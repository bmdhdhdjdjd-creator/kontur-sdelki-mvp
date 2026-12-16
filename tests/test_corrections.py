from pathlib import Path

from test_workspace import env, login, new_case
from api.expert import extract, recognize


def test_field_sources():
    result = extract([('Договор № 222 от 01.02.2024\nПродавец: Петров Иван\n'
                       'Адрес: Москва, ул. Учебная, 11\nДоля: 1/2\nУсловия оплаты: аккредитив',
                       'OCR', [99, 95, 76, 87, 91])])
    fields = {f['label']: f for f in result['fields']}
    assert fields['Дата документа']['value'] == '01.02.2024'
    assert fields['Продавец']['confidence'] == 95
    assert fields['Адрес']['line'] == 3
    assert fields['Номер документа']['value'] == '222'
    assert fields['Доля']['value'] == '1/2'
    assert fields['Условия расчётов']['value'] == 'аккредитив'


def test_quarantine(env):
    client = login(env)
    url = '/api/cases/' + new_case(client)['id'] + '/documents'
    payload = b'%PDF-1.4\n/S/JavaScript\n%%EOF'
    assert recognize(payload)['kind'] == 'Карантин'
    doc = client.post(url, files={'file':('active.pdf', payload)}).json()
    assert client.get(url+'/'+doc['id']).status_code == 423


def test_correction_acl_and_replay(env):
    client = login(env,'analyst')
    url = '/api/cases/' + new_case(client)['id']
    data = (Path(__file__).parent/'samples'/'deal.pdf').read_bytes()
    doc = client.post(url+'/documents', files={'file':('deal.pdf',data)}).json()
    target = url+'/documents/'+doc['id']
    report = client.get(url+'/report').json()
    fields = report['documents'][0]['analysis']['fields']
    i = next(i for i,f in enumerate(fields) if f['label']=='Цена, ₽')
    body = dict(revision=report['revision'], index=i, label='Цена, ₽', page=1,
                value='10 000 000', reason='Учебный пример')
    assert login(env,'other').post(target+'/corrections',json=body).status_code == 404
    assert client.post(target+'/corrections',json=dict(body,page=3)).status_code == 422
    assert client.post(target+'/corrections',json=body).status_code == 200
    assert client.post(target+'/corrections',json=body).status_code == 409
    after = client.get(url+'/report').json()
    assert after['documents'][0]['analysis']['history'][0]['before']==fields[i]
    assert any('10000000' in f for f in after['expert']['evidence'])
    assert after['audit']['valid']
    assert client.get(target).content == data

def test_worker_boundary(monkeypatch):
    from api import expert
    monkeypatch.setenv('KONTUR_STORAGE_MASTER', 'fake')
    original = expert.subprocess.run
    calls = []

    def inspect_worker(args, **kwargs):
        calls.append(kwargs['cwd'])
        assert Path(kwargs['cwd']).is_dir()
        assert kwargs['env']['HOME'] == kwargs['cwd']
        assert 'KONTUR_STORAGE_MASTER' not in kwargs['env']
        assert kwargs['close_fds'] and '-I' in args
        return original(args, **kwargs)

    monkeypatch.setattr(expert.subprocess, 'run', inspect_worker)
    monkeypatch.setattr(expert, 'OCR_TIMEOUT', 0.001)
    result = expert.recognize((Path(__file__).parent/'samples'/'deal.pdf').read_bytes())
    assert result['pages'] == 0 and 'время' in result['warnings'][0]
    assert not Path(calls[0]).exists()
