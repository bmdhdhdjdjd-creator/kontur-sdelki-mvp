import importlib.util
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def env(tmp_path):
    assert importlib.util.find_spec('api.workspace'), 'Server workspace is not implemented'
    from api.workspace import create_app, create_user
    from cryptography.fernet import Fernet
    db_url = os.environ.get('KONTUR_TEST_POSTGRES', f'sqlite:///{tmp_path / "db.sqlite"}')
    if os.environ.get('KONTUR_TEST_POSTGRES'):
        # Only the explicitly named ephemeral test database may be reset.
        from sqlalchemy import create_engine
        from api.storage import metadata
        engine = create_engine(db_url)
        assert engine.url.database == 'kontur_test', 'Refusing to reset a non-test database'
        metadata.drop_all(engine)
        engine.dispose()
    app = create_app(db_url, tmp_path / 'files', Fernet.generate_key(), secure=False)
    for name, role in [('analyst', 'analyst'), ('reviewer', 'reviewer'), ('other', 'analyst')]:
        create_user(app.state.engine, name, 'test-password-long-123', role)
    yield app
    app.state.engine.dispose()


def login(app, name='reviewer'):
    c = TestClient(app)
    r = c.post('/api/login', json={'username': name, 'password': 'test-password-long-123'})
    assert r.status_code == 200, r.text
    c.headers['X-CSRF-Token'] = r.json()['csrf']
    return c


def new_case(c):
    r = c.post('/api/cases', json={'title': 'Учебная квартира'})
    assert r.status_code == 201, r.text
    return r.json()


def test_auth_and_csrf(env):
    c = TestClient(env)
    assert c.get('/api/cases').status_code == 401
    assert c.post('/api/login', json={'username': 'reviewer', 'password': 'wrong'}).status_code == 401
    c = login(env)
    c.headers.pop('X-CSRF-Token')
    assert c.post('/api/cases', json={'title': 'x'}).status_code == 403
    assert c.post('/api/login', json={'username': 'reviewer', 'password': 'test-password-long-123'}, headers={'Origin': 'https://evil.example'}).status_code == 403


def test_case_isolation_and_persistence(env):
    c = login(env, 'analyst')
    case = new_case(c)
    outsider = login(env, 'other')
    assert outsider.get('/api/cases').json() == []
    assert outsider.get('/api/cases/' + case['id']).status_code == 404
    assert login(env, 'analyst').get('/api/cases/' + case['id']).json()['title'] == 'Учебная квартира'


def test_role_and_optimistic_lock(env):
    c = login(env, 'analyst')
    case = new_case(c)
    url = '/api/cases/' + case['id']
    r = c.put(url, json={'revision': 0, 'stage': 0, 'answers': {'authority': 'risk'}})
    assert r.status_code == 200, r.text
    assert r.json()['assessment']['outcome'] == 'pause'
    assert c.put(url, json={'revision': 0, 'stage': 0, 'answers': {}}).status_code == 409
    assert c.post(url + '/decision', json={'revision': 1, 'value': 'pause', 'reason': 'Проверить доверенность'}).status_code == 403


def test_decision_needs_reason_and_fresh_evidence(env):
    c = login(env)
    case = new_case(c)
    url = '/api/cases/' + case['id']
    assert c.post(url+'/decision', json={'revision': 0, 'value': 'continue', 'reason': 'Данных нет'}).status_code == 422
    from api.main import RULES
    answers = {k: 'ok' for k, v in RULES.items() if v['stage'] == 0}
    answers['authority'] = 'risk'
    r = c.put(url, json={'revision': 0, 'stage': 0, 'answers': answers})
    assert r.status_code == 200
    assert c.post(url+'/decision', json={'revision': 1, 'value': 'continue', 'reason': ''}).status_code == 422
    assert c.post(url+'/decision', json={'revision': 1, 'value': 'continue', 'reason': 'Проверено специалистом'}).status_code == 422
    assert c.post(url+'/decision', json={'revision': 1, 'value': 'pause', 'reason': 'Нужна независимая проверка полномочий'}).status_code == 200


def test_stage_requires_new_confirmations_preserving_risk(env):
    c = login(env)
    case = new_case(c)
    url = '/api/cases/' + case['id']
    r = c.put(url, json={'revision': 0, 'stage': 0, 'answers': {'authority': 'risk'}})
    r = c.put(url, json={'revision': 1, 'stage': 1, 'answers': {}})
    assert r.status_code == 422
    result = c.get(url).json()['assessment']
    assert result['outcome'] == 'pause'
    assert result['checked'] == 1
    assert result['signals'][0]['id'] == 'authority'


def test_document_encryption_access_and_audit(env):
    c = login(env)
    case = new_case(c)
    url = '/api/cases/' + case['id']
    payload = b'%PDF-1.4\nsynthetic document\n%%EOF'
    r = c.post(url+'/documents', files={'file': ('test.pdf', payload, 'application/pdf')})
    assert r.status_code == 201, r.text
    docid = r.json()['id']
    assert c.get(url+'/documents/'+docid).content == payload
    outsider = login(env, 'other')
    assert outsider.get(url+'/documents/'+docid).status_code == 404
    stored = list(Path(env.state.storage).glob('*.enc'))
    assert len(stored) == 1
    assert b'synthetic document' not in stored[0].read_bytes()
    assert c.post(url+'/documents', files={'file': ('bad.html', b'<script>bad</script>', 'text/html')}).status_code == 415
    audit = c.get(url+'/audit').json()
    assert audit['valid'] is True
    assert len(audit['events']) >= 3


def test_logout_revokes_session(env):
    c = login(env)
    assert c.post('/api/logout').status_code == 200
    assert c.get('/api/cases').status_code == 401


def test_sources_are_not_fabricated(env):
    c = login(env)
    sources = c.get('/api/sources').json()
    assert sources
    assert all(x['status'] == 'not_connected' for x in sources)


def test_returning_to_previous_stage_does_not_restore_confirmations(env):
    c = login(env)
    case = new_case(c)
    url = '/api/cases/' + case['id']
    from api.main import RULES
    answers = {k: 'ok' for k, v in RULES.items() if v['stage'] == 0}
    assert c.put(url, json={'revision': 0, 'stage': 0, 'answers': answers}).json()['assessment']['outcome'] == 'continue'
    assert c.put(url, json={'revision': 1, 'stage': 1, 'answers': {}}).status_code == 200
    r = c.put(url, json={'revision': 2, 'stage': 0, 'answers': {}})
    assert r.json()['assessment']['checked'] == 0
    assert r.json()['assessment']['outcome'] == 'incomplete'


def test_new_document_invalidates_previous_checks(env):
    c = login(env)
    case = new_case(c)
    url = '/api/cases/' + case['id']
    c.put(url, json={'revision': 0, 'stage': 0, 'answers': {'authority': 'ok'}})
    assert c.post(url+'/documents', files={'file': ('new.pdf', b'%PDF-1.4\nchanged', 'application/pdf')}).status_code == 201
    assert c.get(url).json()['assessment']['checked'] == 0


def test_login_rate_limit_and_expiry(env):
    c = TestClient(env)
    for _ in range(5):
        assert c.post('/api/login', json={'username': 'analyst', 'password': 'wrong'}).status_code == 401
    assert c.post('/api/login', json={'username': 'analyst', 'password': 'test-password-long-123'}).status_code == 429
    c = login(env)
    from api.storage import sessions
    from sqlalchemy import update
    with env.state.engine.begin() as conn:
        conn.execute(update(sessions).values(expires=0))
    assert c.get('/api/cases').status_code == 401


def test_corrupt_file_fails_closed(env):
    c = login(env)
    case = new_case(c)
    url = '/api/cases/' + case['id']
    doc = c.post(url+'/documents', files={'file': ('test.pdf', b'%PDF-1.4\nprivate', 'application/pdf')}).json()
    (Path(env.state.storage)/(doc['id']+'.enc')).write_bytes(b'corrupted ciphertext')
    assert c.get(url+'/documents/'+doc['id']).status_code == 503


def test_tampered_audit_is_reported(env):
    c = login(env)
    case = new_case(c)
    from api.storage import events
    from sqlalchemy import update
    with env.state.engine.begin() as conn:
        conn.execute(update(events).where(events.c.case_id == case['id']).values(payload='{}'))
    assert c.get('/api/cases/'+case['id']+'/audit').json()['valid'] is False


def test_document_comparison(env):
    client = login(env)
    url = '/api/cases/' + new_case(client)['id']
    def upload(name):
        payload=(Path(__file__).parent/'samples'/name).read_bytes()
        response=client.post(url+'/documents',files={'file':(name,payload)})
        assert response.status_code == 201
        return response.json()['id']
    def report():
        return client.get(url+'/report').json()['expert']
    assert report()['headline']=='Недостаточно сведений'
    first=upload('extract.png')
    upload('extract.png')
    assert any('два разных' in x for x in report()['actions'])
    upload('same.jpg')
    before=report()
    assert any('ипотек' in x or 'ограничение' in x for x in before['alerts']),before
    assert not any('расходятся' in x for x in before['alerts'])
    assert not any('два разных' in x for x in before['actions'])
    upload('deal.pdf')
    after=report()
    assert any('Договор купли-продажи' in x for x in after['inventory']),after
    assert any('Выписка ЕГРН' in x for x in after['inventory'])
    assert any('12000000' in x and 'deal.pdf' in x for x in after['evidence'])
    assert sum('расходятся' in x for x in after['alerts'])==2,after
    assert login(env,'other').get(url+'/report').status_code==404
    cache=Path(env.state.storage)/(first+'.ocr')
    assert b'77:01:0000000:1234' not in cache.read_bytes()
    cache.write_bytes(b'corrupted')
    assert any('повторно' in x for x in report()['alerts'])


def test_extract_document_routing():
    from api.expert import extract,route,recognize
    info=extract([('Договор купли-продажи квартиры. Цена договора 12 500 000 руб.','PDF'),
                  ('Кадастровый номер 77:01:1234567:89. Площадь 45,5 м².','OCR')])
    assert info['fields'][0]['value']=='12500000'
    assert info['fields'][1]['page']==2
    assert info['fields'][2]['value']=='45.5'
    assert 'расчёты' in route({'recipient','transfer'})
    assert recognize(b'%PDF-broken')['pages']==0


def test_local_draft_revision_privacy_and_access(env, monkeypatch):
    from api import generation
    monkeypatch.setattr(generation,'RECENT',{})
    monkeypatch.setattr(generation,'available',lambda:True)
    prompts=[]
    def fake(issues):
        prompts.append(generation.prompt_for(issues))
        return 'SYNTHETIC PRIVATE DRAFT'
    monkeypatch.setattr(generation,'infer',fake)
    c=login(env,'analyst')
    row=c.post('/api/cases',json={'title':'UNTRUSTED TITLE'}).json()
    url='/api/cases/'+row['id']
    rev=row['revision']
    endpoint=url+'/draft?revision='+str(rev)
    assert login(env,'other').post(endpoint).status_code==404
    assert c.post(endpoint).status_code==200
    assert c.post(endpoint).status_code==200
    assert len(prompts)==1 and 'UNTRUSTED' not in prompts[0]
    assert c.get(url+'/report').json()['draft']['text']=='SYNTHETIC PRIVATE DRAFT'
    assert b'SYNTHETIC PRIVATE DRAFT' not in (Path(env.state.storage)/(row['id']+'.draft')).read_bytes()
    assert c.put(url,json={'revision':rev,'stage':0,'answers':{'title':'risk'}}).status_code==200
    assert c.post(endpoint).status_code==409
    assert c.get(url+'/report').json()['draft'] is None


def test_transition_cannot_submit_fresh_answers_or_silently_clear_risks(env):
    from api.main import RULES
    c = login(env)
    url = '/api/cases/' + new_case(c)['id']
    answers = {k:'ok' for k,v in RULES.items() if v['stage']==0}

    def put(revision,stage,values,**extra):
        return c.put(url,json=dict(revision=revision,stage=stage,answers=values,**extra))

    assert put(0,1,answers).status_code == 422
    assert put(0,2,{}).status_code == 422
    assert put(0,1,{}).status_code == 422
    assert put(0,0,{**answers,'authority':'risk'}).status_code == 200
    assert put(1,0,answers).status_code == 422
    assert put(1,0,{'authority':'unknown'},resolution='Сигнал оставили без проверки').status_code == 422
    assert put(1,0,answers,resolution='Сверили полномочия с оригиналом').status_code == 200
    assert put(2,1,answers).status_code == 422
    card=put(2,1,{}).json()
    assert card['assessment']['checked']==0
    assert card['stages'][0]['status']=='complete'
    assert card['stages'][1]['status']=='stale'
    assert card['history'][1]['outcome']=='pause'
    assert c.get(url+'/audit').json()['valid']


def test_profile_is_encrypted_scoped_and_invalidates_verdict(env):
    from api.storage import metadata
    from sqlalchemy import select
    c=login(env)
    url='/api/cases/'+new_case(c)['id']
    assert c.post(url+'/decision',json=dict(revision=0,value='pause',reason='Не заполнены поля')).status_code==200
    item=dict(date='2021-01-01',kind='Дарение',source='Учебный договор')
    data=dict(revision=1,profile=dict(address='Тестовая 345'),timeline=[item])
    assert login(env,'other').put(url+'/profile',json=data).status_code==404
    item['document_id']=' чужая ссылка'
    assert c.put(url+'/profile',json=data).status_code==422
    item['document_id']=''
    card=c.put(url+'/profile',json=data).json()
    assert card['decision'] is None
    assert card['history'][1]['decision']['value']=='pause'
    assert c.get(url+'/report').json()['profile']['address']=='Тестовая 345'
    assert c.get(url).json()['timeline'][0]['kind']=='Дарение'
    assert c.put(url+'/profile',json=data).status_code==409
    with env.state.engine.connect() as db:
        assert 'Тестовая' not in db.scalar(select(metadata.tables['case_profiles'].c.payload))


def test_timestamp_expiry_requires_new_checks(env,monkeypatch):
    from api.main import RULES
    from api import progress
    from datetime import datetime, timedelta

    class Later(datetime):
        @classmethod
        def now(cls,tz):
            return datetime.now(tz)+timedelta(days=2)

    c=login(env)
    url='/api/cases/'+new_case(c)['id']
    answers={k:'ok' for k,v in RULES.items() if v['stage']==0}
    assert c.put(url,json=dict(revision=0,stage=0,answers=answers)).status_code==200
    monkeypatch.setattr(progress,'datetime',Later)
    card=c.get(url).json()
    assert card['assessment']['outcome']=='incomplete'
    assert card['stages'][0]['status']=='stale'
    assert c.put(url,json=dict(revision=1,stage=1,answers={})).status_code==422


def test_pause_survives_edits_until_new_specialist_decision(env):
    from api.main import RULES
    specialist=login(env)
    analyst=login(env,'analyst')
    url='/api/cases/'+new_case(analyst)['id']
    assert specialist.post(url+'/decision',json=dict(revision=0,value='pause',reason='Нужно уточнить получателя')).status_code==200
    answers={k:'ok' for k,v in RULES.items() if v['stage']==0}
    card=analyst.put(url,json=dict(revision=1,stage=0,answers=answers)).json()
    assert card['hold'] and not card['decision']
    assert analyst.put(url,json=dict(revision=2,stage=1,answers={})).status_code==422
    assert specialist.post(url+'/decision',json=dict(revision=2,value='continue',reason='Получатель подтверждён')).status_code==200
    assert analyst.put(url,json=dict(revision=3,stage=1,answers={})).status_code==200


def test_rule_catalog_shares_version_and_validity(env):
    data = login(env).get('/api/rules').json()
    rules = [r for g in data['groups'] for r in g['rules']]
    assert len({r['id'] for r in rules}) == 24
    assert all(r['max_age_hours']==24 and r['version']==data['version'] for r in rules)
    assert all(r['category']==g['id'] for g in data['groups'] for r in g['rules'])
