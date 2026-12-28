from copy import deepcopy
import pytest
from pydantic import ValidationError
from app.schemas import EventDraft, Price, SessionDraft
from app.sources import load_registry


def session_data():
    # Synthetic test data; never imported into the service catalog.
    return dict(source_session_key="fixture-1", starts_on="2026-11-04",
                original_schedule="fixture date only", city="Санкт-Петербург",
                address="TEST ONLY", price={"kind": "unknown"})


@pytest.mark.parametrize("value", [
    {"kind": "unknown", "minimum": "0"},
    {"kind": "free"},
    {"kind": "paid", "minimum": "-1", "currency": "RUB"},
    {"kind": "paid", "minimum": "10", "maximum": "5", "currency": "RUB"},
    {"kind": "paid", "minimum": "1.001", "currency": "RUB"},
    {"kind": "paid", "minimum": "0", "currency": "RUB"},
])
def test_invalid_prices(value):
    with pytest.raises(ValidationError): Price.model_validate(value)


def test_unknown_is_not_free_and_date_is_not_midnight():
    session = SessionDraft.model_validate(session_data())
    assert session.starts_at is None
    assert session.price.minimum is None
    assert Price(kind="free", minimum=0, maximum=0, currency="RUB").minimum == 0


@pytest.mark.parametrize("changes", [
    {"starts_at": "2026-11-04T12:00:00"},
    {"starts_at": "2026-11-04T23:00:00Z"},
    {"ends_on": "2026-11-03"},
    {"ends_at": "2026-11-04T12:00:00+03:00"},
])
def test_invalid_schedule(changes):
    with pytest.raises(ValidationError): SessionDraft.model_validate(session_data() | changes)


def test_utc_moscow_day_boundary():
    session = SessionDraft.model_validate(session_data() | {"starts_at": "2026-11-03T22:00:00Z"})
    assert session.starts_on.isoformat() == "2026-11-04"


def test_missing_reasons_and_session_identity():
    data = dict(title="TEST FIXTURE", source_url="https://example.org/fixture",
                sessions=[session_data()], missing_reasons={"sessions.0.price": "not in fixture"})
    assert len(EventDraft.model_validate(data).sessions) == 1
    duplicate = deepcopy(data)
    duplicate["sessions"].append(deepcopy(session_data()))
    with pytest.raises(ValidationError): EventDraft.model_validate(duplicate)
    data["missing_reasons"] = {}
    with pytest.raises(ValidationError): EventDraft.model_validate(data)


def test_registry_is_complete_and_exceptions_are_explicit():
    registry = {row.slug: row for row in load_registry()}
    assert len(registry) == 136
    assert {"myasnikov-mansion", "lets-dance", "summertime-swing"} <= set(registry)
    assert {"lpm-business", "infostart-events", "business-proryv", "dp-pr", "travel-hub",
            "b2b-community", "raketa-networking", "theatre-library"} <= set(registry)
    assert {"bali-new-year", "claret", "bayazet", "admhotel", "domina-new-year", "shuvaloff-new-year"} <= set(registry)
    assert "maison-rouge" in registry
    assert {"wine-dine", "la-vue"} <= set(registry)
    assert "chefs-eatertainment" in registry
    assert registry["jelmino"].access_status == "readable"
    assert {"noisy-river", "eliseev", "borsch"} <= set(registry)
    assert {"culinaryon", "igra-stolov", "istorii-za-stolom", "cookforia"} <= set(registry)
    assert str(registry["vnvnc"].fetch_url) == "https://vnvnc.ru/events"
    assert {"spbcult","city-new-year","visit-petersburg","parkdubki","peterhof","dobro-events"} <= set(registry)
    assert registry["visit-petersburg"].kind == "secondary"
    assert {"k30","kontrkult","lastochka","griboedov"} <= set(registry)
    assert {"raverscon","lomr"} <= set(registry)
    assert registry["moscow-manege"].scope == "excluded"
    assert registry["sobaka-reference"].kind == "secondary"
    assert registry["manege-vk"].kind == "social"
    assert registry["expoforum"].access_status == "captcha"
    assert registry["spdm"].scope == "mixed"
    assert "#events" in str(registry["third-place"].submitted_url)
    assert "#" not in str(registry["third-place"].fetch_url)


def test_alternate_fetch_url_requires_same_official_site_and_explicit_reason():
    from app.sources import SourceSpec
    item=load_registry()[0].model_dump(mode='json')
    with pytest.raises(ValidationError):SourceSpec.model_validate(item|{'fetch_url':'https://evil.invalid/events/','reviewed_fetch_reason':'Test review must not authorize another owner'})
    with pytest.raises(ValidationError):SourceSpec.model_validate(item|{'fetch_url':str(item['fetch_url'])+'other/','reviewed_fetch_reason':None})
