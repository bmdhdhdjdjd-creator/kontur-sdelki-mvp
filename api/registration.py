"""Exchange a managed one-time code for a local, unprivileged account."""
import hmac
import json
import re
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select, insert, delete, update
from sqlalchemy.exc import IntegrityError
from .security import hash_password, digest
from .storage import users, attempts

AUTH = 'https://ep-calm-pond-bfjdb5u0.neonauth.c-5.us-west-2.aws.neon.tech/neondb/auth'

class Address(BaseModel):
    model_config = ConfigDict(extra='forbid')
    email: str = Field(max_length=254)

class Confirmation(Address):
    code: str = Field(pattern=r'^[0-9]{6}$')
    password: str = Field(min_length=14, max_length=256)

def identifier(email, key):
    normalized = email.strip().lower()
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', normalized):
        raise HTTPException(422, 'Проверьте адрес почты.')
    return 'mail:' + hmac.digest(key, b'email-v1:' + normalized.encode(), 'sha256').hex()

def exchange(path, payload, origin):
    req = Request(AUTH + path, data=json.dumps(payload).encode(),
                  headers={'Content-Type':'application/json', 'Origin':origin})
    try:
        with urlopen(req, timeout=12) as response:
            return json.load(response)
    except HTTPError as exc:
        if exc.code == 429:
            raise HTTPException(429, 'Слишком много попыток. Попробуйте позже.')
        if exc.code in (400, 401, 403) and 'otp' in payload:
            raise HTTPException(422, 'Код неверен или истёк. Запросите новый код.')
    except (OSError, ValueError):
        pass
    raise HTTPException(503, 'Почтовый сервис временно недоступен.')

def install(app, engine, key, origin):
    @app.post('/api/register/send')
    def send(body: Address):
        email = body.email.strip().lower()
        name = identifier(email, key)
        now = int(time.time())
        bucket = digest('send:' + name)
        try:
            with engine.begin() as db:
                db.execute(delete(attempts).where(attempts.c.until <= now))
                db.execute(insert(attempts).values(id=bucket, count=1, until=now+60))
        except IntegrityError:
            raise HTTPException(429, 'Повторная отправка доступна через минуту.')
        with engine.connect() as db:
            if db.scalar(select(users.c.id).where(users.c.username == name)):
                return {'sent': True}
        result = exchange('/email-otp/send-verification-otp', {'email':email,'type':'sign-in'}, origin)
        if result.get('success') is not True:
            raise HTTPException(503, 'Не удалось отправить письмо.')
        challenge = digest('verify:' + name)
        with engine.begin() as db:
            db.execute(delete(attempts).where(attempts.c.id == challenge))
            db.execute(insert(attempts).values(id=challenge, count=0, until=now+300))
        return {'sent': True}

    @app.post('/api/register/confirm', status_code=201)
    def confirm(body: Confirmation):
        email = body.email.strip().lower()
        name = identifier(email, key)
        challenge = digest('verify:' + name)
        with engine.begin() as db:
            changed = db.execute(update(attempts).where(attempts.c.id == challenge,
                attempts.c.until > int(time.time()), attempts.c.count < 5).values(count=attempts.c.count+1))
            if not changed.rowcount:
                raise HTTPException(422, 'Запросите новый код или войдите в существующий аккаунт.')
        result = exchange('/sign-in/email-otp', {'email':email,'otp':body.code}, origin)
        user = result.get('user') or {}
        if user.get('emailVerified') is not True or user.get('email','').lower() != email:
            raise HTTPException(422, 'Почта не подтверждена.')
        password = hash_password(body.password)
        try:
            with engine.begin() as db:
                consumed = db.execute(delete(attempts).where(attempts.c.id == challenge,
                    attempts.c.until > int(time.time())))
                if not consumed.rowcount:
                    raise HTTPException(422, 'Запросите новый код.')
                db.execute(insert(users).values(id=str(uuid4()),username=name,password=password,role='analyst'))
        except IntegrityError:
            raise HTTPException(409, 'Войдите с существующим паролем.')
        return {'created':True}
