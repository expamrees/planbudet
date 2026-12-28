"""Read-only cover audit. Run with Pillow installed; review contact sheets by eye.

Never writes editorial registries or replaces covers. Uses a bounded image cache.
"""
import argparse
import concurrent.futures
import hashlib
import json
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from xml.etree import ElementTree

from PIL import Image, ImageDraw, ImageFont, ImageStat

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'apps/backend'))
from app.event_covers import event_cover


def is_svg(body):
    # Pillow cannot decode SVG. Validate it without loading external resources;
    # a valid vector image requires visual inspection, not a broken-image flag.
    head = body.lstrip()[:4096].lower()
    if b'<svg' not in head:
        return False
    if b'<!doctype' in body.lower() or b'<!entity' in body.lower():
        raise ValueError('SVG declarations require manual inspection')
    return ElementTree.fromstring(body).tag.split('}')[-1] == 'svg'


def inspect_image(row, folder, site, force=False, reviewed_hashes=frozenset()):
    image = row.get('resolved_image')
    if not image:
        return {**row, 'issues': ['missing_image']}
    if image.startswith('/'):
        image = site.rstrip('/') + image
    key = hashlib.sha256(image.encode()).hexdigest()
    cached = folder / (key + '.img')
    meta = folder / (key + '.json')
    previous = json.loads(meta.read_text()) if meta.exists() else {}
    try:
        # Approved images are reused. Revalidate availability weekly, never
        # regenerate or search for a replacement merely because an audit ran.
        if force or not cached.exists() or time.time() - cached.stat().st_mtime > 7 * 86400:
            request = urllib.request.Request(image, headers={'User-Agent': 'PetersburgCultureBot/0.1'})
            with urllib.request.urlopen(request, timeout=15) as response:
                body = response.read(12 * 1024 * 1024 + 1)
            if len(body) > 12 * 1024 * 1024:
                raise ValueError('image exceeds 12 MB')
            if not is_svg(body):
                with Image.open(__import__('io').BytesIO(body)) as im:
                    im.verify()
            cached.write_bytes(body)
        body = cached.read_bytes()
        digest = hashlib.sha256(body).hexdigest()
        if is_svg(body):
            issues = ['vector_requires_visual_review']
            if previous.get('sha256') and previous['sha256'] != digest:
                issues.append('image_changed_check_by_eye')
            meta.write_text(json.dumps({'sha256': digest}), encoding='utf-8')
            return {**row, 'image': image, 'format': 'svg', 'sha256': digest,
                    'issues': issues,
                    'visual_review': 'reused' if digest in reviewed_hashes else 'needed'}
        with Image.open(cached) as im:
            width, height = im.size
            thumb = im.convert('L').resize((96, 96))
            contrast = round(ImageStat.Stat(thumb).stddev[0], 2)
        issues = []
        if width < 600 or height < 300:
            issues.append('low_resolution')
        if contrast < 12:
            issues.append('low_contrast_check_by_eye')
        unchanged = previous.get('sha256') == digest
        if previous.get('sha256') and not unchanged:
            issues.append('image_changed_check_by_eye')
        record = {**row, 'image': image, 'file': str(cached), 'width': width,
                  'height': height, 'sha256': digest, 'issues': issues,
                  'visual_review': 'reused' if digest in reviewed_hashes else 'needed'}
        meta.write_text(json.dumps({'sha256': digest}), encoding='utf-8')
        return record
    except Exception as error:
        return {**row, 'image': image, 'issues': ['unavailable'], 'error': str(error)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--site', default='https://spb.planbudet.ru')
    parser.add_argument('--date', default=datetime.now(ZoneInfo('Europe/Moscow')).date().isoformat())
    parser.add_argument('--input', type=Path, help='Existing JSON array or API response')
    parser.add_argument('--output', type=Path, default=ROOT / 'outputs/cover-audit')
    parser.add_argument('--force', action='store_true')
    args = parser.parse_args()
    if args.input:
        data = json.loads(args.input.read_text(encoding='utf-8-sig'))
    else:
        request = urllib.request.Request(args.site.rstrip('/') + '/api/events?when=date&on=' + args.date,
                                         headers={'Cookie': 'afisha-age=adult'})
        with urllib.request.urlopen(request, timeout=45) as response:
            data = json.load(response)
    rows = data if isinstance(data, list) else data['offers']
    venues = json.loads((ROOT / 'apps/frontend/src/lib/venue-photos.json').read_text(encoding='utf-8'))
    prepared = []
    for row in rows:
        cover = event_cover(row['source_url'], row['title'])
        current = row.get('image_url')
        if cover and (cover['status'] == 'approved' or not current or cover.get('replaces_image') == current):
            current = cover['image']
        venue = venues.get(row['venue'], {}).get('image')
        prepared.append({'title': row['title'], 'source_url': row['source_url'], 'venue': row['venue'],
                         'resolved_image': current or venue, 'fallback': not bool(current),
                         'venue_image': venue,
                         'locked': bool(cover and cover['status'] == 'approved')})
    cache = args.output / 'cache'
    cache.mkdir(parents=True, exist_ok=True)
    reviews_file = ROOT / 'apps/backend/app/data/cover_reviews.json'
    reviews = json.loads(reviews_file.read_text(encoding='utf-8')) if reviews_file.exists() else {}
    reviewed_hashes = frozenset(k for k, v in reviews.items() if v.get('status') in {'reviewed', 'approved'})
    unique = {row['resolved_image']: row for row in prepared}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        inspected = dict(zip(unique, pool.map(
            lambda r: inspect_image(r, cache, args.site, args.force, reviewed_hashes), unique.values())))
    results = [{**inspected[row['resolved_image']], **row} for row in prepared]
    fallback_inspected = {}
    for i, result in enumerate(results):
        venue = result.get('venue_image')
        if 'unavailable' in result['issues'] and venue and venue != result['resolved_image']:
            # Several events can share one venue image. Check even failed
            # downloads only once per run, avoiding repeated oversized fetches
            # and avoidable rate-limit responses from the image host.
            if venue not in fallback_inspected:
                fallback_inspected[venue] = inspect_image({'resolved_image': venue},
                                                        cache, args.site, args.force, reviewed_hashes)
            fallback = {**result, **fallback_inspected[venue], 'fallback': True}
            fallback['issues'] = ['event_image_unavailable_using_venue', *fallback['issues']]
            fallback['event_image_error'] = result.get('error')
            results[i] = fallback
    # A second run skips unchanged images, but the first audit requires eyes on
    # every image, including large images that may still be blurred or unrelated.
    failures = {'unavailable', 'missing_image', 'event_image_unavailable_using_venue', 'image_changed_check_by_eye'}
    review = [r for r in results if r.get('visual_review') != 'reused' or failures.intersection(r['issues'])]
    for start in range(0, len(review), 18):
        batch = review[start:start + 18]
        canvas = Image.new('RGB', (1080, 300 * ((len(batch) + 2) // 3)), 'white')
        draw = ImageDraw.Draw(canvas)
        fonts = [Path('C:/Windows/Fonts/arial.ttf'), Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')]
        font_path = next((p for p in fonts if p.exists()), None)
        font = ImageFont.truetype(str(font_path), 14) if font_path else ImageFont.load_default(size=14)
        for i, row in enumerate(batch):
            x, y = (i % 3) * 360, (i // 3) * 300
            if row.get('file'):
                with Image.open(row['file']) as im:
                    im = im.convert('RGB'); im.thumbnail((350, 220))
                    canvas.paste(im, (x, y))
            label = row['title'] + ' | ' + ', '.join(row['issues'])
            for n in range(4):
                draw.text((x + 3, y + 225 + n * 17), label[n * 39:(n + 1) * 39], fill='black', font=font)
        canvas.save(args.output / f'{args.date}-sheet-{start // 18 + 1}.jpg')
    target = args.output / f'{args.date}.json'
    target.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'cards': len(results), 'need_visual_review': len(review),
                      'flagged': sum(bool(r['issues']) for r in results), 'report': str(target)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
