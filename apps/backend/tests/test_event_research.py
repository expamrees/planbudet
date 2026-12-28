from app.event_research import event_description


def test_event_description_prefers_matching_structured_event():
    html = """
    <script type="application/ld+json">
    {"@graph":[
      {"@type":"Event","name":"Другое событие","description":"Чужая программа"},
      {"@type":"TheaterEvent","name":"Путешествие Муравьишки","description":"<p>Спектакль по сказке.</p>"}
    ]}
    </script>
    """
    assert event_description(html, "Путешествие Муравьишки") == "Спектакль по сказке."
    assert event_description(html, "Соседний спектакль") == ""


def test_event_description_rejects_generic_listing():
    html = "<main><h1>Репертуар</h1><p>Путешествие Муравьишки и другие спектакли сезона.</p></main>"
    assert event_description(html, "Путешествие Муравьишки") == ""


def test_public_card_needs_no_review_but_rejects_private_networks(monkeypatch):
    import pytest
    from app import event_research

    monkeypatch.setattr(event_research.socket, "getaddrinfo",
                        lambda *args, **kwargs: [(0, 0, 0, "", ("93.184.216.34", 443))])
    assert event_research.public_page_origin("https://theatre.example/play/new") == "https://theatre.example"

    monkeypatch.setattr(event_research.socket, "getaddrinfo",
                        lambda *args, **kwargs: [(0, 0, 0, "", ("127.0.0.1", 443))])
    with pytest.raises(event_research.StopCollection) as error:
        event_research.public_page_origin("https://theatre.example/play/new")
    assert error.value.code == "non_public_source"


def test_event_description_accepts_prose_near_exact_heading_without_main():
    html = """
    <body><nav><p>Общее описание всех выставок музея.</p></nav>
    <div><div><h1>Стекло и камень</h1></div>
    <div><p>На выставке показывают работы мастеров декоративного искусства.</p></div></div>
    <footer><p>Время работы музея и контакты всех отделений.</p></footer></body>
    """
    assert event_description(html, "Стекло и камень") == "На выставке показывают работы мастеров декоративного искусства."


def test_event_description_excludes_registration_boilerplate():
    html = """
    <main><h1>Французский разговорный клуб</h1>
    <p>Приглашаем обсудить любимые книги на французском.</p>
    <p>Нажимая кнопку, я даю согласие на обработку персональных данных.</p></main>
    """
    assert event_description(html, "Французский разговорный клуб") == (
        "Приглашаем обсудить любимые книги на французском."
    )


def test_long_event_description_keeps_the_detail_at_the_end():
    paragraphs = "<p>В программе разговор о городской культуре и её истории.</p>" * 45
    html = "<main><h1>Клуб</h1>" + paragraphs + "<p>В финале обсудим редкие открытки.</p></main>"
    description = event_description(html, "Клуб")
    assert len(description) > 1800
    assert description.endswith("В финале обсудим редкие открытки.")


def test_title_and_schedule_are_not_a_description():
    from app.editorial_excerpt import has_event_description
    assert not has_event_description(
        "Французский разговорный клуб 12 ноября 18:00 четверг Купить билет",
        "Французский разговорный клуб",
    )


def test_secondary_page_must_match_event_title_and_date():
    html = """
    <script type="application/ld+json">
    {"@type":"Event","name":"Французский клуб","startDate":"2026-11-12T18:00:00+03:00",
     "description":"Участники обсудят современную французскую литературу."}
    </script>
    """
    assert event_description(html, "Французский клуб", ["2026-11-12"])
    assert not event_description(html, "Французский клуб", ["2026-11-19"])
    assert not event_description(html, "Немецкий клуб", ["2026-11-12"])


def test_research_saves_schedule_only_event_without_expiration(monkeypatch):
    from unittest.mock import MagicMock
    from uuid import uuid4

    from pydantic import SecretStr
    from app import event_research

    original = "https://theatre.example/schedule/"
    detail = "https://theatre.example/play/198/"
    paragraph = "Зрители увидят историю рыцаря, который решает освободить город от власти Дракона."
    monkeypatch.setattr(event_research, "public_event_context",
                        lambda _: ({"title": "Дракон", "venue": "Театр", "dates": ["2026-11-13"],
                                    "excerpt": ""}, original))
    monkeypatch.setattr(event_research.settings, "kie_api_key", SecretStr("test-key"))
    connection = MagicMock()
    monkeypatch.setattr(event_research, "research_connection", lambda: connection)
    monkeypatch.setattr(event_research, "download_public_announcement", lambda _, url, title: (
        f"<main><h1>{title}</h1><p>{paragraph}</p></main>" if url == detail else "<h1>Расписание</h1>", "",
    ))
    monkeypatch.setattr(event_research, "kie_gpt_json", lambda *args, **kwargs: {"quotes": []})
    monkeypatch.setattr(event_research, "active_prompt", lambda key, default: default)
    search = MagicMock(return_value=[])
    monkeypatch.setattr(event_research, "find_sources", search)
    request = event_research.ResearchRequest(offer_id=uuid4(), starts_at="2026-11-13T19:00:00+03:00")

    result = event_research.prepare_research(request)
    assert result["status"] == "live"
    assert result["excerpt"] == ""
    search.assert_called_once()
    cache = connection.__enter__.return_value
    cache.set.assert_called_once()
    assert len(cache.set.call_args.args) == 2
    assert not cache.set.call_args.kwargs

    search.return_value = [detail]
    monkeypatch.setattr(event_research, "kie_gpt_json", lambda *args, **kwargs: '{"quotes": ["' + paragraph + '"]}')
    result = event_research.prepare_research(request)
    assert result["status"] == "expanded"
    assert result["source_url"] == detail


def test_description_reads_direct_text_in_div_and_excludes_schedule():
    html = """
    <main>
      <h1>Магазин</h1>
      <p>По мотивам пьесы Олжаса Жанайдарова. Спектакль в 1 действии без антракта.</p>
      <div class="info-spekrakle"><span>О спектакле</span>
        Карлыгаш приезжает в большой город, где хозяйка магазина диктует ей новые правила жизни.
        <br>Пьеса основана на событиях криминальной хроники.
      </div>
      <footer>Соседние события</footer>
    </main>
    """
    excerpt = event_description(html, "Магазин")
    assert "Карлыгаш" in excerpt and "криминальной хроники" in excerpt
    assert "антракта" not in excerpt and "Соседние события" not in excerpt


def test_stage_credit_and_running_format_are_not_program():
    from app.editorial_excerpt import program_excerpt

    assert program_excerpt("По мотивам пьесы Олжаса Жанайдарова. Спектакль в 1 действии без антракта.") == ""
    assert program_excerpt("В одном действии без антракта. Карлыгаш приезжает в столицу.") == "Карлыгаш приезжает в столицу."


def test_tilda_description_is_scoped_to_matching_event_block():
    html = """
    <div class="t017"><h1 class="t017__title">Мать и сын</h1>
      <div class="t017__descr">Вечер посвящён отношениям Анны Ахматовой и Льва Гумилёва.</div>
    </div>
    <div class="t017"><h2 class="t017__title">Другая лекция</h2>
      <div class="t017__descr">Эта лекция посвящена истории музея.</div>
    </div>
    """
    assert event_description(html, "Мать и сын") == "Вечер посвящён отношениям Анны Ахматовой и Льва Гумилёва."


def test_program_excerpt_discards_ticket_row():
    from app.editorial_excerpt import program_excerpt

    assert not program_excerpt("Премьера четверг | 19:00 12 ноября 2026 Орестея Весёлая трагедия Купить билет")


def test_bdt_reads_review_with_plot_and_leaves_cast_outside():
    html = """
    <main><h1>Дама с собачкой</h1>
    <p>А. П. Чехов. Драма с антрактом.</p>
    <div class="spektakl-text"><p>Курортная встреча заставляет Гурова иначе посмотреть на свою московскую жизнь.</p></div>
    <div><p>Режиссёр — Анатолий Праудин.</p></div></main>
    """
    excerpt = event_description(html, "Дама с собачкой", source_slug="bdt")
    assert "московскую жизнь" in excerpt
    assert "Праудин" not in excerpt


def test_rendered_browser_finds_exact_event_link_and_opens_details():
    import shutil

    import pytest
    from app.announcement_browser import view_announcement

    if not shutil.which("chromium"):
        pytest.skip("Chromium is installed in the backend image")
    url = "https://theatre.example/afisha"
    listing = '<main><h1>Афиша</h1><a href="/other">Другое событие</a><a href="/event">Орестея</a></main>'
    view = view_announcement(url, listing, "Орестея")
    assert view.detail_links == ("https://theatre.example/event",)
    detail = """<main><h1>Орестея</h1><details><summary>О спектакле</summary>
      <p>После катастрофы на Земле остаётся одна семья.</p></details></main>"""
    view = view_announcement("https://theatre.example/event", detail, "Орестея")
    assert "остаётся одна семья" in view.visible_description
    assert "<details open" in view.html


def test_reads_description_below_heading_with_age_badge():
    html = """
    <main>
      <h1>ПРОДАВЕЦ ДОЖДЯ <span>16+</span></h1>
      <p>Автор — Ричард Нэш.</p>
      <div style="margin-top:1500px">
        <h3>Описание</h3>
        <div>Семья Карри живёт на ферме и пытается пережить затянувшуюся засуху.</div>
      </div>
    </main>
    """
    assert event_description(html, "ПРОДАВЕЦ ДОЖДЯ") == (
        "Семья Карри живёт на ферме и пытается пережить затянувшуюся засуху."
    )
    assert not event_description(html, "ПРОДАВЕЦ ДОЖДЯ 2")


def test_full_announcement_keeps_production_and_excludes_other_plays():
    from app.event_research import announcement_sections

    html = """
    <main><h1>Старый дом</h1>
      <h2>Описание</h2><p>Олег и Саша впервые решают, как им строить свою жизнь.</p>
      <h2>Творческая группа</h2><p>Режиссёр — Татьяна Казакова.</p>
      <h2>Действующие лица</h2><p>Александр Матвеев — Олег.</p>
      <section><h2>Другие спектакли</h2><p>Холопы: другая постановка.</p></section>
    </main>
    """
    sections = announcement_sections(html, "Старый дом", "")
    assert "Александр Матвеев" in sections["cast"][0]
    assert "Татьяна Казакова" in sections["credits"][0]
    assert "Холопы" not in sections["page_text"]
    assert "Холопы" not in event_description(html, "Старый дом")
    assert not announcement_sections(html, "Холопы", "")

def test_captured_description_reads_div_text_after_matching_title():
    from app.event_research import captured_page_text, opening_description

    story = (
        "В центре спектакля история четырёх молодых поэтов. "
        "В 1912 году Маяковский и его друзья бросают вызов привычной литературе "
        "и превращают публичные выступления в театральные провокации."
    )
    html = f"<main><h1>Пощёчина общественному вкусу (16+)</h1><div>{story}</div><form>Анкета</form></main>"
    captured = captured_page_text(html)
    assert "Анкета" not in captured
    assert opening_description(html, "Пощёчина общественному вкусу", captured) == story
    assert opening_description(html, "Другое событие", captured) == ""
