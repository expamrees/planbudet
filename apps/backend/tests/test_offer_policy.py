import pytest
from app.normalization.offer_policy import assess_offer
from tests.test_normalization import HTML, evaluate


@pytest.mark.parametrize('text,outcome',[
    ('Встреча Twinby во дворе','excluded'),
    ('Вечер Твинби','excluded'),
    ('Скачайте приложение NewDating для участия','excluded'),
    ('Установите бесплатное приложение NewService','excluded'),
    ('Концерт совместно с брендом NewService','review'),
    ('При поддержке фонда культуры','review'),
    ('Рекламодатель ООО Пример. erid: abc','review'),
    ('Промокод EXAMPLE на услуги партнёра','review'),
    ('Лекция «История рекламы». Купить билет','eligible'),
    ('Концерт. Вход свободный. Регистрация на сайте площадки','eligible'),
])
def test_triage(text,outcome):
    assert assess_offer(text).outcome==outcome


def test_event_scope_excludes_footer_ads():
    _,issues,_=evaluate(HTML+'<footer>Скачайте приложение Twinby</footer>')
    assert not any(i.field_path=='offer_policy' for i in issues)


def test_campaign_blocks_otherwise_valid_candidate_and_keeps_evidence():
    _,issues,facts=evaluate(HTML.replace('<p>Город:', '<p>Совместно с NewBrand</p><p>Город:'))
    assert any(i.code=='advertising_review_required' for i in issues)
    assert any(f.field_path=='offer_policy' and f.excerpt=='Совместно с' for f in facts)
