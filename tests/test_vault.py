import pytest
import platform
if platform.system() != 'Linux' or platform.machine() != 'x86_64':
    pytest.skip('Production SQLCipher wheel runs on Linux x86_64',allow_module_level=True)
from api.vault import volume
from api.storage import connect, users
from sqlalchemy import insert, select
from cryptography.fernet import Fernet, InvalidToken
import sqlite3


def test_volume_upgrade(tmp_path):
    path = tmp_path/'model.sqlite'
    doc, master = Fernet.generate_key(), Fernet.generate_key()
    (tmp_path/'document.key').write_bytes(doc)
    old = connect('sqlite:///'+str(path))
    with old.begin() as conn:
        conn.execute(insert(users).values(id='1',username='private-example',password='hash',role='analyst'))
    old.dispose()
    for _ in range(2):
        engine, recovered = volume(tmp_path, master)
        assert recovered == doc
        with engine.begin() as conn:
            assert conn.scalar(select(users.c.username)) == 'private-example'
        engine.dispose()
    assert not (tmp_path/'document.key').exists()
    for file in [path,tmp_path/'before-encryption.sqlcipher']:
        assert b'private-example' not in file.read_bytes()
        with pytest.raises(sqlite3.DatabaseError):
            sqlite3.connect(file).execute('SELECT * FROM users')
    with pytest.raises(InvalidToken):
        volume(tmp_path,Fernet.generate_key())
