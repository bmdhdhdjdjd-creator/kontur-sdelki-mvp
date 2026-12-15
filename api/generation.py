"""Local Qwen inference. Never pass filenames, raw OCR, names or user input to the model."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from threading import Lock
import time

from cryptography.fernet import InvalidToken
from fastapi import HTTPException
from .main import RULES

MODEL='Qwen3-0.6B · Q6_K'
EXEC=Path(os.getenv('KONTUR_COMPLETION','/opt/llama/llama-completion'))
WEIGHTS=Path(os.getenv('KONTUR_GGUF','/opt/model/qwen.gguf'))
LOCK=Lock()
RECENT={}
VERSION='1'


def available():
    return EXEC.is_file() and WEIGHTS.is_file()


def context(case, expert):
    a=case['assessment']
    issues=[]
    descriptions={
        'authority':'Полномочия представителя вызывают сомнения.',
        'contact':'Нужно проверить, действительно ли собственник намерен продать квартиру.',
        'recipient':'Получатель платежа требует дополнительной проверки.',
        'lastchange':'Перед оплатой изменились реквизиты.',
    }
    for signal in a['signals']:
        rule=RULES[signal['id']]
        issues.append(descriptions.get(signal['id'],'Требуется проверка по пункту «'+rule['label']+'».')+' '+rule['action'])
    issues.extend(note for note in expert['observations'] if not (a['signals'] and note.startswith('Для проверки номера')))
    if {'recipient','lastchange'} <= {s['id'] for s in a['signals']}:
        issues.insert(0,'До независимого подтверждения получателя перевод по изменённым платёжным реквизитам следует отложить.')
    if not issues:
        issues.append('В материалах проверки конкретные сигналы не отмечены. Это не подтверждает безопасность.')
    if a['missing'] and not a['signals'] and not expert['alerts']:
        issues.append('Остались непроверенные пункты, в том числе '+', '.join(RULES[k]['label'].lower() for k in a['missing'][:3])+'.')
    return issues


def prompt_for(issues):
    return """<|im_start|>system
Ты пишешь по-русски для специалиста по сделкам с квартирами. Используй только данные из записки. Не придумывай причины, суммы, законы или обстоятельства. Не выноси вердикт. /no_think<|im_end|>
<|im_start|>user
Подготовь краткое заключение о проверке квартиры перед покупкой. Изложи факты из записки и предложи порядок проверки. Не утверждай, что документы достоверны или что факт обмана установлен. Без заголовка, нумерации и вступления.
Записка:
""" + '\n'.join(issues[:8]) + """
<|im_end|>
<|im_start|>assistant
<think>

</think>

В первую очередь следует"""


def infer(issues):
    env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','TEMP','TMP','WINDIR','PATH')}
    result=subprocess.run([str(EXEC),'-m',str(WEIGHTS),'-t','2','-b','64','-ub','64',
        '-c','1280','-n','255','--temp','0.25','--seed','42','--no-conversation',
        '--no-display-prompt','--no-warmup','--simple-io','-p',prompt_for(issues)],
        env=env,timeout=38,check=True,capture_output=True,stdin=subprocess.DEVNULL)
    output=result.stdout.decode('utf8').replace('[end of text]','').strip()
    output='В первую очередь следует '+ ' '.join(output.split())
    if len(output)<50 or not re.search('[а-яА-Я]', output) or re.search(
            r'[<>]|https?://|[\u4e00-\u9fff]|\d{3}|гарантирован|можно подписать|сделка безопасна|является мошенником|без рисков', output,re.I):
        raise ValueError('unusable draft')
    if output[-1] not in '.?!':
        output=output[:output.rfind('.')+1]
    if len(output)<50:
        raise ValueError('incomplete draft')
    if re.search(r'гарантия безопасности|разрешено подписать|признаков мошенничества нет',output,re.I):
        raise ValueError('unsafe claim')
    return output


def draft(case,expert,vault,cipher,actor=None):
    issues=context(case,expert)
    key=hashlib.sha256(json.dumps([VERSION,MODEL,case['id'],case['revision'],issues]).encode()).hexdigest()
    path=vault/(case['id']+'.draft')
    try:
        cached=json.loads(cipher.decrypt(path.read_bytes()))
        if cached.get('key')==key:
            return cached['data']
    except (OSError,InvalidToken,ValueError,KeyError):
        pass
    if actor is None:
        return None
    if not available():
        raise HTTPException(503,'Модель недоступна. Сверка документов сохранена.')
    if not LOCK.acquire(blocking=False):
        raise HTTPException(429,'Модель занята. Повторите через минуту.')
    try:
        now=time.monotonic()
        for user,stamp in list(RECENT.items()):
            if now-stamp>30:
                RECENT.pop(user,None)
        if actor in RECENT:
            raise HTTPException(429,'Подождите 30 секунд перед следующим запросом.')
        RECENT[actor]=now
        try:
            text=infer(issues)
        except ValueError:
            text=infer(['Сформулируйте план сверки.']+issues[:2])
        data={'model':MODEL,'text':text,'revision':case['revision'],
              'notice':'Черновик ИИ. Сверьте каждое утверждение с оригиналами. Решение принимает специалист.'}
        tmp=path.with_suffix('.draft.tmp')
        tmp.write_bytes(cipher.encrypt(json.dumps(dict(key=key,data=data)).encode()))
        tmp.replace(path)
        return data
    except (OSError,ValueError,subprocess.SubprocessError):
        raise HTTPException(503,'Не удалось подготовить полный черновик. Доступна сверка документов.') from None
    finally:
        LOCK.release()
