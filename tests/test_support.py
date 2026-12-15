from fastapi import FastAPI
from fastapi.testclient import TestClient
from api.support import install_support


def test_private_faq(monkeypatch):
    app=FastAPI()
    monkeypatch.setenv('KONTUR_TG_WEBHOOK_SECRET','test-only')
    install_support(app,'https://example.org')
    c=TestClient(app)
    path='/api/telegram/support'
    msg={'message':{'chat':{'id':42,'type':'private'},'text':'/start site'}}
    assert c.post(path,json=msg).status_code==403
    c.headers['X-Telegram-Bot-Api-Secret-Token']='test-only'
    answer=c.post(path,json=msg).json()
    assert answer['method']=='sendMessage' and answer['chat_id']==42
    for row in answer['reply_markup']['keyboard']:
        for button in row:
            msg['message']['text']=button['text']
            assert c.post(path,json=msg).json()['text']!=answer['text']
    msg['message']['chat']['type']='group'
    assert c.post(path,json=msg).status_code==204
