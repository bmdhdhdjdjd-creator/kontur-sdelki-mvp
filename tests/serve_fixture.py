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
    from api import registration
    def test_mail(path, payload, origin):
        if 'otp' not in payload:
            return {'success':True}
        return {'user':{'email':payload['email'],'emailVerified':payload['otp']=='012345'}}
    registration.exchange = test_mail
    app = create_app(f'sqlite:///{root / "test.sqlite"}', root/'documents', Fernet.generate_key(), secure=False,
                     public_origin='http://127.0.0.1:8019')
    for name, role in [('reviewer','reviewer'),('analyst','analyst'),('other','analyst')]:
        create_user(app.state.engine, name, 'test-password-long-123', role)
    uvicorn.run(app, host='127.0.0.1', port=8019)
