"""Match the theatre's repertory photos to official production URLs."""

import json
import sys
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from app.ingestion.images import event_image

REPERTOIRE_URL = 'https://bdt.spb.ru/spektakli/'
PHOTO_INDEX = Path(__file__).resolve().parents[1] / 'data' / 'bdt_photos.json'


def production_path(url: str) -> str | None:
    parts = urlsplit(url)
    if parts.scheme == 'https' and parts.netloc == 'bdt.spb.ru':
        path = parts.path.rstrip('/')
        if path.startswith('/spektakli/') and path.count('/') == 2:
            return path
    return None


def repertory_photos(html: str) -> dict[str, str]:
    candidates: dict[str, set[str]] = {}
    soup = BeautifulSoup(html, 'html.parser')
    for link in soup.select('.spektakl-block > a[href]:has(img)'):
        path = production_path(urljoin(REPERTOIRE_URL, link['href']))
        photo = event_image(link, REPERTOIRE_URL).get('image_url')
        if path and photo and urlsplit(photo).netloc == 'bdt.spb.ru':
            candidates.setdefault(path, set()).add(photo)
    return {path: next(iter(photos)) for path, photos in candidates.items() if len(photos) == 1}


def bdt_photo(event_url: str) -> str | None:
    return PHOTOS.get(production_path(event_url))


def bdt_photo_source(event_url: str) -> str:
    return DETAIL_PAGES.get(production_path(event_url), REPERTOIRE_URL)


if __name__ == '__main__':
    photos = repertory_photos(Path(sys.argv[1]).read_text(encoding='utf-8-sig'))
    if not photos:
        raise SystemExit('No repertory photos found')
    existing = json.loads(PHOTO_INDEX.read_text(encoding='utf-8')) if PHOTO_INDEX.exists() else {}
    detail_pages = {path: url for path, url in existing.get('detail_pages', {}).items() if path not in photos}
    photos.update({path: existing['photos'][path] for path in detail_pages})
    PHOTO_INDEX.write_text(json.dumps({'source': REPERTOIRE_URL, 'photos': photos, 'detail_pages': detail_pages}, indent=2, sort_keys=True) + '\n',
                           encoding='utf-8')
else:
    photo_index = json.loads(PHOTO_INDEX.read_text(encoding='utf-8'))
    PHOTOS = photo_index['photos']
    DETAIL_PAGES = photo_index.get('detail_pages', {})
