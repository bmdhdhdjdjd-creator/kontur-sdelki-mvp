import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from fastapi import HTTPException
from sqlalchemy import select
from api.workspace import create_app
from api.storage import users

@pytest.fixture
def client(tmp_path, monkeypatch):
    def provider(path, payload, origin):
        if path.startswith('/email-otp/'):
            return {'success':True}
        if payload['otp'] != '024680':
            raise HTTPException(422, 'Invalid OTP')
        return {'user':{'email':payload['email'], 'emailVerified':True}}
    monkeypatch.setattr('api.registration.exchange',provider)
    app=create_app(f'sqlite:///{tmp_path / "test.sqlite"}',tmp_path/'docs',Fernet.generate_key(),
                   public_origin='https://testserver')
    yield TestClient(app,base_url='https://testserver')
    app.state.engine.dispose()

address={'email':'Example@example.org'}
data={**address,'code':'024680','password':'synthetic-password-123'}

def test_verified_registration(client):
    assert client.post('/api/register/confirm',json=data).status_code==422
    assert client.post('/api/register/send',json=address).status_code==200
    assert client.post('/api/register/send',json=address).status_code==429
    assert client.post('/api/register/confirm',json={**data,'code':'111111'}).status_code==422
    assert client.post('/api/register/confirm',json=data).status_code==201
    assert client.post('/api/register/confirm',json=data).status_code==422
    with client.app.state.engine.connect() as db:
        row=db.execute(select(users)).mappings().one()
        assert '@' not in row['username'] and row['password'] != data['password']
    result=client.post('/api/login',json={'username':'example@example.org','password':data['password']})
    assert result.json()['role']=='analyst'
    assert client.get('/api/cases').json()==[]

def test_attempts(client):
    client.post('/api/register/send',json=address)
    for _ in range(5):
        assert client.post('/api/register/confirm',json={**data,'code':'111111'}).status_code==422
    assert client.post('/api/register/confirm',json=data).status_code==422

def test_invalid_secret_is_not_echoed(client):
    r=client.post('/api/register/confirm',json={**data,'code':'123'})
    assert r.status_code==422 and data['password'] not in r.text
    assert client.post('/api/register/send',json=address,headers={'Origin':'https://invalid.example'}).status_code==403
