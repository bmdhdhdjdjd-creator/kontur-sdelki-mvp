"""Single-instance public sandbox. No local accounts or data are copied."""
import os
from pathlib import Path
from uuid import uuid4

from .vault import volume
from sqlalchemy import insert, select
from starlette.middleware.trustedhost import TrustedHostMiddleware
from .storage import users, metadata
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
engine, document_key = volume(root, os.environ['KONTUR_STORAGE_MASTER'])
metadata.create_all(engine)
print('Encrypted storage ready. Integrity verified.', flush=True)
domain = os.environ['KONTUR_DOMAIN']
app = create_app(None, root/'documents', document_key, engine=engine,
                 secure=True, public_origin='https://' + domain)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=[domain, 'healthcheck.railway.app', '127.0.0.1'])
with app.state.engine.begin() as conn:
    for name, role in [('expert','reviewer'), ('analyst','analyst')]:
        password_hash = os.environ['KONTUR_' + name.upper() + '_HASH']
        if not conn.scalar(select(users.c.id).where(users.c.username == name)):
            conn.execute(insert(users).values(id=str(uuid4()), username=name, role=role, password=password_hash))
