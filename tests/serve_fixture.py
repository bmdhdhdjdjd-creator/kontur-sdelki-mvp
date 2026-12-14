"""Synthetic, temporary browser-test server; never used for deployments."""
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import uvicorn
from cryptography.fernet import Fernet
from api.workspace import create_app, create_user

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    app = create_app(f'sqlite:///{root / "test.sqlite"}', root/'documents', Fernet.generate_key(), secure=False)
    for name, role in [('reviewer','reviewer'),('analyst','analyst'),('other','analyst')]:
        create_user(app.state.engine, name, 'test-password-long-123', role)
    uvicorn.run(app, host='127.0.0.1', port=8019)
