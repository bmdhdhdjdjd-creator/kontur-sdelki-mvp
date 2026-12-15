"""Provider sign-in. Only server-verified identities can open a local session."""
import base64
import hmac
import json
import os
import secrets
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from uuid import uuid4

from fastapi import HTTPException, Request as Incoming, Response
from pydantic import BaseModel, Field
from sqlalchemy import insert, select, delete, update
from sqlalchemy.exc import IntegrityError

from .registration import AUTH, exchange, identifier
from .security import digest, hash_password
from .storage import attempts, users, sessions


class Callback(BaseModel):
    flow: str = Field(pattern=r'^[A-Za-z0-9_-]{43}$')
    verifier: str = Field(min_length=1, max_length=4096)


class Phone(BaseModel):
    phone: str = Field(pattern=r'^\+[1-9][0-9]{7,14}$')


class Confirmation(Phone):
    code: str = Field(pattern=r'^[0-9]{6}$')


def options():
    return {'google': True, 'apple': os.getenv('KONTUR_APPLE_ENABLED') == '1',
            'phone': all(os.getenv(k) for k in ('TWILIO_ACCOUNT_SID', 'TWILIO_AUTH_TOKEN', 'TWILIO_VERIFY_SID'))}


def fetch_identity(verifier, origin):
    url = AUTH + '/get-session?' + urlencode({'neon_auth_session_verifier': verifier})
    try:
        with urlopen(Request(url, headers={'Origin':origin}), timeout=10) as res:
            data = json.load(res)
    except (OSError, ValueError):
        raise HTTPException(401, 'Не удалось подтвердить вход. Начните заново.')
    if not data or not data.get('session') or not data.get('user'):
        raise HTTPException(401, 'Сессия не подтверждена.')
    return data['user']


def sms(phone, code=None):
    if not options()['phone']:
        raise HTTPException(503, 'Вход по телефону пока недоступен.')
    endpoint = 'VerificationCheck' if code else 'Verifications'
    url = 'https://verify.twilio.com/v2/Services/' + os.environ['TWILIO_VERIFY_SID'] + '/' + endpoint
    auth = os.environ['TWILIO_ACCOUNT_SID'] + ':' + os.environ['TWILIO_AUTH_TOKEN']
    payload = {'To':phone, **({'Code':code} if code else {'Channel':'sms'})}
    req = Request(url, data=urlencode(payload).encode(), headers={
        'Authorization':'Basic ' + base64.b64encode(auth.encode()).decode()})
    try:
        with urlopen(req, timeout=10) as res:
            result = json.load(res)
    except HTTPError as exc:
        raise HTTPException(429 if exc.code == 429 else 422, 'Проверьте номер и код. Повторите позже.')
    except (OSError, ValueError):
        raise HTTPException(503, 'Сервис SMS недоступен.')
    if result.get('to') != phone or result.get('status') != ('approved' if code else 'pending'):
        raise HTTPException(422, 'Номер не подтверждён.')


def install_providers(app, engine, key, origin, secure):
    def session(name, response):
        with engine.begin() as db:
            user = db.execute(select(users).where(users.c.username == name)).mappings().first()
            if not user:
                user = dict(id=str(uuid4()), username=name, role='analyst',
                            password=hash_password(secrets.token_urlsafe(40)))
                try:
                    db.execute(insert(users).values(**user))
                except IntegrityError:
                    raise HTTPException(409, 'Повторите вход.')
            token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            now = int(time.time())
            db.execute(delete(sessions).where(sessions.c.expires <= now))
            db.execute(insert(sessions).values(id=digest(token), user_id=user['id'], csrf=csrf, expires=now+28800))
        response.set_cookie('kontur_session', token, httponly=True, secure=secure, samesite='strict', max_age=28800)
        return {'username':name, 'role':user['role'], 'csrf':csrf}

    @app.post('/api/social/start/{provider}')
    def start(provider: str, response: Response):
        if provider not in ('google','apple') or not options()[provider]:
            raise HTTPException(404, 'Провайдер не подключён.')
        flow = secrets.token_urlsafe(32)
        secret = secrets.token_urlsafe(32)
        result = exchange('/sign-in/social', {'provider':provider, 'disableRedirect':True,
                          'callbackURL':origin+'/cabinet?flow='+flow}, origin)
        url = result.get('url','')
        if not url.startswith(AUTH + '/sign-in/social/init?'):
            raise HTTPException(503, 'Не удалось начать вход.')
        now = int(time.time())
        with engine.begin() as db:
            db.execute(delete(attempts).where(attempts.c.until <= now))
            db.execute(insert(attempts).values(id=digest('social:'+flow+secret), count=0, until=now+600))
        response.set_cookie('kontur_flow',secret,httponly=True,secure=secure,samesite='lax',max_age=600)
        return {'url':url}

    @app.post('/api/social/finish')
    def finish(body: Callback, request: Incoming, response: Response):
        flow = digest('social:'+body.flow+request.cookies.get('kontur_flow',''))
        with engine.begin() as db:
            if not db.execute(delete(attempts).where(attempts.c.id == flow,
                              attempts.c.until > int(time.time()))).rowcount:
                raise HTTPException(401, 'Срок входа истёк. Начните заново.')
        user = fetch_identity(body.verifier, origin)
        if user.get('emailVerified') is not True or not user.get('email'):
            raise HTTPException(403, 'Провайдер не подтвердил почту.')
        response.delete_cookie('kontur_flow')
        return session(identifier(user['email'], key), response)

    def phone_name(phone):
        return 'tel:' + hmac.digest(key, b'phone-v1:'+phone.encode(), 'sha256').hex()

    @app.post('/api/phone/send')
    def send(body: Phone):
        if not options()['phone']:
            raise HTTPException(503, 'Вход по телефону пока недоступен.')
        now = int(time.time())
        name = phone_name(body.phone)
        try:
            with engine.begin() as db:
                db.execute(delete(attempts).where(attempts.c.until <= now))
                db.execute(insert(attempts).values(id=digest('send:'+name),count=1,until=now+60))
                bucket = digest('sms-hour:'+str(now//3600))
                if not db.execute(update(attempts).where(attempts.c.id==bucket,attempts.c.count<30)
                                  .values(count=attempts.c.count+1)).rowcount:
                    db.execute(insert(attempts).values(id=bucket,count=1,until=now+3600))
        except IntegrityError:
            raise HTTPException(429, 'Лимит SMS. Попробуйте позже.')
        sms(body.phone)
        with engine.begin() as db:
            challenge = digest('verify:'+name)
            db.execute(delete(attempts).where(attempts.c.id==challenge))
            db.execute(insert(attempts).values(id=challenge,count=0,until=now+300))
        return {'sent':True}

    @app.post('/api/phone/confirm')
    def confirm(body: Confirmation, response: Response):
        name = phone_name(body.phone)
        challenge = digest('verify:'+name)
        with engine.begin() as db:
            if not db.execute(update(attempts).where(attempts.c.id==challenge,
                              attempts.c.until>int(time.time()),attempts.c.count<5)
                              .values(count=attempts.c.count+1)).rowcount:
                raise HTTPException(422, 'Запросите новый код.')
        sms(body.phone,body.code)
        with engine.begin() as db:
            if not db.execute(delete(attempts).where(attempts.c.id==challenge,
                              attempts.c.until>int(time.time()))).rowcount:
                raise HTTPException(422, 'Запросите новый код.')
        return session(name,response)

    return phone_name, session
