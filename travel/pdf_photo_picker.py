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
from functools import lru_cache

from PIL import Image, ImageOps, ImageStat

# Scenic photo titles are a useful first guard, not a substitute for manual
# review of what is actually visible within an uploaded photograph.
NON_SCENIC = re.compile(
    r"\b(?:people|person|persons|portrait|selfie|selfies|wedding|couple|family|"
    r"tourists?|crowds?|models?|models?hoot|fashion|performers?|dancers?|"
    r"men|women|woman|children|child|boys?|girls?|faces?|headshots?|"
    r"rallies|protests?|groups?|ceremony|ceremonies|procession|"
    r"festival|carnival|kathakali|theyyam|performances?|dances?|onam|"
    r"costumes?|parade|spectators?|devotees?|boat races?)\b", re.I
)
SCENIC = re.compile(
    r"\b(?:fort|palace|mahal|temple|mandir|mosque|church|monument|"
    r"lake|river|beach|coast|waterfall|falls|mountain|hill|valley|"
    r"landscape|sunset|sunrise|architecture|skyline|garden|bridge|"
    r"street|bazaar|market|desert|dunes|forest|heritage|view|"
    r"panorama|scenic|aerial|cityscape|nightscape|gardens?|"
    r"haveli|cenotaph|mausoleum|thada|clock tower)\b", re.I
)

# Specific scene labels, not just city names, determine editorial suitability.
# These known file titles describe views *from* landmarks over dense buildings,
# not the landmarks themselves. They remain in the verified library for other
# uses, but must not displace attractive itinerary photographs.
GENERIC_URBAN = {
    "view of jaipur city from hawa mahal",
    "view from jaisalmer fort",
    "bluecityviewfrommehrangarhfort",
    "jodhpur city view from meherangarh fort",
    "view from mehrangarh fort",
    "mehrangarh fort overlooking the blue city",
    "gangtok city",
    "gangtok panoramic view",
    "guwahati city 02",
    "jammu city",
    "skyline of kathmandu",
    "kathmandu nepal",
    "the image of tirupati city from the hill of tirumala andhra pradesh",
    "kochi skyline",
}
SCENIC_SUBJECT = re.compile(
    r"\b(?:fort|palace|mahal|temple|mandir|shrine|mosque|church|monastery|dzong|"
    r"memorial|tomb|cenotaph|gopuram|ghat|ghats|lake|river|sea|beach|waterfall|"
    r"mountains?|himalaya|himalayas|valley|meadows?|tea gardens?|tea plantations?|"
    r"wetlands?|forest|backwaters?|bridge|lighthouse|island|gardens?|hills?|"
    r"desert|dunes|fishing nets|national park|landscape|sunset|sunrise)\b",
    re.I,
)
GOLDEN_HOUR = re.compile(r"\b(?:sunset|sunrise|evening|golden hour|dusk|twilight)\b", re.I)


def scene_title(value):
    value = urllib.parse.unquote(str(value or ""))
    value = re.sub(r"^File:", "", value, flags=re.I)
    value = re.sub(r"\.(?:jpe?g|png|webp)$", "", value, flags=re.I)
    return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))


@lru_cache(maxsize=1)
def visually_reviewed_photos():
    """Exact base-photo review; the HQ variant is checksum-linked to it."""
    from django.conf import settings
    try:
        path = Path(settings.BASE_DIR) / "travel/data/pdf_scenic_visual_review.json"
        return json.loads(path.read_text(encoding="utf-8")).get("photos", {})
    except (OSError, ValueError, TypeError):
        return {}


def scenic_tier(title):
    """0 = avoid dense generic urban views; 1 = other verified scenes;
    2 = recognisable landmarks or natural scenery.
    """
    name = scene_title(title)
    if name in GENERIC_URBAN or re.search(
            r"\b(?:city view from|view of .+ city from|cityscape|city skyline)\b", name):
        # Distinctive coastal and water-based city scenes remain eligible.
        if not re.search(r"\b(?:marine drive|sea|lake|river|waterfront|bridge)\b", name):
            return 0
    if SCENIC_SUBJECT.search(name):
        return 2
    return 1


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
        self.credit_by_path = {}
        self.repeat_counts = {}
        self._load(package, approved_route_photos)

    @staticmethod
    def _fingerprint(path):
        try:
            with Image.open(path) as image:
                image.verify()
            # A small base thumbnail may have a verified, larger version of
            # the same photograph. Assess the pixels actually printed, but
            # use the original checksum for deduplication and route approval.
            from .premium_cover import quality_source
            with Image.open(quality_source(path)) as image:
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

    def add(self, path, label, kind="destination", source_title=""):
        if not path:
            return
        path = Path(path)
        if NON_SCENIC.search(str(label or "")) or NON_SCENIC.search(path.stem):
            return
        reviewed = visually_reviewed_photos().get(path.name, {})
        if reviewed.get("tier") == -1:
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
        title = str(source_title or label or "")
        self.candidates.append(dict(path=path, label=str(label or ""), kind=kind, sig=sig,
                                    title=title,
                                    scenic_tier=reviewed.get("tier", scenic_tier(title)),
                                    twilight=bool(reviewed.get("twilight", GOLDEN_HOUR.search(scene_title(title))))))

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
        """Use only individually reviewed and destination-matched artwork.

        Partner cover URLs, gallery uploads, hotel and sightseeing uploads,
        and generic Commons search hits have not been visually approved for
        PDF use. Never silently promote those to print publication.
        """
        from .pdf_cover_refresh import cover_index
        index = cover_index()
        for image, credit in approved_route_photos:
            label = str(credit).split(": ", 1)[0] if Path(image).stem.startswith("scenic-") else Path(image).stem.replace("-", " ")
            row = index.get(Path(image).name, {})
            source = str(row.get("title") or "")
            if not source:
                match = re.search(r"commons\.wikimedia\.org/wiki/File:([^\s]+)", str(credit))
                source = match.group(1).rstrip(".") if match else label
            before = len(self.candidates)
            self.add(image, label, "destination", source_title=source)
            if credit and len(self.candidates) > before:
                self.credits.append(str(credit))
                self.credit_by_path[str(image)] = str(credit)

        # Owner-reviewed images are the only way to cover every page with
        # many *different* real photographs. Images appear only after the
        # admin has checked the actual scene and explicitly approved it.
        from .cinematic_pdf import approved_photo_matches_route
        for record in package.pdf_photos.filter(approved=True).order_by("order", "id"):
            if not record.photo_credit or not approved_photo_matches_route(
                package, {"depicted_place": record.depicted_place}
            ):
                continue
            path = safe_local(record.image)
            old_count = len(self.candidates)
            self.add(path, record.depicted_place, "destination")
            if len(self.candidates) > old_count:
                self.credits.append(record.photo_credit)
                self.credit_by_path[str(path)] = record.photo_credit

        # Images provided in the explicit PDF cover field are owner-selected.
        # matched_photo() includes only such a cover or a checksum-verified
        # licensed destination photo from the reviewed manifest. If a cover is
        # already part of approved_route_photos it is excluded by the usual
        # used-set logic below.
        from .cinematic_pdf import matched_photo
        cover, _ = matched_photo(package)
        if cover:
            sig = self._fingerprint(cover)
            if sig:
                self.used.add(sig)
                self.repeat_counts[sig] = 1

    def _add_commons_location_photos(self, cities, deadline_seconds=10):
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
        for city in cities[:2]:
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
                    with urllib.request.urlopen(req, timeout=2) as response:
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
            selected = sorted(choices.items(), key=priority)[:min(12, remaining + 3)]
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

    def reserve_cover(self, cover):
        """Reserve the final cover and all near-identical encodings of it."""
        self.used.clear()
        self.repeat_counts.clear()
        if not cover:
            return
        sig = self._fingerprint(cover)
        visual = self._visual_signature(cover)
        matching = {sig} if sig else set()
        for candidate in self.candidates:
            candidate_visual = self._visual_signature(candidate["path"])
            if (visual is not None and candidate_visual is not None
                    and (visual ^ candidate_visual).bit_count() <= 4):
                matching.add(candidate["sig"])
        self.used.update(matching)
        self.repeat_counts.update({value: 1 for value in matching})

    @property
    def unused_destination_count(self):
        return sum(c["sig"] not in self.used and c["kind"] != "hotel"
                   for c in self.candidates)

    def select(self, context="", kind="", allow_repeat=False):
        pool = [c for c in self.candidates
                if (c["kind"] == "hotel") == (kind == "hotel")]
        if kind != "hotel":
            # Do not fill spare pages with dense city views simply to obtain
            # a unique image. Reuse a verified attractive route photograph
            # when the suitable pool is exhausted. If none exists at all,
            # retain the valid route fallback rather than invent a photo.
            preferred = [c for c in pool if c.get("scenic_tier", 1) > 0]
            if preferred:
                pool = preferred
        available = [c for c in pool if c["sig"] not in self.used]
        repeating = False
        if not available and allow_repeat:
            available = pool
            repeating = True
        if not available:
            return None

        context = (context or "").lower()
        # On general information pages a real sunset/evening scene takes
        # precedence. Detailed day and attraction pages still favour relevance.
        detailed = "day-wise" in context or "sightseeing" in context
        from .premium_cover import strip_native_width
        def score(c):
            name = c["label"].lower().strip()
            subject = scene_title(c.get("title", name))
            words = [word for word in re.findall(r"[a-z]{4,}", name + " " + subject)
                     if word not in {"hotel", "photo", "image", "view", "travel", "india"}]
            exact = bool(name and name in context)
            matches = sum(word in context for word in set(words))
            bonus = 4 if kind == c["kind"] else 0
            twilight = int(bool(c.get("twilight", GOLDEN_HOUR.search(subject))))
            relevance = int(exact) * 50 + matches * 9 + bonus
            order = (relevance, twilight) if detailed else (twilight, relevance)
            return (c.get("scenic_tier", 1), *order,
                    1 if c["kind"] == "sightseeing" else 0,
                    strip_native_width(str(c['path'])))
        if repeating:
            selected = max(available, key=lambda c: (-self.repeat_counts.get(c["sig"], 0), *score(c)))
        else:
            selected = max(available, key=score)
        self.used.add(selected["sig"])
        if hasattr(self, "repeat_counts"):
            self.repeat_counts[selected["sig"]] = self.repeat_counts.get(selected["sig"], 0) + 1
        return selected["path"]

