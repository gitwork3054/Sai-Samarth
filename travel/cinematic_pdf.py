"""Destination-specific cinematic itinerary brochures for Sai Samarth Holidays.

Uses the selected tour's actual route, day plan, price, hotel options, inclusions,
exclusions and conditions. Never substitutes unrelated destination photography.
"""
import hashlib
import json
import html
import io
import re
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from django.conf import settings
from PIL import Image as PILImage, ImageOps
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

from .curated_photos import SOURCES, photo_url
from .pdf import _fonts, _logo

W, H = 450, 675
LEFT, RIGHT = 27, 423
CARD_W = RIGHT - LEFT
INK = colors.HexColor("#1A1A30")
TOP = colors.HexColor("#29253F")
CARD = colors.HexColor("#303047")
WHITE = colors.HexColor("#FFF9F2")
MUTED = colors.HexColor("#C2BBCD")
ORANGE = colors.HexColor("#F28B5D")
LINE = colors.HexColor("#4D485E")
TRUSTED = {"upload.wikimedia.org", "akhilbharat.in"}
HOME = "https://www.saisamarthholidays.com/"


def txt(value):
    return str(value or "").strip()


def inr(value):
    n = int(value or 0)
    t = str(abs(n))
    a, b = t[:-3], t[-3:]
    result = ""
    while len(a) > 2:
        result = "," + a[-2:] + result
        a = a[:-2]
    return ("-" if n < 0 else "") + "₹" + (a + result + "," if len(t) > 3 else "") + b


def safe_local(field):
    if not field:
        return None
    try:
        path = Path(field.path)
        if path.is_file():
            return path
    except (AttributeError, OSError, NotImplementedError, ValueError):
        pass
    return None


def fetch_trusted_photo(url):
    parsed = urlparse(txt(url))
    if parsed.scheme != "https" or parsed.hostname not in TRUSTED:
        return None
    folder = Path(tempfile.gettempdir()) / "sai-samarth-pdf-cache"
    folder.mkdir(exist_ok=True)
    dest = folder / (hashlib.sha256(url.encode()).hexdigest() + ".jpg")
    if dest.is_file() and dest.stat().st_size > 2000:
        return dest
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "SaiSamarth-CataloguePDF/1.0"})
        with urllib.request.urlopen(req, timeout=4) as response:
            if urlparse(response.geturl()).hostname not in TRUSTED:
                return None
            raw = response.read(7 * 1024 * 1024 + 1)
        if len(raw) > 7 * 1024 * 1024:
            return None
        with PILImage.open(io.BytesIO(raw)) as image:
            fixed = ImageOps.exif_transpose(image).convert("RGB")
            fixed.thumbnail((1800, 1800), PILImage.Resampling.LANCZOS)
            fixed.save(dest, "JPEG", quality=88, optimize=True)
        return dest
    except Exception:
        return None



REGION_FALLBACKS = {
    "Andaman & Nicobar": "Port Blair",
    "Andaman Islands": "Port Blair",
    "Rajasthan": "Jaipur",
    "Gujarat": "Dwarka",
    "Himachal Pradesh": "Shimla",
    "Jammu & Kashmir": "Srinagar",
    "Kashmir": "Srinagar",
    "Karnataka": "Mysore",
    "Kerala": "Cochin",
    "North East India": "Guwahati",
    "Odisha": "Bhubaneswar",
    "Uttar Pradesh": "Ayodhya",
    "Uttarakhand": "Corbett National Park",
    "West Bengal & Sikkim": "Gangtok",
    "Sikkim": "Gangtok",
    "Delhi / Agra / Rajasthan": "Agra",
    "Tamil Nadu": "Chennai",
    "Delhi": "Delhi",
    "Punjab": "Amritsar",
    "Goa": "Goa",
    "Ladakh": "Ladakh",
    "Maharashtra": "Mumbai",
}


def approved_photo_matches_route(package, item):
    """Avoid treating a photograph of one city as any city in its state."""
    depicted = txt(item.get("depicted_place"))
    if not depicted:
        return True
    route = (package.source_details or {}).get("route") or []
    places = [txt(package.title), txt(package.destination.name)]
    places.extend(txt(step.get("city")) for step in route if isinstance(step, dict))
    places.extend(txt(day.title) + " " + txt(day.stay) + " " + txt(day.description) for day in package.itinerary.all())
    places.extend(txt(spot.name) for spot in package.sightseeing.all())
    text = " ".join(places).casefold()
    return bool(re.search(r"(?<![a-z])" + re.escape(depicted.casefold()) +
                          r"(?![a-z])", text))


def packaged_destination_photo(package):
    """Select only a reviewed, licensed destination photo belonging to the tour.

    No unreviewed cover_url, Wikimedia search result, generic homepage
    carousel photo, or automated filename match is ever shown in a brochure.
    """
    index_file = Path(settings.BASE_DIR) / "travel/data/pdf_destination_photos.json"
    if not index_file.is_file():
        return None, None
    try:
        catalog = json.loads(index_file.read_text(encoding="utf-8"))
        photos = catalog.get("photos") or {}
    except (OSError, ValueError, TypeError):
        return None, None
    if not catalog.get("approved_cover_count"):
        return None, None
    route = (package.source_details or {}).get("route") or []
    stops = [txt(step.get("city")) for step in route if isinstance(step, dict) and step.get("city")]
    stays = [txt(day.stay) for day in package.itinerary.all() if day.stay]
    destination = package.destination
    dest_name = txt(destination.name)
    state_name = txt(destination.state_or_country)
    title = txt(package.title).casefold()
    # Where the tour title names a city on the actual route, use that
    # distinctive city rather than a broad state-level tourism photo.
    route_named_in_title = [city for city in stops + stays
                            if len(city) >= 4 and city.casefold() in title]
    # State-level, manually configured trips should show their named state,
    # not an incidental Delhi transit stop from a multi-state route.
    imported = (package.source_details or {}).get("catalogue_kind") == "domestic_private_van"
    if imported:
        suggested = route_named_in_title + stops + stays + [dest_name, state_name]
    else:
        named = [dest_name] if dest_name and dest_name.casefold() in title else []
        suggested = route_named_in_title + named + [dest_name] + stays + stops + [state_name]
    # Do not substitute the best-known city of a state for a route that
    # never visits it. E.g. Jodhpur is not a Jaipur brochure and Munnar is
    # not a generic Kochi tour. Only explicitly named destinations/stops are
    # eligible for the PDF cover.

    seen = set()
    base = Path(settings.BASE_DIR).resolve()
    photo_root = (base / "static/img/pdf_destinations").resolve()
    for name in suggested:
        key = txt(name)
        if not key or key.casefold() in seen:
            continue
        seen.add(key.casefold())
        item = photos.get(key)
        if not item or item.get("cover_review_status") != "approved":
            continue
        if not approved_photo_matches_route(package, item):
            continue
        source = txt(item.get("source_url"))
        licence = txt(item.get("license"))
        licence_link = txt(item.get("license_url"))
        if not source.startswith("https://commons.wikimedia.org/wiki/File:"):
            continue
        if not (licence.lower().startswith(("cc by", "cc0", "public domain"))):
            continue
        relative = Path(item.get("file") or "")
        path = (base / relative).resolve()
        try:
            if not path.is_relative_to(photo_root) or not path.is_file():
                continue
            expected_sha = txt(item.get("sha256"))
            if not expected_sha or hashlib.sha256(path.read_bytes()).hexdigest() != expected_sha:
                continue
        except (OSError, ValueError):
            continue
        author = txt(item.get("photographer")) or "Wikimedia Commons contributor"
        credit = (f"{author} / Wikimedia Commons ({licence}). Image source: {source}. "
                  "Adaptation: resized and cropped for the booklet cover.")
        if licence_link:
            credit += f" Licence: {licence_link}."
        return path, credit
    return None, None


def matched_photo(package):
    """Use the owner's explicitly chosen PDF cover, then approved destination art."""
    chosen = safe_local(package.pdf_cover_image)
    if chosen and package.pdf_cover_verified:
        return chosen, "Cover photograph approved by Sai Samarth Holidays."
    library_path, library_credit = packaged_destination_photo(package)
    if library_path:
        return library_path, library_credit
    # Explicit staff-reviewed manual artwork is allowed as an exception;
    # never auto-use unreviewed uploads, stock galleries or tour cover URLs.
    details = package.source_details or {}
    if details.get("pdf_cover_approved") is True and details.get("pdf_cover_credit"):
        for field in (package.cover_image, package.destination.image):
            file = safe_local(field)
            if file:
                return file, txt(details["pdf_cover_credit"])
    # A matching photo is optional; a clean Sai Samarth brand-colour cover
    # is much better than a misleading destination photograph.
    return None, None



def verified_route_photos(package):
    """Return photos for actual itinerary stops, only when approved and checksum-verified.

    Do not substitute nearby towns or plausible-looking destinations. One matching,
    vetted image is better than a gallery of unrelated photographs.
    """
    photos = []
    used = set()

    def add(path, credit=""):
        if path and str(path) not in used:
            photos.append((path, credit))
            used.add(str(path))

    cover, credit = matched_photo(package)
    add(cover, credit)
    manifest = Path(settings.BASE_DIR) / "travel/data/pdf_destination_photos.json"
    try:
        catalog = json.loads(manifest.read_text(encoding="utf-8")).get("photos", {})
    except (OSError, ValueError, TypeError):
        from .pdf_scenic_library import supplemental_route_photos
        return photos + supplemental_route_photos(package)

    # Include places documented in this actual tour, not regions chosen by keyword.
    stops = []
    for row in (package.source_details or {}).get("route", []):
        if isinstance(row, dict) and row.get("city"):
            stops.append(txt(row["city"]))
    stops.extend(txt(day.stay) for day in package.itinerary.all() if day.stay)
    stops.append(txt(package.destination.name))

    # Many imported group packages have no stored overnight city and use a
    # broad region as their Destination. Recognise ONLY exact approved place
    # names explicitly named in the tour title or its day headings. This
    # recovers genuine Port Blair, Ayodhya, Mussoorie, Mysore, etc. photographs
    # without guessing a nearby attraction or borrowing an unrelated region.
    tour_text = " ".join([txt(package.title)] + [
        txt(day.title) for day in package.itinerary.all()
    ]).casefold()
    for city in catalog:
        if len(city) < 4:
            continue
        if re.search(r"(?<![a-z])" + re.escape(city.casefold()) + r"(?![a-z])", tour_text):
            stops.append(city)
    for stop in stops:
        item = next((value for name, value in catalog.items()
                     if stop.casefold() == name.casefold()), None)
        if not item or item.get("cover_review_status") != "approved":
            continue
        if not approved_photo_matches_route(package, item):
            continue
        rel = item.get("file", "")
        if not rel.startswith("static/img/pdf_destinations/"):
            continue
        image_path = Path(settings.BASE_DIR) / rel
        if not image_path.is_file():
            continue
        try:
            sha = item.get("sha256")
            if not sha or hashlib.sha256(image_path.read_bytes()).hexdigest() != sha:
                continue
        except OSError:
            continue
        attribution = (txt(item.get("photographer")) + " / Wikimedia Commons, " +
                       txt(item.get("license")) + ". " + txt(item.get("source_url")))
        add(image_path, attribution)
    from .pdf_scenic_library import supplemental_route_photos
    for path, credit in supplemental_route_photos(package):
        add(path, credit)
    return photos


def photo_focal_point(photo):
    """Keep a photographed landmark visible when a landscape photo is cropped.

    Most destinations use the image center. Reviewed covers may include
    cover_focus_x/cover_focus_y in their photographic attribution metadata.
    """
    if not photo:
        return 0.5, 0.5
    try:
        index = Path(settings.BASE_DIR) / "travel/data/pdf_destination_photos.json"
        catalog = json.loads(index.read_text(encoding="utf-8")).get("photos", {})
        match = next(
            (item for item in catalog.values()
             if Path(item.get("file", "")).name == Path(photo).name
             and item.get("cover_review_status") == "approved"), None
        )
        if match:
            x = float(match.get("cover_focus_x", 0.5))
            y = float(match.get("cover_focus_y", 0.5))
            return max(0.05, min(0.95, x)), max(0.05, min(0.95, y))
    except (OSError, ValueError, TypeError, StopIteration):
        pass
    return 0.5, 0.5


def photo_overlay_image():
    """Continuous transparency gradient without visible PDF stripe seams.

    The reference brochure uses navy photo scrims, a darker lower title area
    and extra contrast under oversized destination lettering. Draw this as a
    single RGBA image instead of stacked vector strips to avoid banding.
    """
    height = int(H*2)
    veil = PILImage.new("RGBA", (2, height))
    pixels = veil.load()
    for row in range(height):
        y = H - row/2.0
        top = .16 * max(0.0, min(1.0, (y-480.0)/195.0))**1.15
        headline = .14 * max(0.0, 1.0-abs(y-360.0)/175.0)
        lower = .54 * max(0.0, min(1.0, (265.0-y)/175.0))**.7
        alpha = round(255*min(.79, .12+top+headline+lower))
        pixels[0,row] = (26, 26, 48, alpha)
        pixels[1,row] = (26, 26, 48, alpha)
    return ImageReader(veil)


def text_style(name, size=9, leading=14, color=WHITE, bold=False):
    return ParagraphStyle(name, fontName="TripBold" if bold else "TripRegular",
                          fontSize=size, leading=leading, textColor=color, splitLongWords=True)


class Brochure:
    def __init__(self, package, site, customization=None):
        _fonts()
        self.p, self.site = package, site
        self.customization = customization
        self.buf = io.BytesIO()
        self.c = canvas.Canvas(self.buf, pagesize=(W, H), pageCompression=1)
        self.c.setTitle(f"{package.title} | Sai Samarth Holidays")
        self.c.setAuthor(site.brand_name)
        self.photo, self.credit = matched_photo(package)
        self.photos = verified_route_photos(package)
        self._page_photo = None
        self.logo = _logo(site)
        self.page = 0
        self.section = ("YOUR JOURNEY", "Discover your journey", "")
        self.y = 0
        self.body = text_style("body", 8.8, 14)
        self.small = text_style("small", 7.6, 11.4, MUTED)
        self.heading = text_style("heading", 14.8, 19, ORANGE, True)
        self.section_title = text_style("section", 24, 29, WHITE, True)
        self.section_subtitle = text_style("intro", 8.8, 14, MUTED)

    def draw_text(self, words, x, top, style, width):
        safe = html.escape(txt(words), quote=False).replace("\n", "<br/>")
        para = Paragraph(safe, style)
        _, height = para.wrap(width, 20000)
        if top is not None:
            para.drawOn(self.c, x, top-height)
        return height

    def logo_box(self):
        c = self.c
        c.setFillColor(WHITE)
        c.roundRect(324, 608, 100, 41, 11, fill=1, stroke=0)
        if self.logo:
            try:
                c.drawImage(self.logo, 333, 612, width=82, height=32,
                            preserveAspectRatio=True, anchor="c", mask="auto")
                return
            except Exception:
                pass
        c.setFillColor(INK)
        c.setFont("TripBold", 10)
        c.drawCentredString(374, 635, "SAI SAMARTH")
        c.setFont("TripRegular", 6)
        c.drawCentredString(374, 623, "HOLIDAYS")

    def arches(self):
        c = self.c
        c.saveState()
        c.setStrokeColor(ORANGE)
        if hasattr(c, "setStrokeAlpha"):
            c.setStrokeAlpha(.055)
        c.setLineWidth(.7)
        for x in range(-24, 525, 68):
            for n in range(5):
                radius = 34-n*5
                p = c.beginPath()
                p.moveTo(x-radius, 466)
                p.lineTo(x-radius, 583)
                p.curveTo(x-radius, 617+n*3, x+radius, 617+n*3, x+radius, 583)
                p.lineTo(x+radius, 466)
                c.drawPath(p)
        c.restoreState()

    def cover(self):
        c = self.c
        self.page = 1
        c.setFillColor(INK)
        c.rect(0, 0, W, H, fill=1, stroke=0)
        if self.photo:
            try:
                with PILImage.open(self.photo) as source:
                    rgb=ImageOps.exif_transpose(source).convert("RGB")
                    iw,ih=rgb.size
                    ratio=max(W/iw,H/ih)
                    cw,ch=iw*ratio,ih*ratio
                    # ImageReader supports JPG, PNG and WEBP without an
                    # unsupported ReportLab file-extension decoder.
                    focus_x, focus_y = photo_focal_point(self.photo)
                    offset_x = min(0, max(W-cw, W/2 - focus_x*cw))
                    offset_y = min(0, max(H-ch, H/2 - focus_y*ch))
                    c.drawImage(ImageReader(rgb), offset_x, offset_y,
                                width=cw, height=ch)
            except Exception:
                pass
        else:
            c.setFillColor(colors.HexColor("#6A3955"))
            c.rect(0, 0, W, H, fill=1, stroke=0)
            c.setFillColor(colors.HexColor("#EE8460"))
            c.circle(350, 365, 155, fill=1, stroke=0)
        # A smooth midnight-blue image scrim, without harsh horizontal seams.
        # Leave the photo vivid while retaining a strong editorial text panel.
        c.drawImage(photo_overlay_image(), 0, 0, width=W, height=H,
                    mask="auto")
        # Fine architectural arches are the recurring pattern of the series.
        self.arches()
        self.logo_box()
        c.saveState()
        c.setFillColor(INK)
        if hasattr(c, "setFillAlpha"):
            c.setFillAlpha(.48)
        c.setFont("TripRegular", 11)
        c.drawCentredString(W/2+1.0, 561, "EXPLORE WITH SAI SAMARTH")
        c.restoreState()
        c.setFillColor(WHITE)
        c.setFont("TripRegular", 11)
        c.drawCentredString(W/2, 562, "EXPLORE WITH SAI SAMARTH")
        place = txt(self.p.destination.name or self.p.destination.state_or_country).upper()
        if len(place) > 25:
            place = txt(self.p.destination.name).upper()
        parts = [place]
        if len(place) > 16:
            terms = place.replace(" / ", " ").split()
            if len(terms) > 1:
                half = max(1, (len(terms)+1)//2)
                parts = [" ".join(terms[:half]), " ".join(terms[half:])]
        for idx, title in enumerate(parts[:2]):
            size = 103 if len(parts)==1 else 78
            while size > 24 and pdfmetrics.stringWidth(title, "TripBold", size) > W-26:
                size -= 1.6
            c.saveState()
            c.setFillColor(INK)
            if hasattr(c, "setFillAlpha"):
                c.setFillAlpha(.54)
            c.setFont("TripBold", size)
            c.drawCentredString(W/2+1.4, 378.6 - idx*82, title)
            c.restoreState()
            c.setFillColor(WHITE)
            c.setFont("TripBold", size)
            c.drawCentredString(W/2, 380 - idx*82, title)
        c.setStrokeColor(ORANGE)
        c.setLineWidth(2)
        c.line(LEFT, 176, LEFT+47, 176)
        self.draw_text(self.p.title, LEFT, 164, text_style("cover-name", 18, 22, WHITE, True), CARD_W)
        c.setFillColor(WHITE)
        c.setFont("TripRegular", 8)
        c.drawString(LEFT, 77, txt(self.p.duration_label).upper())
        code = (self.p.source_details or {}).get("original_code") or self.p.tour_code or ""
        c.setFont("TripBold", 8)
        c.drawRightString(RIGHT, 77, code)
        c.setStrokeColor(MUTED)
        c.line(LEFT, 62, RIGHT, 62)
        c.setFont("TripRegular", 8)
        c.drawString(LEFT, 42, "YOUR DESTINATION. YOUR STORY.")
        c.drawRightString(RIGHT, 42, "SAI SAMARTH HOLIDAYS")
        c.showPage()

    def scenic_footer(self):
        """Reference-inspired destination photo strip with a transparent navy veil."""
        if not self.photos and not self._page_photo:
            return
        photo = self._page_photo or self.photos[(self.page - 2) % len(self.photos)][0]
        try:
            with PILImage.open(photo) as image:
                rgb = ImageOps.exif_transpose(image).convert("RGB")
                # Print resolution remains crisp but the PDF stays manageable.
                band = ImageOps.fit(rgb, (1600, 530), method=PILImage.Resampling.LANCZOS)
                self.c.drawImage(ImageReader(band), 0, 35, width=W, height=150)
                self.c.saveState()
                self.c.setFillColor(INK)
                if hasattr(self.c, "setFillAlpha"):
                    self.c.setFillAlpha(.23)
                self.c.rect(0, 35, W, 150, stroke=0, fill=1)
                self.c.restoreState()
        except (OSError, ValueError):
            return

    def begin_page(self, kicker, headline, subtitle, continuation=False):
        if self.page >= 2:
            self.c.showPage()
        self.page += 1
        if not continuation:
            self.section = (kicker, headline, subtitle)
        c = self.c
        c.setFillColor(INK)
        c.rect(0, 0, W, H, fill=1, stroke=0)
        c.setFillColor(TOP)
        c.rect(0, 465, W, 210, fill=1, stroke=0)
        self.scenic_footer()
        self.arches()
        self.logo_box()
        c.setFillColor(ORANGE)
        c.setFont("TripBold", 8.5)
        c.drawString(LEFT, 629, (kicker+" / CONTINUED" if continuation else kicker).upper())
        self.draw_text(headline, LEFT, 599, self.section_title, CARD_W)
        self.draw_text(subtitle, LEFT, 536, self.section_subtitle, CARD_W)
        c.setStrokeColor(ORANGE)
        c.line(LEFT, 35, RIGHT, 35)
        c.setFillColor(MUTED)
        c.setFont("TripRegular", 7)
        c.drawString(LEFT, 21, "SAI SAMARTH HOLIDAYS  /  ITINERARY")
        c.setFillColor(ORANGE)
        c.setFont("TripBold", 7)
        c.drawRightString(RIGHT, 21, f"{self.page:02d}")
        self.y = 448
        self._page_photo = None

    def next_page(self):
        self.begin_page(*self.section, continuation=True)

    def card_height(self, headline, body, subtitle="", footnote=""):
        inside = CARD_W-36
        title_h = self.draw_text(headline, 0, None, self.heading, inside)
        body_h = self.draw_text(body or "Details confirmed when booking.", 0, None, self.body, inside)
        sub_h = self.draw_text(subtitle, 0, None, self.small, inside) if subtitle else 0
        foot_h = self.draw_text(footnote, 0, None, self.small, inside) if footnote else 0
        return 57 + title_h + body_h + (sub_h+6 if subtitle else 0) + (foot_h+10 if footnote else 0)

    def draw_card(self, eyebrow, headline, body, subtitle="", footnote=""):
        h = self.card_height(headline, body, subtitle, footnote)
        if self.y-h < 145:
            self.next_page()
        x, top = LEFT, self.y
        c = self.c
        c.setFillColor(CARD)
        c.setStrokeColor(ORANGE)
        c.setLineWidth(.65)
        c.roundRect(x, top-h, CARD_W, h, 12, fill=1, stroke=1)
        c.setFillColor(ORANGE)
        c.setFont("TripBold", 8)
        c.drawString(x+17, top-21, eyebrow.upper()[:65])
        cursor = top-30
        cursor -= self.draw_text(headline, x+17, cursor, self.heading, CARD_W-35)+7
        if subtitle:
            cursor -= self.draw_text(subtitle, x+17, cursor, self.small, CARD_W-35)+7
        cursor -= self.draw_text(body or "Details confirmed when booking.",
                                 x+17, cursor, self.body, CARD_W-35)
        if footnote:
            cursor -= 9
            self.draw_text(footnote, x+17, cursor, self.small, CARD_W-35)
        self.y -= h+12

    def card(self, eyebrow, headline, description, subtitle="", footnote=""):
        """Break any long paragraph into continuation cards; never discard text."""
        original = txt(description)
        if self.card_height(headline, original, subtitle, footnote) <= 275:
            self.draw_card(eyebrow, headline, original, subtitle, footnote)
            return
        rest = original.split()
        first = True
        while rest:
            lo, hi, n = 1, len(rest), 1
            while lo <= hi:
                mid = (lo+hi)//2
                label = headline if first else headline+" (continued)"
                if self.card_height(label, " ".join(rest[:mid]),
                                    subtitle if first else "", footnote if mid==len(rest) else "") <= 265:
                    n = mid
                    lo = mid+1
                else:
                    hi = mid-1
            label = headline if first else headline+" (continued)"
            self.draw_card(eyebrow if first else eyebrow+" / MORE", label,
                           " ".join(rest[:n]), subtitle if first else "",
                           footnote if n==len(rest) else "")
            rest = rest[n:]
            first = False

    def items(self, title, lines, per_card=5, empty=None):
        values = [txt(x) for x in lines if txt(x)]
        if not values and empty:
            self.card("TO CONFIRM", title, empty)
        for index in range(0, len(values), per_card):
            self.card(f"{title} / {index+1:02d}", title,
                      "\n".join("• "+item for item in values[index:index+per_card]))

    def price(self):
        if self.p.price_on_request:
            return "PRICE ON REQUEST"
        return "FROM " + inr(self.p.price_from) + " / PERSON"

    def price_notes(self):
        p = self.p
        details = p.source_details or {}
        if details.get("catalogue_kind")=="domestic_private_van":
            parts = []
            if p.base_price:
                parts.append("Published supplier reference: " + inr(p.base_price) + " per person.")
            if details.get("valid_from") and details.get("valid_until"):
                parts.append("Travel validity: "+details["valid_from"]+" to "+details["valid_until"]+".")
            parts.append("Sai Samarth reconfirms the final amount, inclusions and availability in writing.")
            return " ".join(parts)
        parts = ["Indicative starting price, subject to travel dates, availability and confirmed arrangements."]
        if p.savings and not p.price_on_request:
            parts.append(f"Current discount: {p.effective_discount}%.")
        if p.offer_valid_till:
            parts.append("Offer valid until "+str(p.offer_valid_till)+".")
        return " ".join(parts)

    def route(self):
        src = (self.p.source_details or {}).get("route") or []
        if src:
            return [f"{x.get('city')} ({x.get('nights')} nights)" for x in src
                    if isinstance(x, dict) and x.get("city")]
        return [f"{day.stay} - Day {day.day_number}" for day in self.p.itinerary.all() if day.stay] or [self.p.destination.name]

    def render(self):
        """Reference-style brochure. Every field is read from this package at request time."""
        p, site = self.p, self.site
        self.cover()

        # 01 / Overview. Never reuse the Jaipur demo's invented highlights.
        self.begin_page("01 / TOUR OVERVIEW", "Your holiday, beautifully planned",
                        f"{p.destination.name} / {p.duration_label}")
        self.card("THE EXPERIENCE", p.title, p.overview or p.short_description,
                  footnote=p.tour_code or "")
        self.card("JOURNEY AT A GLANCE", "The route", "  |  ".join(self.route()),
                  footnote="Overnight destinations as listed in the tour itinerary.")
        if p.themes.exists():
            self.card("TOUR THEME", "Your travel style",
                      ", ".join(theme.name for theme in p.themes.all()))
        self.card("PACKAGE HIGHLIGHTS", "Included experiences",
                  "\n".join(p.inclusion_list) if p.inclusion_list else
                  "The confirmed inclusions will be provided in the final quotation.")

        # 02 / Stay and price at a glance, from the same server-side pricing
        # engine as the website calculator.
        self.begin_page("02 / PACKAGE & MEALS", "Your trip at a glance",
                        "Accommodation, meal plan and indicative package pricing.")
        days = list(p.itinerary.all())
        for day in days:
            detail = txt(day.description)
            self.card(f"DAY {day.day_number:02d}",
                      day.title or f"Day {day.day_number}", detail,
                      footnote="  |  ".join(x for x in (
                          "MEALS: " + day.meals if day.meals else "",
                          "OVERNIGHT: " + day.stay if day.stay else "") if x))
        if not days:
            self.card("ITINERARY", "Details to be confirmed",
                      "The tour team will provide a day-wise itinerary before confirmation.")

        # 03 / Hotel tier pages. These show *package* rates, not live hotel
        # tariffs. Uploaded staff hotel information is the only source.
        stays = list(p.hotels.filter(include_in_pdf=True))
        if self.customization:
            stays = [h for h in stays if h.tier == self.customization["tier"]]
        tiers = (("standard", "Standard"), ("deluxe", "Deluxe"),
                 ("premium", "Premium"))
        for key, label in tiers:
            selected = [h for h in stays if h.tier == key]
            if not selected:
                continue
            self._page_photo = next((safe_local(h.image) for h in selected if safe_local(h.image)), None)
            self.begin_page("03 / STAY COLLECTION",
                            label + " stays",
                            "Suggested accommodation, subject to supplier confirmation.")
            for hotel in selected:
                facts = "  |  ".join(x for x in (
                    hotel.city, hotel.room_category, f"{hotel.nights} night(s)",
                    f"{hotel.star_rating} stars" if hotel.star_rating else "") if x)
                self.card("FEATURED HOTEL", hotel.name,
                          hotel.description or "Property information to be confirmed.",
                          footnote=facts)
                if hotel.room_list:
                    self.items("ROOM OPTIONS", hotel.room_list, 4)
                if hotel.website:
                    self.card("HOTEL REFERENCE", "Property website", hotel.website)
            if p.price_on_request:
                rate = "PRICE ON REQUEST"
            else:
                upgrade = p.pricing_config()["tiers"][key]
                rate = inr(round((p.base_price + upgrade) *
                                 (100 - p.effective_discount) / 100))
                rate += " / ADULT, INDICATIVE"
            self.card("PACKAGE PRICE FOR THIS CATEGORY", rate,
                      "Based on the package's published adult price and hotel-category "
                      "upgrade. It is not a live hotel rate or confirmed quotation.")
            self.card("ROOM & MEAL PLAN", "Confirm before you travel",
                      "Hotel category, room occupancy, bedding, meal basis and "
                      "availability are finalized in the written quotation.")

        # 04 / Actual inclusions and exclusions from the CMS.
        self.begin_page("04 / PACKAGE SCOPE", "What is included",
                        "The selected package's inclusions and exclusions.")
        self.items("INCLUSIONS", p.inclusion_list, 5,
                   "Confirmed inclusions are provided in the final quotation.")
        self.items("EXCLUSIONS", p.exclusion_list, 5,
                   "Confirm excluded services, fees and taxes before booking.")
        activities = list(p.activities.all())
        if activities:
            self.begin_page("04 / OPTIONAL UPGRADES", "Make it yours",
                            "Extras offered for this tour; availability is subject to confirmation.")
            for activity in activities:
                self.card("OPTIONAL ACTIVITY", activity.name,
                          activity.description or "Details available from the travel team.",
                          footnote=f"Adult {inr(activity.adult_price)} / Child {inr(activity.child_price)}")

        # 05 / Payment details. Never fabricate account numbers, policies or
        # payment deadlines from a decorative sample brochure.
        self.begin_page("05 / BOOKING ESSENTIALS", "Payment & cancellation",
                        "Please verify all terms directly with Sai Samarth Holidays.")
        if site.booking_terms:
            self.card("APPROVED BOOKING TERMS", "Terms & policies", site.booking_terms)
        else:
            self.card("PAYMENT TERMS", "Request written confirmation",
                      "Deposit, balance amount, payment instructions and cancellation "
                      "conditions will be provided by the travel team in writing.")
        self.card("SECURITY REMINDER", "Pay through verified channels",
                  "Confirm payment details with the company and request an official receipt. "
                  "This brochure is not a payment request.")

        # 06 / Individual day pages. Each page has a different approved route
        # photo when one exists; all descriptions come from admin-managed days.
        for day in days:
            self.begin_page(f"06 / DAY {day.day_number:02d}",
                            day.title or f"Day {day.day_number}",
                            "Your journey, step by step")
            self.card("THE DAY'S PLAN", "What to expect", day.description)
            if day.meals:
                self.card("MEALS", "Your meal plan", day.meals)
            if day.stay:
                self.card("OVERNIGHT", "Where you'll stay", day.stay)
            self.card("TRAVEL NOTE", "Plan with confidence",
                      "Travel timings and activities remain subject to transport, "
                      "weather, local access and the final confirmed schedule.")

        # Tour-specific sightseeing, without inventing place names or hours.
        places = list(p.sightseeing.all())
        if places:
            self.begin_page("07 / DISCOVER MORE", "Sights & experiences",
                            f"Places listed for {p.destination.name}.")
            for i, spot in enumerate(places, 1):
                facts = "  |  ".join(f"{label}: {value}" for label, value in (
                    ("Opening hours", spot.visiting_hours),
                    ("Closed", spot.closed_days),
                    ("Entry", spot.admission),
                    ("Best time", spot.best_time)) if value)
                self.card(f"SIGHTSEEING / {i:02d}", spot.name,
                          spot.description or "Part of the published tour itinerary.",
                          footnote=facts)

        # 08 / Tour information and practical guidance. No claims about
        # location-specific weather, shopping or food unless entered in CMS.
        self.begin_page("08 / TRAVEL GUIDE", "Before you go",
                        "Useful information for your selected journey.")
        for label, detail in p.info_list:
            self.card("TOUR INFORMATION", label or "Important information", detail)
        self.card("TRAVEL ESSENTIALS", "Pack thoughtfully",
                  "Check the expected local weather, carry valid identification and "
                  "confirm accessibility, timings and supplier policies before departure.")
        self.card("TRAVEL ASSISTANCE", "We're here to help",
                  f"Phone: {site.phone}\nEmail: {site.email}")

        # 09 / Current estimated price. Customized visitor selections always
        # take precedence over the generic published starting price.
        self.begin_page("09 / YOUR PACKAGE PRICE", "Your travel estimate",
                        "Your price reflects the selected options, not a confirmed booking.")
        if self.customization:
            choice, quote = self.customization, self.customization["quote"]
            self.card("YOUR SELECTIONS", "Your customized holiday",
                      f"Adults: {choice['adults']}\n"
                      f"Children: {choice['children']}\n"
                      f"Hotel category: {choice['tier_label']}\n"
                      f"Departure city: {choice['departure_city'] or 'Not selected'}\n"
                      f"Optional activities: {', '.join(quote['activities']) or 'None selected'}")
            if quote["price_on_request"]:
                self.card("ESTIMATED TOTAL", "PRICE ON REQUEST",
                          "The travel team must prepare a quotation for these selections.")
            else:
                self.card("ESTIMATED TOTAL", inr(quote["total"]),
                          f"Base package: {inr(quote['base'])}\n"
                          f"Hotel upgrade: {inr(quote['hotel_upgrade'])}\n"
                          f"Discount: -{inr(quote['discount'])}\n"
                          f"Departure surcharge: {inr(quote['departure_surcharge'])}\n"
                          f"Optional activities: {inr(quote['activities_total'])}",
                          footnote="Indicative amount only; final quotation subject to confirmation.")
        else:
            self.card("PUBLISHED PRICE", self.price(), self.price_notes())
            for tier, label in tiers:
                value = p.pricing_config()["tiers"].get(tier, 0)
                self.card("HOTEL CATEGORY OPTION", label,
                          "Upgrade from Standard: " + inr(value) +
                          " per person before applicable discount."
                          if tier != "standard" else
                          "Standard category is included in the package base rate.")
        if p.departure_list:
            self.items("GROUP DEPARTURES", p.departure_list)

        # 10 / Approved terms, no invented cancellation slabs.
        self.begin_page("10 / TERMS & CONDITIONS", "Travel with clarity",
                        "Only written terms from the company govern your booking.")
        if site.booking_terms:
            self.card("BOOKING CONDITIONS", "Your approved terms", site.booking_terms)
        else:
            self.card("TERMS TO CONFIRM", "Before paying",
                      "Request the company's written booking, cancellation, refund, "
                      "payment and itinerary-change conditions.")

        # 11 / Contact and provenance. Do not reproduce the Jaipur sample's
        # outdated demonstration pricing or unconfirmed business claims.
        self.begin_page("11 / ABOUT US", "Journeys, thoughtfully made",
                        site.tagline or "Sai Samarth Holidays")
        self.card("OUR TRAVEL TEAM", site.brand_name,
                  "Domestic and international holidays, group tours and corporate travel.")
        self.card("LET'S CONNECT", "Plan with us",
                  "Phone: " + site.phone + "\nEmail: " + site.email +
                  ("\nAddress: " + site.address if site.address else ""))
        self.card("WEBSITE", "Explore our journeys", HOME)

        # One clear photo-credit page if licensed public photographs were used.
        credits = [credit for _image, credit in self.photos if credit and
                   "Wikimedia Commons" in credit]
        if credits:
            self.begin_page("12 / PHOTO CREDITS", "Our destination imagery",
                            "Images are destination references, not hotel reservations.")
            for credit in dict.fromkeys(credits):
                self.card("IMAGE ATTRIBUTION", "Destination photo", credit)

        self.begin_page("13 / YOUR NEXT JOURNEY", "Your journey begins here",
                        "Tell us your dates, preferred hotels and number of travellers.")
        self.card("REQUEST A QUOTE", "Let's plan your escape",
                  f"{p.title}\n{p.duration_label}\n"
                  f"Call: {site.phone}\nEmail: {site.email}",
                  footnote="Prices and arrangements require final written confirmation.")
        self.c.showPage()
        self.c.save()
        return self.buf.getvalue()


def build_cinematic_pdf(package, site, customization=None):
    """Render the compact brochure, capped at 15 pages for every package."""
    from .compact_pdf import build_compact_pdf
    return build_compact_pdf(package, site, customization=customization)
