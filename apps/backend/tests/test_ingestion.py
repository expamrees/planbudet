from pathlib import Path
import httpx
import pytest
from app.ingestion.adapters import ADAPTERS, LayoutChanged
from app.ingestion.collector import SafeFetcher, StopCollection, retry_after_seconds
from app.ingestion.robots import evaluate_robots

FIXTURES=Path(__file__).with_name('fixtures')


@pytest.mark.parametrize('body,url,allowed',[
    ('User-agent: *\nDisallow: /private','https://example.org/private/item',False),
    ('User-agent: *\nDisallow: /\nAllow: /afisha$','https://example.org/afisha',True),
    ('User-agent: *\nDisallow: /tilda/*','https://example.org/tilda/form1',False),
    ('User-agent: *\nDisallow: /\nUser-agent: PetersburgCultureBot\nAllow: /afisha','https://example.org/afisha',True),
    ('User-agent: *\nDisallow: /afisha\nDisallow:','https://example.org/afisha',False),
    ('User-agent: *\nCrawl-delay: broken','https://example.org/',False),
])
def test_robots(body,url,allowed):
    assert evaluate_robots(body,url).allowed is allowed


def test_robots_crawl_delay_is_not_reduced():
    result=evaluate_robots('User-agent: *\nCrawl-delay: 23\nRequest-rate: 1/60','https://example.org/')
    assert result.delay==60


class FakeLock:
    def acquire(self):return True
    def release(self):pass


class FakeRedis:
    def __init__(self):self.values={}
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def ttl(self,key):return -2
    def set(self,key,value,ex):self.values[key]=(value,ex)
    def lock(self,*args,**kwargs):return FakeLock()


@pytest.mark.parametrize('status,body,headers,code',[
    (403,'denied',{},'http_access_denied'),
    (302,'',{'location':'https://other.example/'},'redirect_requires_review'),
    (429,'',{'retry-after':'7200'},'http_429'),
    (200,'<title>Captcha</title>',{'content-type':'text/html'},'captcha'),
    (200,'not html',{'content-type':'application/json'},'unexpected_content_type'),
])
def test_fetcher_stops_on_restrictions(status,body,headers,code):
    redis=FakeRedis()
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(status,text=body,headers=headers))) as client:
        with pytest.raises(StopCollection) as error:
            SafeFetcher(client,redis,'https://example.org').get('https://example.org/afisha',limit=1024,html=True)
    assert error.value.code==code
    if status==429:assert error.value.retry_after==7200


def test_fetcher_limits_body_and_rejects_external_origin():
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,text='a'*1025,headers={'content-type':'text/html'}))) as client:
        fetcher=SafeFetcher(client,FakeRedis(),'https://example.org')
        with pytest.raises(StopCollection) as error:fetcher.get('https://example.org/',limit=1024,html=True)
        assert error.value.code=='response_too_large'
        with pytest.raises(StopCollection) as error:fetcher.get('https://other.example/',limit=1024,html=True)
        assert error.value.code=='outside_origin'


@pytest.mark.parametrize('slug,count',[('levashovsky',2),('third-place',2)])
def test_real_markup_fixtures_keep_verbatim_schedule(slug,count):
    html=(FIXTURES/f'{slug}.html').read_text(encoding='utf-8')
    items=ADAPTERS[slug].extract(html)
    assert len(items)==count
    assert all(item.schedule_text and 'starts_at' not in item.model_dump() for item in items)
    if slug=='third-place':
        assert items[0].schedule_text=='13 ноября — 31 января 2027'
        assert all('Foundation' not in item.title_text and 'BAR' not in item.title_text for item in items)
    else:assert items[0].schedule_text=='14 ноября, 12:00'


@pytest.mark.parametrize('slug',list(ADAPTERS))
def test_layout_changes_never_mean_empty_calendar(slug):
    with pytest.raises(LayoutChanged):ADAPTERS[slug].extract('<html><h1>changed</h1></html>')


def test_different_popup_keys_are_not_merged():
    html=(FIXTURES/'levashovsky.html').read_text(encoding='utf-8')
    items=ADAPTERS['levashovsky'].extract(html)
    assert len({item.source_key for item in items})==2
    with pytest.raises(LayoutChanged):ADAPTERS['levashovsky'].extract(html+html)


def test_retry_after_invalid_is_conservative():
    assert retry_after_seconds(None)==3600
    assert retry_after_seconds('-10')==60


def test_cooldown_stops_before_network():
    redis=FakeRedis()
    redis.ttl=lambda key:3600
    with httpx.Client(transport=httpx.MockTransport(lambda r:pytest.fail('Cooldown accessed network'))) as client:
        with pytest.raises(StopCollection) as error:
            SafeFetcher(client,redis,'https://example.org').get('https://example.org/',limit=1024,html=True)
        assert error.value.status=='deferred' and error.value.retry_after>=3600


def test_login_sdk_on_reviewed_public_listing_is_not_access_challenge():
    body=(FIXTURES/'tboil-cards.html').read_text(encoding='utf-8')
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,text=body,headers={'content-type':'text/html'}))) as client:
        fetched,_,_=SafeFetcher(client,FakeRedis(),'https://tboil.spb.ru').get(ADAPTERS['tboil'].url,limit=2097152,html=True,public_cards_selector=ADAPTERS['tboil'].public_cards_selector)
        assert len(ADAPTERS['tboil'].extract(fetched))==16


@pytest.mark.parametrize('challenge',['<title>Captcha</title>','<div class="g-recaptcha" data-sitekey="x"></div>','<script src="/cf-chl-test"></script>'])
def test_public_card_does_not_override_real_challenge(challenge):
    body='<div class="event_cart"><div class="calendar">date</div></div>'+challenge
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,text=body,headers={'content-type':'text/html'}))) as client:
        with pytest.raises(StopCollection):
            SafeFetcher(client,FakeRedis(),'https://example.org').get('https://example.org/',limit=4096,html=True,public_cards_selector='.event_cart .calendar')


@pytest.mark.parametrize('header',['text/html; charset=windows-1251','text/html'])
def test_explicit_legacy_cyrillic_encoding_preserves_source_text(header):
    body='<meta charset="windows-1251"><p>Лекция в библиотеке</p>'
    raw=body.encode('cp1251')
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,content=raw,headers={'content-type':header}))) as client:
        fetched,_,metadata=SafeFetcher(client,FakeRedis(),'https://example.org').get('https://example.org/',limit=4096,html=True)
    assert fetched==body
    assert metadata['source_encoding']=='windows-1251'


@pytest.mark.parametrize('body,opt_in,allowed', [
    ('User-agent: *\nDisallow: /private', True, True),
    ('User-agent: *\nDisallow: /private', False, False),
    ('<html><title>Access check</title></html>', True, False),
])
def test_mislabeled_robots_accepts_only_verified_plain_directives(body, opt_in, allowed):
    url = 'https://example.org/robots.txt'
    transport = httpx.MockTransport(lambda request: httpx.Response(
        200, text=body, headers={'content-type': 'text/html; charset=utf-8'}))
    with httpx.Client(transport=transport) as client:
        fetcher = SafeFetcher(client, FakeRedis(), 'https://example.org')
        if allowed:
            text, _, _ = fetcher.get(url, limit=4096, html=False, allow_mislabeled_robots=opt_in)
            assert not evaluate_robots(text, 'https://example.org/private').allowed
        else:
            with pytest.raises(StopCollection, match='unexpected_content_type'):
                fetcher.get(url, limit=4096, html=False, allow_mislabeled_robots=opt_in)
