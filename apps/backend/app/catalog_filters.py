"""Catalog navigation: explicit format signals and Moscow calendar days."""
import re
from datetime import date,datetime,timedelta
from enum import Enum
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo


class EventCategory(str,Enum):
    children='children'
    workshop='workshop'
    dance='dance'
    gastronomy='gastronomy'
    business='business'
    quiz='quiz'
    lecture='lecture'
    exhibition='exhibition'
    cinema='cinema'
    humor='humor'
    music='music'
    theatre='theatre'
    tour='tour'
    sport='sport'
    boardgames='boardgames'
    show='show'
    meeting='meeting'
    festival='festival'
    other='other'


RULES={
    EventCategory.children:r'\b(?:для детей|детск\w*|для всей семьи|для подростков)\b',
    EventCategory.workshop:r'\b(?:мастер[\s-]*класс\w*|воркшоп\w*|свободная лепка|коллажная мастерская)\b',
    EventCategory.quiz:r'\b(?:квиз\w*|викторин\w*|музыкальн\w* лото)\b',
    EventCategory.lecture:r'\b(?:лекци\w*|лектори\w*)\b',
    EventCategory.exhibition:r'\b(?:выставк\w*|экспозици\w*)\b',
    EventCategory.cinema:r'\b(?:кинопоказ\w*|киноклуб\w*|кино на вокзале|показ фильма)\b',
    EventCategory.humor:r'\b(?:ст[еэ]нд[\s-]*ап\w*|stand[\s-]*up|концерт\w* (?:опытных |топовых )?комиков|комедийн\w* шоу)\b',
    EventCategory.music:r'\b(?:концерт\w*|караоке|супердискотек\w*|по[её]м хором|музыкальн\w* (?:вечер|шоу|клуб)|орган в планетарии|космический джаз)\b',
    EventCategory.tour:r'\bэкскурси\w*\b',
    EventCategory.boardgames:r'\b(?:настольн\w* игр\w*|игротек\w*|dungeons\s*&\s*dragons|dnd)\b',
    EventCategory.show:r'\b(?:цирк\w*|ледов\w* шоу|шоу иллюзи\w*|аудиовизуальн\w* шоу)\b',
    EventCategory.sport:r'\b(?:спортивн\w*|шахмат\w*|турнир\w*|забег\w*|марафон\w*|массов\w* катани\w*|ска-вмф)\b',
    EventCategory.meeting:r'\b(?:встреч\w*|дискусси\w*|разговорн\w* клуб|клуб чтения|творческ\w* вечер|вечер памяти|питч[\s-]*сесси\w*|питчинг|демо[\s-]*день|конференци\w*|(?:бизнес[\s-]*)?форум\w*)\b',
    EventCategory.festival:r'\b(?:(?:кино)?фестивал\w*|фест)\b',
}

GASTRONOMY_SOURCES = frozenset({
    'borsch', 'chefs-eatertainment', 'cookforia', 'culinaryon',
    'eliseev', 'igra-stolov', 'istorii-za-stolom', 'jelmino',
})
GASTRONOMY_SIGNAL = re.compile(
    r'\b(?:гастро(?:ужин|тур|бранч|вечер|фестивал)\w*|эно(?:ужин|вечер|гастрономическ\w* ужин)\w*|'
    r'бранч\w*|(?:гастрономическ\w*|кулинарн\w*) (?:мастер[\s-]*класс|вечер|ужин|фестивал|тур)\w*|'
    r'(?:винн\w*|историческ\w*|тематическ\w*) ужин\w*|'
    r'дегустаци\w* (?:вин\w*|сыр\w*|кофе|чая|шоколад\w*|блюд\w*|пива|виски)|'
    r'(?:винн\w*|сырн\w*|кофейн\w*|шоколадн\w*) дегустаци\w*|'
    r'мастер[\s-]*класс\w* (?:по )?(?:приготовлени\w*|шоколад\w*|росписи пряник\w*))\b',
    re.I,
)
BUSINESS_SIGNAL = re.compile(
    r'\b(?:бизнес[\s‑–-]*(?:завтрак|встреч|форум|нетворкинг|конференци)\w*|'
    r'делов\w*\s+(?:завтрак|нетворкинг)\w*|'
    r'(?:встреч|митап|форум)\w*\s+(?:для\s+)?предпринимател\w*|'
    r'питчинг\s+(?:стартап|проект)\w*|питч[\s‑–-]*сесси\w*\s+стартап\w*|'
    r'ИИ[\s‑–-]*инструмент\w*\s+стартап\w*|баркемп\s+20[.,]35)\b', re.I,
)


def is_gastronomy(title: str, description: str, source_slug: str = '') -> bool:
    return source_slug in GASTRONOMY_SOURCES or bool(GASTRONOMY_SIGNAL.search(f'{title} {description[:300]}'))


# Official programs with short titles that do not identify the format on their own.
REVIEWED_FORMATS = {
    'alexandrinsky': {'день рождения сказки': ('theatre', True)},
    'akhmatova': {
        'анна ахматова и лев гумилёв. мать и сын': ('lecture', False),
        'три апельсина': ('theatre', True),
        'дневник фокса микки': ('theatre', True),
        'наум клейман. о «каменноостровском цикле» а.с. пушкина': ('lecture', False),
        '«сказки для тех, кто ещё не вырос»': ('theatre', True),
        'хармс.doc revival': ('theatre', False),
    },
    'pl-spb': {
        'филиграни: невидимые свидетели истории на страницах книг': ('meeting', False),
        'неочевидный рим': ('lecture', False),
        'мастерская аудиовизуального перевода': ('workshop', False),
    },
    'planetarium-one': {'ла-ла ленд': ('music', False)},
    'ice-palace': {
        'лолита': ('music', False), 'пелагея': ('music', False),
        'сергей орлов «звезда»': ('humor', False), 'ева польна': ('music', False),
        'пикник. вечное движение': ('music', False),
        'concord orchestra. симфонические хиты. колесо любви': ('music', False),
        'макsим': ('music', False), 'иванушки international. 30 солнечных лет на бис!': ('music', False),
        'звезды дорожного радио': ('music', False), 'nю. юрий николаенко': ('music', False),
        'аладдин и повелитель огня': ('show', True),
    },
    'vokzal1853': {'мероприятия от маф': ('tour', False)},
}


def categorize(title:str,description:str='',*,hint:str|None=None,gastronomy:bool=False,
               source_slug:str='',source_url:str='')->list[EventCategory]:
    def formats(text):
        found=[c for c,p in RULES.items() if c!=EventCategory.children and re.search(p,text,re.I)]
        if re.search(r'(?:^\s*[«"]?(?:мультимедийный\s+)?спектакль|\bдраматический спектакль|\bтеатральная постановка)\b',text,re.I):found.insert(0,EventCategory.theatre)
        return found
    # A source's explicit label is stronger than words about an event's subject.
    explicit=EventCategory(hint) if hint in EventCategory._value2member_map_ and hint not in {'other','children'} else None
    title_key = ' '.join(title.casefold().split())
    reviewed, children = REVIEWED_FORMATS.get(source_slug, {}).get(title_key, (None, False))
    if source_slug == 'vsmysle':
        path = urlsplit(source_url).path
        if re.search(r'/lektsiya-|/anna-khoruzhaya-kak-zaglyanut', path):
            reviewed = 'lecture'
        elif re.search(r'/poeticheskiy-monospektakl-|/pasha-chitaet-slovar-kh', path):
            reviewed = 'theatre'
        elif '/kamernyy-uzhin-' in path:
            reviewed = 'gastronomy'
    if source_slug == 'dom-radio':
        if title_key.startswith('лаборатория перформанса «игры»'):
            reviewed = 'meeting'
        elif title_key.startswith('курс «модульный синтез звука»'):
            reviewed = 'music'
    found=formats(title)
    if not found:found=formats(description[:300])
    # One main format; children is an independent audience, not another format.
    primary=(EventCategory(reviewed) if reviewed else explicit) or next((c for c in found if c!=EventCategory.meeting),None) or next(iter(found),None)
    result=[primary] if primary else []
    if source_slug in {'myasnikov-mansion', 'lets-dance', 'eifman-academy', 'eifman-ballet', 'jacobson-ballet'}:
        result.append(EventCategory.dance)
    if source_slug == 'alexandrinsky' and urlsplit(source_url).path.rstrip('/') == '/afisha-i-bilety/shchelkunchik-premera':
        result = [EventCategory.theatre, EventCategory.dance]
    if primary != EventCategory.business and BUSINESS_SIGNAL.search(title):
        result.append(EventCategory.business)
    if primary != EventCategory.gastronomy and (gastronomy or is_gastronomy(title, description)):
        result.append(EventCategory.gastronomy)
    audience_text=title+' '+description[:300]
    if children or re.search(RULES[EventCategory.children],audience_text,re.I):result.insert(0,EventCategory.children)
    return result


def deduplicate_offers(offers):
    """Collapse repeated source blocks only; keep different sessions and URLs."""
    import unicodedata
    def normalized(text):
        text=unicodedata.normalize('NFKC',text or '').casefold().replace('ё','е')
        return ' '.join(re.sub(r'[^\w\s]',' ',text).split())
    def key(offer):
        title=re.sub(r'^экскурсия\s+','',normalized(offer.title))
        sessions=tuple((normalized(s.original_schedule),str(s.starts_on),str(s.ends_on),str(s.starts_at),str(s.ends_at)) for s in offer.proposal.sessions)
        return (offer.venue,offer.source_url,title,sessions)
    result={}
    for offer in sorted(offers,key=lambda o:str(o.id)):
        identity=key(offer)
        previous=result.get(identity)
        if previous is None or (not previous.categories and offer.categories):result[identity]=offer
    return list(result.values())


Period=Literal['all','today','tomorrow','upcoming','weekend','date']


def date_window(period:Period,on:date|None,now:datetime)->tuple[date,date]|None:
    today=now.astimezone(ZoneInfo('Europe/Moscow')).date()
    if period=='all':return None
    if period=='date':
        if on is None:raise ValueError('date_required')
        return on,on
    if period=='today':return today,today
    if period=='upcoming':return today,today+timedelta(days=1)
    if period=='tomorrow':return today+timedelta(days=1),today+timedelta(days=1)
    saturday=today+timedelta(days=(5-today.weekday())%7 if today.weekday()<5 else 5-today.weekday())
    return saturday,saturday+timedelta(days=1)


def matches_window(sessions,window):
    if window is None:return True
    start,end=window
    return any(s.starts_on is not None and s.starts_on<=end and (s.ends_on or s.starts_on)>=start for s in sessions)


def chronological_offers(offers,limit=200,offset=0):
    def key(offer):
        starts=[]
        for session in offer.proposal.sessions:
            if session.starts_on is None:continue
            moment=session.starts_at.astimezone(ZoneInfo('Europe/Moscow')) if session.starts_at else None
            starts.append((session.starts_on,moment.hour*3600+moment.minute*60+moment.second if moment else 0))
        day,seconds=min(starts) if starts else (date.max,0)
        return (not bool(starts),day,seconds,offer.title.casefold(),str(offer.id))
    # Apply the limit after sorting, not to the newest publications first.
    return sorted(offers,key=key)[offset:offset+limit]
