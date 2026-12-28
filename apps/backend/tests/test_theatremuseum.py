from pathlib import Path
from bs4 import BeautifulSoup
import pytest
from app.ingestion.adapters import ADAPTERS,LayoutChanged
from app.normalization.engine import scope_for

HTML=Path(__file__).with_name('fixtures').joinpath('theatremuseum-cards.html').read_text(encoding='utf-8')


def test_saved_official_cards_preserve_individual_identity_dates_and_images():
    items=ADAPTERS['theatremuseum'].extract(HTML)
    assert len(items)==10
    assert len({i.source_key for i in items})==10
    soup=BeautifulSoup(HTML,'html.parser')
    for item in items:
        assert scope_for(soup,item,'theatremuseum') is not None
        for field,value in [('title',item.title_text),('schedule',item.schedule_text)]:
            matches=soup.select(item.locators[field])
            assert len(matches)==1 and matches[0].get_text(' ',strip=True)==value
        assert item.locators['image_url'].startswith('https://theatremuseum.ru/')


@pytest.mark.parametrize('html',['<html></html>',HTML+HTML,HTML.replace('event_period','changed')])
def test_changed_or_ambiguous_markup_fails_closed(html):
    with pytest.raises(LayoutChanged):ADAPTERS['theatremuseum'].extract(html)
