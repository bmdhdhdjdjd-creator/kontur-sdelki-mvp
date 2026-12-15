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

def test_social_requires_bound_flow_and_verified_email(client,monkeypatch):
    from api import providers
    flows=[]
    def start(path,payload,origin):
        flows.append(payload['callbackURL'].split('flow=')[1])
        return {'url':providers.AUTH+'/sign-in/social/init?test'}
    monkeypatch.setattr(providers,'exchange',start)
    monkeypatch.setattr(providers,'fetch_identity',lambda v,o: {'emailVerified':v=='verified',**address})
    assert client.post('/api/social/start/apple').status_code==404
    assert client.post('/api/social/start/google').status_code==200
    finish='/api/social/finish'
    assert client.post(finish,json={'flow':'a'*43,'verifier':'verified'}).status_code==401
    assert client.post(finish,json={'flow':flows[-1],'verifier':'unverified'}).status_code==403
    assert client.post('/api/social/start/google').status_code==200
    payload={'flow':flows[-1],'verifier':'verified'}
    assert client.post(finish,json=payload).json()['role']=='analyst'
    assert client.get('/api/me').status_code==200
    assert client.post(finish,json=payload).status_code==401


def test_phone_once(client,monkeypatch):
    phone={'phone':'+12025550123'}
    assert client.post('/api/phone/send',json=phone).status_code==503
    for name in ('TWILIO_ACCOUNT_SID','TWILIO_AUTH_TOKEN','TWILIO_VERIFY_SID'):
        monkeypatch.setenv(name,'test')
    def verify(number,code=None):
        if code and code!='012345':
            raise HTTPException(422,'Invalid')
    monkeypatch.setattr('api.providers.sms',verify)
    assert client.post('/api/phone/send',json=phone).status_code==200
    assert client.post('/api/phone/send',json=phone).status_code==429
    assert client.post('/api/phone/confirm',json={**phone,'code':'123456'}).status_code==422
    payload={**phone,'code':'012345'}
    assert client.post('/api/phone/confirm',json=payload).json()['role']=='analyst'
    assert client.get('/api/me').json()['username'].startswith('tel:')
    assert client.post('/api/phone/confirm',json=payload).status_code==422


def test_push_after_phone_verification(client,monkeypatch):
    from api import push
    for name in ('TWILIO_ACCOUNT_SID','TWILIO_AUTH_TOKEN','TWILIO_VERIFY_SID',
                 'VAPID_PUBLIC_KEY','VAPID_PRIVATE_KEY','VAPID_SUBJECT'):
        monkeypatch.setenv(name,'test')
    monkeypatch.setattr('api.providers.sms',lambda *args:None)
    deliveries=[]
    monkeypatch.setattr(push,'deliver',lambda device,code: deliveries.append(code))
    phone={'phone':'+12025550124'}
    sub={'endpoint':'https://fcm.googleapis.com/fcm/send/example','keys':{'p256dh':'x'*87,'auth':'a'*22}}
    assert client.post('/api/push/device',json=sub).status_code==401
    client.post('/api/phone/send',json=phone)
    signed=client.post('/api/phone/confirm',json={**phone,'code':'012345'}).json()
    headers={'X-CSRF-Token':signed['csrf']}
    assert client.post('/api/push/device',json=sub,headers=headers).status_code==200
    client.post('/api/logout',headers=headers)
    assert client.post('/api/push/send',json=phone).status_code==200
    assert len(deliveries)==1 and len(deliveries[0])==6 and deliveries[0].isdigit()
    assert client.post('/api/push/send',json=phone).status_code==429
    payload={**phone,'code':deliveries[0]}
    assert client.post('/api/push/confirm',json=payload).json()['username']==signed['username']
    assert client.post('/api/push/confirm',json=payload).status_code==422


def test_push_by_email_without_sms_provider(client,monkeypatch):
    from api import push
    for name in ('VAPID_PUBLIC_KEY','VAPID_PRIVATE_KEY','VAPID_SUBJECT'):
        monkeypatch.setenv(name,'test')
    deliveries=[]
    monkeypatch.setattr(push,'deliver',lambda device,code:deliveries.append(code))
    assert client.get('/api/features').json()['pushKey']=='test'
    assert client.post('/api/register/send',json=address).is_success
    assert client.post('/api/register/confirm',json=data).is_success
    signed=client.post('/api/login',json={'username':address['email'],'password':data['password']}).json()
    headers={'X-CSRF-Token':signed['csrf']}
    device={'endpoint':'https://web.push.apple.com/abc','keys':{'auth':'x'*22,'p256dh':'y'*87}}
    assert client.post('/api/push/device',json=device).status_code==403
    assert client.post('/api/push/device',json=device,headers=headers).is_success
    assert client.get('/api/push/device').json()['enrolled']
    assert client.post('/api/logout',headers=headers).is_success
    assert client.post('/api/push/send',json=address).is_success
    assert len(deliveries)==1 and len(deliveries[0])==6
    candidate={**address,'code':deliveries[0]}
    with TestClient(client.app,base_url='https://testserver') as other:
        assert other.post('/api/push/confirm',json=candidate).status_code==422
    result=client.post('/api/push/confirm',json=candidate).json()
    assert result['username']==signed['username']
    assert client.post('/api/push/confirm',json=candidate).status_code==422
    assert client.delete('/api/push/device',headers={'X-CSRF-Token':result['csrf']}).is_success
    assert not client.get('/api/push/device').json()['enrolled']
