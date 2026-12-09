"""Destination-accurate, no-repeat illustration selection for PDF brochures.

Images are taken from the selected package's own media, approved destination
manifest, and named Commons illustrations explicitly curated for its sightseeing.
Nothing is generated or guessed from unrelated nearby destinations.
"""
import hashlib
import html
import json
import re
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image

from .cinematic_pdf import safe_local, fetch_trusted_photo
from .curated_photos import SOURCES


class TourPhotoPicker:
    def __init__(self, package, approved_route_photos):
        self.package = package
        self.candidates = []
        self.seen = set()
        self.used = set()
        self.credits = []
        self._load(package, approved_route_photos)

    @staticmethod
    def _fingerprint(path):
        try:
            with Image.open(path) as image:
                if min(image.size) < 360:
                    return None
                image.verify()
            with open(path, "rb") as stream:
                return hashlib.sha256(stream.read()).hexdigest()
        except (OSError, ValueError):
            return None

    def add(self, path, label, kind="destination"):
        if not path:
            return
        path = Path(path)
        sig = self._fingerprint(path)
        if not sig or sig in self.seen:
            return
        self.seen.add(sig)
        self.candidates.append(dict(path=path, label=str(label or ""), kind=kind, sig=sig))

    @staticmethod
    def _commons_photo(page_url):
        """Resolve an explicitly curated Commons page with a compatible license.

        External requests are cached and strictly limited. If Commons cannot
        be reached the PDF remains valid and uses local photographs.
        """
        if not page_url or not page_url.startswith("https://commons.wikimedia.org/wiki/"):
            return None
        filename = urllib.parse.unquote(urllib.parse.urlparse(page_url).path).split("/")[-1]
        if not filename.startswith("File:"):
            return None
        cache = Path(tempfile.gettempdir()) / "sai-samarth-curated-pdf"
        cache.mkdir(parents=True, exist_ok=True)
        dest = cache / (hashlib.sha256(filename.encode()).hexdigest() + ".jpg")
        if dest.exists() and dest.stat().st_size > 3000:
            return dest
        params = urllib.parse.urlencode({
            "action": "query", "format": "json", "prop": "imageinfo",
            "titles": filename, "iiprop": "url|extmetadata", "iiurlwidth": "1600",
        })
        req = urllib.request.Request("https://commons.wikimedia.org/w/api.php?" + params,
                                     headers={"User-Agent": "SaiSamarthHolidays-PDF/1.0 (tour image attribution)"})
        try:
            with urllib.request.urlopen(req, timeout=2) as response:
                data = json.load(response)
            pages = data.get("query", {}).get("pages", {})
            record = next(iter(pages.values()))
            info = (record.get("imageinfo") or [{}])[0]
            meta = info.get("extmetadata", {})
            license_name = re.sub(r"<[^>]+>", "", meta.get("LicenseShortName", {}).get("value", "")).strip().lower()
            if not (license_name.startswith(("cc by", "cc0", "public domain"))):
                return None
            url = info.get("thumburl") or info.get("url")
            if not url or urllib.parse.urlparse(url).hostname != "upload.wikimedia.org":
                return None
            return fetch_trusted_photo(url)
        except (OSError, ValueError, KeyError, IndexError, TimeoutError):
            return None

    def _load(self, package, approved_route_photos):
        for image, _credit in approved_route_photos:
            self.add(image, package.destination.name, "destination")
        for item in package.gallery.all():
            self.add(safe_local(item.image), item.caption or package.destination.name, "gallery")
        curated_attempts = 0
        for spot in package.sightseeing.all():
            self.add(safe_local(spot.image), spot.name, "sightseeing")
            # Use only the exact landmark name listed in this tour, and only
            # sources pre-curated in the site mapping; never broad search.
            key = f"{package.destination.name}|{spot.name}"
            if key in SOURCES and curated_attempts < 5 and len(self.candidates) < 9:
                curated_attempts += 1
                photo = self._commons_photo(SOURCES[key])
                if photo:
                    self.add(photo, spot.name, "sightseeing")
                    self.credits.append(spot.name + ": Wikimedia Commons curated image: " + SOURCES[key])
        for hotel in package.hotels.filter(include_in_pdf=True):
            self.add(safe_local(hotel.image), hotel.name, "hotel")
        # The cover image is already shown once. Never repeat it on the pages.
        from .cinematic_pdf import matched_photo
        cover, _ = matched_photo(package)
        if cover:
            sig = self._fingerprint(cover)
            if sig:
                self.used.add(sig)

    def select(self, context="", kind=""):
        available = [c for c in self.candidates if c["sig"] not in self.used
                     and (kind != "hotel" or c["kind"] == "hotel")]
        if kind != "hotel":
            available = [c for c in available if c["kind"] != "hotel"]
        if not available:
            return None

        context = (context or "").lower()
        def score(c):
            name = c["label"].lower().strip()
            words = [word for word in re.findall(r"[a-z]{4,}", name)
                     if word not in {"hotel", "photo", "image", "view", "travel", "india"}]
            exact = bool(name and name in context)
            matches = sum(word in context for word in words)
            bonus = 4 if kind == c["kind"] else 0
            return (int(exact) * 50 + matches * 9 + bonus,
                    1 if c["kind"] == "sightseeing" else 0)
        selected = max(available, key=score)
        self.used.add(selected["sig"])
        return selected["path"]
