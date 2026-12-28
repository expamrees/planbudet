import json
from datetime import datetime
from types import SimpleNamespace

from app.ingestion.gastronomy_adapters import CHEFS_SLOTS, GASTRONOMY_ADAPTERS
from app.ingestion.gelmino import GelminoAdapter
from app.normalization.engine import normalize


def test_palkin_uses_monthly_day_headers_and_local_price():
    adapter = GASTRONOMY_ADAPTERS["palkin"]
    html = """<html><body><div class="t-feed__post-popup__content-wrapper">
      <h1 itemprop="headline">Афиша на ноябрь</h1>
      <div itemprop="articleBody"><div class="t-redactor__text">
        19 ноября<br>• 12:30 — Экскурсия по ресторану<br>• 19:00 — Киноужин<br>Стоимость: 7 000 ₽
        <br>2 декабря<br>20:00 — Другая программа
      </div></div></div></body></html>"""
    tour, dinner = adapter.extract(html)
    assert tour.schedule_text == "19 ноября 12:30"
    assert dinner.schedule_text == "19 ноября 19:00"
    now = datetime.fromisoformat("2026-11-11T12:00:00+03:00")
    snapshot = SimpleNamespace(body=html, final_url=adapter.url)
    assert normalize(tour, snapshot, adapter.slug, now, now)[0].sessions[0].price.kind == "unknown"
    assert normalize(dinner, snapshot, adapter.slug, now, now)[0].sessions[0].price.minimum == 7000


def test_aiki_reads_visible_times_only_when_date_matches():
    adapter = GASTRONOMY_ADAPTERS["aiki"]
    html = """<html><body><ol class="agenda-modal__list">
      <li><time datetime="2026-11-21">21 ноября<br>21:00—23:00</time><h3>Ночь в неоне</h3></li>
      <li><time datetime="2026-11-22">21 ноября<br>20:00—22:00</time><h3>Другой концерт</h3></li>
      <li><time datetime="2026-08-28">28 августа — 20 ноября</time><h3>Список важных дел</h3><p>Выставка</p></li>
    </ol></body></html>"""
    concert, exhibition = adapter.extract(html)
    now = datetime.fromisoformat("2026-11-11T12:00:00+03:00")
    snapshot = SimpleNamespace(body=html, final_url=adapter.url)
    proposal, _, _ = normalize(concert, snapshot, adapter.slug, now, now)
    assert proposal.sessions[0].starts_at.isoformat() == "2026-11-21T21:00:00+03:00"
    assert proposal.sessions[0].ends_at.isoformat() == "2026-11-21T23:00:00+03:00"
    proposal, _, _ = normalize(exhibition, snapshot, adapter.slug, now, now)
    assert exhibition.locators["category_hint"] == "exhibition"
    assert proposal.sessions[0].starts_at is None
    assert proposal.sessions[0].ends_on.isoformat() == "2026-11-20"


def test_grouped_afisha_uses_only_its_own_day_header_and_validates_weekday():
    slug = "dacha-shalyapina"
    adapter = GASTRONOMY_ADAPTERS[slug]
    def day(printed_date, weekday, starts):
        return f"""<section class="dacha-afisha__day"><header><div>
          <div class="elementor-col-50"><div class="date-plate-text"><p>{printed_date}</p></div></div>
          <div class="elementor-col-50"><div class="date-plate-text"><p>{weekday}</p></div></div>
        </div></header><div class="dacha-afisha__events"><article class="dacha-afisha__event">
          <div class="event-time"><p>{starts}</p></div>
          <div class="event-description"><h4><a href="/spektakl_dom/">Спектакль Дом</a></h4><p>Билеты от 1400₽</p></div>
          <a class="more-info-button" href="/spektakl_dom/">Подробнее</a>
        </article></div></section>"""
    html = "<html><body>" + day("13 Ноября", "Пятница", "19:30") + day("19 Ноября", "Четверг", "20:00") + day("03 Января", "Воскресенье", "19:30") + "</body></html>"
    items = adapter.extract(html)
    assert len(items) == 2
    now = datetime.fromisoformat("2026-11-11T12:00:00+03:00")
    snapshot = SimpleNamespace(body=html, final_url=adapter.url)
    for item, expected in zip(items, ("2026-11-13T19:30:00+03:00", "2026-11-19T20:00:00+03:00"), strict=True):
        proposal, issues, _ = normalize(item, snapshot, slug, now, now)
        assert proposal.sessions[0].starts_at.isoformat() == expected
        assert proposal.sessions[0].price.kind == "paid"
        assert not any(issue.code == "core_evidence_mismatch" for issue in issues)


def test_restaurant_calendars_keep_visible_dates_and_skip_undated_brunch():
    metropole = GASTRONOMY_ADAPTERS["metropole-events"]
    html = """<ul>
      <li class="t688__col"><div class="t-card__title"><a class="t-card__link" href="/performance">Киноужин</a></div>
        <div class="t-card__uptitle">25 ноября 20:00</div></li>
      <li class="t688__col"><div class="t-card__title"><a class="t-card__link" href="/brunch">Бранч</a></div>
        <div class="t-card__uptitle">Каждое воскресенье</div></li>
    </ul>"""
    item, = metropole.extract(html)
    assert item.schedule_text == "25 ноября 20:00"

    jurgens = GASTRONOMY_ADAPTERS["jurgens"]
    item, = jurgens.extract("""<div class="element-text text-style-title">
      <time>Дуэт Полины Кукариной</time><time>14 ноября</time><time>20:00 - 21:45</time>
    </div>""")
    assert item.schedule_text == "14 ноября 20:00 - 21:45"

    katyusha = GASTRONOMY_ADAPTERS["katyusha"]
    item, = katyusha.extract("""<div class="slider__item"><div class="slider__title">
      <a href="/spb/event/152612">Вечернее шоу</a><div class="slider__subtitle">14 November 2026 в 20:00</div>
    </div></div>""")
    assert item.schedule_text == "14.11.2026 20:00"


def test_tea_studio_uses_visible_date_instead_of_stale_datetime():
    slug = "tea-studio"
    adapter = GASTRONOMY_ADAPTERS[slug]
    html = """<html><body><main><h1>Ноябрь 2026</h1><div class="row">
      <p><time itemprop="startDate" datetime="2026-11-15T18:00">14 ноября, СБ<br>18:00</time> Иван Кашицин</p>
      <p class="f__h2">Чайный каппинг. Шайхуны</p>
      <a href="https://n1257634.yclients.ru/company/1149802/activity/info/56055089">Забронировать</a>
    </div></main></body></html>"""
    item, = adapter.extract(html)
    now = datetime.fromisoformat("2026-11-11T12:00:00+03:00")
    proposal, issues, _ = normalize(item, SimpleNamespace(body=html, final_url=adapter.url), slug, now, now)
    assert proposal.sessions[0].starts_at.isoformat() == "2026-11-14T18:00:00+03:00"
    assert not any(issue.code == "core_evidence_mismatch" for issue in issues)


def test_chocolate_festival_keeps_both_official_dates():
    slug = "brusnitsyn-chocolate"
    adapter = GASTRONOMY_ADAPTERS[slug]
    html = """<html><body><div id="allrecords">
      <div class="t270__title">ПРАЗДНИК ШОКОЛАДА</div>
      <div class="t497__name">28 – 29 ноября<br>12:00–21:00</div>
      <a href="https://chocodays.com/">Билеты</a>
    </div></body></html>"""
    item, = adapter.extract(html)
    now = datetime.fromisoformat("2026-11-11T12:00:00+03:00")
    proposal, issues, _ = normalize(item, SimpleNamespace(body=html, final_url=adapter.url), slug, now, now)
    session, = proposal.sessions
    assert session.starts_on.isoformat() == "2026-11-28"
    assert session.ends_on.isoformat() == "2026-11-29"
    assert not any(issue.code == "core_evidence_mismatch" for issue in issues)


def test_holiday_landing_preserves_event_year_and_leaves_unknown_time_empty():
    now = datetime.fromisoformat("2026-11-10T12:00:00+03:00")
    for slug, html, date_text, time in [
        ("bali-new-year", '<main id="main"><h1 id="hero-title">Новогодняя ночь 2027</h1>'
         '<span class="kicker">31 декабря 2026 · 22:00–04:00</span></main>', "31 декабря 2026 22:00", 22),
        ("bayazet", '<main class="container-list"><div class="element-347818027"><h1>Новогодняя ночь 2026–2027</h1></div>'
         '<p class="bm-over">31 декабря · Новогодняя ночь 2026 – 2027</p></main>', "31 декабря 2026", None),
    ]:
        adapter = GASTRONOMY_ADAPTERS[slug]
        item, = adapter.extract(html)
        assert item.schedule_text == date_text
        assert item.locators["category_hint"] == "gastronomy"
        snapshot = SimpleNamespace(body=html, final_url=adapter.url)
        proposal, issues, _ = normalize(item, snapshot, slug, now, now)
        assert proposal.sessions[0].starts_on.isoformat() == "2026-12-31"
        starts_at = proposal.sessions[0].starts_at
        assert (starts_at.hour if starts_at else None) == time
        assert not any(issue.code == "core_evidence_mismatch" for issue in issues)


def test_wine_dine_imports_open_tastings_without_concerts_or_sold_out_cards():
    card = """<div class="afp-card" data-active="true" data-type="tasting">
      <a class="afp-card__link" href="https://wineanddine.group/classicvine"></a>
      <h3 class="afp-card__name">Классический профиль вина</h3>
      <p class="afp-card__date">14 ноября 2026 17:00</p>
      <a class="afp-card__buy" href="https://wineanddine.group/classicvine">Купить</a>
      <span class="afp-card__price">5 000 ₽</span>
    </div>"""
    html = ('<section class="afp-block">' + card + card.replace('5 000 ₽', 'Солд аут') +
            '</section><section class="afp-block afp-block--music">' + card + '</section>')
    item, = GASTRONOMY_ADAPTERS["wine-dine"].extract(html)
    assert item.schedule_text == "14 ноября 2026 17:00"
    assert item.locators["category_hint"] == "gastronomy"


def test_historical_dinner_checks_exact_session_and_price():
    adapter = GASTRONOMY_ADAPTERS["istorii-za-stolom"]
    html = """<html><body>
    <div class="t776__col" data-product-lid="1">
      <div class="js-product-name">Исторический ужин</div>
      <div class="t776__descr">12 ноября в 19.00 Ресторан</div>
      <div class="t776__price">6 490 р.</div>
    </div>
    <div class="t776__col" data-product-lid="2">
      <div class="js-product-name">Винная дегустация</div>
      <div class="t776__descr">15 ноября в 19.00 Ресторан</div>
    </div>
    </body></html>"""
    item, = adapter.extract(html)
    now = datetime.fromisoformat("2026-11-10T12:00:00+03:00")
    snapshot = SimpleNamespace(body=html, final_url=adapter.url)
    proposal, issues, _ = normalize(item, snapshot, adapter.slug, now, now)
    assert proposal.sessions[0].starts_at.isoformat() == "2026-11-12T19:00:00+03:00"
    assert proposal.sessions[0].price.kind == "paid"
    assert {issue.code for issue in issues} == {"missing_city", "missing_address"}

    snapshot.body = html.replace("19.00", "18.00", 1)
    _, issues, _ = normalize(item, snapshot, adapter.slug, now, now)
    assert "core_evidence_mismatch" in {issue.code for issue in issues}


def test_culinaryon_skips_disagreement_between_list_and_event_link():
    adapter = GASTRONOMY_ADAPTERS["culinaryon"]
    card = """<a class="classes-list-item" href="/calendar/{date}test/">
      <div class="classes-list-item-info-title">Кулинарный мастер-класс</div>
      <div class="classes-list-item-info-head">14 ноября суббота 18:00 Seno</div>
    </a>"""
    good = card.format(date="2026-11-14")
    conflicting = card.format(date="2026-11-12")
    item, = adapter.extract("<html><body>" + good + conflicting + "</body></html>")
    assert item.schedule_text == "14 ноября 2026 18:00"


def test_culinaryon_accepts_only_confirmed_reschedule_for_old_link():
    adapter = GASTRONOMY_ADAPTERS["culinaryon"]
    card = """<a class="classes-list-item" href="/calendar/2026-10-29ispanskaia-fiesta-paelia-osminog-i-krema-katalana/">
      <div class="classes-list-item-info-title">Испанская фиеста</div>
      <div class="classes-list-item-info-head">{schedule} Студия на Петроградской</div>
    </a>"""
    verified = card.format(schedule="15 ноября воскресенье 18:00")
    changed = card.format(schedule="15 ноября воскресенье 19:00")
    item, = adapter.extract("<html><body>" + verified + changed + "</body></html>")
    assert item.schedule_text == "15 ноября 2026 18:00"


def test_cookforia_filters_out_non_food_listings():
    adapter = GASTRONOMY_ADAPTERS["cookforia"]
    card = """<article class="events-board__item item-events-card">
      <a class="item-programs__title" href="/events/{slug}/">{title}</a>
      <div class="item-programs__benefit"><span>28 ноября в 13:00</span></div>
      <div class="item-programs__price">5 300 ₽ / 1 билет</div>
    </article>"""
    cooking = card.format(slug="cooking", title="Кулинарный мастер-класс")
    theatre = card.format(slug="theatre", title="Кукольный спектакль")
    item, = adapter.extract("<html><body>" + cooking + theatre + "</body></html>")
    assert item.detail_url == "https://cookforia.ru/events/cooking/"
    assert item.schedule_text == "28 ноября 13:00"


def test_noisy_river_uses_concert_time_and_checks_displayed_date():
    adapter = GASTRONOMY_ADAPTERS["noisy-river"]
    html = """<html><body><ul class="nr-n-home-calendar-list">
      <li data-nr-event-id="1">
        <time datetime="2026-11-12" aria-label="12 ноября 2026">12.11</time>
        <a class="nr-n-home-calendar-artist" href="https://noisyriver.ru/afisha/jazz/">Джаз</a>
        <span class="nr-n-home-calendar-time">20:15</span>
        <a data-nr-booking-time="19:30">Забронировать стол</a>
      </li></ul></body></html>"""
    item, = adapter.extract(html)
    assert item.schedule_text == "12.11.2026 20:15"
    now = datetime.fromisoformat("2026-11-10T12:00:00+03:00")
    snapshot = SimpleNamespace(body=html.replace(">12.11<", ">13.11<"), final_url=adapter.url)
    _, issues, _ = normalize(item, snapshot, adapter.slug, now, now)
    assert "core_evidence_mismatch" in {issue.code for issue in issues}


def test_borsch_store_index_only_uses_official_https_product_paths():
    adapter = GASTRONOMY_ADAPTERS["borsch"]
    xml = """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://borsch-studio.ru/snail-ravioli</loc></url>
      <url><loc>http://borsch-studio.ru/steak</loc></url>
      <url><loc>https://example.org/event</loc></url>
      <url><loc>https://borsch-studio.ru/snail-ravioli</loc></url>
    </urlset>"""
    assert adapter.extra_urls(xml) == ["https://borsch-studio.ru/snail-ravioli"]
    html = """<html><body><div class="t760">
      <h1 class="t760__title js-product-name">Равиоли</h1>
      <span class="js-product-sku">13 ноября, 19:00</span>
      <a class="t760__btn">Записаться</a>
    </div></body></html>"""
    item, = adapter.extract_page(html, adapter.extra_urls(xml)[0])
    assert item.schedule_text == "13 ноября 19:00"
    assert item.detail_url == "https://borsch-studio.ru/snail-ravioli"
    assert adapter.extract_page(html.replace("Записаться", "Купить билет"), item.detail_url) == [item]


def test_gelmino_verifies_public_session_and_excludes_sold_out():
    adapter = GelminoAdapter()
    first = {"id": "example01", "title": "Пряники", "masterClassSlug": "gingerbread",
             "date": "2026-11-12", "time": "18:00", "capacity": 10, "bookedSeats": 3,
             "priceMinor": 190000}
    rows = [first, {**first, "id": "example02", "bookedSeats": 10}]

    def page(sessions):
        data = json.dumps({"sessions": sessions})
        push = json.dumps([1, "1:" + data])
        return f'<a href="/master-klassy/gingerbread">Пряники</a><script>self.__next_f.push({push})</script>'

    now = datetime.fromisoformat("2026-11-10T12:00:00+03:00")
    item, = adapter.extract(page(rows), now=now)
    snapshot = SimpleNamespace(body=page(rows), final_url=adapter.url)
    proposal, issues, facts = normalize(item, snapshot, "jelmino", now, now)
    assert proposal.sessions[0].price.minimum == 1900
    assert proposal.sessions[0].starts_at.isoformat() == "2026-11-12T18:00:00+03:00"
    assert any(fact.locator.endswith(".priceMinor") for fact in facts)
    assert {issue.code for issue in issues} == {"missing_city", "missing_address"}

    snapshot.body = page([{**first, "time": "20:00"}])
    _, issues, _ = normalize(item, snapshot, "jelmino", now, now)
    assert [issue.code for issue in issues] == ["core_evidence_mismatch"]


def test_chefs_pairs_each_date_with_its_own_title_and_available_seats():
    def column(index, title, day, clock, seats, slug):
        fields = CHEFS_SLOTS[index]
        markup = "".join(f'<div field="tn_text_{field}">{value}</div>' for field, value in
                         zip(fields, [title, day, clock, seats, "6 000 ₽"]))
        return markup + (
            f'<div data-elem-id="{fields[5]}"><a href="/{slug}">Подробности</a></div>'
            f'<div data-elem-id="{fields[6]}"><a href="#popup:{slug}">Купить билет</a></div>'
        )

    adapter = GASTRONOMY_ADAPTERS["chefs-eatertainment"]
    left = column("left", "Завтрак", "14 ноября, суббота", "12:00", "3", "breakfast")
    right = column("right", "Ужин", "17 ноября, вторник", "19:00", "0", "dinner")
    html = f'<html><body><div class="t396__artboard">{left}{right}</div></body></html>'
    item, = adapter.extract(html)
    assert item.title_text == "Завтрак"
    assert item.schedule_text == "14 ноября 12:00"
    assert item.detail_url.endswith("/breakfast")
