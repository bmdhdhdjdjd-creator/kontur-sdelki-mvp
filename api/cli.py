"""Local model administration. Secrets are never sent to remote services."""
import argparse
import getpass
import json
import os
from pathlib import Path

from cryptography.fernet import Fernet

from .storage import connect
from .workspace import create_app, create_user

def settings():
    root = Path(os.environ.get('KONTUR_DATA_DIR', 'work/local-data')).resolve()
    config = root/'settings.json'
    if not config.exists():
        raise SystemExit('Run python -m api.cli init first.')
    key = (root/'document.key').read_bytes()
    url = os.environ.get('KONTUR_DATABASE_URL') or f'sqlite:///{root / "model.sqlite"}'
    return root, url, key

def main():
    parser = argparse.ArgumentParser(description='Контур сделки — локальная модель')
    parser.add_argument('command', choices=['init', 'user', 'serve'])
    parser.add_argument('--username')
    parser.add_argument('--role', choices=['analyst','reviewer','admin'], default='reviewer')
    parser.add_argument('--port', type=int, default=8001)
    args = parser.parse_args()
    if args.command == 'init':
        root = Path(os.environ.get('KONTUR_DATA_DIR', 'work/local-data')).resolve()
        root.mkdir(parents=True, exist_ok=True)
        key = root/'document.key'
        if not key.exists():
            if (root/'settings.json').exists():
                raise SystemExit('Encryption key is missing. Restore it from backup; initialization refused.')
            with key.open('xb') as file:
                file.write(Fernet.generate_key())
            if os.name != 'nt':
                key.chmod(0o600)
        config = root/'settings.json'
        if not config.exists():
            config.write_text(json.dumps({'mode':'local-model','version':1}), encoding='utf-8')
        print('Local storage initialized. Add a user with python -m api.cli user --username NAME')
    elif args.command == 'user':
        if not args.username:
            parser.error('--username is required')
        _, url, _ = settings()
        password = getpass.getpass('Password (at least 14 characters): ')
        if password != getpass.getpass('Repeat password: '):
            raise SystemExit('Passwords do not match.')
        create_user(connect(url), args.username, password, args.role)
        print('User created.')
    else:
        import uvicorn
        root, url, key = settings()
        app = create_app(url, root/'documents', key, secure=False)
        uvicorn.run(app, host='127.0.0.1', port=args.port)

if __name__ == '__main__':
    main()
