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
        if REJECT.search(title + " " + description + " " + field("Categories")):
            return None
        if info.get("mime") not in ("image/jpeg", "image/png", "image/webp"):
            return None
        if min(info.get("width", 0), info.get("height", 0)) < 600:
            return None
        key = hashlib.sha256(title.encode("utf-8")).hexdigest()[:20]
        path = OUT / ("scenic-" + key + ".jpg")
        for url in dict.fromkeys([info.get("thumburl"), info.get("url")]):
            if not url or urlparse(url).hostname != "upload.wikimedia.org":
                continue
            try:
                with requests.get(url, headers=HEADERS, timeout=12, stream=True) as response:
                    response.raise_for_status()
                    if urlparse(response.url).hostname != "upload.wikimedia.org":
                        continue
                    raw = bytearray()
                    for chunk in response.iter_content(65536):
                        raw.extend(chunk)
                        if len(raw) > 14 * 1024 * 1024:
                            raise ValueError("photo exceeds download limit")
                with Image.open(BytesIO(raw)) as original:
                    pic = ImageOps.exif_transpose(original).convert("RGB")
                    if min(pic.size) < 360:
                        continue
                    pic.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
                    pic.save(path, "JPEG", quality=87, optimize=True)
                break
            except (OSError, ValueError, requests.RequestException):
                continue
        else:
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
    records = []
    pairs = list(targets.values())
    for i in range(0, len(pairs), 25):
        batch = pairs[i:i+25]
        lookup = {normalized(title): city for city, title in batch}
        try:
            response = get_json({"action": "query", "format": "json", "prop": "imageinfo",
                                "titles": "|".join(title for _, title in batch),
                                "iiprop": "url|size|mime|extmetadata", "iiurlwidth": "1600"})
            for page in response.get("query", {}).get("pages", {}).values():
                title = page.get("title", "")
                city = lookup.get(normalized(title))
                infos = page.get("imageinfo") or []
                if city and infos:
                    records.append((city, title, infos[0]))
        except (requests.RequestException, ValueError):
            print("PDF scenic Commons metadata batch unavailable", i, flush=True)
    generated = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        for entry in pool.map(fetch, records):
            if entry:
                generated.append(entry)
    MANIFEST.write_text(json.dumps({"photos": generated}, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print("PDF scenic catalogue:", len(generated), "licensed scenic files from", len({x["city"] for x in generated}), "places", flush=True)
    missing = sorted(set(sources) - {x["city"] for x in generated})
    print("PDF scenic locations without new downloads:", ", ".join(missing), flush=True)

if __name__ == "__main__":
    main()
