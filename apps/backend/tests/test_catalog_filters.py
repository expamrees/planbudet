from datetime import date,datetime,timezone
import pytest
from app.catalog_filters import categorize,date_window,is_gastronomy,matches_window
from app.normalization.contracts import PartialSession


@pytest.mark.parametrize('title,expected',[
    ('Мастер-класс для детей «Театральная афиша»',{'children','workshop'}),
    ('Квиз «Хорроры»',{'quiz'}),('Лекция-обсуждение спектакля',{'lecture'}),
    ('КИНО НА ВОКЗАЛЕ',{'cinema'}),('Шахматные турниры',{'sport'}),
    ('ПОЁМ ХОРОМ В VOKZAL 1853!',{'music'}),('Новая программа',set()),
    ('Спектакль «Три апельсина»',{'theatre'}),
])
def test_formats_use_explicit_event_signals(title,expected):
    assert set(categorize(title))==expected


def test_audience_and_format_are_independent():
    assert set(categorize('Мастер-класс','Для детей и родителей'))=={'children','workshop'}


def test_gastronomy_is_independent_of_format_and_audience():
    title = 'Бенто-торт из мороженого'
    assert categorize(title, hint='workshop', gastronomy=is_gastronomy(title, '', 'jelmino')) == ['workshop', 'gastronomy']
    assert categorize('Кулинарный мастер-класс для детей') == ['children', 'workshop', 'gastronomy']
    assert categorize('Гастроужин с живой музыкой') == ['gastronomy']
    assert categorize('Дегустация вина') == ['gastronomy']
    assert categorize('Тематический вечер', 'В программе дегустация сыра') == ['gastronomy']
    assert categorize('Концерт', 'Во время концерта работает бар') == ['music']
    assert not is_gastronomy('Струнный квартет', '', 'noisy-river')


def test_day_is_moscow_even_when_utc_is_previous_day():
    now=datetime(2026,11,4,21,30,tzinfo=timezone.utc)
    assert date_window('today',None,now)==(date(2026,11,5),date(2026,11,5))
    assert date_window('tomorrow',None,now)==(date(2026,11,6),date(2026,11,6))


@pytest.mark.parametrize('day,saturday',[(4,7),(6,7),(7,7),(8,7),(9,14)])
def test_weekend_includes_current_saturday_and_sunday(day,saturday):
    assert date_window('weekend',None,datetime(2026,11,day,9,tzinfo=timezone.utc))==(date(2026,11,saturday),date(2026,11,saturday+1))


def test_date_is_required_and_not_guessed():
    with pytest.raises(ValueError):date_window('date',None,datetime.now(timezone.utc))
    chosen=date(2027,1,1)
    assert date_window('date',chosen,datetime.now(timezone.utc))==(chosen,chosen)


def test_ranges_overlap_and_unknown_dates_never_match_calendar_filters():
    def session(**kw):return PartialSession(source_session_key='TEST ONLY',original_schedule='TEST ONLY',**kw)
    window=(date(2026,11,7),date(2026,11,8))
    assert matches_window([session(starts_on=date(2026,11,1),ends_on=date(2026,11,30))],window)
    assert not matches_window([session(starts_on=date(2026,11,9))],window)
    assert not matches_window([session()],window)
    assert matches_window([session()],None)


def test_biography_does_not_change_explicit_event_format():
    assert categorize("Творческий вечер", "Участник выставок и лекций") == ["meeting"]
    assert categorize("Айвазовский", "Живописец родился в 1817 году",hint="exhibition") == ["exhibition"]


@pytest.mark.parametrize('title,description,hint,expected',[
 ('Гарри Поттер. Музыкальное шоу','','',{'music'}),
 ('Кинофестиваль «Маяк»','','',{'festival'}),
 ('Вечер настольных игр','','',{'boardgames'}),
 ('Цирк на воде «Остров»','','',{'show'}),
 ('Забег в парке Сосновка','','',{'sport'}),
 ('Вечер памяти','','',{'meeting'}),
 ('Семейная история художника','Лекция об архиве','',{'lecture'}),
 ('Лекция о выставке','Концерт в биографии автора','lecture',{'lecture'}),
 ('Мастер-класс для детей','Экскурсия и выставка','',{'children','workshop'}),
 ('Мультимедийный спектакль-сказка «Щелкунчик»','','',{'theatre'}),
])
def test_categories_have_one_justified_format(title,description,hint,expected):
    assert set(categorize(title,description,hint=hint or None))==expected


def test_reviewed_titles_are_scoped_to_the_organizer():
    assert categorize('ПЕЛАГЕЯ', source_slug='ice-palace') == ['music']
    assert categorize('ПЕЛАГЕЯ') == []
    assert categorize('ДЕНЬ РОЖДЕНИЯ СКАЗКИ', source_slug='alexandrinsky') == ['children', 'theatre']
    assert categorize('Алексей Решетун', source_slug='vsmysle',
                      source_url='https://vsmysle.spb.ru/community/afisha/lektsiya-alekseya-reshetuna-anatomicheskie-teatry/') == ['lecture']


def test_duplicate_blocks_do_not_merge_distinct_sessions_or_urls():
    from types import SimpleNamespace
    from app.catalog_filters import deduplicate_offers
    def offer(identifier,title='«Сказки»',schedule='28 ноября, 13:30',url='https://venue.test/event',venue='Площадка'):
        return SimpleNamespace(id=identifier,title=title,source_url=url,venue=venue,categories=['other'],proposal=SimpleNamespace(sessions=[PartialSession(source_session_key='test',original_schedule=schedule)]))
    a=offer('a');duplicate=offer('b',title='«Сказки...»')
    # Punctuation and non-breaking spaces are not a new event.
    duplicate=offer('b',title='«Сказки»',schedule='28 ноября,\u00a013:30')
    second_date=offer('c',schedule='29 ноября, 13:30')
    second_session=offer('d',url='https://venue.test/event?session=2')
    second_venue=offer('e',venue='Другая площадка')
    assert len(deduplicate_offers([a,duplicate,second_date,second_session,second_venue]))==4
    assert deduplicate_offers([duplicate,a])[0].id=='a'
