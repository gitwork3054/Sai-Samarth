"""Destination-accurate, no-repeat illustration selection for PDF brochures.

Images are taken from the selected package's own media, approved destination
manifest, and named Commons illustrations explicitly curated for its sightseeing.
Nothing is generated or guessed from unrelated nearby destinations.
"""
import hashlib
import html
import json
import re
import time
import tempfile
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from PIL import Image, ImageOps, ImageStat

# Scenic photo titles are a useful first guard, not a substitute for manual
# review of what is actually visible within an uploaded photograph.
NON_SCENIC = re.compile(
    r"\b(?:people|person|persons|portrait|selfie|selfies|wedding|couple|family|"
    r"tourists?|crowds?|models?|models?hoot|fashion|performers?|dancers?|"
    r"men|women|woman|children|child|boys?|girls?|faces?|headshots?|"
    r"rallies|protests?|groups?|ceremony|ceremonies|procession)\b", re.I
)
SCENIC = re.compile(
    r"\b(?:fort|palace|mahal|temple|mandir|mosque|church|monument|"
    r"lake|river|beach|coast|waterfall|falls|mountain|hill|valley|"
    r"landscape|sunset|sunrise|architecture|skyline|garden|bridge|"
    r"street|bazaar|market|desert|dunes|forest|heritage|view|"
    r"panorama|scenic|aerial|cityscape|nightscape|gardens?|"
    r"haveli|cenotaph|mausoleum|thada|clock tower)\b", re.I
)

from .cinematic_pdf import safe_local, fetch_trusted_photo
from .curated_photos import SOURCES, photo_url


class TourPhotoPicker:
    def __init__(self, package, approved_route_photos):
        self.package = package
        self.candidates = []
        self.seen = set()
        self.seen_visual = []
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

    @staticmethod
    def _visual_signature(path):
        try:
            with Image.open(path) as img:
                # Difference hash recognizes many resized/re-encoded copies.
                grey = ImageOps.exif_transpose(img).convert("L").resize((9, 8))
                if ImageStat.Stat(grey).stddev[0] < 3:
                    return None
                pixels = list(grey.getdata())
            return sum((1 << (y * 8 + x)) for y in range(8) for x in range(8)
                       if pixels[y * 9 + x] > pixels[y * 9 + x + 1])
        except (OSError, ValueError):
            return None

    def add(self, path, label, kind="destination"):
        if not path:
            return
        path = Path(path)
        if NON_SCENIC.search(str(label or "")) or NON_SCENIC.search(path.stem):
            return
        sig = self._fingerprint(path)
        if not sig or sig in self.seen:
            return
        visual = self._visual_signature(path)
        if visual is not None and any((visual ^ seen).bit_count() <= 4
                                      for seen in self.seen_visual):
            return
        self.seen.add(sig)
        if visual is not None:
            self.seen_visual.append(visual)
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
        if not filename.startswith("File:") or NON_SCENIC.search(filename):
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
        # These uploaded photos belong to this specific package or its exact
        # destination, and their file contents must pass resolution checks.
        self.add(safe_local(package.cover_image), package.title, "gallery")
        self.add(safe_local(package.destination.image), package.destination.name, "destination")
        # The website may use a remote Wikimedia image instead of an
        # ImageField. Reuse it only from an explicitly trusted photo host.
        from .cinematic_pdf import TRUSTED
        url = str(package.cover_url or "")
        parsed = urllib.parse.urlparse(url)
        # Imported partner records sometimes point at the WRONG state
        # (Himachal's old card URL is literally named "Kedarnath_Uttarakhand").
        # Only use a URL when its image filename explicitly names a city
        # from this tour, or an exact destination name.
        image_label = urllib.parse.unquote(parsed.path).casefold().replace("_", " ")
        possible_places = [
            str(package.destination.name or "").casefold(),
            *[str(day.stay or "").casefold() for day in package.itinerary.all()],
            *[str(day.title or "").casefold() for day in package.itinerary.all()],
        ]
        exact_places = [place for place in possible_places
                        if len(place) >= 4 and place not in ("himachal packages",)]
        if (parsed.scheme == "https" and parsed.hostname in TRUSTED
                and any(place in image_label for place in exact_places)):
            self.add(fetch_trusted_photo(url), package.title, "destination")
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
                # Wikimedia API metadata endpoint is sometimes unreachable
                # on Render. The curated direct URL is deterministic and
                # from the exact reviewed file page; try it before the API.
                photo = (fetch_trusted_photo(photo_url(package.destination.name, spot.name))
                         or self._commons_photo(SOURCES[key]))
                if photo:
                    self.add(photo, spot.name, "sightseeing")
                    self.credits.append(spot.name + ": Wikimedia Commons curated image: " + SOURCES[key])
        # Gather other curated photographs of the *same* destination,
        # even where that attraction has no dedicated Sightseeing record.
        # Each curated key was reviewed for its named destination.
        destination = str(package.destination.name or "").strip()
        route_cities = {
            str(step.get("city", "")).strip()
            for step in (package.source_details or {}).get("route", [])
            if isinstance(step, dict) and step.get("city")
        }
        route_cities.update(str(day.stay or "").strip() for day in package.itinerary.all())
        # Imported group itineraries often have a broad destination label
        # (e.g. "Himachal Packages"), while days identify exact cities.
        # Only accept complete city names explicitly listed in the curated
        # tourism photo catalogue, never a guessed neighboring destination.
        known_catalog_cities = {key.partition("|")[0].casefold() for key in SOURCES}
        day_text = " ".join(str(day.title or "") + " " + str(day.stay or "")
                            for day in package.itinerary.all()).casefold()
        for candidate in known_catalog_cities:
            if len(candidate) >= 4 and re.search(
                r"(?<![a-z])" + re.escape(candidate) + r"(?![a-z])", day_text
            ):
                route_cities.add(candidate)
        known_cities = {place.casefold() for place in route_cities if len(place) > 3}
        if destination:
            known_cities.add(destination.casefold())
        # Avoid city guesses from broad state labels; a route stop or destination
        # must match the curated city name *exactly*.
        for key, photo_page in SOURCES.items():
            city, _, landmark = key.partition("|")
            if not landmark or city.casefold() not in known_cities:
                continue
            if len([c for c in self.candidates if c["kind"] != "hotel"]) >= 15:
                break
            # A few remote calls at most; further images can be uploaded by admin.
            if curated_attempts >= 12:
                break
            curated_attempts += 1
            item = (fetch_trusted_photo(photo_url(city, landmark))
                    or self._commons_photo(photo_page))
            if item:
                self.add(item, landmark, "sightseeing")
                self.credits.append(landmark + ": " + photo_page)

        # When a destination still lacks enough photos, find strictly named
        # location photos on Wikimedia Commons rather than repeating a picture.
        # The search is only for a real, curated destination/city, never for
        # an unverified title fragment or an unrelated regional substitute.
        if known_cities and len(self.candidates) < 15:
            # Search the actual destination, even if it has no pre-curated
            # record. Route cities are only accepted when specifically named
            # by this tour, not guessed from broad regions.
            preferred = str(package.destination.name or "").strip().casefold()
            query_cities = ([preferred] if preferred and len(preferred) >= 4 else [])
            query_cities.extend(city for city in sorted(known_cities)
                                if city != preferred and len(city) >= 4)
            self._add_commons_location_photos(query_cities, deadline_seconds=16)
        for hotel in package.hotels.filter(include_in_pdf=True):
            self.add(safe_local(hotel.image), hotel.name, "hotel")
        # The cover image is already shown once. Never repeat it on the pages.
        from .cinematic_pdf import matched_photo
        cover, _ = matched_photo(package)
        if cover:
            sig = self._fingerprint(cover)
            if sig:
                self.used.add(sig)

    def _add_commons_location_photos(self, cities, deadline_seconds=16):
        """Collect a sufficiently large set of verified, unique local scenery.

        Wikimedia file search returns metadata in one request. Download promising
        scenic matches concurrently rather than serially: the old sequential
        2s API + 4s photo requests often exhausted the entire 12s budget
        after just two or three photos. Destination and license are checked
        *before* any photo is downloaded.
        """
        if not cities:
            return
        end_at = time.monotonic() + deadline_seconds
        target = 17  # cover plus at most 14 non-cover PDF pages
        for city in cities[:3]:
            if time.monotonic() >= end_at or len(self.candidates) >= target:
                break
            city = str(city).strip()
            if len(city) < 4:
                continue
            pattern = re.compile(r"(?<![A-Za-z])" + re.escape(city) + r"(?![A-Za-z])", re.I)
            # Search city and scenery, not people. Searches are merged and
            # de-duplicated by title, then capped to prevent slow downloads.
            search_terms = (
                f'intitle:"{city}" (fort OR palace OR landscape OR lake OR temple)',
                f'intitle:"{city}" (view OR street OR architecture OR sunset OR mountain)',
                f'intitle:"{city}"',
            )
            choices = {}
            for term in search_terms:
                if time.monotonic() >= end_at:
                    break
                params = urllib.parse.urlencode({
                    "action": "query", "format": "json", "generator": "search",
                    "gsrsearch": term, "gsrnamespace": "6", "gsrlimit": "50",
                    "prop": "imageinfo", "iiprop": "url|size|extmetadata",
                    "iiurlwidth": "1600",
                })
                req = urllib.request.Request(
                    "https://commons.wikimedia.org/w/api.php?" + params,
                    headers={"User-Agent": "SaiSamarthHolidays-PDF/1.0 (scenic destination photos)"}
                )
                try:
                    with urllib.request.urlopen(req, timeout=4) as response:
                        pages = json.load(response).get("query", {}).get("pages", {})
                except (OSError, ValueError, TimeoutError):
                    continue
                for entry in pages.values():
                    title = str(entry.get("title", ""))
                    if not pattern.search(title) or NON_SCENIC.search(title):
                        continue
                    if not SCENIC.search(title) or not title.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                        continue
                    if any(word in title.lower() for word in (
                        "map", "logo", "poster", "signboard", "stamp", "advert",
                        "flag", "diagram", "ticket", "document", "brochure"
                    )):
                        continue
                    info = (entry.get("imageinfo") or [{}])[0]
                    if min(info.get("width", 0), info.get("height", 0)) < 800:
                        continue
                    metadata = info.get("extmetadata", {})
                    caption = re.sub(r"<[^>]+>", " ",
                        metadata.get("ImageDescription", {}).get("value", ""))[:500]
                    if NON_SCENIC.search(caption):
                        continue
                    license_label = re.sub(r"<[^>]*>", "",
                        metadata.get("LicenseShortName", {}).get("value", "")
                    ).strip().lower()
                    if not license_label.startswith(("cc by", "cc0", "public domain")):
                        continue
                    url = info.get("thumburl") or info.get("url")
                    if not url or urllib.parse.urlparse(url).hostname != "upload.wikimedia.org":
                        continue
                    choices[title] = (url, license_label)

            def priority(item):
                title = item[0].lower()
                keywords = ("fort", "palace", "lake", "waterfall", "mountain",
                            "sunset", "architecture", "heritage", "river",
                            "garden", "temple", "cityscape", "landscape")
                return (-sum(keyword in title for keyword in keywords), title)

            # Network I/O runs concurrently, while image dedupe and credit
            # bookkeeping stay in this thread. Missing/slow remote sources
            # must never turn an itinerary PDF into a server error.
            remaining = max(0, target - len(self.candidates))
            selected = sorted(choices.items(), key=priority)[:min(22, remaining + 8)]
            if not selected:
                continue
            try:
                with ThreadPoolExecutor(max_workers=6) as pool:
                    futures = {pool.submit(fetch_trusted_photo, url): (title, license_label)
                               for title, (url, license_label) in selected}
                    for task in as_completed(futures):
                        try:
                            photo = task.result()
                        except Exception:
                            continue
                        if not photo or len(self.candidates) >= target:
                            continue
                        title, license_label = futures[task]
                        label = title.removeprefix("File:").rsplit(".", 1)[0].replace("_", " ")
                        before = len(self.candidates)
                        self.add(photo, label, "destination")
                        if len(self.candidates) > before:
                            self.credits.append(
                                f"{label}: Wikimedia Commons ({license_label}) - "
                                f"https://commons.wikimedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}"
                            )
            except (OSError, RuntimeError):
                continue

    @property
    def unused_destination_count(self):
        return sum(c["sig"] not in self.used and c["kind"] != "hotel"
                   for c in self.candidates)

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
