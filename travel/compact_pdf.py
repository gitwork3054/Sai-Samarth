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
CONTENT_TOP = 490
CONTENT_BOTTOM = 208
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
        # Preserve the existing interior photo sequence; refresh only page one.
        self.previous_cover = self.photo
        from .pdf_cover_refresh import refresh_cover
        self.photo = refresh_cover(package, self.photo, self.photos)
        if self.photo != self.previous_cover:
            # Reserve the refreshed cover, freeing the former cover for use
            # on inside pages. This maintains existing unique-photo behaviour.
            old_sig = self.photo_picker._fingerprint(self.previous_cover) if self.previous_cover else None
            new_sig = self.photo_picker._fingerprint(self.photo) if self.photo else None
            if old_sig:
                self.photo_picker.used.discard(old_sig)
                self.photo_picker.repeat_counts.pop(old_sig, None)
            if new_sig:
                self.photo_picker.used.add(new_sig)
                self.photo_picker.repeat_counts[new_sig] = 1
        self._photo_attributions = []
        self.compact_body = ParagraphStyle(
            "compact-body", fontName="TripRegular",
            fontSize=8.5, leading=12.0, textColor=WHITE
        )
        self.compact_head = ParagraphStyle(
            "compact-heading", fontName="TripBold",
            fontSize=12.2, leading=14.8, textColor=ORANGE
        )

    def photo_credit(self, photo, y):
        """Record attribution without drawing text on the brochure artwork."""
        import re
        credit = (self.photo_picker.credit_by_path.get(str(photo), "") or
                  next((value for path, value in self.photos if str(path)==str(photo)), ""))
        if not credit:
            return
        self._photo_attributions.append((self.page, credit))
        url = re.search(r"https://commons\.wikimedia\.org/wiki/[^\s]+", credit)
        if url:
            # A source link remains at the former credit location. No
            # visible borders, captions or extra content are added to the page.
            self.c.linkURL(url.group(0).rstrip("."), (LEFT, y-1, RIGHT, y+7), relative=0, thickness=0)

    def cover(self):
        """Full-bleed photography with the destination title behind its skyline."""
        from PIL import Image as PILImage, ImageStat
        from reportlab.lib.utils import ImageReader
        from .cinematic_pdf import photo_focal_point
        from .premium_cover import cover_photo, cover_scrim, skyline_mask, title_layout, register_cover_font
        c = self.c
        self.page = 1
        c.setFillColor(INK)
        c.rect(0, 0, W, H, fill=1, stroke=0)
        background = foreground = None
        if self.photo:
            try:
                with PILImage.open(self.photo) as raw:
                    pic = cover_photo(raw, photo_focal_point(self.photo))
                background = cover_scrim(pic)
                foreground = skyline_mask(pic)
                c.drawImage(ImageReader(background), 0, 0, width=W, height=H)
            except (OSError, ValueError):
                self.photo = None
                background = foreground = None
        if not self.photo:
            c.setFillColor(colors.HexColor("#40334D"))
            c.rect(0, 0, W, H, fill=1, stroke=0)

        destination = txt(self.p.destination.name)
        title = txt(self.p.title) if destination.lower().endswith("packages") else destination
        font = register_cover_font()
        lines, size, scale = title_layout(title.upper(), W-2*LEFT, font)
        # Try a few nearby placements. Never hide an entire word or large
        # parts of the title just to create the effect.
        top = H - 110
        step = size*.94
        chosen_mask = None
        if foreground is not None:
            for shift in (0, 12, -12, 24, -24, 36, 48, 60, 72, 84, 96, 108):
                candidate_top = top - shift
                masks = []
                for idx, line in enumerate(lines):
                    baseline = candidate_top - size*.81 - idx*step
                    line_w = pdfmetrics.stringWidth(line, font, size)*scale
                    box = (round(LEFT*2), round((H-baseline-size*.81)*2),
                           round((LEFT+line_w)*2), round((H-baseline)*2))
                    masks.append(ImageStat.Stat(foreground.crop(box)).mean[0]/255)
                    # Check individual letters as well: a small aggregate
                    # overlap must never swallow a whole ending or word.
                    left=LEFT
                    for letter in line:
                        span=pdfmetrics.stringWidth(letter,font,size)*scale
                        if letter.strip() and span>1:
                            glyph_box=(round(left*2), box[1], round((left+span)*2), box[3])
                            if ImageStat.Stat(foreground.crop(glyph_box)).mean[0]/255 > .48:
                                masks.append(1)
                        left+=span
                if max(masks, default=0) <= .23 and max(masks, default=0) >= .014:
                    top = candidate_top
                    chosen_mask = foreground
                    break
        c.saveState()
        c.setFillColor(colors.HexColor("#FFFFFF"))
        for idx, line in enumerate(lines):
            baseline = top - size*.81 - idx*step
            text = c.beginText(LEFT, baseline)
            text.setFont(font, size)
            text.setHorizScale(scale*100)
            text.textOut(line)
            c.drawText(text)
        c.restoreState()
        last_baseline = top - size*.81 - (len(lines)-1)*step
        self.cover_depth_applied = chosen_mask is not None
        if chosen_mask is not None and background is not None:
            # Repaint only the original foreground silhouette across the
            # lettering. The rest of the photograph is never fabricated.
            y0 = max(0, int((H-top-2)*2))
            y1 = min(background.height, int((H-last_baseline+3)*2))
            box = (0, y0, background.width, y1)
            front = background.crop(box).convert("RGBA")
            front.putalpha(chosen_mask.crop(box))
            c.drawImage(ImageReader(front), 0, H-y1/2, width=W,
                        height=(y1-y0)/2, mask="auto")

        # Branding above the photograph and over the cutout, as in the sample.
        c.setFillColor(WHITE)
        c.roundRect(LEFT, H-79, 130, 55, 8, fill=1, stroke=0)
        if self.logo:
            try:
                c.drawImage(self.logo, LEFT+8, H-73, width=114, height=42,
                            preserveAspectRatio=True, anchor="c", mask="auto")
            except Exception:
                c.setFillColor(INK)
                c.setFont("TripBold", 11)
                c.drawString(LEFT+11, H-57, "SAI SAMARTH")
        else:
            c.setFillColor(INK)
            c.setFont("TripBold", 11)
            c.drawString(LEFT+11, H-57, "SAI SAMARTH")
        c.setFillColor(colors.HexColor("#FFCC4D"))
        place = txt(self.p.destination.state_or_country or destination).upper()
        label_size = 10
        while label_size > 6 and pdfmetrics.stringWidth(place,"TripBold",label_size)>W-180:
            label_size -= .5
        c.setFont("TripBold", label_size)
        c.drawRightString(RIGHT, H-38, place)
        info = ParagraphStyle("cover-info", fontName="TripRegular", fontSize=12,
                              leading=17, textColor=WHITE)
        y = last_baseline-19
        package_title = txt(self.p.title)
        if package_title.casefold() != title.casefold():
            label = limit_text(package_title, info, CARD_W, 34)
            y -= self.draw_text(label, LEFT, y, info, CARD_W)+4
        duration = txt(self.p.duration_label)
        if self.customization and self.customization.get("departure_city"):
            duration += " | From " + txt(self.customization["departure_city"])
        self.draw_text(duration, LEFT, y, info, CARD_W)
        c.setStrokeColor(colors.HexColor("#FFCC4D"))
        c.setLineWidth(1.2)
        c.line(LEFT, 74, LEFT+50, 74)
        c.setFillColor(WHITE)
        c.setFont("TripBold", 9)
        c.drawString(LEFT, 54, "SAI SAMARTH HOLIDAYS")
        code = txt(self.p.tour_code)
        if code:
            c.drawRightString(RIGHT, 54, code)
        if self.photo:
            self.photo_credit(self.photo, 35)
        c.showPage()

    def begin_page(self, kicker, headline, subtitle, continuation=False):
        """Reference-style navy pages flowing into colourful full-width scenery."""
        if self.page >= 2:
            self.c.showPage()
        self.page += 1
        self.section = (kicker, headline, subtitle)
        c = self.c
        c.setFillColor(INK)
        c.rect(0, 0, W, H, fill=1, stroke=0)
        self.scenic_footer()
        self.logo_box()
        c.setFillColor(ORANGE)
        c.setFont("TripBold", 8.5)
        c.drawString(LEFT, 629, kicker.upper())
        head = ParagraphStyle("premium-heading", fontName="TripBold", fontSize=25,
                              leading=28, textColor=WHITE)
        sub = ParagraphStyle("premium-subtitle", fontName="TripRegular", fontSize=9,
                             leading=13, textColor=MUTED)
        y = 600-self.draw_text(headline,LEFT,600,head,CARD_W)-5
        y -= self.draw_text(subtitle,LEFT,y,sub,CARD_W)
        c.setStrokeColor(ORANGE)
        c.setLineWidth(1.25)
        c.line(LEFT,max(CONTENT_TOP+6,y-7),RIGHT,max(CONTENT_TOP+6,y-7))
        c.setFillColor(WHITE)
        c.setFont("TripRegular",7)
        c.drawString(LEFT,21,"SAI SAMARTH HOLIDAYS  /  ITINERARY")
        c.setFont("TripBold",7)
        c.drawRightString(RIGHT,21,f"{self.page:02d}")
        self.y=CONTENT_TOP
        self._page_photo=None

    def scenic_footer(self):
        if not self._page_photo:
            return
        from PIL import Image as PILImage
        from reportlab.lib.utils import ImageReader
        from .premium_cover import scenic_photo
        photo=self._page_photo
        try:
            with PILImage.open(photo) as raw:
                image=scenic_photo(raw)
            self.c.drawImage(ImageReader(image),0,0,width=W,height=218.57)
            self.photo_credit(photo,8)
        except (OSError,ValueError):
            pass

    def section_page(self, section, title, subtitle, entries, photo=None, hide_last=False):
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
        for eyebrow, headline, body in (entries[:-1] if hide_last else entries):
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
        dense = height < 58
        head_style = self.compact_head
        body_style = self.compact_body
        if dense:
            head_style = ParagraphStyle("dense-heading", parent=self.compact_head,
                                        fontSize=10.3, leading=11.8)
            body_style = ParagraphStyle("dense-body", parent=self.compact_body,
                                        fontSize=7.5, leading=9.8)
        y = top - (7 if dense else 11)
        c.setFillColor(ORANGE)
        c.setFont("TripBold", 6.6 if dense else 7)
        c.drawString(left + pad, y, txt(eyebrow).upper()[:58])
        y -= 3 if dense else 5
        # Reserve at least one body line even on the six-row itinerary pages.
        remaining = y - (top-height+4)
        heading_budget = max(head_style.leading, min(head_style.leading*2,
                             remaining-body_style.leading-3))
        heading = limit_text(headline, head_style, width, heading_budget)
        p = Paragraph(html.escape(heading, quote=False), head_style)
        _, hh = p.wrap(width, 9999)
        p.drawOn(c, left + pad, y - hh)
        y -= hh + (2 if dense else 4)
        space = max(0, y - (top - height + 4))
        if space >= body_style.leading:
            short = limit_text(body, body_style, width, space)
            if short:
                para = Paragraph(html.escape(short, quote=False).replace("\n", "<br/>"),
                                 body_style)
                _, bh = para.wrap(width, 9999)
                if bh <= space:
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
                  "Let our team prepare your confirmed quotation.", closing, hide_last=bool(credits))

        # Cover + overview + <=7 day pages + hotel + sights + scope + price
        # + booking + closing = at most 15. Never depend on pdf page clipping.
        if self.page > MAX_PAGES:
            raise RuntimeError("Brochure page budget exceeded")
        self.c.showPage()
        self.c.save()
        data = self.buf.getvalue()
        if self._photo_attributions:
            # Keep licence and photographer credits accessible inside the PDF
            # without adding visible copy, a new page or changing the layout.
            import io
            from pypdf import PdfWriter
            writer = PdfWriter(clone_from=io.BytesIO(data))
            attribution = "Sai Samarth Holidays - photograph sources and licences\n"
            attribution += "Scenic photographs have been cropped and colour-treated for this brochure.\n\n"
            attribution += "\n\n".join(f"Page {page}: {credit}" for page, credit in self._photo_attributions)
            writer.add_attachment("Photo credits.txt", attribution.encode("utf-8"))
            writer.add_metadata({"/Subject": "Itinerary. Photograph attribution is included in the attached Photo credits.txt."})
            out = io.BytesIO()
            writer.write(out)
            return out.getvalue()
        return data


def build_compact_pdf(package, site, customization=None):
    return CompactBrochure(package, site, customization).render()

