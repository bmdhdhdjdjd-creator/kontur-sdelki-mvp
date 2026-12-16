"""Source descriptions are inert until a provider is contractually enabled."""
from dataclasses import asdict, dataclass
from typing import Literal

State = Literal['connected','not_connected','awaiting','unavailable','manual','training']


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    purpose: str
    status: State = 'not_connected'
    queried_at: str | None = None
    valid_at: str | None = None
    result: str | None = None
    error: str | None = None
    basis: str = 'Основание доступа не согласовано'
    detail: str = 'Доступ не предоставлен. Автоматическая проверка не выполнялась.'

    def lookup(self, reference):
        raise ConnectionError('Источник не подключён')


CATALOG = [
    Source('egrn','Росреестр / ЕГРН','Права на объект и ограничения'),
    Source('fssp','ФССП','Исполнительные производства'),
    Source('bankruptcy','ЕФРСБ / Федресурс','Банкротство'),
    Source('courts','Судебные источники','Споры об объекте'),
    Source('notary','Федеральная нотариальная палата','Доверенности'),
    Source('identity','Проверка личности','Идентификация участника'),
    Source('market','Рыночные аналоги','Сопоставление стоимости')
]
SOURCES = [asdict(source) for source in CATALOG]
