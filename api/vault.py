"""Encrypted SQLite volume for the single-process Railway deployment."""
from contextlib import closing
import base64
import hmac
import os
import shutil
from cryptography.fernet import Fernet
from sqlcipher3 import dbapi2 as sql
from sqlalchemy import create_engine
from sqlalchemy.pool import QueuePool


def verify(db, encrypted=True):
    if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise RuntimeError('Database integrity check failed')
    if encrypted and db.execute('PRAGMA cipher_integrity_check').fetchall():
        raise RuntimeError('Encrypted page verification failed')
    return {name: db.execute('SELECT count(*) FROM "' + name.replace('"', '""') + '"').fetchone()[0]
            for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def volume(root, master):
    secret = base64.urlsafe_b64decode(master)
    if len(secret) != 32:
        raise RuntimeError('Expected 256-bit storage key')
    key = hmac.digest(secret, b'kontur.database.v1', 'sha256').hex()
    wrapper = Fernet(base64.urlsafe_b64encode(hmac.digest(secret, b'kontur.wrap.v1', 'sha256')))
    path = root/'model.sqlite'
    legacy, wrapped = root/'document.key', root/'document.wrapped'

    def unlock(filename):
        db = sql.connect(str(filename), check_same_thread=False, timeout=15)
        db.execute(f"""PRAGMA key = "x'{key}'" """)
        db.execute('PRAGMA temp_store=MEMORY')
        db.execute('PRAGMA secure_delete=ON')
        return db

    if not wrapped.exists():
        if path.exists() and not legacy.exists():
            raise RuntimeError('Missing document key')
        tmp = root/'document.wrapping'
        tmp.write_bytes(wrapper.encrypt(legacy.read_bytes() if legacy.exists() else Fernet.generate_key()))
        os.replace(tmp, wrapped)
    document_key = wrapper.decrypt(wrapped.read_bytes())
    if legacy.exists() and not hmac.compare_digest(document_key, legacy.read_bytes()):
        raise RuntimeError('Document key mismatch')
    if path.exists():
        with path.open('rb') as stream:
            plain = stream.read(16) == b'SQLite format 3\x00'
        if plain:
            # The Railway volume has a single writer and migration runs before serving requests.
            candidate = root/'model.migrating'
            candidate.unlink(missing_ok=True)
            with closing(sql.connect(str(path))) as db:
                if db.execute('PRAGMA journal_mode=DELETE').fetchone()[0] != 'delete':
                    raise RuntimeError('Could not checkpoint legacy database')
                expected = verify(db, encrypted=False)
                db.execute(f"""ATTACH DATABASE ? AS encrypted KEY "x'{key}'" """, (str(candidate),))
                db.execute("SELECT sqlcipher_export('encrypted')").fetchall()
                db.execute('DETACH DATABASE encrypted')
            backup = root/'before-encryption.sqlcipher'
            shutil.copyfile(candidate, backup)
            for file in (candidate, backup):
                with closing(unlock(file)) as check:
                    if verify(check) != expected:
                        raise RuntimeError('Encrypted database copy mismatch')
            os.replace(candidate, path)
    with closing(unlock(path)) as db:
        if not db.execute('PRAGMA cipher_version').fetchone():
            raise RuntimeError('SQLCipher unavailable')
        verify(db)
    legacy.unlink(missing_ok=True)
    engine = create_engine('sqlite://', module=sql, poolclass=QueuePool, creator=lambda: unlock(path), pool_pre_ping=True)
    return engine, document_key
