"""Optional second factor. A verified session is bound to a single account and CSRF token."""
import hmac
import time
import pyotp
from cryptography.fernet import InvalidToken
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, delete, insert, update
from sqlalchemy.exc import IntegrityError
from .security import digest
from .storage import factors, attempts


class Proof(BaseModel):
    code: str = Field(pattern=r'^[0-9]{6}$')
    challenge: str = Field(default='', max_length=512)


def protect(app, engine, cipher, session_user):
    def lookup(user):
        with engine.connect() as db:
            return db.execute(select(factors).where(factors.c.account == user['id'])).mappings().first()

    def verified(row, user):
        return not row or hmac.compare_digest(row['verified_session'], digest(user['csrf']))

    def authenticated(user=Depends(session_user)):
        if not verified(lookup(user), user):
            raise HTTPException(403, 'Введите код приложения-аутентификатора.')
        return user

    @app.get('/api/factor')
    def status(user=Depends(session_user)):
        row = lookup(user)
        return dict(enabled=bool(row), required=not verified(row, user), csrf=user['csrf'])

    @app.post('/api/factor/enroll')
    def enroll(user=Depends(authenticated)):
        if lookup(user):
            raise HTTPException(409, 'Второй фактор уже подключён.')
        secret = pyotp.random_base32()
        data = (user['id'] + ':' + user['csrf'] + ':' + secret).encode()
        return dict(secret=secret, challenge=cipher.encrypt(data).decode())

    @app.post('/api/factor/verify')
    def verify(body: Proof, user=Depends(session_user)):
        uid = user['id']
        row = lookup(user)
        try:
            if row:
                secret = cipher.decrypt(row['secret'].encode()).decode()
            else:
                account, token, secret = cipher.decrypt(body.challenge.encode(), ttl=300).decode().split(':')
                if account != uid or token != user['csrf']:
                    raise InvalidToken
        except (InvalidToken, ValueError):
            raise HTTPException(422, 'Запустите настройку повторно.')
        now = int(time.time())
        bucket = digest('totp:' + uid)
        try:
            with engine.begin() as db:
                db.execute(delete(attempts).where(attempts.c.id == bucket, attempts.c.until <= now))
                if not db.scalar(select(attempts.c.count).where(attempts.c.id == bucket)):
                    db.execute(insert(attempts).values(id=bucket, count=0, until=now+300))
                if not db.execute(update(attempts).where(attempts.c.id == bucket,
                        attempts.c.count < 5).values(count=attempts.c.count+1)).rowcount:
                    raise HTTPException(429, 'Повторите через пять минут.')
            totp = pyotp.TOTP(secret)
            counter = next((c for c in (now//30, now//30-1) if
                            hmac.compare_digest(totp.at(c*30), body.code)), None)
            if counter is not None:
                with engine.begin() as db:
                    values = dict(counter=counter, verified_session=digest(user['csrf']))
                    if row:
                        if not db.execute(update(factors).where(factors.c.account == uid,
                                factors.c.counter < counter).values(**values)).rowcount:
                            raise HTTPException(422, 'Дождитесь следующего кода.')
                    else:
                        db.execute(insert(factors).values(account=uid,
                            secret=cipher.encrypt(secret.encode()).decode(), **values))
                    db.execute(delete(attempts).where(attempts.c.id == bucket))
                return {'verified': True}
        except IntegrityError:
            raise HTTPException(409, 'Обновите страницу.')
        raise HTTPException(422, 'Неверный код. Проверьте время устройства.')

    return authenticated
