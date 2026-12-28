"""Bounded cache of immutable HTML-derived presentation, never publication decisions."""
import json
import re
from collections import OrderedDict
from functools import lru_cache
from threading import Lock
from types import SimpleNamespace
from typing import Literal
from bs4 import BeautifulSoup
from app.normalization.engine import scope_for
from app.normalization.contracts import Proposal

Admission = Literal['paid','free','unknown']
ScopeDetails = tuple[str | None, Admission, str | None]
SCENES = {
    'vasilievsky': ('.playbill-list--day--info-list b', {
        'большая сцена': 'vasilievsky-main',
        'камерная сцена': 'vasilievsky-chamber',
        'сцена стачка': 'vasilievsky-stachka',
    }),
    'alexandrinsky': ('.box-historical-scene span, .box-new-scene span', {
        'основная сцена': 'alexandrinsky-main',
        'новая сцена': 'alexandrinsky-new',
    }),
    'bdt': ('.cell-place > span.color-bdt, .cell-place > span.text-primary', {
        'основная сцена бдт': 'bdt-fontanka',
        'малая сцена бдт': 'bdt-fontanka',
        'вторая сцена бдт': 'bdt-kamennoostrovsky',
    }),
    'pl-spb': ('.events__address', {
        'наб. р. фонтанки, 44': 'mayakovsky-fontanka-44',
        'наб. р. фонтанки, 46': 'mayakovsky-fontanka-46',
        'невский пр., 20': 'mayakovsky-nevsky',
        'кожевенная линия, 40д': 'mayakovsky-sevcable',
        'большеохтинский пр., 8': 'mayakovsky-okhta',
    }),
    'dom-radio': ('.event-item-type', {'невский, 62': 'dom-radio-nevsky'}),
    'culinaryon': ('span', {'студия на петроградской': 'culinaryon-pavlova', 'студия «сено»': 'culinaryon-seno'}),
    'cookforia': ('span', {
        'студия на ул. ильюшина, 5к1': 'cookforia-ilushina',
        'студия на московский пр. 183-185': 'cookforia-moskovsky',
    }),
    'chefs-eatertainment': ('.tn-atom', {'медиков 10': 'chefs-medikov'}),
    'igra-stolov': (None, {
        'заневский пр., 65, к. 5': 'igra-stolov-zanevsky',
        'выборгское шоссе, 13': 'igra-stolov-vyborgsky',
    }),
    'rusmuseum': ('span', {
        'корпус бенуа': 'rusmuseum-benois',
        'строгановский дворец': 'rusmuseum-stroganov',
        'михайловский дворец': 'rusmuseum-mikhailovsky',
        'мраморный дворец': 'rusmuseum-marble',
    }),
}

EVENT_ADDRESS_PATTERNS = {
    'b2b-community': {
        'b2b-cherish': r'\bcherish\s*[,;]?\s*малая посадская\s*,\s*(?:дом\s+)?3\b',
    },
    'istorii-za-stolom': {
        'stories-palkin': r'\bневский\s+пр(?:-т|оспект)?\.?\s*,\s*47\b',
        'stories-bip': r'\bмариинская\s+ул\.?\s*,\s*4\b',
        'stories-dostoevsky': r'\bвладимирский\s+пр(?:-т|оспект)?\.?\s*,\s*9\s*а\b',
        'stories-galladay': r'\b1(?:-я)?\s+линия васильевского острова\s*,\s*34\b',
    },
}


def scope_location(source_slug: str, scope) -> str | None:
    if patterns := EVENT_ADDRESS_PATTERNS.get(source_slug):
        event_text = ' '.join(scope.get_text(' ', strip=True).casefold().split())
        matches = [key for key, pattern in patterns.items() if re.search(pattern, event_text)]
        return matches[0] if len(matches) == 1 else None
    if source_slug not in SCENES:
        return None
    selector, labels = SCENES[source_slug]
    if selector is None:
        locations = {labels[text] for node in scope.stripped_strings
                     if (text := ' '.join(node.split()).casefold()) in labels}
        return next(iter(locations)) if len(locations) == 1 else None
    locations = set()
    for node in scope.select(selector):
        # BDT puts the stage, then the building address, in the same element.
        text = (next(node.stripped_strings, '') if source_slug == 'bdt'
                else ' '.join(node.stripped_strings)).casefold()
        if text in labels:
            locations.add(labels[text])
    return next(iter(locations)) if len(locations) == 1 else None

FREE_ENTRY = re.compile(
    r'\b(?:вход\s*[:—–-]?\s*(?:свободн\w*|бесплатн\w*|по бесплатным билетам)|'
    r'бесплатн\w*\s+(?:вход|входной билет|участие|посещение)|'
    r'(?:участие|посещение)\s*[:—–-]?\s*бесплатн\w*|'
    r'бесплатно\s+по\s+(?:предварительной\s+)?регистрации)\b', re.I,
)
FREE_RESTRICTION = re.compile(
    r'^\s*(?:[,;—–-]\s*)?(?:только\b|для\b|до\s+\d|после\s+\d|'
    r'при\s+(?:покупке|заказе|оплате)\b)', re.I,
)
PAID_ENTRY = re.compile(r'\b(?:купить|приобрести|оплатить)\s+(?:(?:входн\w*|электронн\w*)\s+)?билет\w*\b|\b(?:покупка|продажа)\s+билет\w*\b|\bбилеты\s+(?:уже\s+)?в\s+продаже\b|\b(?:вход|участие|посещение)\s*[:—–-]?\s*платн\w*\b',re.I)
ADULT_PROGRAM = re.compile(
    r'(?<!\d)18\s*\+(?!\d)|🔞|\b(?:винн\w*\s+(?:дегустац\w*|сопровожден\w*)|'
    r'дегустац\w*\s+(?:вин[а]?|виски|пива|сидра|коньяка|рома|джина)|'
    r'алкогольн\w*\s+(?:напитк\w*|коктейл\w*))\b', re.I,
)


def has_adult_program(description: str | None) -> bool:
    return bool(ADULT_PROGRAM.search(description or ''))


def admission_status(proposal: Proposal, evidence: Admission='unknown') -> Admission:
    kinds={session.price.kind for session in proposal.sessions}
    if 'paid' in kinds:return 'paid'
    if 'free' in kinds:return 'free'
    return evidence


def scope_admission(scope) -> Admission:
    text=scope.get_text(' ',strip=True)
    controls=[value for node in [scope,*scope.select('a,button,[role=button]')]
              for key in ('aria-label','title','value') if isinstance(value:=node.get(key),str)]
    if any(
        not FREE_RESTRICTION.match(value[match.end():])
        for value in (text, *controls)
        for match in FREE_ENTRY.finditer(value)
    ) or any(value.casefold().strip() == 'бесплатно' for value in controls):
        return 'free'
    if text.casefold()=='бесплатно' or any(
        node.get_text(' ',strip=True).casefold()=='бесплатно' for node in scope.select('a,button,[role=button], [class*=price]')
    ):return 'free'
    if PAID_ENTRY.search(text) or any(PAID_ENTRY.search(value) for value in controls):
        return 'paid'
    return 'unknown'


@lru_cache(maxsize=64)
def snapshot_scope_details(source_slug: str, body: str, items: tuple) -> dict[str, ScopeDetails]:
    return extract_scope_details(source_slug, body, items)


def extract_scope_details(source_slug: str, body: str, items: tuple, *, full_description=False) -> dict[str, ScopeDetails]:
    if source_slug == "stage-standup" and body.lstrip().startswith("{"):
        from app.ingestion.stage_widgets import bundle_observation
        try:
            observation, payload, _ = bundle_observation(body)
            card = BeautifulSoup(json.loads(body)["card_html"], "html.parser")
            description = BeautifulSoup(payload["event"]["title"].get("desc", ""), "html.parser").get_text(" ", strip=True)
            if not full_description:
                description = description[:300]
            return {identifier: (description, scope_admission(card), None) if source_key == observation.source_key else (None, "unknown", None)
                    for identifier, source_key, _ in items}
        except (ValueError, KeyError, TypeError):
            return {identifier: (None, "unknown", None) for identifier, _, _ in items}
    soup=BeautifulSoup(body,'html.parser')
    result={}
    for identifier,source_key,locators in items:
        item=SimpleNamespace(source_key=source_key,locators=json.loads(locators))
        scope=scope_for(soup,item,source_slug)
        if full_description and scope is not None:
            # Work on a copy so stripping controls does not affect other cards.
            description_scope = BeautifulSoup(str(scope), "html.parser")
            for node in description_scope.select("form, nav, footer, aside, script, style, button, input, [hidden]"):
                node.decompose()
            result[identifier] = (description_scope.get_text(" ", strip=True), "unknown", None)
            continue
        result[identifier]=(scope.get_text(' ',strip=True)[:300], scope_admission(scope),
                            scope_location(source_slug, scope)) if scope is not None else (None, 'unknown', None)
    return result


_catalog_details = OrderedDict()
_catalog_details_lock = Lock()


def catalog_snapshot_details(snapshot_id, source_slug, items, load_body):
    """Reuse only immutable presentation data and serialize cold HTML extraction."""
    key = snapshot_id, source_slug, items
    with _catalog_details_lock:
        if key not in _catalog_details:
            _catalog_details[key] = extract_scope_details(source_slug, load_body(), items)
            if len(_catalog_details) > 512:
                _catalog_details.popitem(last=False)
        _catalog_details.move_to_end(key)
        return _catalog_details[key]
