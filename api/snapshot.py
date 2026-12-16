"""Cold snapshots for the small, local SQLite teaching installation only."""
import argparse
from contextlib import closing
import io
import os
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from cryptography.fernet import Fernet


def verify(path):
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)) as db:
        if db.execute('pragma integrity_check').fetchall()!=[('ok',)]:
            raise ValueError('SQLite failed integrity check.')
        db.execute('SELECT id FROM cases LIMIT 1')


def backup(root, output):
    if (root/'document.wrapped').exists() or (root/'model.sqlite-wal').exists():
        raise ValueError('Stop the local server. SQLCipher requires a separate recovery plan.')
    cipher=Fernet((root/'document.key').read_bytes())
    verify(root/'model.sqlite')
    files=[root/'model.sqlite',root/'settings.json']
    docs=root/'documents'
    if docs.is_symlink():
        raise ValueError('Linked storage is not supported.')
    if docs.exists():
        files.extend(docs.iterdir())
    if any(f.is_symlink() or not f.is_file() for f in files):
        raise ValueError('Unexpected file layout.')
    if sum(f.stat().st_size for f in files)>64*1024**2:
        raise ValueError('This tool supports up to 64 MiB.')
    buffer=io.BytesIO()
    with ZipFile(buffer,'w') as z:
        for f in files:
            z.write(f, f.relative_to(root).as_posix())
    data=cipher.encrypt(buffer.getvalue())
    with output.open('xb') as stream:
        stream.write(data)


def restore(root, archive, key):
    if root.exists():
        raise FileExistsError('Choose an unused destination.')
    token=key.read_bytes()
    data=Fernet(token).decrypt(archive.read_bytes())
    with TemporaryDirectory(dir=root.parent) as tmp:
        staging=Path(tmp)
        with ZipFile(io.BytesIO(data)) as z:
            for name in z.namelist():
                path=staging/name
                if (path.parent not in (staging,staging/'documents') or
                        '..' in Path(name).parts or ':' in name or '\\' in name or
                        Path(name).is_absolute()):
                    raise ValueError('Invalid archive member.')
                path.parent.mkdir(exist_ok=True)
                with path.open('xb') as stream:
                    stream.write(z.read(name))
        verify(staging/'model.sqlite')
        with (staging/'document.key').open('xb') as stream:
            stream.write(token)
        if os.name!='nt':
            (staging/'document.key').chmod(0o600)
        shutil.copytree(staging,root)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation',choices=['backup','restore'])
    parser.add_argument('directory',type=Path)
    parser.add_argument('archive',type=Path)
    parser.add_argument('--key',type=Path)
    args=parser.parse_args()
    if os.environ.get('KONTUR_DATABASE_URL'):
        parser.error('Only the local SQLite installation is supported.')
    if args.operation=='backup':
        backup(args.directory.resolve(),args.archive)
    elif args.key:
        restore(args.directory.resolve(),args.archive,args.key)
    else:
        parser.error('Specify the original --key file.')
