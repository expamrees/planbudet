from bs4 import BeautifulSoup
from app.ingestion.images import event_image


def node(html):return BeautifulSoup(html,'html.parser').select_one('article')


def test_original_image_preferred_to_lazy_placeholder():
    result=event_image(node('<article><img src="https://thb.tildacdn.com/-/empty/a.jpg" data-original="https://static.tildacdn.com/event.jpg"></article>'),'https://third.place/')
    assert result['image_url']=='https://static.tildacdn.com/event.jpg'


def test_largest_trusted_responsive_photo_preferred_to_thumbnail():
    html = '<article><img src="https://nevcbs.spb.ru/small.png" srcset="https://nevcbs.spb.ru/medium.png 400w, https://nevcbs.spb.ru/full.png 1200w, https://untrusted.example/wrong.png 2000w"></article>'
    assert event_image(node(html), 'https://nevcbs.spb.ru/')['image_url'] == 'https://nevcbs.spb.ru/full.png'


def test_image_is_taken_only_from_current_event():
    soup=BeautifulSoup('<article id="one">No photo</article><article id="two"><img src="https://static.tildacdn.com/other.jpg"></article>','html.parser')
    assert event_image(soup.select_one('#one'),'https://third.place/')=={}


def test_library_and_lensovet_official_image_hosts():
    for url in ['https://nevcbs.spb.ru/wp-content/uploads/event.png',
                'https://lensov.tmweb.ru/images/announcements/878.jpg?v27']:
        assert event_image(node(f'<article><img src="{url}"></article>'), url)['image_url'] == url


def test_lensovet_sibling_poster_is_not_shared_with_next_event():
    from app.ingestion.lensovet import LensovetAdapter
    html = '''<div class="js-feed-post-image" data-original="https://lensov.tmweb.ru/images/announcements/878.jpg"></div>
    <div class="t-feed__textwrapper"><div class="js-feed-post-title"><a href="/repertoire/one/">One</a></div>
    <div class="js-feed-post-date"><!--2026-11-21--><span>12:00</span></div></div>
    <div class="t-feed__textwrapper"><div class="js-feed-post-title"><a href="/repertoire/two/">Two</a></div>
    <div class="js-feed-post-date"><!--2026-11-21--><span>15:00</span></div></div>'''
    rows = LensovetAdapter().extract(html)
    assert rows[0].locators['image_url'].endswith('/878.jpg')
    assert not rows[1].locators.get('image_url')


def test_css_image_and_forbidden_urls():
    assert event_image(node('<article style="background-image: url(https://static.tildacdn.com/event.png)"></article>'),'https://third.place/')['image_url'].endswith('event.png')
    for url in ['http://static.tildacdn.com/a.jpg','https://evil.example/a.jpg','data:image/png;base64,abcd','https://static.tildacdn.com/logo.png']:
        assert event_image(node(f'<article><img src="{url}"></article>'),'https://third.place/')=={}
def test_bdt_repertory_photo_is_matched_to_the_link_and_conflicts_are_ignored():
    from app.ingestion.bdt_photos import repertory_photos

    html = """
    <div class="spektakl-block">
      <a href="/spektakli/kholopy/"><img src="/upload/kholopy.jpg"></a>
    </div>
    <div class="spektakl-block">
      <a href="/spektakli/ambiguous/"><img src="/upload/one.jpg"></a>
      <a href="/spektakli/ambiguous/"><img src="/upload/two.jpg"></a>
    </div>
    """
    assert repertory_photos(html) == {'/spektakli/kholopy': 'https://bdt.spb.ru/upload/kholopy.jpg'}
