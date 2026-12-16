"""Append-only corrections. Raw OCR and original bytes remain immutable."""
import json
from datetime import datetime, timezone

from cryptography.fernet import InvalidToken
from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Column, Integer, String, Table, Text, insert, select, update

from .expert import cached, normalize, PATTERNS
from .storage import cases, documents, metadata

corrections = Table('ocr_corrections', metadata,
    Column('document', String(36), primary_key=True),
    Column('revision', Integer, primary_key=True),
    Column('payload', Text, nullable=False))


class Correction(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, strict=True)
    revision: int = Field(ge=0)
    index: int | None = Field(None, ge=0)
    label: str = Field(max_length=50)
    page: int = Field(ge=1, le=8)
    value: str = Field(min_length=1, max_length=240)
    reason: str = Field(min_length=5, max_length=300)


def enrich_docs(conn, docs, vault, cipher):
    by_id = {doc['id']: {**doc, 'analysis': cached(vault, cipher, doc)} for doc in docs}
    if not by_id:
        return []
    stmt = select(corrections).where(corrections.c.document.in_(by_id)).order_by(corrections.c.revision)
    for row in conn.execute(stmt).mappings():
        info = by_id[row['document']]['analysis']
        try:
            item = json.loads(cipher.decrypt(row['payload'].encode()))
            if item['document'] != row['document'] or item['revision'] != row['revision']:
                raise ValueError()
            index = item['index']
            field = dict(label=item['label'], value=item['value'], page=item['page'], method='Вручную')
            if index is None:
                info['fields'].append(field)
            elif info['fields'][index] == item['before']:
                info['fields'][index] = field
            else:
                raise ValueError()
            info.setdefault('history', []).append(item)
        except (InvalidToken, ValueError, IndexError, KeyError) as error:
            raise HTTPException(503, 'Не удалось проверить историю сверки.') from error
    return list(by_id.values())


def install_corrections(app, engine, vault, cipher, authenticated, get_case, claim_revision, append_event):
    @app.post('/api/cases/{case_id}/documents/{document_id}/corrections')
    def correct(case_id: str, document_id: str, body: Correction, user=Depends(authenticated)):
        with engine.begin() as conn:
            row = get_case(conn, case_id, user)
            doc = conn.execute(select(documents).where(documents.c.case_id == case_id,
                               documents.c.id == document_id)).mappings().first()
            if not doc:
                raise HTTPException(404, 'Документ не найден.')
            claim_revision(conn, row, body.revision)
            info = enrich_docs(conn, [doc], vault, cipher)[0]['analysis']
            value = normalize(body.label, body.value)
            if not value or body.label not in PATTERNS or body.page > info['pages']:
                raise HTTPException(422, 'Проверьте поле, значение и страницу документа.')
            before = None
            if body.index is not None:
                if body.index >= len(info['fields']):
                    raise HTTPException(422, 'Поле не найдено.')
                before = info['fields'][body.index]
                if before['label'] != body.label or (before['value'],before['page']) == (value,body.page):
                    raise HTTPException(422, 'Исправьте выбранный реквизит или его страницу.')
            item = dict(body.model_dump(), document=document_id, revision=row['revision']+1,
                        value=value, before=before, actor=user['id'], at=datetime.now(timezone.utc).isoformat())
            conn.execute(insert(corrections).values(document=document_id, revision=item['revision'],
                         payload=cipher.encrypt(json.dumps(item).encode()).decode()))
            answers = json.loads(row['answers'])
            for answer in answers.values():
                answer['phase'] = -1
            conn.execute(update(cases).where(cases.c.id == case_id).values(
                decision=None, answers=json.dumps(answers)))
            append_event(conn, {**row, 'revision': item['revision']}, user, 'document_corrected',
                         {'id': document_id, 'label': body.label, 'page': body.page})
        return {'revision': item['revision']}
