import io
import time

import pyotp
import pypdfium2
from docx import Document
from test_workspace import env, login


def test_two_factor_scopes_and_replay(env):
    first = login(env, 'analyst')
    other = login(env, 'analyst')
    setup = first.post('/api/factor/enroll').json()
    secret = pyotp.TOTP(setup['secret'])
    proof = {'challenge':setup['challenge'], 'code':secret.at(time.time()-30)}
    assert other.post('/api/factor/verify',json=proof).status_code==422
    assert first.post('/api/factor/verify',json=proof).status_code==200
    assert first.get('/api/cases').status_code==200
    assert other.get('/api/cases').status_code==403
    assert other.get('/api/factor').json()['required']
    assert other.post('/api/factor/verify',json=proof).status_code==422
    assert other.post('/api/factor/verify',json={'code':secret.now()}).status_code==200
    assert other.get('/api/cases').status_code==200
    assert first.get('/api/cases').status_code==403
    assert first.post('/api/logout').status_code==200


def test_printable_reports_are_scoped_and_versioned(env):
    client = login(env,'analyst')
    other = login(env,'other')
    c = client.post('/api/cases',json={'title':'Контрольный объект'}).json()
    url = '/api/cases/'+c['id']+'/export/'
    for fmt in ['docx','pdf']:
        path = url+fmt+'?revision='+str(c['revision'])
        assert other.get(path).status_code==404
        assert client.get(url+fmt+'?revision=42').status_code==409
        response=client.get(path)
        assert response.status_code==200
        if fmt=='docx':
            assert 'Контрольный объект' in [p.text for p in Document(io.BytesIO(response.content)).paragraphs]
        else:
            with pypdfium2.PdfDocument(response.content) as pdf:
                assert len(pdf)>1
                assert 'Контрольный объект' in pdf[0].get_textpage().get_text_bounded()


def test_cold_recovery_and_corruption(tmp_path):
    import pytest
    from cryptography.fernet import Fernet, InvalidToken
    from api.storage import connect
    from api.snapshot import backup, restore
    key=tmp_path/'document.key'
    key.write_bytes(Fernet.generate_key())
    (tmp_path/'settings.json').write_text('{}')
    (tmp_path/'documents').mkdir()
    doc=tmp_path/'documents'/'sample.enc'
    doc.write_bytes(Fernet(key.read_bytes()).encrypt(b'training'))
    connect(f"sqlite:///{tmp_path/'model.sqlite'}").dispose()
    archive=tmp_path/'archive.enc'
    backup(tmp_path,archive)
    assert b'SQLite format' not in archive.read_bytes()
    restored=tmp_path/'test-recovery'
    restore(restored,archive,key)
    assert (restored/'documents'/doc.name).read_bytes()==doc.read_bytes()
    with pytest.raises(FileExistsError):
        restore(restored,archive,key)
    archive.write_bytes(archive.read_bytes()[:100])
    with pytest.raises(InvalidToken):
        restore(tmp_path/'invalid',archive,key)


def test_cross_checks_and_market():
    from api.analysis import structured_checks
    from api.sources import CATALOG
    import pytest
    with pytest.raises(ConnectionError):
        CATALOG[0].lookup('synthetic')
    notes, _, market = structured_checks({'profile':{
        'area':'50.0','seller':'А','recipient':'Б','price':'120','comparables':'99, 100, 105'}},
        {'Площадь, м²':{'50,00':{'a'}},'Продавец':{'Б':{'b'}}})
    assert len(notes)==2 and '+20.0 %' in market
    assert structured_checks({}, {})==([],[],None)
