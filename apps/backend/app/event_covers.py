"""Reusable, reviewed covers keyed by the official event URL."""
import json
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

def cover_key(url):
    parts = urlsplit(url)
    # Preserve event IDs in query strings; only discard known tracking values.
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not k.lower().startswith('utm_') and k.lower() not in {'fbclid', 'gclid', 'ticket'}]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip('/'), urlencode(sorted(query)), ''))

COVERS = json.loads((Path(__file__).parent / 'data/event_covers.json').read_text(encoding='utf-8'))

def event_cover(url, title=''):
    key = cover_key(url)
    title_key = ' '.join(title.casefold().replace('ё', 'е').split())
    entry = COVERS.get(key + '::' + title_key) or COVERS.get(key)
    if entry and entry.get('status') in {'approved', 'reviewed'}:
        return entry
    return None
