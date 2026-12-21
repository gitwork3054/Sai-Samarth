"""Bounded, reference-inspired tour brochure: always 15 pages or fewer.

Every PDF is generated from the current Package/Hotel/Itinerary database state.
The concise printed edition explicitly refers readers to the full website when
a very long source field cannot fit on a finite-size page.
"""
import html
import math
import re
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


def row_icon(section, eyebrow, headline):
    """Choose icons from the actual section and row, never invent activities."""
    section, eyebrow, headline = (txt(v).casefold() for v in (section, eyebrow, headline))
    if eyebrow.startswith("day"):
        if re.search(r"\b(departure|depart|check out|check-out|return home|fly home)\b", headline):
            return "plane"
        if re.search(r"\b(arrival|arrive|check in|check-in|pickup|pick up)\b", headline):
            return "suitcase"
        if re.search(r"\b(transfer|drive|journey|travel|road trip)\b", headline):
            return "route"
        if re.search(r"\b(temple|palace|fort|heritage|monastery|museum)\b", headline):
            return "landmark"
        if re.search(r"\b(beach|lake|mountain|valley|waterfall|forest|hill)\b", headline):
            return "mountain"
        return "camera"
    if "stay collection" in section or "hotel" in eyebrow:
        return "bed"
    if "sightseeing" in section:
        return "camera"
    if "not included" in headline:
        return "minus"
    if "included" in headline:
        return "check"
    if "meal" in eyebrow or "meal" in headline:
        return "meal"
    if "pricing" in section or "price" in eyebrow or "estimate" in eyebrow:
        return "wallet"
    if "payment" in eyebrow:
        return "shield"
    if "booking" in eyebrow or "terms" in headline:
        return "document"
    if "route" in eyebrow:
        return "route"
    if "duration" in eyebrow:
        return "calendar"
    if "website" in eyebrow:
        return "globe"
    if "get in touch" in headline or "plan your trip" in eyebrow:
        return "phone"
    if "experience" in eyebrow or "tour style" in eyebrow:
        return "compass"
    if "tour" in eyebrow:
        return "suitcase"
    return "info"


def draw_row_icon(c, kind, x, y, radius):
    """Resolution-independent copper pictograms in reference-style circles."""
    c.saveState()
    c.translate(x, y)
    c.scale(radius / 12, radius / 12)
    c.setStrokeColor(ORANGE)
    c.setFillColor(ORANGE)
    c.setLineWidth(.85)
    c.setFillColor(INK)
    c.circle(0, 0, 12, fill=1, stroke=1)
    c.setFillColor(ORANGE)
    c.setLineWidth(1.25)
    c.setLineCap(1)
    c.setLineJoin(1)
    def stroke(points, close=False, fill=False):
        path = c.beginPath()
        path.moveTo(*points[0])
        for point in points[1:]:
            path.lineTo(*point)
        if close:
            path.close()
        c.drawPath(path, stroke=not fill, fill=fill)
    if kind == "suitcase":
        c.roundRect(-6,-5,12,9,1.2,fill=1,stroke=0)
        c.roundRect(-2,4,4,3,.6,fill=0,stroke=1)
    elif kind == "plane":
        stroke([(-7,-1),(-4,0),(-6,4),(-4,4),(0,1),(5,5),(7,4),(3,0),(7,-4),(5,-5),(0,-2),(-4,-4),(-5,-3),(-2,-1)],True,True)
    elif kind == "landmark":
        stroke([(-7,-5),(-7,2),(-4,2),(-4,5),(0,8),(4,5),(4,2),(7,2),(7,-5)],True,True)
        c.setFillColor(INK)
        c.roundRect(-2,-5,4,6,2,stroke=0,fill=1)
    elif kind == "mountain":
        stroke([(-8,-5),(-2,6),(2,0),(5,4),(8,-5)],True)
        c.circle(5,7,1,stroke=0,fill=1)
    elif kind == "camera":
        c.roundRect(-7,-5,14,10,2,fill=0,stroke=1)
        stroke([(-4,5),(-2,7),(2,7),(4,5)])
        c.circle(0,0,3,stroke=1,fill=0)
        c.circle(4.5,2.5,.65,stroke=0,fill=1)
    elif kind == "bed":
        stroke([(-7,-5),(-7,5)])
        stroke([(-7,-1),(7,-1),(7,-5)])
        c.roundRect(-4,0,3,3,.6,fill=1,stroke=0)
        c.roundRect(0,0,7,3,.6,fill=1,stroke=0)
        c.line(-7,-3,7,-3)
    elif kind == "route":
        c.circle(-5,5,2,stroke=1,fill=0)
        c.circle(5,-5,2,stroke=1,fill=0)
        stroke([(-3,5),(5,5),(5,1),(-5,1),(-5,-5),(3,-5)])
    elif kind == "meal":
        for a in (-6,-4,-2):
            c.line(a,6,a,2)
        stroke([(-6,2),(-6,0),(-2,0),(-2,2)])
        c.line(-4,0,-4,-7)
        stroke([(5,7),(2,2),(2,-1),(5,-1),(5,-7)])
    elif kind == "check":
        stroke([(-6,0),(-2,-4),(7,5)])
    elif kind == "minus":
        c.line(-6,0,6,0)
    elif kind == "wallet":
        c.roundRect(-7,-5,14,10,1.5,fill=0,stroke=1)
        c.roundRect(2,-2,5,4,1,fill=0,stroke=1)
        c.circle(4.5,0,.7,fill=1,stroke=0)
        c.line(-5,5,4,7)
    elif kind == "shield":
        stroke([(-6,6),(0,8),(6,6),(6,0),(4,-4),(0,-7),(-4,-4),(-6,0)],True)
        stroke([(-3,0),(-1,-2),(3,3)])
    elif kind == "document":
        stroke([(-5,-7),(-5,7),(2,7),(6,3),(6,-7)],True)
        stroke([(2,7),(2,3),(6,3)])
        c.line(-2,0,3,0)
        c.line(-2,-3,3,-3)
    elif kind == "calendar":
        c.roundRect(-6,-6,12,12,1.4,fill=0,stroke=1)
        c.line(-6,2,6,2)
        for a in (-3,3):
            c.line(a,4,a,8)
        for a in (-3,0,3):
            c.circle(a,-1,.7,fill=1,stroke=0)
            c.circle(a,-4,.7,fill=1,stroke=0)
    elif kind == "globe":
        c.circle(0,0,7,fill=0,stroke=1)
        c.ellipse(-3,-7,3,7,fill=0,stroke=1)
        c.line(-7,0,7,0)
        c.line(-5.8,4,5.8,4)
        c.line(-5.8,-4,5.8,-4)
    elif kind == "phone":
        stroke([(-6,6),(-3,7),(-1,3),(-3,1),(1,-3),(3,-1),(7,-3),(6,-6),(3,-7),(-2,-4),(-6,1)],True,True)
    elif kind == "compass":
        c.circle(0,0,7,fill=0,stroke=1)
        stroke([(-4,-4),(-1,2),(4,4),(1,-2)],True,True)
    else:
        c.circle(0,5,1,fill=1,stroke=0)
        c.line(0,1,0,-6)
    c.restoreState()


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
        from .premium_cover import cover_photo, cover_scrim, reviewed_mask, title_layout, register_cover_font, quality_source, choose_title_depth, photo_reader
        c = self.c
        self.page = 1
        c.setFillColor(INK)
        c.rect(0, 0, W, H, fill=1, stroke=0)
        background = foreground = None
        if self.photo:
            try:
                with PILImage.open(quality_source(self.photo)) as raw:
                    pic = cover_photo(raw, photo_focal_point(self.photo))
                background = cover_scrim(pic)
                foreground = reviewed_mask(pic, self.photo)
                c.drawImage(photo_reader(background), 0, 0, width=W, height=H)
            except (OSError, ValueError):
                self.photo = None
                background = foreground = None
        if not self.photo:
            c.setFillColor(colors.HexColor("#40334D"))
            c.rect(0, 0, W, H, fill=1, stroke=0)

        destination = txt(self.p.destination.name)
        title = txt(self.p.title) if destination.lower().endswith("packages") else destination
        font = register_cover_font()
        lines, size, scale = title_layout(title.upper().replace('–', ' ').replace('-', ' '), W-2*LEFT, font)
        top = H - 110
        top, depth, size, scale = choose_title_depth(foreground, lines, size, scale, font, W, H, LEFT, top)
        step = size*.94
        chosen_mask = foreground if depth else None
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
            pixels_per_point = background.height/H
            y0 = max(0, int((H-top-2)*pixels_per_point))
            y1 = min(background.height, int((H-last_baseline+3)*pixels_per_point))
            box = (0, y0, background.width, y1)
            front = background.crop(box).convert("RGBA")
            front.putalpha(chosen_mask.crop(box))
            c.drawImage(ImageReader(front), 0, H-y1/pixels_per_point, width=W,
                        height=(y1-y0)/pixels_per_point, mask="auto")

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
        from .premium_cover import scenic_photo, quality_source, photo_reader
        photo=self._page_photo
        try:
            with PILImage.open(quality_source(photo)) as raw:
                image=scenic_photo(raw)
            self.c.drawImage(photo_reader(image),0,0,width=W,height=W*17/35)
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
        visible = entries[:-1] if hide_last else entries
        if "DAY-WISE" in section and len(visible) > 1:
            # The dotted timeline joins the circles behind each day's icon.
            c = self.c
            c.saveState()
            c.setStrokeColor(ORANGE)
            c.setLineWidth(.65)
            c.setDash(1.5, 2)
            c.line(LEFT+13, top-18, LEFT+13, top-18-(len(visible)-1)*(height+gap))
            c.restoreState()
        for eyebrow, headline, body in visible:
            self.panel(top, height, eyebrow, headline, body)
            top -= height + gap

    def panel(self, top, height, eyebrow, headline, body):
        c = self.c
        left = LEFT
        # The icon column is separate from the bounded text region.
        # Copper line-art stays sharp on printed and zoomed PDF pages.
        dense = height < 58
        pad = 36
        width = CARD_W - pad - 3
        draw_row_icon(c, row_icon(self.section[0], eyebrow, headline),
                      left + 13, top - 18, 10.5 if dense else 12)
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


