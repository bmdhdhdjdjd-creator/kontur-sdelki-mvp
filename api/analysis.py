"""Deterministic comparisons only. Never send raw profile fields to the generator."""
import re
from decimal import Decimal
from statistics import median


def normalized(label, value):
    text = ' '.join(value.casefold().replace('ё','е').split())
    if label in ('Цена, ₽','Площадь, м²'):
        text = text.replace(' ','').replace(',','.')
        if re.fullmatch(r'\d+(?:\.\d+)?',text):
            return Decimal(text)
    return text


def cross_check(profile, fields, names):
    for key, label in names.items():
        value = profile.get(key)
        if not value:
            continue
        for recognized, refs in fields.get(label,{}).items():
            if normalized(label,value)!=normalized(label,recognized):
                yield f'{label} · в карточке «{value}», в документе «{recognized}» ({", ".join(sorted(refs))}). Сверьте с оригиналом.'


def property_checks(profile, fields):
    return cross_check(profile,fields,{'address':'Адрес','cadastral':'Кадастровый номер','area':'Площадь, м²'})


def participant_checks(profile, fields):
    return cross_check(profile,fields,{'seller':'Продавец','buyer':'Покупатель'})


def payment_checks(profile, fields):
    yield from cross_check(profile,fields,{'price':'Цена, ₽'})
    seller, recipient = profile.get('seller'), profile.get('recipient')
    if seller and recipient and normalized('',seller)!=normalized('',recipient):
        yield 'Карточка · продавец и получатель указаны по-разному. Установите основание платежа и проверьте реквизиты.'


def market(profile):
    price=normalized('Цена, ₽',profile.get('price',''))
    raw=profile.get('comparables','').split(',')
    prices=[normalized('Цена, ₽',n) for n in raw]
    if len(prices)<3 or not all(isinstance(n, Decimal) and n>0 for n in [price]+prices):
        return None
    base=median(prices)
    return f'Медиана введённых аналогов {base:,.0f} ₽ · отклонение {(price/base-1)*100:+.1f} %. Сопоставимость проверяет специалист.'.replace(',',' ')


def structured_checks(case, facts):
    profile=case.get('profile',{})
    alerts=[note for fn in (property_checks, participant_checks, payment_checks) for note in fn(profile,facts)]
    recommendations=[]
    if profile.get('representative'):
        recommendations.append('Представитель указан в карточке. Проверьте действительность и объём полномочий.')
    transfers=sum(e['kind'] in ('Продажа','Переход права','Дарение','Наследование') for e in case.get('timeline',[]))
    if transfers>1:
        recommendations.append(f'В хронологии отмечены переходы права ({transfers}). Сверьте даты и основания. Само число событий не подтверждает нарушение.')
    return alerts,recommendations,market(profile)
