"""Authenticated, local-first working model. External registries remain disconnected."""
import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, insert, select, update, text
from sqlalchemy.exc import SQLAlchemyError

from starlette.concurrency import run_in_threadpool
from . import generation
from .support import install_support
from .expert import analyze, analysis_path, conclude
from .main import GROUPS, RULES, Screening, evaluate
from .security import check_password, digest, hash_password
from .storage import attempts, cases, connect, documents, events, sessions, users
from .registration import identifier, install
from .providers import install_providers, options
from .push import public_key, install_push
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

ROOT = Path(__file__).resolve().parents[1]
RULE_VERSION = hashlib.sha256((ROOT/'docs/rules.json').read_bytes()).hexdigest()
SOURCES = [
    {'id': key, 'name': name, 'status': 'not_connected', 'detail': 'Доступ не предоставлен. Автоматическая проверка не выполнялась.'}
    for key, name in [('egrn','Росреестр / ЕГРН'), ('fssp','ФССП'), ('bankruptcy','ЕФРСБ / Федресурс'),
                      ('courts','Судебные источники'), ('notary','Нотариальные доверенности'), ('identity','Проверка личности')]
]

def now():
    return datetime.now(timezone.utc).isoformat()

def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))

def create_user(engine, username, password, role):
    if role not in ('analyst', 'reviewer', 'admin') or not username.strip() or len(username) > 80:
        raise ValueError('Invalid user or role')
    with engine.begin() as conn:
        conn.execute(insert(users).values(id=str(uuid4()), username=username.strip(), password=hash_password(password), role=role))

class Model(BaseModel):
    model_config = ConfigDict(extra='forbid')

class Login(Model):
    username: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)

class NewCase(Model):
    title: str = Field(min_length=1, max_length=160)

class CaseUpdate(Screening):
    revision: int = Field(strict=True, ge=0)

class Decision(Model):
    revision: int = Field(strict=True, ge=0)
    value: Literal['continue', 'review', 'pause']
    reason: str = Field(min_length=10, max_length=2000)

def assessment_for(row):
    answers = json.loads(row['answers'])
    values = {k: a['value'] for k, a in answers.items() if RULES[k]['stage'] <= row['stage'] and
              (a['phase'] == row['stage'] or a['value'] == 'risk')}
    result = evaluate(Screening(stage=row['stage'], answers=values))
    missing = [k for k, rule in RULES.items() if rule['stage'] <= row['stage'] and
               (k not in answers or answers[k]['phase'] != row['stage'] or answers[k]['value'] == 'unknown')]
    result['missing'] = missing
    result['checked'] = result['total'] - len(missing)
    if missing and result['outcome'] == 'continue':
        result['outcome'] = 'incomplete'
    result['rules_version'] = RULE_VERSION
    result['source_mode'] = 'manual'
    return result

def present(row):
    return {**dict(row), 'answers': json.loads(row['answers']),
            'decision': json.loads(row['decision']) if row['decision'] else None,
            'assessment': assessment_for(row)}

def append_event(conn, row, user, action, detail):
    last = conn.execute(select(events).where(events.c.case_id == row['id']).order_by(events.c.sequence.desc()).limit(1)).mappings().first()
    previous = last['digest'] if last else '0'*64
    payload = encoded({'at': now(), 'actor': user['username'], 'action': action, 'detail': detail,
                       'rules_version': RULE_VERSION, 'revision': row['revision']})
    conn.execute(insert(events).values(id=str(uuid4()), case_id=row['id'], sequence=last['sequence']+1 if last else 1,
        payload=payload, previous=previous, digest=digest(previous+payload)))

def create_app(database_url, storage, encryption_key, secure=True, public_origin=None, *, engine=None):
    app = FastAPI(title='Контур сделки — рабочая модель', version='0.2.0', docs_url=None, redoc_url=None, openapi_url=None)
    if engine is None:
        engine = connect(database_url)
    vault = Path(storage).resolve()
    vault.mkdir(parents=True, exist_ok=True)
    cipher = Fernet(encryption_key)
    app.state.engine, app.state.storage = engine, vault
    install_support(app,public_origin)
    dummy_password = hash_password(secrets.token_urlsafe(32))
    if public_origin:
        install(app, engine, encryption_key, public_origin)
        phone_name, provider_session = install_providers(app, engine, encryption_key, public_origin, secure)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        return JSONResponse({'detail':'Проверьте заполненные поля.'}, status_code=422)

    @app.get('/api/features')
    def features():
        return {'pushKey':public_key() if public_origin else '', 'registration':bool(public_origin), 'providers':options() if public_origin else {}}

    @app.middleware('http')
    async def security_headers(request, call_next):
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            origin = request.headers.get('origin')
            if origin and origin != (public_origin or str(request.base_url).rstrip('/')):
                return Response('Недопустимый источник запроса', status_code=403)
            if request.headers.get('sec-fetch-site') == 'cross-site':
                return Response('Недопустимый источник запроса', status_code=403)
            length = request.headers.get('content-length')
            if length and (not length.isdecimal() or int(length) > 6*1024*1024):
                return Response('Слишком большой запрос', status_code=413)
        response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        response.headers['Cache-Control'] = 'no-store'
        if secure:
            response.headers['Strict-Transport-Security'] = 'max-age=31536000'
        return response

    def authenticated(request: Request):
        token = request.cookies.get('kontur_session', '')
        with engine.connect() as conn:
            session = conn.execute(select(sessions).where(sessions.c.id == digest(token))).mappings().first()
            if not session or session['expires'] <= int(time.time()):
                raise HTTPException(401, 'Войдите в кабинет.')
            user = conn.execute(select(users).where(users.c.id == session['user_id'])).mappings().first()
        if not user:
            raise HTTPException(401, 'Пользователь недоступен.')
        if request.method not in ('GET', 'HEAD') and not hmac.compare_digest(request.headers.get('x-csrf-token', ''), session['csrf']):
            raise HTTPException(403, 'Обновите страницу: защитный токен недействителен.')
        return {**dict(user), 'csrf': session['csrf']}

    if public_origin:
        install_push(app, engine, encryption_key, authenticated, phone_name, provider_session, secure)

    def get_case(conn, case_id, user):
        row = conn.execute(select(cases).where(cases.c.id == case_id)).mappings().first()
        if not row or (row['owner'] != user['id'] and user['role'] not in ('reviewer', 'admin')):
            raise HTTPException(404, 'Карточка не найдена.')
        return row

    def claim_revision(conn, row, revision):
        changed = conn.execute(update(cases).where(cases.c.id == row['id'], cases.c.revision == revision).values(revision=revision+1))
        if changed.rowcount != 1:
            raise HTTPException(409, 'Карточка изменена. Загрузите её снова перед сохранением.')

    @app.get('/healthz')
    def health():
        try:
            with engine.connect() as conn:
                conn.execute(text('SELECT 1'))
        except SQLAlchemyError:
            raise HTTPException(503, 'Хранилище недоступно.')
        return {'status': 'ok', 'mode': 'working_model', 'rules_version': RULE_VERSION}

    @app.post('/api/login')
    def login(body: Login, request: Request, response: Response):
        name = body.username.strip()
        if '@' in name:
            name = identifier(name, encryption_key)
        elif name.startswith('mail:'):
            raise HTTPException(401, 'Введите адрес почты.')
        key = digest(name.casefold())
        stamp = int(time.time())
        with engine.begin() as conn:
            attempt = conn.execute(select(attempts).where(attempts.c.id == key)).mappings().first()
            if attempt and attempt['until'] > stamp and attempt['count'] >= 5:
                raise HTTPException(429, 'Слишком много попыток. Повторите через 15 минут.')
            user = conn.execute(select(users).where(users.c.username == name)).mappings().first()
            valid = check_password(body.password, user['password'] if user else dummy_password)
            if not user or not valid:
                count = attempt['count']+1 if attempt and attempt['until'] > stamp else 1
                conn.execute(delete(attempts).where(attempts.c.id == key))
                conn.execute(insert(attempts).values(id=key, count=count, until=stamp+900))
            else:
                conn.execute(delete(attempts).where(attempts.c.id == key))
                token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
                conn.execute(delete(sessions).where(sessions.c.expires <= stamp))
                conn.execute(insert(sessions).values(id=digest(token), user_id=user['id'], csrf=csrf, expires=stamp+28800))
        if not user or not valid:
            raise HTTPException(401, 'Неверный логин или пароль.')
        response.set_cookie('kontur_session', token, httponly=True, secure=secure, samesite='strict', max_age=28800)
        return {'username': user['username'], 'role': user['role'], 'csrf': csrf}

    @app.get('/api/me')
    def me(user=Depends(authenticated)):
        return {k: user[k] for k in ('username', 'role', 'csrf')}

    @app.post('/api/logout')
    def logout(request: Request, response: Response, user=Depends(authenticated)):
        with engine.begin() as conn:
            conn.execute(delete(sessions).where(sessions.c.id == digest(request.cookies.get('kontur_session', ''))))
        response.delete_cookie('kontur_session')
        return {'ok': True}

    @app.get('/api/rules')
    def rules(user=Depends(authenticated)):
        return {'groups': GROUPS, 'version': RULE_VERSION}

    @app.get('/api/sources')
    def sources(user=Depends(authenticated)):
        return SOURCES

    @app.get('/api/cases')
    def list_cases(user=Depends(authenticated)):
        latest = (select(events.c.payload).where(events.c.case_id == cases.c.id)
                  .order_by(events.c.sequence.desc()).limit(1).scalar_subquery())
        query = select(cases, latest.label('last_event'))
        if user['role'] == 'analyst':
            query = query.where(cases.c.owner == user['id'])
        with engine.connect() as conn:
            rows = []
            for row in conn.execute(query).mappings():
                card = dict(row)
                event = json.loads(card.pop('last_event') or '{}')
                card['updated_at'] = event.get('at', card['created_at'])
                rows.append(card)
            return [present(row) for row in sorted(rows, key=lambda c: c['updated_at'], reverse=True)[:200]]

    @app.post('/api/cases', status_code=201)
    def new_case(body: NewCase, user=Depends(authenticated)):
        if not body.title.strip():
            raise HTTPException(422, 'Укажите название карточки.')
        row = {'id': str(uuid4()), 'owner': user['id'], 'title': body.title.strip(), 'stage': 0,
               'revision': 0, 'answers': '{}', 'decision': None, 'created_at': now()}
        with engine.begin() as conn:
            conn.execute(insert(cases).values(**row))
            append_event(conn, row, user, 'case_created', {'title': row['title']})
        return present(row)

    @app.get('/api/cases/{case_id}')
    def read_case(case_id: str, user=Depends(authenticated)):
        with engine.connect() as conn:
            return present(get_case(conn, case_id, user))

    @app.put('/api/cases/{case_id}')
    def save_case(case_id: str, body: CaseUpdate, user=Depends(authenticated)):
        evaluate(body)
        with engine.begin() as conn:
            row = get_case(conn, case_id, user)
            if abs(body.stage-row['stage']) > 1:
                raise HTTPException(422, 'Перейдите к соседнему этапу и выполните сверку.')
            claim_revision(conn, row, body.revision)
            answers = json.loads(row['answers'])
            if body.stage != row['stage']:
                for answer in answers.values():
                    answer['phase'] = -1
            for key, value in body.answers.items():
                answers[key] = {'value': value, 'phase': body.stage, 'date': now(), 'source': 'manual', 'actor': user['username']}
            changes = {'stage': body.stage, 'answers': encoded(answers), 'decision': None, 'revision': body.revision+1}
            conn.execute(update(cases).where(cases.c.id == case_id).values(**changes))
            row = {**dict(row), **changes}
            append_event(conn, row, user, 'checks_updated', {'stage': body.stage, 'answers': body.answers})
        return present(row)

    @app.post('/api/cases/{case_id}/decision')
    def decide(case_id: str, body: Decision, user=Depends(authenticated)):
        if user['role'] not in ('reviewer', 'admin'):
            raise HTTPException(403, 'Решение фиксирует специалист.')
        if len(body.reason.strip()) < 10:
            raise HTTPException(422, 'Укажите содержательное обоснование.')
        with engine.begin() as conn:
            row = get_case(conn, case_id, user)
            result = assessment_for(row)
            if body.value == 'continue' and result['outcome'] != 'continue':
                raise HTTPException(422, 'Продолжение недоступно: устраните сигналы и завершите повторную сверку.')
            claim_revision(conn, row, body.revision)
            decision = {'value': body.value, 'reason': body.reason.strip(), 'actor': user['username'], 'date': now(),
                        'stage': row['stage'], 'assessment': result}
            changes = {'decision': encoded(decision), 'revision': body.revision+1}
            conn.execute(update(cases).where(cases.c.id == case_id).values(**changes))
            row = {**dict(row), **changes}
            append_event(conn, row, user, 'decision', decision)
        return present(row)

    @app.get('/api/cases/{case_id}/audit')
    def audit(case_id: str, user=Depends(authenticated)):
        with engine.connect() as conn:
            get_case(conn, case_id, user)
            rows = conn.execute(select(events).where(events.c.case_id == case_id).order_by(events.c.sequence)).mappings().all()
        previous, valid = '0'*64, True
        for index, row in enumerate(rows, 1):
            valid = valid and row['sequence'] == index and row['previous'] == previous and row['digest'] == digest(previous+row['payload'])
            previous = row['digest']
        return {'valid': valid, 'events': [{**json.loads(row['payload']), 'digest': row['digest']} for row in rows]}

    @app.get('/api/cases/{case_id}/documents')
    def list_documents(case_id: str, user=Depends(authenticated)):
        with engine.connect() as conn:
            get_case(conn, case_id, user)
            return [dict(row) for row in conn.execute(select(documents).where(documents.c.case_id == case_id)).mappings()]

    @app.post('/api/cases/{case_id}/documents', status_code=201)
    async def upload(case_id: str, file: UploadFile, user=Depends(authenticated)):
        with engine.connect() as conn:
            get_case(conn, case_id, user)
        payload = await file.read(5*1024*1024+1)
        await file.close()
        if len(payload) > 5*1024*1024:
            raise HTTPException(413, 'Максимальный размер документа — 5 МБ.')
        name = (file.filename or '').replace('\\', '/').split('/')[-1]
        if not name or len(name) > 160 or any(ord(c) < 32 for c in name):
            raise HTTPException(422, 'Недопустимое имя документа.')
        extension = Path(name).suffix.lower()
        signatures = {'.pdf': (b'%PDF-', 'application/pdf'), '.png': (b'\x89PNG\r\n\x1a\n', 'image/png'), '.jpg': (b'\xff\xd8\xff', 'image/jpeg'), '.jpeg': (b'\xff\xd8\xff', 'image/jpeg')}
        signature, mime = signatures.get(extension, (b'', ''))
        if not signature or not payload.startswith(signature):
            raise HTTPException(415, 'Разрешены PDF, PNG и JPEG с соответствующим содержимым.')
        doc = {'id': str(uuid4()), 'case_id': case_id, 'name': name, 'mime': mime, 'size': len(payload),
               'digest': hashlib.sha256(payload).hexdigest(), 'created_at': now()}
        path = vault / (doc['id']+'.enc')
        try:
            path.write_bytes(cipher.encrypt(payload))
            await run_in_threadpool(analyze, vault, cipher, doc, payload)
            with engine.begin() as conn:
                row = get_case(conn, case_id, user)
                claim_revision(conn, row, row['revision'])
                previous_answers = json.loads(row['answers'])
                for answer in previous_answers.values():
                    answer['phase'] = -1
                conn.execute(update(cases).where(cases.c.id == case_id).values(decision=None, answers=encoded(previous_answers)))
                conn.execute(insert(documents).values(**doc))
                append_event(conn, {**dict(row), 'revision': row['revision']+1}, user, 'document_uploaded', doc)
        except BaseException:
            analysis_path(vault,doc).unlink(missing_ok=True)
            path.unlink(missing_ok=True)
            raise
        return doc

    @app.get('/api/cases/{case_id}/documents/{document_id}')
    def download(case_id: str, document_id: str, user=Depends(authenticated)):
        with engine.begin() as conn:
            row = get_case(conn, case_id, user)
            doc = conn.execute(select(documents).where(documents.c.id == document_id, documents.c.case_id == case_id)).mappings().first()
            if not doc:
                raise HTTPException(404, 'Документ не найден.')
            try:
                payload = cipher.decrypt((vault / (doc['id']+'.enc')).read_bytes())
            except (OSError, InvalidToken):
                raise HTTPException(503, 'Документ недоступен или нарушена его целостность.')
            if hashlib.sha256(payload).hexdigest() != doc['digest']:
                raise HTTPException(503, 'Нарушена целостность документа.')
            claim_revision(conn, row, row['revision'])
            append_event(conn, {**dict(row), 'revision': row['revision']+1}, user, 'document_downloaded', {'id': doc['id']})
        return Response(payload, media_type='application/octet-stream', headers={'Content-Disposition': 'attachment; filename="document'+Path(doc['name']).suffix+'"'})

    @app.get('/api/cases/{case_id}/report')
    def report(case_id: str, user=Depends(authenticated)):
        with engine.connect() as conn:
            row = present(get_case(conn, case_id, user))
            docs = [dict(item) for item in conn.execute(select(documents).where(documents.c.case_id == case_id)).mappings()]
            audit_rows = conn.execute(select(events).where(events.c.case_id == case_id).order_by(events.c.sequence)).mappings().all()
        previous, valid = '0'*64, True
        for index, event in enumerate(audit_rows, 1):
            valid = valid and event['sequence'] == index and event['previous'] == previous and event['digest'] == digest(previous+event['payload'])
            previous = event['digest']
        expert=conclude(row, docs, vault, cipher)
        return {**row, 'generated_at': now(), 'expert': expert, 'sources': SOURCES,
                'generation_available':generation.available(), 'draft':generation.draft(row,expert,vault,cipher), 'documents': docs,
                'audit': {'valid': valid, 'events': len(audit_rows), 'head': previous},
                'notice': 'Рабочая модель. Отметки внесены вручную; подлинность документов и сведения реестров автоматически не подтверждены.'}

    @app.post('/api/cases/{case_id}/draft')
    def generate_draft(case_id:str, revision:int, user=Depends(authenticated)):
        with engine.connect() as conn:
            row=present(get_case(conn,case_id,user))
            docs=conn.execute(select(documents).where(documents.c.case_id==case_id)).mappings().all()
        if revision!=row['revision']:
            raise HTTPException(409,'Обновите карточку.')
        info=conclude(row,docs,vault,cipher)
        result=generation.draft(row,info,vault,cipher,user['id'])
        with engine.connect() as conn:
            if get_case(conn,case_id,user)['revision']!=revision:
                raise HTTPException(409,'Карточка изменилась. Обновите её перед генерацией.')
        return result

    @app.get('/cabinet')
    def cabinet_page():
        return FileResponse(ROOT/'docs/workspace.html')

    app.mount('/', StaticFiles(directory=ROOT/'docs', html=True), name='frontend')
    return app
