"""Bounded, reference-inspired tour brochure: always 15 pages or fewer.

Every PDF is generated from the current Package/Hotel/Itinerary database state.
The concise printed edition explicitly refers readers to the full website when
a very long source field cannot fit on a finite-size page.
"""
import html
import math
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph
from reportlab.pdfbase import pdfmetrics

from .cinematic_pdf import (
    Brochure, W, H, LEFT, RIGHT, CARD_W, CARD, ORANGE, WHITE, MUTED, INK, inr, txt,
    HOME
)

MAX_PAGES = 15
MAX_DAY_PAGES = 7
CONTENT_TOP = 450
CONTENT_BOTTOM = 190
CONTENT_HEIGHT = CONTENT_TOP - CONTENT_BOTTOM


def limit_text(value, style, width, height):
    """Fit text by word boundary; never draw beyond the assigned panel."""
    value = txt(value)
    if not value:
        return ""
    parts = value.split()
    if not parts:
        return ""
    escaped = lambda t: html.escape(t, quote=False).replace("\n", "<br/>")
    def height_of(candidate):
        return Paragraph(escaped(candidate), style).wrap(width, 10000)[1]
    if height_of(value) <= height:
        return value
    low, high, best = 1, len(parts), ""
    while low <= high:
        mid = (low + high) // 2
        candidate = " ".join(parts[:mid]) + " ..."
        if height_of(candidate) <= height:
            best = candidate
            low = mid + 1
        else:
            high = mid - 1
    return best or "See the full itinerary online."


class CompactBrochure(Brochure):
    """Fixed section/page budget with image footers and bounded text panels."""

    def __init__(self, package, site, customization=None):
        super().__init__(package, site, customization)
        from .pdf_photo_picker import TourPhotoPicker
        self.photo_picker = TourPhotoPicker(package, self.photos)
        # The original page-one renderer only reads matched_photo(), which
        # returns None for many valid packages with broad regional labels.
        # Select the best matching verified photo from this tour instead.
        if self.photo is None:
            self.photo = self.photo_picker.select(
                package.title + " " + package.destination.name
                + " " + " ".join(day.title for day in package.itinerary.all())
            )
        self.compact_body = ParagraphStyle(
            "compact-body", fontName="TripRegular",
            fontSize=7.9, leading=11.2, textColor=WHITE
        )
        self.compact_head = ParagraphStyle(
            "compact-heading", fontName="TripBold",
            fontSize=10.8, leading=13.5, textColor=ORANGE
        )

    def photo_credit(self, photo, y):
        """Keep the source on the individual page, even if closing text is condensed."""
        import re
        credit = self.photo_picker.credit_by_path.get(str(photo), "")
        if not credit:
            return
        url = re.search(r"https://commons\.wikimedia\.org/wiki/[^\s]+", credit)
        label = re.split(r"https?://", credit, maxsplit=1)[0].strip(" .")
        label = (label[:105] + "..." if len(label) > 105 else label)
        self.c.setFillColor(WHITE)
        self.c.setFont("TripRegular", 5.5)
        self.c.drawString(LEFT, y, label)
        if url:
            self.c.linkURL(url.group(0).rstrip("."), (LEFT, y-1, RIGHT, y+7), relative=0)

    def cover(self):
        """Photographic full-bleed cover based on the supplied Jaipur sample."""
        from PIL import Image as PILImage, ImageOps
        from reportlab.lib.utils import ImageReader
        from .cinematic_pdf import photo_overlay_image, photo_focal_point
        c = self.c
        self.page = 1
        c.setFillColor(INK)
        c.rect(0, 0, W, H, fill=1, stroke=0)
        if self.photo:
            try:
                with PILImage.open(self.photo) as raw:
                    pic = ImageOps.exif_transpose(raw).convert("RGB")
                    iw, ih = pic.size
                    factor = max(W / iw, H / ih)
                    pw, ph = iw * factor, ih * factor
                    fx, fy = photo_focal_point(self.photo)
                    px = min(0, max(W - pw, W / 2 - fx * pw))
                    py = min(0, max(H - ph, H / 2 - fy * ph))
                    c.drawImage(ImageReader(pic), px, py, width=pw, height=ph)
            except (OSError, ValueError):
                self.photo = None
        if not self.photo:
            # The absence of an accurate photo must never fabricate scenery.
            # Brand styling stays readable while new media is sourced.
            c.setFillColor(colors.HexColor("#40334D"))
            c.rect(0, 0, W, H, fill=1, stroke=0)
        c.drawImage(photo_overlay_image(), 0, 0, width=W, height=H, mask="auto")
        # The supplied brochure has the Sai Samarth logo at the top LEFT,
        # while the state/country label sits in the top RIGHT.
        c.setFillColor(WHITE)
        c.roundRect(LEFT, H - 79, 130, 55, 9, fill=1, stroke=0)
        if self.logo:
            try:
                c.drawImage(self.logo, LEFT + 8, H - 73, width=114, height=42,
                            preserveAspectRatio=True, anchor="c", mask="auto")
            except Exception:
                c.setFillColor(INK)
                c.setFont("TripBold", 11)
                c.drawString(LEFT + 11, H - 57, "SAI SAMARTH")
        else:
            c.setFillColor(INK)
            c.setFont("TripBold", 11)
            c.drawString(LEFT + 11, H - 57, "SAI SAMARTH")
        c.setFillColor(ORANGE)
        c.setFont("TripBold", 9)
        place_label = txt(self.p.destination.state_or_country or self.p.destination.name)
        c.drawRightString(RIGHT, H - 38, place_label[:32].upper())
        destination = txt(self.p.destination.name)
        # A regional collection label is not the traveller's actual route.
        title = txt(self.p.title) if destination.lower().endswith("packages") else destination
        title = title.upper()
        # Large editorial typography, wrapping only at words.
        import textwrap
        lines = textwrap.wrap(title.replace("-", " - "), width=14,
                              break_long_words=False, break_on_hyphens=False)
        if not lines:
            lines = ["YOUR JOURNEY"]
        if len(lines) > 3:
            lines = lines[:2] + [" ".join(lines[2:])]
        c.setFillColor(WHITE)
        cursor = 475 if len(lines) < 3 else 510
        for line in lines:
            size = 76
            while size > 26 and pdfmetrics.stringWidth(line, "TripBold", size) > W - 42:
                size -= 2
            c.setFont("TripBold", size)
            c.drawString(LEFT, cursor, line)
            cursor -= size * 1.1
        c.setFont("TripRegular", 14)
        c.drawString(LEFT, max(cursor - 8, 158), txt(self.p.title)[:53])
        c.setFont("TripRegular", 11)
        c.drawString(LEFT, max(cursor - 29, 136), txt(self.p.duration_label))
        c.setStrokeColor(ORANGE)
        c.setLineWidth(1.25)
        c.line(LEFT, 97, LEFT + 55, 97)
        c.setFont("TripRegular", 9)
        c.drawString(LEFT, 75, "YOUR DESTINATION. YOUR STORY.")
        c.setFont("TripBold", 8)
        c.drawString(LEFT, 44, "SAI SAMARTH HOLIDAYS")
        if self.photo:
            self.photo_credit(self.photo, 30)
        code = txt(self.p.tour_code)
        if code:
            c.drawRightString(RIGHT, 44, code)
        c.showPage()

    def scenic_footer(self):
        # Keep the selected destination photo crisp but compact, so content
        # can fit in at most 15 pages without covering the text.
        if not self._page_photo:
            return
        from PIL import Image as PILImage, ImageOps
        from reportlab.lib.utils import ImageReader
        photo = self._page_photo
        try:
            with PILImage.open(photo) as raw:
                image = ImageOps.fit(ImageOps.exif_transpose(raw).convert("RGB"),
                                    (1050, 350), method=PILImage.Resampling.BICUBIC)
                self.c.drawImage(ImageReader(image), 0, 35, width=W, height=140)
                self.c.saveState()
                self.c.setFillColor(INK)
                if hasattr(self.c, "setFillAlpha"):
                    self.c.setFillAlpha(.2)
                self.c.rect(0, 35, W, 140, stroke=0, fill=1)
                self.c.restoreState()
                self.photo_credit(photo, 40)
        except (OSError, ValueError):
            pass

    def section_page(self, section, title, subtitle, entries, photo=None):
        """Draw a whole page, never creating automatic continuation pages.

        Entry content is condensed for the printed edition when necessary.
        """
        if photo is None:
            context = " ".join([section, title, subtitle] + [
                " ".join(txt(x) for x in row) for row in entries
            ])
            category = "hotel" if "STAY COLLECTION" in section else (
                "sightseeing" if "SIGHTSEEING" in section else ""
            )
            photo = self.photo_picker.select(context, kind=category)
            # The accommodation page should also have a photo when the
            # hotel has not supplied one; use a different, verified photo
            # of the tour destination rather than leaving a blank strip.
            if photo is None and category == "hotel":
                photo = self.photo_picker.select(context, kind="")
            if photo is None:
                photo = self.photo_picker.select(context, allow_repeat=True)
        self._page_photo = photo
        self.begin_page(section, title, subtitle)
        self._page_photo = None
        entries = list(entries) or [("INFORMATION", "Details", "Confirm details with our travel team.")]
        count = len(entries)
        gap = 5 if count > 4 else 8
        # A dense page still needs readable panel heights. Keep the tour's
        # full detailed record online when the printed brochure is condensed.
        if count > 6:
            hidden = count - 5
            entries = entries[:5] + [(
                "MORE PACKAGE DETAILS",
                str(hidden) + " additional item(s)",
                "Review the complete package information and descriptions on the website."
            )]
        count = len(entries)
        height = (CONTENT_HEIGHT - gap * (count - 1)) / count
        top = CONTENT_TOP
        for eyebrow, headline, body in entries:
            self.panel(top, height, eyebrow, headline, body)
            top -= height + gap

    def panel(self, top, height, eyebrow, headline, body):
        c = self.c
        left = LEFT
        # Reference brochure's editorial rows: orange vertical accent,
        # spacious text, photographic footer, not generic outlined cards.
        pad = 15
        width = CARD_W - 2 * pad
        c.setStrokeColor(ORANGE)
        c.setLineWidth(1.65)
        c.line(left + 3, top - 13, left + 3, top - height + 12)
        y = top - 13
        c.setFillColor(ORANGE)
        c.setFont("TripBold", 7)
        c.drawString(left + pad, y, txt(eyebrow).upper()[:58])
        y -= 5
        heading = limit_text(headline, self.compact_head, width, max(13, height * .32))
        p = Paragraph(html.escape(heading, quote=False), self.compact_head)
        _, hh = p.wrap(width, 9999)
        p.drawOn(c, left + pad, y - hh)
        y -= hh + 4
        space = max(0, y - (top - height + 10))
        if space >= 10:
            short = limit_text(body, self.compact_body, width, space)
            if short:
                para = Paragraph(html.escape(short, quote=False).replace("\n", "<br/>"),
                                 self.compact_body)
                _, bh = para.wrap(width, 9999)
                para.drawOn(c, left + pad, y - bh)

    def render(self):
        p, site = self.p, self.site
        self.cover()  # page 1

        route = "  /  ".join(self.route())
        overview = [
            ("THE EXPERIENCE", p.title, p.overview or p.short_description),
            ("TOUR DURATION", p.duration_label, "Tour code: " + txt(p.tour_code)),
            ("YOUR ROUTE", p.destination.name, route),
        ]
        if p.themes.exists():
            overview.append(("TOUR STYLE", "Travel themes", ", ".join(t.name for t in p.themes.all())))
        self.section_page("01 / TOUR OVERVIEW", "Your holiday at a glance",
                  "A journey designed around this package's actual route.", overview)

        # Day-by-day pages: at most seven. Group consecutive days rather than
        # generating a standalone page for every day and card.
        days = list(p.itinerary.all())
        if not days:
            self.section_page("02 / ITINERARY", "Day-wise itinerary",
                      "The tour team will confirm your schedule.",
                      [("DAY PLAN", "To be confirmed",
                        "A complete route and schedule will be shared before booking.")])
        else:
            num_day_pages = min(MAX_DAY_PAGES, max(1, math.ceil(len(days) / 4)))
            group_size = math.ceil(len(days) / num_day_pages)
            batches = [days[i:i + group_size] for i in range(0, len(days), group_size)]
            for batch in batches:
                entries = []
                for d in batch:
                    desc = txt(d.description)
                    notes = "  |  ".join(x for x in (
                        "Meals: " + d.meals if d.meals else "",
                        "Stay: " + d.stay if d.stay else "") if x)
                    if notes:
                        desc += "\n" + notes
                    entries.append((f"DAY {d.day_number:02d}",
                                    d.title or f"Day {d.day_number}", desc))
                self.section_page("02 / DAY-WISE JOURNEY", "Your days, thoughtfully planned",
                          "Daily activities are subject to confirmed travel arrangements.", entries)

        # One complete hotel-selection page with the package's actual rooms.
        stays = list(p.hotels.filter(include_in_pdf=True))
        if self.customization:
            stays = [h for h in stays if h.tier == self.customization["tier"]]
        hotel_entries = []
        for h in stays:
            hotel_entries.append((
                h.get_tier_display() + " / " + txt(h.city),
                h.name,
                "  |  ".join(x for x in (
                    h.room_category,
                    f"{h.nights} night(s)",
                    h.description,
                    "Room options: " + ", ".join(h.room_list) if h.room_list else ""
                ) if x)
            ))
        if len(hotel_entries) > 11:
            hotel_entries = hotel_entries[:11] + [
                ("ADDITIONAL HOTEL OPTIONS", "See the tour page",
                 "More approved hotel options and room categories are available online.")]
        self.section_page("03 / STAY COLLECTION", "Where you'll stay",
                  "Suggested hotel options; final allocation requires confirmation.",
                  hotel_entries or [("ACCOMMODATION", "Hotels to be confirmed",
                                    "Your travel adviser will confirm room and hotel options.")],
                  photo=None)

        # One sightseeing page; only include sights supplied for this tour.
        sights = list(p.sightseeing.all())
        sight_entries = [
            ("SIGHTSEEING / " + str(i), x.name,
             x.description or "Included in the published tour itinerary.")
            for i, x in enumerate(sights[:11], 1)
        ]
        if len(sights) > 11:
            sight_entries.append(("MORE SIGHTS", "See tour details",
                                  f"{len(sights) - 11} additional listed sights on the website."))
        self.section_page("04 / SIGHTSEEING", "Sights & experiences",
                  "Listed locations for your chosen tour.", sight_entries or [
                      ("SIGHTSEEING", "Included attractions",
                       "See the daily itinerary for the scheduled visits.")])

        # Inclusions/exclusions and optional experience names.
        def items_text(lines):
            return "\n".join("- " + txt(line) for line in lines)
        activities = list(p.activities.all())
        scope = [
            ("PACKAGE SCOPE", "What's included",
             items_text(p.inclusion_list) or "Only services confirmed in writing are included."),
            ("PACKAGE SCOPE", "Not included",
             items_text(p.exclusion_list) or "Confirm exclusions and taxes before booking."),
        ]
        if activities:
            scope.append(("OPTIONAL EXPERIENCES", "Available upgrades",
                          items_text(a.name + " (adult " + inr(a.adult_price) +
                                     ", child " + inr(a.child_price) + ")" for a in activities)))
        self.section_page("05 / PACKAGE SCOPE", "What's included",
                  "Exactly what the tour package includes and excludes.", scope)

        # Price: the online calculator is authoritative for a customized PDF.
        cost = []
        if self.customization:
            choice = self.customization
            quote = choice["quote"]
            selected = [
                f"{choice['adults']} adult(s), {choice['children']} child(ren)",
                "Hotel category: " + choice["tier_label"],
                "Departure city: " + (choice["departure_city"] or "Not selected"),
                "Activities: " + (", ".join(quote["activities"]) or "None"),
            ]
            cost.append(("YOUR CUSTOMIZED SELECTIONS", "Your holiday", "\n".join(selected)))
            if quote["price_on_request"]:
                cost.append(("ESTIMATED PRICE", "Price on request",
                             "Final pricing will be prepared by your travel adviser."))
            else:
                cost.append(("ESTIMATED TOTAL", inr(quote["total"]), "\n".join([
                    "Base package: " + inr(quote["base"]),
                    "Hotel upgrade: " + inr(quote["hotel_upgrade"]),
                    "Discount: -" + inr(quote["discount"]),
                    "Departure surcharge: " + inr(quote["departure_surcharge"]),
                    "Optional activities: " + inr(quote["activities_total"]),
                ])))
        else:
            cost.append(("PUBLISHED STARTING PRICE", self.price(), self.price_notes()))
            config = p.pricing_config()
            cost.append(("HOTEL UPGRADES", "Category options",
                         "\n".join([
                            "Standard: included in base package",
                            "Deluxe: +" + inr(config["tiers"]["deluxe"]) + " per person",
                            "Premium: +" + inr(config["tiers"]["premium"]) + " per person",
                         ])))
        cost.append(("IMPORTANT", "Estimate, not a reservation",
                     "Rates, dates, taxes and availability require final written confirmation."))
        self.section_page("06 / PRICING", "Your travel estimate",
                  "Current package prices and your selected options.", cost)

        info = [
            ("BOOKING & CANCELLATION", "Travel terms",
             site.booking_terms or "Request written booking, cancellation and refund conditions before paying."),
            ("TRAVEL INFORMATION", "Good to know",
             "\n".join((label + ": " if label else "") + value
                       for label, value in p.info_list) or
             "Carry valid identification and confirm travel requirements before departure."),
            ("PAYMENT SECURITY", "Please verify payment instructions",
             "Use the company's verified payment channel and retain your official receipt."),
        ]
        self.section_page("07 / BOOKING ESSENTIALS", "Travel with confidence",
                  "Please read the final written quotation and terms.", info)

        credits = list(dict.fromkeys(
            [credit for _, credit in self.photos if credit and "Wikimedia Commons" in credit]
            + self.photo_picker.credits
        ))
        closing = [
            ("ABOUT SAI SAMARTH", site.brand_name,
             site.tagline or "Journeys that feel like golden hour"),
            ("YOUR TOUR", p.title, p.duration_label),
            ("PLAN YOUR TRIP", "Get in touch",
             "Phone: " + site.phone + "\nEmail: " + site.email +
             ("\nOffice: " + site.address if site.address else "")),
            ("WEBSITE", "Discover more", HOME),
        ]
        if credits:
            closing.append(("DESTINATION PHOTO CREDITS", "Licensed photography",
                            "Photographer and licence details appear on the corresponding photograph pages; select the credit to open its Commons source."))
        self.section_page("08 / YOUR NEXT JOURNEY", "Your journey begins here",
                  "Let our team prepare your confirmed quotation.", closing)

        # Cover + overview + <=7 day pages + hotel + sights + scope + price
        # + booking + closing = at most 15. Never depend on pdf page clipping.
        if self.page > MAX_PAGES:
            raise RuntimeError("Brochure page budget exceeded")
        self.c.showPage()
        self.c.save()
        return self.buf.getvalue()


def build_compact_pdf(package, site, customization=None):
    return CompactBrochure(package, site, customization).render()
