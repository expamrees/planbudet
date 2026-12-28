"""Keep registration and legal boilerplate out of editorial briefs."""
import re

def announcement_title_key(value: str) -> str:
    """Ignore an age badge appended to an event heading or link label."""
    title = re.sub(r"\s+\(?\s*(?:0|6|12|16|18)\s*\+\s*\)?\s*$", "", value)
    return " ".join(re.findall(r"\w+", title.casefold().replace("ё", "е")))


PAGE_BOILERPLATE = re.compile(
    r"персональн\w*\s+данн\w*|политик\w*\s+конфиденциальност\w*|"
    r"пользовательск\w*\s+соглашени\w*|файл\w*\s+cookie|"
    r"соглас\w*\s+на\s+(?:обработку|рассылку)|"
    r"нажимая\s+(?:на\s+)?кнопку|"
    r"privacy policy|processing of personal data",
    re.IGNORECASE,
)


def clean_event_excerpt(text: str | None) -> str:
    if not text:
        return ""
    # Flattened cards often append a consent control directly after the description.
    # Keep only the material preceding the first legal marker.
    if match := PAGE_BOILERPLATE.search(text):
        prefix = text[:match.start()].rstrip()
        # A marker can be in the middle of a consent sentence. Drop that fragment.
        boundary = max(prefix.rfind(". "), prefix.rfind("! "), prefix.rfind("? "), prefix.rfind("\n"))
        if boundary >= 0:
            return prefix[:boundary + 1].strip()
        return ""
    return text.strip()


PROGRAM_METADATA = re.compile(
    r"^(?:по мотивам\s+(?:пьесы|романа|повести|рассказа)\s+[^.!?]{1,65}"
    r"|(?:спектакль\s+)?(?:ид[её]т\s+)?(?:в\s+(?:\d+|одном|двух|тр[её]х)(?:-х)?\s+действи[а-яё]+"
    r"(?:\s*[,]?\s*(?:без|с)\s+(?:\d+\s+)?антракт[а-яё]*)?|без\s+антракта)"
    r"|продолжительность\s*[:—-]?\s*[\d\sчмин.]+|(?:купить|проверить)\s+билеты?)\s*[.!?]?$",
    re.IGNORECASE,
)


CREDIT_LINE = re.compile(
    r"^(?:автор(?:ы)?|режисс[её]р(?:-постановщик)?|постановка|инсценировка|"
    r"композитор|хореограф(?:-постановщик)?|художник(?: по [а-яё]+)?|"
    r"исполнители|творческая группа|действующие лица|в ролях)\s*[:—–-]",
    re.IGNORECASE,
)


def program_excerpt(text: str | None) -> str:
    cleaned = clean_event_excerpt(text)
    if not cleaned:
        return ""
    parts = re.split(r"(?<=[.!?])\s+(?=[А-ЯЁA-Z«])|\n+", cleaned)
    return " ".join(
        part.strip() for part in parts if part.strip() and not PROGRAM_METADATA.fullmatch(part.strip())
        and not CREDIT_LINE.match(part.strip())
        and not (re.search(r"\b\d{1,2}:\d{2}\b", part)
                 and re.search(r"\b(?:купить|проверить)\s+билеты?\b", part, re.I))
    )


def has_event_description(excerpt: str, title: str) -> bool:
    words = lambda value: re.findall(r"[а-яёa-z]+", value.casefold().replace("ё", "е"))
    title_words = set(words(title))
    labels = {
        "билет", "билеты", "купить", "цена", "вход", "бесплатно", "регистрация", "подробнее",
        "сегодня", "завтра", "начало", "ноября", "декабря", "января", "февраля", "марта", "апреля",
        "мая", "июня", "июля", "августа", "сентября", "октября", "понедельник", "вторник",
        "среда", "четверг", "пятница", "суббота", "воскресенье", "абонемент",
    }
    details = {word for word in words(excerpt) if len(word) > 2} - title_words - labels
    return len(details) >= 4
