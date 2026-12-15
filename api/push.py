"""Six-digit push sign-in for a device enrolled after email or phone verification."""
import hmac
import json
import os
import re
import secrets
import time
from fastapi import Depends, HTTPException, Response, Request
from pydantic import BaseModel, Field
from sqlalchemy import insert, select, update, delete
from sqlalchemy.exc import IntegrityError
from cryptography.fernet import Fernet
from .storage import push_devices, push_codes, attempts
from .security import digest
from .providers import Phone, Confirmation
from .registration import Address, identifier


class MailCode(Address):
    code: str = Field(pattern=r'^[0-9]{6}$')


class Subscription(BaseModel):
    endpoint: str = Field(max_length=2048)
    keys: dict[str,str]


def public_key():
    if os.getenv('VAPID_PRIVATE_KEY') and os.getenv('VAPID_SUBJECT'):
        return os.getenv('VAPID_PUBLIC_KEY','')
    return ''


def deliver(device, code):
    from pywebpush import webpush, WebPushException
    try:
        webpush(subscription_info=device, data=json.dumps({'code':code}),
                vapid_private_key=os.environ['VAPID_PRIVATE_KEY'],
                vapid_claims={'sub':os.environ['VAPID_SUBJECT']},ttl=300,timeout=8)
    except (WebPushException, ValueError, OSError):
        raise HTTPException(503,'Push недоступен. Выберите другой способ входа.')


def install_push(app,engine,key,authenticated,phone_name,session,secure):
    cipher=Fernet(key)

    def account(body):
        return identifier(body.email,key) if isinstance(body,Address) else phone_name(body.phone)

    def proof(name,code,nonce):
        return hmac.digest(key, ('push-v2:'+name+':'+code+':'+nonce).encode(),'sha256').hex()

    @app.get('/api/push/device')
    def status(user=Depends(authenticated)):
        with engine.connect() as db:
            return {'enrolled':bool(db.scalar(select(push_devices.c.account).where(
                push_devices.c.account==user['username'])))}

    @app.post('/api/push/device')
    def enroll(body: Subscription,user=Depends(authenticated)):
        name=user['username']
        if not public_key() or not name.startswith(('tel:','mail:')):
            raise HTTPException(403,'Сначала подтвердите почту или телефон.')
        if not re.fullmatch(r'https://(?:fcm\.googleapis\.com|web\.push\.apple\.com|updates\.push\.services\.mozilla\.com)/[A-Za-z0-9_:.%/=-]+',body.endpoint):
            raise HTTPException(422,'Сервис уведомлений не поддерживается.')
        if not all(re.fullmatch(r'[A-Za-z0-9_-]{16,128}',body.keys.get(k,'')) for k in ['auth','p256dh']):
            raise HTTPException(422,'Подписка недействительна.')
        with engine.begin() as db:
            db.execute(delete(push_codes).where(push_codes.c.account==name))
            db.execute(delete(push_devices).where(push_devices.c.account==name))
            db.execute(insert(push_devices).values(account=name,subscription=cipher.encrypt(body.model_dump_json().encode()).decode()))
        return {'ok':True}

    @app.delete('/api/push/device')
    def revoke(user=Depends(authenticated)):
        with engine.begin() as db:
            for table in (push_devices,push_codes):
                db.execute(delete(table).where(table.c.account==user['username']))
        return {'ok':True}

    @app.post('/api/push/send')
    def send(body: Phone | Address, response: Response):
        if not public_key():
            raise HTTPException(503,'Уведомления не подключены.')
        name=account(body)
        now=int(time.time())
        nonce=secrets.token_urlsafe(32)
        response.set_cookie('kontur_push',nonce,max_age=300,httponly=True,secure=secure,samesite='strict')
        code=f'{secrets.randbelow(1000000):06d}'
        try:
            with engine.begin() as db:
                db.execute(delete(attempts).where(attempts.c.until<=now))
                db.execute(insert(attempts).values(id=digest('push:'+name),count=1,until=now+60))
                subscription=db.scalar(select(push_devices.c.subscription).where(push_devices.c.account==name))
                if not subscription:
                    return {'sent':True}
                db.execute(delete(push_codes).where(push_codes.c.account==name))
                db.execute(insert(push_codes).values(account=name,proof=proof(name,code,nonce),expires=now+300,tries=0))
        except IntegrityError:
            raise HTTPException(429,'Повторите через минуту.')
        try:
            deliver(json.loads(cipher.decrypt(subscription.encode())),code)
        except Exception:
            with engine.begin() as db:
                db.execute(delete(push_codes).where(push_codes.c.account==name,
                                                   push_codes.c.proof==proof(name,code,nonce)))
            raise HTTPException(503,'Не удалось доставить код. Войдите другим способом.') from None
        return {'sent':True}

    @app.post('/api/push/confirm')
    def confirm(body: Confirmation | MailCode,request: Request,response: Response):
        if not public_key():
            raise HTTPException(503,'Уведомления не подключены.')
        name=account(body)
        nonce=request.cookies.get('kontur_push')
        if not nonce:
            raise HTTPException(422,'Запросите код в этом браузере.')
        with engine.begin() as db:
            changed=db.execute(update(push_codes).where(push_codes.c.account==name,
                push_codes.c.expires>int(time.time()),push_codes.c.tries<5).values(tries=push_codes.c.tries+1))
            valid=changed.rowcount and db.execute(delete(push_codes).where(
                push_codes.c.account==name,push_codes.c.proof==proof(name,body.code,nonce))).rowcount
        if not valid:
            raise HTTPException(422,'Код неверен или истёк.')
        response.delete_cookie('kontur_push')
        return session(name,response)
