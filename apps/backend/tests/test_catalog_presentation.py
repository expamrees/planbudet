import json
import pytest
from bs4 import BeautifulSoup
from app.catalog_presentation import has_adult_program,scope_admission,scope_location,snapshot_scope_details


@pytest.mark.parametrize(('description','adult'),[
    ('Событие начнётся в 18:30',False),
    ('Дегустация выдержанных пуэров',False),
    ('Ужин с винным сопровождением',True),
    ('Возрастное ограничение 18 +',True),
    (None,False),
])
def test_adult_program_evidence(description,adult):
    assert has_adult_program(description) is adult


@pytest.mark.parametrize(('html','status'),[
    ('<a href="/tickets">Купить билет</a>','paid'),
    ('<button aria-label="Приобрести электронные билеты"></button>','paid'),
    ('<p>Вход свободный</p><button>Купить билет</button>','free'),
    ('<p>Участие бесплатно по регистрации</p>','free'),
    ('<p>Вход по бесплатным билетам</p>','free'),
    ('<p>Бесплатно по предварительной регистрации</p>','free'),
    ('<p>Бесплатный вход для детей</p>','unknown'),
    ('<p>Вход свободный до 18:00</p><button>Купить билет</button>','paid'),
    ('<p>Участие бесплатно при покупке абонемента</p>','unknown'),
    ('<button>Зарегистрироваться</button><p>Бесплатный гардероб</p>','unknown'),
    ('<a href="/tickets">Билеты</a>','unknown'),
])
def test_admission_requires_event_specific_evidence(html,status):
    assert scope_admission(BeautifulSoup(html,'html.parser'))==status


def test_immutable_html_cache_is_bounded_and_changes_with_content_and_item_scope():
    snapshot_scope_details.cache_clear()
    body='<div class="event" id="one"><p>Лекция</p></div>'
    items=(('1','key',json.dumps({'scope':'#one'})),)
    one=snapshot_scope_details('k30',body,items)
    assert one=={'1':('Лекция','unknown',None)}
    assert snapshot_scope_details('k30',body,items) is one
    assert snapshot_scope_details.cache_info().hits==1
    assert snapshot_scope_details('k30',body.replace('Лекция','Кино'),items)=={'1':('Кино','unknown',None)}
    assert snapshot_scope_details('k30',body,(('1','key',json.dumps({'scope':'#missing'})),))=={'1':(None,'unknown',None)}
    assert snapshot_scope_details.cache_info().maxsize==64


@pytest.mark.parametrize(('slug', 'html', 'location'), [
    ('vasilievsky', '<div class="playbill-list--day--info-list"><b>Сцена СТАЧКА</b></div><p><b>Большая сцена</b></p>', 'vasilievsky-stachka'),
    ('vasilievsky', '<p><b>Большая сцена</b></p>', None),
    ('alexandrinsky', '<div class="box-new-scene"><span>Новая сцена</span></div>', 'alexandrinsky-new'),
    ('alexandrinsky', '<div class="box-new-scene"><span>Новая сцена</span></div>'
     '<div class="box-historical-scene"><span>Основная сцена</span></div>', None),
    ('bdt', '<div class="cell-place"><span class="color-bdt">МАЛАЯ СЦЕНА БДТ<br>наб. Фонтанки, 65</span></div>', 'bdt-fontanka'),
    ('bdt', '<div class="cell-place"><span class="text-primary">ВТОРАЯ СЦЕНА БДТ<br>(Каменноостровский театр)<br>пл. Старого Театра, 13</span></div>', 'bdt-kamennoostrovsky'),
    ('pl-spb', '<div class="events__address">наб. р. Фонтанки, 46</div><footer>Невский пр., 20</footer>', 'mayakovsky-fontanka-46'),
    ('igra-stolov', '<p>Заневский пр., 65, к. 5</p><p>Выборгское шоссе, 13</p>', None),
    ('igra-stolov', '<p>Выборгское шоссе, 13</p>', 'igra-stolov-vyborgsky'),
    ('rusmuseum', '<span>Корпус Бенуа</span>', 'rusmuseum-benois'),
    ('istorii-za-stolom', '<p>Ресторан «Палкинъ» (Невский пр., 47)</p>', 'stories-palkin'),
    ('istorii-za-stolom', '<p>Невский пр., 47</p><p>Мариинская ул., 4</p>', None),
    ('b2b-community', '<dd>Cherish, Малая Посадская, 3</dd>', 'b2b-cherish'),
    ('b2b-community', '<dd>Cherish, Малая Посадская, 31</dd>', None),
])
def test_scope_location_uses_only_explicit_venue_label(slug, html, location):
    assert scope_location(slug, BeautifulSoup(html, 'html.parser')) == location
