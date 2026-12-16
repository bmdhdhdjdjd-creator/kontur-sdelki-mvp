"""Render the same authorised snapshot as the JSON report, without remote services."""
from io import BytesIO
from pathlib import Path
from typing import Literal

from fastapi import Depends, HTTPException, Response
from docx import Document
from docx.shared import Pt, RGBColor
from fpdf import FPDF

PHASES = ('До подписания','До регистрации','До расчётов')
LABELS = {'ok':'Подтверждено вручную','risk':'Сигнал','na':'Не применимо',
          'unknown':'Нет отметки','incomplete':'Недостаточно данных',
          'review':'Нужна проверка','pause':'Пауза','continue':'Можно продолжить'}


def sections(r, groups):
    a = r['assessment']
    yield 'Контур сделки', [r['title'], '№ '+r['id'], r['generated_at'][:19]+' UTC · '+PHASES[r['stage']],
        LABELS[a['outcome']], f"Проверено {a['checked']} из {a['total']}", r['notice']]
    yield 'Объект', [label+' · '+(r['profile'].get(key) or 'Нет данных') for key,label in (
        ('address','Адрес'),('cadastral','Кадастровый номер'),('area','Площадь, м²'),
        ('price','Стоимость, ₽'),('basis','Основание права'),('source','Источник'))]
    decision = r.get('decision')
    yield 'Решение специалиста', [LABELS[decision['value']], decision['reason'],decision['date']] if decision else ['Не принято']
    for g in groups:
        rows = []
        for rule in g['rules']:
            key = rule['id']
            v = r['answers'].get(key,{}).get('value','unknown')
            if rule['stage'] > r['stage'] and v != 'risk':
                continue
            label = LABELS[v]+(' · нужна сверка' if key in a['missing'] else '')
            if v=='risk' and rule.get('critical'):
                label='КРИТИЧЕСКИЙ СИГНАЛ'
            rows.extend([rule['label']+' — '+label,'Для проверки · '+rule['source']])
            if v=='risk':
                rows.append(rule['action'])
        if rows:
            yield g['label'], rows
    yield 'Документы', [d['name'] for d in r['documents']] or ['Документы отсутствуют']
    for key, label in [('evidence','Реквизиты'),('alerts','Расхождения и пробелы'),('actions','Рекомендации')]:
        if r['expert'][key]:
            yield label, r['expert'][key]
    if r['draft']:
        yield 'Гипотеза ИИ · '+r['draft']['model'], [r['draft']['text'],r['draft']['notice']]
    yield 'Ограничения и источники', [s['name']+' · '+s['detail'] for s in r['sources']]+[
        'Версия правил · '+a['rules_version'],r['expert']['notice']]


def document(blocks):
    doc = Document()
    doc.styles['Normal'].font.size = Pt(11)
    for title, lines in blocks:
        doc.add_heading(title,1)
        for line in lines:
            doc.add_paragraph(line)
    doc.sections[0].footer.paragraphs[0].add_run('Контур сделки    /    Предварительное заключение').font.color.rgb=RGBColor(24,68,105)
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


def pdf(blocks):
    doc = FPDF()
    fonts = [Path(p) for p in ('C:/Windows/Fonts/arial.ttf','/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
             '/System/Library/Fonts/Supplemental/Arial.ttf')]
    font = next((p for p in fonts if p.is_file()), None)
    if not font:
        raise HTTPException(503,'Установите шрифт DejaVu Sans на сервере.')
    doc.add_font('Kontur',fname=str(font))
    doc.set_margins(17,16,17)
    doc.set_auto_page_break(True,17)
    doc.add_page()
    for title, lines in blocks:
        if doc.will_page_break(25):
            doc.add_page()
        doc.ln(4)
        doc.set_fill_color(231,241,250)
        doc.set_text_color(15,59,96)
        doc.set_font('Kontur',size=14)
        doc.multi_cell(0,10,title,fill=True,new_x='LMARGIN',new_y='NEXT')
        doc.set_text_color(28,43,63)
        doc.set_font('Kontur',size=10)
        for line in lines:
            doc.multi_cell(0,6,line,new_x='LMARGIN',new_y='NEXT')
    return bytes(doc.output())


def install_exports(app, authenticated, report, groups):
    @app.get('/api/cases/{case_id}/export/{fmt}')
    def export(case_id:str, fmt:Literal['pdf','docx'], revision:int, user=Depends(authenticated)):
        snapshot = report(case_id,user)
        if snapshot['revision']!=revision:
            raise HTTPException(409,'Карточка изменилась. Обновите данные.')
        blocks = [(title,[''.join(c for c in str(s) if c.isprintable() or c=='\n') for s in rows])
                  for title, rows in sections(snapshot,groups)]
        data = pdf(blocks) if fmt=='pdf' else document(blocks)
        mime = 'application/pdf' if fmt=='pdf' else 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        return Response(data, media_type=mime,headers={'Content-Disposition':f'attachment; filename="kontur.{fmt}"'})
