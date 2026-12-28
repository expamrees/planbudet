from datetime import datetime,timezone,date
from pathlib import Path
from types import SimpleNamespace
from bs4 import BeautifulSoup
import pytest
from app.ingestion.adapters import ADAPTERS,LayoutChanged
from app.normalization.engine import normalize,scope_for
from app.offers import ensure_current


def body(slug):return Path(__file__).with_name('fixtures').joinpath(slug+'-cards.html').read_text(encoding='utf-8')


@pytest.mark.parametrize('slug,count',[('rosphoto',15),('rusmuseum',6),('erarta',25)])
def test_official_card_identity_provenance_and_images(slug,count):
    html=body(slug);soup=BeautifulSoup(html,'html.parser');items=ADAPTERS[slug].extract(html)
    assert len(items)==count and len({i.source_key for i in items})==count
    for item in items:
        assert scope_for(soup,item,slug) is not None
        assert item.locators['image_url'].startswith('https://')
        for field,value in [('title',item.title_text),('schedule',item.schedule_text)]:
            nodes=soup.select(item.locators[field])
            assert len(nodes)==1 and nodes[0].get_text(' ',strip=True)==value


@pytest.mark.parametrize('slug',['rosphoto','rusmuseum','erarta'])
def test_changed_layout_is_not_an_empty_calendar(slug):
    with pytest.raises(LayoutChanged):ADAPTERS[slug].extract('<html></html>')


def test_russian_museum_does_not_publish_regional_or_archived_exhibitions():
    items=ADAPTERS['rusmuseum'].extract(body('rusmuseum'))
    assert len(items)==6
    assert all('/current/' in i.detail_url for i in items)
    assert not any('Печоры' in i.title_text or 'Нестеров' in i.title_text for i in items)


def test_rosphoto_end_date_never_becomes_an_invented_start_date():
    html=body('rosphoto');item=next(i for i in ADAPTERS['rosphoto'].extract(html) if i.title_text=='Туманные картины Трансвааля')
    now=datetime(2026,11,4,9,tzinfo=timezone.utc)
    proposal,issues,_=normalize(item,SimpleNamespace(body=html,final_url=ADAPTERS['rosphoto'].url),'rosphoto',now,now)
    assert proposal.sessions[0].starts_on is None
    assert proposal.sessions[0].ends_on==date(2026,12,5)
    assert any(i.code=='missing_start_date' for i in issues)
    with pytest.raises(ValueError,match='event_in_past'):
        ensure_current(proposal,datetime(2026,12,6,9,tzinfo=timezone.utc),datetime(2026,12,6,9,tzinfo=timezone.utc))
