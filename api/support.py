"""Telegram FAQ. No user lookup, model call, file handling or message storage."""
import os
import secrets
from fastapi import HTTPException, Request, Response

TOPICS = {
    'Вход и регистрация': ('В кабинете выберите «Регистрация», укажите почту и подтвердите её кодом. Если письмо не пришло, проверьте спам и адрес. Никому не сообщайте пароль или код.', 'cabinet'),
    'Документы': ('Откройте карточку и добавьте учебные файлы по одному. Принимаются PDF до 8 страниц, JPEG и PNG. Лимит 5 МБ. При ошибке распознавания попробуйте чёткое фото без бликов.', 'cabinet'),
    'Заключение': ('Сохраните отметки в карточке. В разборе сделки проверьте реквизиты по страницам оригинала, затем нажмите «Скачать заключение». Подлинность и реестры автоматически не проверяются.', 'cabinet'),
    'Подозрение на обман': ('На сайте можно скачать черновик обращения. Бот не принимает официальные заявления и не передаёт их в МВД. Не присылайте сюда документы и персональные данные.', '#fraud'),
    'Установка': ('На iPhone откройте сайт в Safari, нажмите «Поделиться» и «На экран Домой». На Android откройте меню Chrome и выберите «Установить приложение» или «Добавить на главный экран».', ''),
    'Частые вопросы': ('Как проверить квартиру и прочитать результат? Подробные ответы собраны на сайте.', '#faq'),
}


def reply(update,origin):
    msg=update.get('message')
    if not isinstance(msg,dict) or not isinstance(msg.get('chat'),dict):
        return None
    chat=msg['chat']
    if chat.get('type')!='private' or type(chat.get('id')) is not int:
        return None
    text=str(msg.get('text','')).strip()[:128].casefold()
    topic=next((label for label in TOPICS if label.casefold()==text),None)
    if not topic:
        topic=next((k for k,words in zip(TOPICS,[
            ('войти','вход','регистра','код','пароль','почт'),('файл','загруз','документ','скан','pdf'),
            ('заключ','отчёт','отчет'),('обман','мошен','мвд'),('установ','телефон'),('помощ','вопрос')
        ]) if any(w in text for w in words)),None)
    answer,path=TOPICS.get(topic,('Здравствуйте! Я бот поддержки «Контур сделки». Выберите тему ниже. Не присылайте документы, личные данные, пароли и коды. Доступа к вашим сделкам у меня нет.', '#faq'))
    labels=list(TOPICS)
    return {'method':'sendMessage','chat_id':chat['id'],'text':answer+'\n\n'+origin+'/'+path,
            'link_preview_options':{'is_disabled':True},
            'reply_markup':{'keyboard':[[{'text':t} for t in labels[i:i+2]] for i in range(0,len(labels),2)],
                            'resize_keyboard':True}}


def install_support(app,origin):
    secret=os.environ.get('KONTUR_TG_WEBHOOK_SECRET','')
    if not origin or not secret:
        return

    @app.post('/api/telegram/support')
    async def telegram_support(request:Request):
        if not secrets.compare_digest(request.headers.get('x-telegram-bot-api-secret-token','').encode(),secret.encode()):
            raise HTTPException(403)
        if int(request.headers.get('content-length','0'))>65536:
            raise HTTPException(413)
        try:
            update=await request.json()
        except ValueError:
            raise HTTPException(400) from None
        return (reply(update,origin) if isinstance(update,dict) else None) or Response(status_code=204)
