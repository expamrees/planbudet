"""Conservative advertising triage of one event, never the site's footer.

Absence of a signal is not proof of absence of advertising. New ambiguous
campaigns require review; this module does not authorize publication.
"""
import re
from typing import Literal
from pydantic import Field
from app.schemas import StrictModel


class OfferAssessment(StrictModel):
    outcome: Literal['eligible', 'excluded', 'review']
    code: str
    excerpt: str = Field(max_length=500)


def assess_offer(text: str) -> OfferAssessment:
    text = re.sub(r'\s+', ' ', text).strip()
    # Explicit operator exclusion, independent of the campaign's wording.
    match = re.search(r'\b(?:twinby|твинби)\b', text, re.I)
    if match:
        return OfferAssessment(outcome='excluded', code='advertising_excluded_brand', excerpt=match.group())
    # A service/app promotion is explicit; buying a venue ticket is not.
    match = re.search(r'\b(?:скачайте|скачай|установите|установи)\s+(?:(?:наше|новое|бесплатное)\s+)?приложение\b', text, re.I)
    if match:
        return OfferAssessment(outcome='excluded', code='advertising_app_promotion', excerpt=match.group())
    # Labels, sponsors and collaborations alone do not establish what is sold.
    match = re.search(r'\berid\s*:|\b(?:рекламодатель|промокод|промокоду|спонсор|спонсоры)\b|'
                      r'\b(?:совместно с|при поддержке|партн[её]р проекта|партн[её]р мероприятия)\b', text, re.I)
    if match:
        return OfferAssessment(outcome='review', code='advertising_review_required', excerpt=match.group())
    return OfferAssessment(outcome='eligible', code='advertising_no_rule_match', excerpt='')
