import re
from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo
from app.schemas import Price

MONTHS={name:index+1 for index,name in enumerate('января февраля марта апреля мая июня июля августа сентября октября ноября декабря'.split())}
MONTH_PATTERN='(?:'+'|'.join(MONTHS)+')'
POINT=re.compile(rf'(?P<day>\d{{1,2}})\s+(?P<month>{MONTH_PATTERN})(?:\s+(?P<year>20\d{{2}})(?:\s*г\.?)?)?(?:\s*,?\s*(?P<hour>\d{{1,2}}):(?P<minute>\d{{2}}))?',re.I)
NUMERIC_POINT=re.compile(r'(?P<day>\d{2})\.(?P<month>\d{2})\.(?P<year>20\d{2})(?:\s*,?\s*(?P<hour>\d{1,2}):(?P<minute>\d{2}))?')


class ParseBlocked(ValueError):
    pass


def clean(value: str) -> str:
    return ' '.join(value.replace('\xa0',' ').split())


def schedule_with_operator_year(value: str,year:int) -> tuple[str,bool]:
    """Normalize supported source syntax; missing years use the explicit operator policy."""
    value=clean(value)
    morning=re.fullmatch(rf'утро воскресенья (\d{{1,2}} {MONTH_PATTERN} 20\d{{2}}) года\.',value,re.I)
    if morning:value=morning[1]
    theatre_card=re.fullmatch(rf'(?:понедельник|вторник|среда|четверг|пятница|суббота|воскресенье) \| (\d{{1,2}}:\d{{2}}) (\d{{1,2}} {MONTH_PATTERN} 20\d{{2}})',value,re.I)
    if theatre_card:value=f'{theatre_card[2]} {theatre_card[1]}'
    value=re.sub(r' (?:ПН|ВТ|СР|ЧТ|ПТ|СБ|ВС|понедельник|вторник|среда|четверг|пятница|суббота|воскресенье) (?:в )?(?=\d{1,2}:\d{2}$)',' ',value,flags=re.I)
    value=re.sub(rf'^(?:ПН|ВТ|СР|ЧТ|ПТ|СБ|ВС) (?=\d{{1,2}} {MONTH_PATTERN} 20\d{{2}} \d{{1,2}}:\d{{2}}$)','',value,flags=re.I)
    theater=re.fullmatch(r'(\d{2})/(\d{2}) Начало в (\d{1,2}:\d{2})',value)
    if theater:return f'{theater[1]}.{theater[2]}.{year}, {theater[3]}',True
    workshop_date=re.fullmatch(r'Дата: (\d{2}/\d{2}/20\d{2})',value)
    if workshop_date:value=workshop_date[1].replace('/','.')
    december=re.fullmatch(r'(\d{1,2} декабря) в (\d{1,2})\.(\d{2})',value,re.I)
    if december:value=f'{december[1]}, {december[2]}:{december[3]}'
    value=re.sub(r'\s+Начало в (?=\d{1,2}:\d{2}$)',', ',value,flags=re.I)
    value=re.sub(r',\s*(?:пн|вт|ср|чт|пт|сб|вс)(?=\s+\d{1,2}:\d{2}$)','',value,flags=re.I)
    bullet=re.fullmatch(rf'(\d{{1,2}}\s+{MONTH_PATTERN}(?:\s+20\d{{2}})?)\s*•\s*(\d{{1,2}}:\d{{2}})',value,re.I)
    if bullet:value=f'{bullet[1]}, {bullet[2]}'
    slash=re.fullmatch(rf'(\d{{1,2}}\s+{MONTH_PATTERN}(?:\s+20\d{{2}})?)\s*/\s*(\d{{1,2}}:\d{{2}})',value,re.I)
    if slash:value=f'{slash[1]}, {slash[2]}'
    hall=re.fullmatch(rf'(\d{{1,2}}\s+{MONTH_PATTERN}\s+20\d{{2}})\s*[—–-]\s*(\d{{1,2}})\s*:\s*(\d{{2}}),\s*(?:большой зал|малый зал|два зала)',value,re.I)
    if hall:value=f'{hall[1]}, {hall[2]}:{hall[3]}'
    # Explicit dates on both sides of a night, with shared printed month/year.
    night=re.fullmatch(rf'В ночь с (\d{{1,2}}) на (\d{{1,2}}) ({MONTH_PATTERN}) (20\d{{2}}) года, с (\d{{1,2}}:\d{{2}}) до (\d{{1,2}}:\d{{2}})(?: — [^.]+\.(?: .*)?)?',value,re.I)
    if night:value=f'{night[1]} {night[3]} {night[4]}, {night[5]} — {night[2]} {night[3]} {night[4]}, {night[6]}'
    # Reviewed promoter badge: date, explicitly SPB, venue and one start time.
    badge=re.fullmatch(rf'(\d{{1,2}})\s+({MONTH_PATTERN})\s*/\s*(20\d{{2}})\s+(?:СПБ|Санкт-Петербург)\s*•\s*[^•]+\s*•\s*(\d{{1,2}}:\d{{2}})\s+(?:\d+ ТАНЦПОЛА?\s*•\s*\d+\+|FORMAT \d+°)',value,re.I)
    if badge:value=f'{badge[1]} {badge[2].lower()} {badge[3]}, {badge[4]}'
    # A shared month/year explicitly printed for both ends of a single range.
    shared=re.fullmatch(rf'С\s+(\d{{1,2}})\s+по\s+(\d{{1,2}})\s+({MONTH_PATTERN})\s+(20\d{{2}})\s+года(?:\s+.*)?',value,re.I)
    if shared:value=f'{shared[1]} {shared[3]} {shared[4]} — {shared[2]} {shared[3]} {shared[4]}'
    program=re.fullmatch(r'Программа фестиваля[^()]*\((\d{2}\.\d{2}[–—-]\d{2}\.\d{2}\.20\d{2})\)',value)
    if program:value=program[1]
    numeric_shared=re.fullmatch(r'(\d{2}\.\d{2})[–—-](\d{2}\.\d{2})\.(20\d{2})',value)
    if numeric_shared:value=f'{numeric_shared[1]}.{numeric_shared[3]} — {numeric_shared[2]}.{numeric_shared[3]}'
    value=re.sub(r'\s+в\s+(\d{1,2})-(\d{2})$',r' \1:\2',value)
    if re.fullmatch(rf'\d{{1,2}}\s+{MONTH_PATTERN}\s+(?:Понедельник|Вторник|Среда|Четверг|Пятница|Суббота|Воскресенье)\s+\d{{1,2}}:\d{{2}}\s+20\d{{2}}',value,re.I):return value,False
    value=re.sub(r'^Артмуза\s+с\s+','',value,flags=re.I)
    value=re.sub(r'\s+по\s*$','',value,flags=re.I)
    value=re.sub(r'^(?:пн|вт|ср|чт|пт|сб|вс),?\s+','',value,flags=re.I)
    value=re.sub(r'\s+\((?:пн|вт|ср|чт|пт|сб|вс)\)','',value,flags=re.I)
    value=re.sub(r'\s*\|\s*Санкт-Петербург\s*$','',value,flags=re.I)
    value=re.sub(r'\s+(?:Публичная программа|События цикла)\s*$','',value,flags=re.I)
    value=re.sub(r'\s+в\s+(?=\d{1,2}:)',' ',value,flags=re.I)
    leading=re.fullmatch(rf'(\d{{1,2}}\s+{MONTH_PATTERN}(?:\s+20\d{{2}})?\s*,?\s*\d{{1,2}}:\d{{2}})\s+([^\d]+)',value,re.I)
    if leading:value=leading[1]
    abbreviations={'янв':'января','фев':'февраля','мар':'марта','апр':'апреля','июн':'июня','июл':'июля','авг':'августа','сен':'сентября','окт':'октября','ноя':'ноября','дек':'декабря'}
    for short,full in abbreviations.items():value=re.sub(r'\b'+short+r'\.?\b',full,value,flags=re.I)
    value=re.sub(r'\b(20\d{2})-(\d{2})-(\d{2})\b',lambda m:f'{m[3]}.{m[2]}.{m[1]}',value)
    assumed=False
    def numeric(m):
        nonlocal assumed
        printed=m[3]
        if not printed:assumed=True
        elif len(printed)==2:assumed=True
        actual=str(year) if not printed else ('20'+printed if len(printed)==2 else printed)
        return f'{int(m[1]):02}.{int(m[2]):02}.{actual}'
    value=re.sub(r'(?<![\d.])(\d{1,2})\.(\d{2})(?:\.(20\d{2}|\d{2}))?(?![\d.])',numeric,value)
    def written(m):
        nonlocal assumed
        if m[3]:return m[0]
        assumed=True;return f'{m[1]} {m[2]} {year}'
    value=re.sub(rf'\b(\d{{1,2}})\s+({MONTH_PATTERN})(?:\s+(20\d{{2}}))?',written,value,flags=re.I)
    return value,assumed


def parse_schedule(value: str | None, *, default_year:int|None=None) -> dict:
    if not value:raise ParseBlocked('missing_schedule')
    value=clean(value)
    if default_year is not None:value,_=schedule_with_operator_year(value,default_year)
    numeric_range=re.fullmatch(r'(\d{2}\.\d{2}\.20\d{2})\s*[—–-]\s*(\d{2}\.\d{2}\.20\d{2})',value)
    if numeric_range:value=f'{numeric_range[1]} — {numeric_range[2]}'
    # SPDM explicitly prints year after weekday/time; reorder proven components.
    printed=re.fullmatch(rf'(\d{{1,2}})\s+({MONTH_PATTERN})\s+(?:Понедельник|Вторник|Среда|Четверг|Пятница|Суббота|Воскресенье)\s+(\d{{1,2}}:\d{{2}})\s+(20\d{{2}})',value,re.I)
    if printed:value=f'{printed[1]} {printed[2]} {printed[4]}, {printed[3]}'
    # One date followed by an intraday time range denotes that same day.
    intraday=re.fullmatch(r'(\d{2}\.\d{2}\.20\d{2})\s+(\d{1,2}:\d{2})\s+-\s+(\d{1,2}:\d{2})',value)
    if intraday:value=f'{intraday[1]} {intraday[2]} — {intraday[1]} {intraday[3]}'
    printed_intraday=re.fullmatch(rf'(\d{{1,2}}\s+{MONTH_PATTERN}\s+20\d{{2}})\s+(\d{{1,2}}:\d{{2}})\s+-\s+(\d{{1,2}}:\d{{2}})',value,re.I)
    if printed_intraday:value=f'{printed_intraday[1]} {printed_intraday[2]} — {printed_intraday[1]} {printed_intraday[3]}'
    # Both ends of a range must carry their own explicit year.
    parts=re.split(r'\s+[—–-]\s+|\s+по\s+',value)
    if len(parts)>2:raise ParseBlocked('ambiguous_sessions')
    matches=[POINT.fullmatch(part) or NUMERIC_POINT.fullmatch(part) for part in parts]
    if not all(matches):raise ParseBlocked('unsupported_schedule')
    if any(not match['year'] for match in matches):raise ParseBlocked('missing_year')
    try:
        dates=[date(int(m['year']),int(m['month']) if m['month'].isdigit() else MONTHS[m['month'].lower()],int(m['day'])) for m in matches]
        moments=[datetime.combine(day,time(int(m['hour']),int(m['minute'])),ZoneInfo('Europe/Moscow')) if m['hour'] else None for day,m in zip(dates,matches)]
    except ValueError:raise ParseBlocked('invalid_date_or_time')
    if len(dates)==2 and dates[1]<dates[0]:raise ParseBlocked('reversed_dates')
    if len(dates)==2 and any(moments) and not all(moments):raise ParseBlocked('mixed_date_time_range')
    if len(dates)==2 and all(moments) and moments[1]<moments[0]:raise ParseBlocked('reversed_times')
    return dict(starts_on=dates[0],ends_on=dates[1] if len(dates)==2 else None,
                starts_at=moments[0],ends_at=moments[1] if len(dates)==2 else None)


def schedule_signature(value: str):
    match=POINT.fullmatch(clean(value))
    if not match:return None
    return (int(match['day']),MONTHS[match['month'].lower()],
            int(match['year']) if match['year'] else None,match['hour'],match['minute'])


def schedules_conflict(first: str,second: str) -> bool:
    a,b=schedule_signature(first),schedule_signature(second)
    if a is None or b is None:return clean(first)!=clean(second)
    return a[:2]!=b[:2] or any(x is not None and y is not None and x!=y for x,y in zip(a[2:],b[2:]))


def parse_price(value: str) -> Price:
    value=clean(value).lower()
    value=re.sub(r'^(?:цена|стоимость|билет|вход)\s*:\s*','',value)
    if value in {'бесплатно','вход свободный'}:
        return Price(kind='free',minimum=0,maximum=0,currency='RUB')
    match=re.fullmatch(r'(от\s+)?(\d+(?:[.,]\d{1,2})?)(?:\s*[—–-]\s*(\d+(?:[.,]\d{1,2})?))?\s*(?:₽|руб\.?|рублей|рубля)',value)
    if not match:raise ParseBlocked('unsupported_price_or_conditions')
    start=Decimal(match[2].replace(',','.'))
    end=Decimal(match[3].replace(',','.')) if match[3] else None if match[1] else start
    if start<=0 or (end is not None and end<start):raise ParseBlocked('invalid_price')
    return Price(kind='paid',minimum=start,maximum=end,currency='RUB')
