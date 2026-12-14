"""Single-instance public sandbox. No local accounts or data are copied."""
import os
from pathlib import Path
from uuid import uuid4

from cryptography.fernet import Fernet
from sqlalchemy import insert, select
from starlette.middleware.trustedhost import TrustedHostMiddleware
from .storage import users
from .workspace import create_app

root = Path('/data')
if not root.is_mount():
    raise RuntimeError('Persistent storage required')
if os.getuid() == 0:
    os.chown(root, 10001, 10001)
    os.setgroups([])
    os.setgid(10001)
    os.setuid(10001)
os.umask(0o077)
key = root/'document.key'
if not key.exists():
    if (root/'model.sqlite').exists():
        raise RuntimeError('Restore the document key from backup')
    with key.open('xb') as stream:
        stream.write(Fernet.generate_key())
domain = os.environ['KONTUR_DOMAIN']
app = create_app('sqlite:////data/model.sqlite', root/'documents', key.read_bytes(),
                 secure=True, public_origin='https://' + domain)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=[domain, 'healthcheck.railway.app', '127.0.0.1'])
with app.state.engine.begin() as conn:
    for name, role in [('expert','reviewer'), ('analyst','analyst')]:
        password_hash = os.environ['KONTUR_' + name.upper() + '_HASH']
        if not conn.scalar(select(users.c.id).where(users.c.username == name)):
            conn.execute(insert(users).values(id=str(uuid4()), username=name, role=role, password=password_hash))
