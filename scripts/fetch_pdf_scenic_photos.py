#!/usr/bin/env python3
"""Fetch only explicitly selected, place-specific Commons photographs at build time.

Titles in pdf_scenic_sources.json are sourced from individual Commons file pages.
No free-form search, partner image hotlinks or generated scenery. The Wikimedia
API rechecks license, provenance, image dimensions and description on every build.
Unavailable or unsuitable files are omitted, never replaced by unrelated pictures.
"""
import hashlib
import json
import re
import time
from threading import Lock
from email.utils import parsedate_to_datetime

REQUEST_LOCK = Lock()
MEDIA_HOSTS = {"upload.wikimedia.org", "thumb.wikimedia.org"}
MEDIA_RATE_LIMITED = False
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

import requests
from bs4 import BeautifulSoup
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "travel/data"
OUT = ROOT / "static/img/pdf_destinations"
MANIFEST = DATA / "pdf_scenic_generated.json"
API = "https://commons.wikimedia.org/w/api.php"
HEADERS = {"User-Agent": "SaiSamarthHolidaysBrochure/2.0 (https://www.saisamarthholidays.com/; licensed destination photos)"}
REJECT = re.compile(r"\b(?:portrait|selfie|watermark(?:ed|ing)?|digital watermark|fashion|wedding|crowd|procession|festival|dancers?|tourist group|group photo|map|illustration|poster|drawing|painting|logo|stamp|signboard|diagram)\b", re.I)

def plain(value):
    return BeautifulSoup(value or "", "html.parser").get_text(" ", strip=True)

def normalized(name):
    return unquote(name).replace("_", " ").removeprefix("File:").casefold().strip()

def get_json(params):
    response = requests.get(API, params=params, headers=HEADERS, timeout=15)
    response.raise_for_status()
    return response.json()


def local_record_valid(item):
    try:
        path = (ROOT / item['file']).resolve()
        return path.is_relative_to(OUT.resolve()) and path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == item['sha256']
    except (KeyError, OSError, ValueError):
        return False


def direct_urls(title):
    # Commons originals use the MD5 directory of the canonical file name.
    name = title.removeprefix('File:').replace(' ', '_')
    digest = hashlib.md5(name.encode('utf-8')).hexdigest()
    file = quote(name, safe='')
    base = 'https://upload.wikimedia.org/wikipedia/commons/'
    segment = f'{digest[0]}/{digest[:2]}/{file}'
    suffix = '.png' if name.lower().endswith('.svg') else ''
    thumb = 'https://thumb.wikimedia.org/wikipedia/commons/thumb/' + segment + '/'
    return [thumb + '960px-' + file + suffix, base + segment, thumb + '1280px-' + file + suffix]


def download_image(city, title, urls):
    key = hashlib.sha256(title.encode('utf-8')).hexdigest()[:20]
    path = OUT / ('scenic-' + key + '.jpg')
    global MEDIA_RATE_LIMITED
    for url in dict.fromkeys(urls):
        if MEDIA_RATE_LIMITED:
            return None
        if not url or urlparse(url).hostname not in MEDIA_HOSTS:
            continue
        try:
            # Serialize media requests and allow time between downloads. The
            # service may instruct us to back off; do not switch hosts to evade it.
            with REQUEST_LOCK:
                if MEDIA_RATE_LIMITED:
                    return None
                time.sleep(1.8)
                response = requests.get(url, headers=HEADERS, timeout=(8, 20), stream=True)
                if response.status_code == 429:
                    retry = response.headers.get('Retry-After', '60')
                    try:
                        wait = int(retry)
                    except ValueError:
                        try:
                            wait = int(parsedate_to_datetime(retry).timestamp() - time.time()) + 1
                        except (TypeError, ValueError):
                            wait = 60
                    wait = max(60, wait)
                    (ROOT / '.pdf-photo-retry').write_text(str(wait))
                    print('Wikimedia rate limit reached; retry after', wait, 'seconds', flush=True)
                    response.close()
                    MEDIA_RATE_LIMITED = True
                    return None
            with response:
                response.raise_for_status()
                if urlparse(response.url).hostname not in MEDIA_HOSTS:
                    continue
                raw = bytearray()
                for chunk in response.iter_content(65536):
                    raw.extend(chunk)
                    if len(raw) > 20 * 1024 * 1024:
                        raise ValueError('photo exceeds download limit')
            with Image.open(BytesIO(raw)) as original:
                pic = ImageOps.exif_transpose(original).convert('RGB')
                if min(pic.size) < 360:
                    continue
                pic.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
                pic.save(path, 'JPEG', quality=87, optimize=True)
            return path
        except (OSError, ValueError, requests.RequestException) as exc:
            print('Scenic download failed:', city, title, str(exc)[:90], flush=True)
    return None


def fetch_priority(item):
    city, title = item['city'], 'File:' + item['title']
    path = download_image(city, title, direct_urls(title))
    if not path:
        return None
    return dict(item, depicted_place=city, file=str(path.relative_to(ROOT)),
                sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                review_status='identified_location_and_license')

def fetch(record):
    city, title, info = record
    try:
        meta = info.get("extmetadata", {})
        def field(key):
            return plain(meta.get(key, {}).get("value", ""))
        licence = field("LicenseShortName")
        author = field("Artist")
        description = field("ImageDescription")
        if not author or not re.match(r"^(?:cc by(?:-sa)?(?: [0-9.]+)?(?: international| unported)?|cc0(?: [0-9.]+)?|public domain)$", licence.casefold()):
            return None
        if REJECT.search(title + " " + description) or re.search(r"watermark|copyright violation|deletion request", field("Categories"), re.I):
            return None
        if info.get("mime") and info.get("mime") not in ("image/jpeg", "image/png", "image/webp"):
            return None
        if min(info.get("width", 0), info.get("height", 0)) < 600:
            return None
        path = download_image(city, title, [info.get("thumburl"), info.get("url"), *direct_urls(title)])
        if not path:
            return None
        return {"city": city, "depicted_place": city, "title": title.removeprefix("File:"),
                "file": str(path.relative_to(ROOT)), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "source_url": "https://commons.wikimedia.org/wiki/" + quote(title.replace(" ", "_"), safe=":"),
                "photographer": author, "license": licence, "license_url": field("LicenseUrl"),
                "review_status": "identified_location_and_license"}
    except Exception as exc:
        print("PDF scenic photo unavailable:", city, title, type(exc).__name__, flush=True)
        return None

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (ROOT / '.pdf-photo-retry').unlink(missing_ok=True)
    sources = json.loads((DATA / "pdf_scenic_sources.json").read_text())
    old = json.loads((DATA / "pdf_destination_photos.json").read_text()).get("photos", {})
    blocked = {normalized(urlparse(x.get("source_url", "")).path.split("/")[-1])
               for x in old.values() if x.get("cover_review_status") != "approved"}
    targets = {}
    for city, names in sources.items():
        for name in names:
            key = normalized(name)
            if key not in blocked:
                targets[key] = (city, "File:" + name)
    # Preserve previously downloaded, checksum-verified assets even on a network failure.
    try:
        generated = [x for x in json.loads(MANIFEST.read_text()).get("photos", []) if local_record_valid(x)]
    except (OSError, ValueError):
        generated = []
    already = {normalized(x["title"]) for x in generated}
    priority = json.loads((DATA / "pdf_scenic_priority.json").read_text())
    priority = [x for x in priority if normalized(x["title"]) not in already and normalized(x["title"]) not in blocked]
    # First cover distinct places before adding alternative angles.
    counts = {}
    def rank(item):
        n = counts.get(item['city'], 0)
        counts[item['city']] = n + 1
        return n
    priority.sort(key=rank)
    with ThreadPoolExecutor(max_workers=1) as pool:
        for entry in pool.map(fetch_priority, priority):
            if entry:
                generated.append(entry)
    already = {normalized(x["title"]) for x in generated}
    print("Priority scenic files downloaded/retained:", len(generated), flush=True)
    records = []
    pairs = [pair for key, pair in targets.items() if key not in already]
    for i in range(0, len(pairs), 12):
        if MEDIA_RATE_LIMITED:
            break
        batch = pairs[i:i+12]
        lookup = {normalized(title): city for city, title in batch}
        try:
            response = get_json({"action": "query", "format": "json", "prop": "imageinfo",
                                "titles": "|".join(title for _, title in batch),
                                "iiprop": "url|size|mime|extmetadata", "iiurlwidth": "960", "redirects": "1"})
            for page in response.get("query", {}).get("pages", {}).values():
                title = page.get("title", "")
                city = lookup.get(normalized(title))
                infos = page.get("imageinfo") or []
                if city and infos:
                    records.append((city, title, infos[0]))
        except (requests.RequestException, ValueError):
            print("PDF scenic Commons metadata batch unavailable", i, flush=True)
    print("Commons metadata matched:", len(records), "of", len(pairs), flush=True)
    with ThreadPoolExecutor(max_workers=1) as pool:
        for entry in pool.map(fetch, records):
            if entry:
                generated.append(entry)
    generated = sorted({normalized(x["title"]): x for x in generated}.values(), key=lambda x: (x["city"], x["title"]))
    MANIFEST.write_text(json.dumps({"photos": generated}, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print("PDF scenic catalogue:", len(generated), "licensed scenic files from", len({x["city"] for x in generated}), "places", flush=True)
    missing = sorted(set(sources) - {x["city"] for x in generated})
    print("PDF scenic locations without new downloads:", ", ".join(missing), flush=True)

if __name__ == "__main__":
    main()
