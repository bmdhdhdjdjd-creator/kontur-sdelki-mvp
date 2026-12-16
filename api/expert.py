"""Local nearest-example classifier and traceable, extractive case summary."""
from collections import Counter
from pathlib import Path
from threading import BoundedSemaphore
from tempfile import TemporaryDirectory
from cryptography.fernet import InvalidToken
import json
import math
import os
import re
import subprocess
import sys
import sysconfig

from .analysis import structured_checks
from .main import RULES

# Small synthetic reference set. No training on customer uploads.
SAMPLES = {
    'Выписка ЕГРН': ['выписка из единого государственного реестра недвижимости об объекте недвижимости',
                    'выписка егрн кадастровый номер правообладатель вид права ограничение прав'],
    'Договор купли-продажи': ['договор купли продажи квартиры продавец покупатель цена договора',
                              'продавец обязуется передать в собственность покупателя квартиру порядок расчетов'],
    'Доверенность': ['доверенность настоящей доверенностью уполномочиваю представлять мои интересы',
                     'доверенность удостоверена нотариусом доверитель срок полномочий'],
    'Соглашение о задатке': ['соглашение о задатке сумма задатка передана в счет оплаты квартиры',
                             'договор задатка покупатель передал продавцу денежные средства в качестве задатка']
}
SLOTS = BoundedSemaphore(2)
OCR_TIMEOUT = 30


def vector(text):
    clean = ' '.join(re.findall('[а-я]+', text.lower().replace('ё','е')))
    return Counter(clean[i:i+3] for i in range(len(clean)-2))


def cosine(a,b):
    return sum(a[t]*b[t] for t in b)/max(1,math.hypot(*a.values())*math.hypot(*b.values()))


MODEL = [(name,vector(sample)) for name,samples in SAMPLES.items() for sample in samples]


def classify(text):
    v = vector(text[:400])
    scores = {name:max(cosine(v,x) for label,x in MODEL if label==name) for name in SAMPLES}
    first,second = sorted(scores,key=scores.get,reverse=True)[:2]
    return first if scores[first]>=.32 and scores[first]-scores[second]>.07 else 'Тип не определён'


PATTERNS = dict([
    ('Кадастровый номер',r'(?<!\d)(\d{2}\s*:\s*\d{2}\s*:\s*\d{6,7}\s*:\s*\d{1,9})(?!\d)'),
    ('Площадь, м²',r'(?:общая )?площадь(?: квартиры| объекта)?\s*[:–-]?\s*(\d{1,5}(?:[.,]\d{1,3})?)\s*(?:кв\.?\s*м|м[²2])'),
    ('Цена, ₽',r'цена(?: договора| квартиры| объекта)?\s*[:–-]?\s*(\d[\d ]{2,15})\s*(?:руб|₽)'),
    ('Адрес',r'\bадрес(?: квартиры| объекта| недвижимости)?\s*[:–-]\s*([^;\n]{5,180})'),
    ('Продавец', r'\b(?:продавец|правообладатель)\s*[:–-]\s*([а-яё-]+(?: +[а-яё-]+){1,2})'),
    ('Покупатель', r'\bпокупатель\s*[:–-]\s*([а-яё-]+(?: +[а-яё-]+){1,2})'),
    ('Доля', r'\bдоля(?: в праве)?\s*[:–-]?\s*(\d{1,5}\s*/\s*\d{1,5})'),
    ('Дата документа', r'\b(?:дата(?: договора| выдачи| документа)?|от)\s*[:–-]?\s*(\d{2}\.\d{2}\.\d{4})\b'),
    ('Номер документа', r'\b(?:договор[а]?|документ[а]?|выписк[аи]|доверенность)\s*№\s*([\w/-]{1,60})'),
    ('Условия расчётов', r'\b(?:условия оплаты|(?:условия|порядок) расч[её]тов)\s*[:–-]\s*([^\n;]{3,200})'),
])


def normalize(label,value):
    value=' '.join(value.split()).strip(' .;')
    if label in ('Площадь, м²','Цена, ₽','Кадастровый номер','Доля'):
        value=value.replace(' ','').replace(',','.')
    if label=='Площадь, м²' and re.fullmatch(r'\d{1,5}(?:\.\d{1,3})?',value):
        value=str(float(value)).removesuffix('.0')
    return value


def extract(pages):
    result = {'kind':classify(pages[0][0]),'pages':len(pages),'fields':[], 'warnings':[]}
    for i,(raw,method,*metrics) in enumerate(pages,1):
        raw=raw.replace('\r\n','\n').replace('\r','\n').replace('\xa0',' ')
        text = ' '.join(raw.lower().replace('ё','е').split())
        if len(re.findall('[а-я]',text))<10:
            result['warnings'].append(f'Стр. {i} · мало читаемого текста. Загрузите чёткую копию.')
        for label,pattern in PATTERNS.items():
            values = set()
            for match in re.finditer(pattern,raw,re.I):
                value=normalize(label,match[1])
                line=raw.count('\n',0,match.start(1))+1
                scores=metrics[0] if metrics else []
                confidence=scores[line-1] if line<=len(scores) else None
                if value and value not in values:
                    result['fields'].append(dict(label=label,value=value,page=i,method=method,
                                                 line=line,confidence=confidence))
                    values.add(value)
                if len(values)>=5:
                    result['warnings'].append(f'Стр. {i} · много значений, проверьте весь перечень вручную.')
                    break
        for pattern,note in [
            (r'\b(?:ипотек[аиу]|залог[ае]?|арест[а]?|запрета? регистрационных действий)\b',
             'Упомянуто возможное ограничение. Сверьте контекст и актуальную выписку ЕГРН.'),
            (r'по доверенности|настоящей доверенностью','Сверьте полномочия представителя и срок доверенности.'),
            (r'на счет третьего лица|передать деньги третьему лицу','Проверьте получателя платежа и основание выплаты третьему лицу.')]:
            if re.search(pattern,text):
                result['warnings'].append(f'Стр. {i} · {note}')
    if not result['fields']:
        result['warnings'].append('Реквизиты объекта не извлечены. Сверьте документ вручную.')
    return result


def unsafe_pdf(payload):
    # Conservative quarantine of explicit active content, not a malware verdict.
    return payload.startswith(b'%PDF-') and bool(re.search(
        rb'/(?:JavaScript|JS|Launch|EmbeddedFile|RichMedia|SubmitForm|ImportData)\b',payload,re.I))


def recognize(payload):
    if unsafe_pdf(payload):
        return dict(kind='Карантин',pages=0,fields=[],warnings=[
            'Есть признаки активного содержимого PDF. Распознавание и скачивание заблокированы.'])

    if not SLOTS.acquire(blocking=False):
        from fastapi import HTTPException
        raise HTTPException(429,'Распознавание занято. Повторите через минуту.')
    try:
        worker = Path(__file__).resolve().with_name('read_document.py')
        with TemporaryDirectory(prefix='kontur-ocr-') as scratch:
            env = {k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR')}
            env.update(OMP_THREAD_LIMIT='1', HOME=scratch, TMPDIR=scratch, TEMP=scratch, TMP=scratch)
            command = [sys.executable, '-I', '-B', str(worker)]
            if os.name == 'nt' and sys.prefix != sys.base_prefix:
                # A Windows venv launcher can leave the child holding the pipe after a timeout.
                # Start the interpreter directly, adding only this venv's package directory.
                command = [sys._base_executable, '-I', '-B', '-S', '-c',
                           'import runpy,sys;sys.path.insert(0,sys.argv[1]);runpy.run_path(sys.argv[2],run_name="__main__")',
                           sysconfig.get_path('purelib'), str(worker)]
            proc = subprocess.run(command,
                                  env=env, cwd=scratch, close_fds=True, input=payload,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  check=True, timeout=OCR_TIMEOUT)
        return extract(json.loads(proc.stdout))
    except subprocess.TimeoutExpired:
        return dict(kind='Не распознано',pages=0,fields=[],warnings=[
            'Превышено время распознавания. Разделите документ на части и повторите сверку.'])
    except (ValueError,IndexError,OSError,subprocess.SubprocessError):
        return {'kind':'Не распознано','pages':0,'fields':[],
                'warnings':['Не удалось прочитать файл. Проверьте формат и качество, разбейте PDF на части до 8 страниц.']}
    finally:
        SLOTS.release()


def analysis_path(vault,doc):
    return vault/(doc['id']+'.ocr')


def analyze(vault,cipher,doc,payload):
    info = recognize(payload)
    info['digest'] = doc['digest']
    info['document'] = doc['id']
    analysis_path(vault,doc).write_bytes(cipher.encrypt(json.dumps(info).encode()))
    return info


def cached(vault,cipher,doc):
    try:
        info=json.loads(cipher.decrypt(analysis_path(vault,doc).read_bytes()))
        if info['digest']==doc['digest'] and info['document']==doc['id']:
            return info
    except (OSError,InvalidToken,ValueError,KeyError):
        pass
    return dict(kind='Нет анализа',fields=[],pages=0,warnings=['Загрузите повторно для распознавания.'])


# Weighted nearest neighbours over anonymised teaching cases. Route is advisory.
ROUTES = {
    'Объект': ('cadastre mismatch|mismatch|cadastre title|cadastre matching',
               'Положите рядом страницы с описанием объекта. Сопоставьте квартиру, а не дом или земельный участок.'),
    'Право продавца': ('title basis|history share|share minors consent|title occupancy',
                       'Восстановите цепочку переходов права и проверьте состав собственников.'),
    'Полномочия': ('authority proxy|identity contact|coercion matching|identity authority',
                  'Отдельно подтвердите волю собственника и полномочия подписанта на получение денег.'),
    'Ограничения': ('burden mention|burden registration|dispute enforcement|bankruptcy dispute',
                    'Уточните вид ограничения, дату записи и основание её снятия.'),
    'Расчёты': ('recipient lastchange|price deposit|recipient transfer|method release|price conflict',
                'Сопоставьте договорную цену, получателя и условие перечисления средств. Уточните причины изменений.'),
}


def route(features):
    neighbours=[]
    for label,(examples,_) in ROUTES.items():
        for example in examples.split('|'):
            sample=set(example.split())
            score=len(sample & features)/len(sample | features)
            if score:
                neighbours.append((score,label))
    votes=Counter()
    for score,label in sorted(neighbours,reverse=True)[:3]:
        votes[label]+=score**2
    if not votes:
        return ''
    label=votes.most_common(1)[0][0]
    return 'Фокус проверки по учебным примерам — '+label.lower()+'. '+ROUTES[label][1]


def conclude(case,docs,vault,cipher):
    facts,alerts,actions,inventory = {},[],[],[]
    observations=[]
    unreadable=False
    numbered=set()
    seen=set()
    features={s['id'] for s in case['assessment']['signals']}
    for doc in sorted(docs,key=lambda d:(d['created_at'],d['id'])):
        info=doc.get('analysis') or cached(vault,cipher,doc)
        unreadable |= not info['pages']
        name=doc['name']
        if doc['digest'] in seen:
            inventory.append(f'{name} · повторная копия, исключена из сверки')
            continue
        seen.add(doc['digest'])
        if info['kind']=='Доверенность':
            features.add('proxy')
        for note in info['warnings']:
            if 'ограничение' in note:
                features.add('mention')
            if 'получателя' in note:
                features.add('transfer')
        inventory.append(f"{name} · {info['kind']} · страниц обработано {info['pages']}")
        for field in info['fields']:
            if field['label']=='Кадастровый номер':
                numbered.add(doc['digest'])
            ref=f"{name}, стр. {field['page']} ({field['method']})"
            facts.setdefault(field['label'],{}).setdefault(field['value'],set()).add(ref)
        alerts.extend(f'{name} · {w}' for w in info['warnings'])
    evidence=[]
    findings=[]
    differences=[]
    for label,values in facts.items():
        for value,refs in values.items():
            evidence.append(f"{label} — {value} · {', '.join(sorted(refs))}")
        if len(values)==1 and len(next(iter(values.values())))>1:
            findings.append(f'{label} · повторяется одно значение. Сверьте его с оригиналами.')
        if len(values)>1 and label in ('Дата документа','Номер документа'):
            findings.append(f'{label} · сверяйте реквизиты каждого документа отдельно.')
            continue
        if len(values)>1:
            differences.append(label.split(',')[0].lower())
            features.add('conflict' if label.startswith('Цена') else 'mismatch')
            alerts.insert(0,f'{label} · значения расходятся. Уточните, относятся ли они к одной квартире, и сверьте оригиналы.')
        if label=='Кадастровый номер' and any(not v.startswith('77:') for v in values):
            observations.append('Уточните регион объекта по номеру.')
            alerts.append('Номер вне префикса 77. Уточните регион объекта.')
    if differences:
        observations.insert(0,'В документах не совпадают следующие сведения — '+', '.join(differences)+'. Сначала сверьте оригиналы. Возможно, при распознавании текста возникла ошибка.')
    if 'mention' in features:
        observations.append('В тексте упомянуто возможное ограничение. Уточните контекст и наличие актуальных обременений по выписке ЕГРН.')
    if 'proxy' in features:
        observations.append('Возможно участие представителя. Сверьте срок и объём полномочий с оригиналом доверенности.')
    if 'transfer' in features:
        observations.append('Упомянута оплата третьему лицу. Уточните основание и получателя.')
    if not docs:
        observations.append('Запросите выписку ЕГРН и проект договора для сверки.')
    elif len(numbered)<2:
        observations.append('Для проверки номера квартиры не хватает двух независимых документов с читаемыми реквизитами.')
    if unreadable:
        observations.append('Есть непрочитанный документ. Запросите более чёткую копию.')
    notes, suggested, comparison = structured_checks(case,facts)
    alerts.extend(notes)
    actions.extend(suggested)
    if comparison:
        findings.append(comparison)
    if notes:
        observations.append('Отмечены расхождения в сведениях карточки. Сверьте их с оригиналами.')
    a=case['assessment']
    if not docs:
        actions.append('Добавьте учебную выписку ЕГРН и проект договора для сверки объекта.')
    elif len(numbered)<2:
        actions.append('Для сопоставления нужны два разных документа с читаемым кадастровым номером.')
    focus=route(features)
    if focus:
        actions.insert(0,focus)
    for signal in a['signals']:
        actions.append(signal['action'])
    for key in a['missing'][:4]:
        actions.append(RULES[key]['label']+' — '+RULES[key]['source'])
    if not a['missing'] and not a['signals'] and not alerts:
        actions.append('Повторно сверьте источники перед сменой этапа и передайте дело специалисту.')
    if not actions:
        actions.append('Уточните замечания к файлам до передачи дела специалисту.')
    headline = ('Приоритетная проверка' if alerts or a['signals'] else
                'Недостаточно сведений' if a['missing'] or len(numbered)<2 else 'Передать на итоговую сверку')
    if a['outcome']=='pause':
        headline='Рекомендуется пауза'
    return dict(market=comparison,observations=observations,headline=headline,summary=f"Документов — {len(docs)}. Ручных проверок — {a['checked']} из {a['total']}. Сигналов по отметкам — {len(a['signals'])}.",
                inventory=inventory,evidence=findings+evidence,alerts=alerts,actions=actions,
                notice='Модель по сходству текста предполагает тип документа. Сверка реквизитов выполняется по правилам. Возможны ошибки OCR. Подлинность и сведения реестров не проверены. Решение принимает специалист.')
