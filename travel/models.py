import re
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from .curated_photos import photo_url


class SiteSettings(models.Model):
    """Single row: brand, logo and contact details used across the whole site."""
    brand_name = models.CharField(max_length=80, default="Sai Samarth Holidays Pvt. Ltd.")
    tagline = models.CharField(max_length=160, default="Journeys that feel like golden hour")
    logo = models.ImageField(upload_to="brand/", blank=True, help_text="Upload your logo (PNG with transparent background works best).")
    phone = models.CharField(max_length=30, default="+91 9510088833")
    whatsapp_number = models.CharField(max_length=20, default="919510088833", help_text="Digits only with country code, e.g. 919876543210")
    email = models.EmailField(default="holidays@saisamarthholidays.in", help_text="Enquiries are also sent to this address.")
    address = models.CharField(max_length=250, blank=True)
    instagram = models.URLField(blank=True)
    facebook = models.URLField(blank=True)
    youtube = models.URLField(blank=True)
    hero_title = models.CharField(max_length=140, default="Chase the sunset, anywhere in the world")
    hero_subtitle = models.CharField(max_length=240, default="100+ handcrafted domestic and international holidays with transparent pricing.")

    domestic_state_order = models.TextField(blank=True, help_text="Optional custom state order: one state or region name per line. Unlisted states follow alphabetically.")
    international_country_order = models.TextField(blank=True, help_text="Optional country order: one country per line.")
    slideshow_interval = models.PositiveIntegerField(default=1500, help_text="Pause between homepage slides, in milliseconds (minimum 1000).")
    preview_characters = models.PositiveSmallIntegerField(default=300, help_text="Overview and itinerary preview length before Read more (minimum 100).")
    corporate_intro = models.TextField(blank=True, help_text="Your corporate travel services introduction.")
    contact_intro = models.TextField(blank=True)
    google_reviews_url = models.URLField(blank=True, help_text="Your own Google Business reviews URL.")
    assistant_enabled = models.BooleanField(default=True, help_text="Enable the guided tour-search helper (not an AI adviser).")
    booking_terms = models.TextField(blank=True, help_text="Paste your approved booking terms. Leave blank until supplied.")
    analytics_enabled = models.BooleanField(default=True, help_text="Offer optional first-party visit analytics. Tracking starts only after the visitor accepts.")

    class Meta:
        verbose_name = "Site settings"
        verbose_name_plural = "Site settings"

    def __str__(self):
        return self.brand_name

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class Theme(models.Model):
    """Trip type / interest, e.g. Beach, Adventure & Wildlife, Heritage."""
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(unique=True, blank=True)
    icon = models.CharField(max_length=8, blank=True, help_text="An emoji, e.g. 🏖️")
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "name"]

    def __str__(self):
        return self.name

    def save(self, *a, **k):
        self.slug = self.slug or slugify(self.name)
        super().save(*a, **k)


class Audience(models.Model):
    """Traveller category: Gen-Z, Family, Couple, Senior..."""
    name = models.CharField(max_length=60, unique=True)
    slug = models.SlugField(unique=True, blank=True)
    icon = models.CharField(max_length=8, blank=True)
    description = models.CharField(max_length=160, blank=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "name"]
        verbose_name_plural = "Traveller categories"

    def __str__(self):
        return self.name

    def save(self, *a, **k):
        self.slug = self.slug or slugify(self.name)
        super().save(*a, **k)


class Destination(models.Model):
    REGIONS = [("domestic", "Domestic"), ("international", "International")]
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(unique=True, blank=True)
    region = models.CharField(max_length=15, choices=REGIONS, default="domestic")
    state_or_country = models.CharField(max_length=80, blank=True, help_text="State (domestic) or country (international)")
    tagline = models.CharField(max_length=160, blank=True)
    image = models.ImageField(upload_to="destinations/", blank=True)
    is_popular = models.BooleanField(default=False, help_text="Show in 'Popular places' on the home page")
    display_order = models.PositiveSmallIntegerField(default=0)
    youtube_url = models.URLField(blank=True)
    source_url = models.URLField(blank=True, help_text="Optional latest partner collection URL; opens separately from your own packages.")

    class Meta:
        ordering = ["display_order", "name"]

    def __str__(self):
        return self.name

    def save(self, *a, **k):
        self.slug = self.slug or slugify(self.name)
        super().save(*a, **k)


def _fmt_lines(text):
    return [l.strip() for l in (text or "").splitlines() if l.strip()]


class Package(models.Model):
    TOUR_TYPES = [("individual", "Individual / Customised"), ("group", "Group (fixed departure)"), ("corporate", "Corporate / MICE")]

    title = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180, unique=True, blank=True)
    tour_code = models.CharField(max_length=20, unique=True, null=True, blank=True, help_text="Leave blank to auto-generate (e.g. FTD-0012).")
    destination = models.ForeignKey(Destination, on_delete=models.PROTECT, related_name="packages")
    tour_type = models.CharField(max_length=12, choices=TOUR_TYPES, default="individual")
    themes = models.ManyToManyField(Theme, blank=True, related_name="packages")
    audiences = models.ManyToManyField(Audience, blank=True, related_name="packages")
    days = models.PositiveSmallIntegerField(default=5)
    nights = models.PositiveSmallIntegerField(default=4)
    short_description = models.CharField(max_length=240)
    overview = models.TextField(blank=True)

    source_details = models.JSONField(default=dict, blank=True, help_text="Original imported tour details, preserved verbatim")
    price_on_request = models.BooleanField(default=False)

    # pricing (INR, per person)
    base_price = models.PositiveIntegerField(help_text="Adult price per person, Standard hotels, before discount")
    child_price = models.PositiveIntegerField(default=0, help_text="Child (2-11 yrs) price per person")
    infant_price = models.PositiveIntegerField(default=0, help_text="Infant price per person (reference only; confirmed by travel team)")
    deluxe_upgrade = models.PositiveIntegerField(default=0, help_text="Extra per person for Deluxe hotels")
    premium_upgrade = models.PositiveIntegerField(default=0, help_text="Extra per person for Premium hotels")
    discount_percent = models.PositiveSmallIntegerField(default=0, help_text="0-90. Applied to base + hotel price")
    offer_label = models.CharField(max_length=60, blank=True, help_text="e.g. Early-bird, Monsoon Sale")
    offer_valid_till = models.DateField(null=True, blank=True)

    # events / festivals / group
    is_event = models.BooleanField("Event / festival tour", default=False)
    event_name = models.CharField(max_length=100, blank=True, help_text="e.g. Rann Utsav, Diwali in Jaipur")
    event_date = models.DateField(null=True, blank=True)
    departure_dates = models.TextField(blank=True, help_text="Group tours: one departure date per line")

    # media
    cover_image = models.ImageField(upload_to="packages/", blank=True)
    cover_url = models.URLField(blank=True, help_text="Optional: link to an image instead of uploading")
    pdf_cover_image = models.ImageField(
        upload_to="pdf-covers/", blank=True,
        help_text="Optional dedicated itinerary PDF cover photo. Does not change the website card image."
    )
    pdf_cover_verified = models.BooleanField(
        default=False,
        help_text="Approve only after opening the exact cover photo: accurate tour place, attractive real scenery, absolutely no visible people or watermarks."
    )
    custom_itinerary_pdf = models.FileField(
        upload_to="itinerary-pdfs/", blank=True,
        help_text="Optional fixed PDF file. Only used publicly if 'Use uploaded PDF' is enabled."
    )
    use_custom_pdf = models.BooleanField(
        default=False,
        help_text="OFF: Always generate this brochure from the latest package, hotel, itinerary and pricing data. ON: serve the uploaded static PDF instead (it will not auto-update)."
    )
    youtube_url = models.URLField(blank=True, help_text="Any YouTube link (watch, youtu.be or shorts)")

    source_url = models.URLField(blank=True, help_text="Optional partner itinerary URL. Local details and your enquiry remain available.")
    related_packages = models.ManyToManyField("self", symmetrical=False, blank=True, help_text="Optional hand-picked alternatives; otherwise use relevant destinations and prices.")

    # info blocks (one item per line)
    inclusions = models.TextField(blank=True, help_text="One per line")
    exclusions = models.TextField(blank=True, help_text="One per line")
    tour_info = models.TextField(blank=True, help_text="Important notes, one per line (Title: text)")

    display_order = models.PositiveIntegerField(default=100, help_text="Lower numbers appear first in package lists")
    is_featured = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True, help_text="Untick to hide from the website")
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["display_order", "-is_featured", "-created"]

    def __str__(self):
        return f"{self.tour_code or '—'} · {self.title}"

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title)[:170] or "package"
            slug, n = base, 2
            while Package.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        if self.discount_percent > 90:
            self.discount_percent = 90
        super().save(*args, **kwargs)
        if not self.tour_code:
            prefix = "FTD" if self.destination.region == "domestic" else "FTI"
            code = f"{prefix}-{self.pk:04d}"
            Package.objects.filter(pk=self.pk).update(tour_code=code)
            self.tour_code = code

    def get_absolute_url(self):
        return reverse("package_detail", args=[self.slug])

    @property
    def partner_url(self):
        """Original package URL from Flamingo/import data, when available."""
        details = self.source_details or {}
        return (
            self.source_url
            or details.get("source_url")
            or details.get("package_url")
            or details.get("detail_url")
            or details.get("flamingo_url")
            or details.get("url")
            or ""
        )

    # ---- derived ----
    @property
    def region(self):
        return self.destination.region

    @property
    def offer_active(self):
        return self.discount_percent > 0 and (not self.offer_valid_till or self.offer_valid_till >= timezone.localdate())

    @property
    def effective_discount(self):
        return self.discount_percent if self.offer_active else 0

    @property
    def price_from(self):
        return int(round(self.base_price * (100 - self.effective_discount) / 100))

    @property
    def savings(self):
        return self.base_price - self.price_from

    @property
    def cover(self):
        if self.cover_image:
            return self.cover_image.url
        # Keep owner-provided URLs, but upgrade the old automatically generated
        # Wikimedia default (including saved copies of that default).
        from .website_cover import reviewed_website_cover, is_imported_cover_default
        legacy_url = photo_url(self.destination.name)
        if self.cover_url and self.cover_url != legacy_url and not is_imported_cover_default(self):
            return self.cover_url
        reviewed = reviewed_website_cover(self)
        if reviewed:
            return reviewed
        if self.cover_url:
            return self.cover_url

        if (self.source_details or {}).get("catalogue_kind") == "domestic_private_van":
            # Use approved, *actual itinerary stop* photos. The old fallback
            # always chose the state first, giving every Kerala/Andaman card
            # the same irrelevant picture regardless of its route.
            from functools import lru_cache
            import hashlib
            import json
            from pathlib import Path
            from django.templatetags.static import static

            @lru_cache(maxsize=1)
            def approved_photos():
                manifest = Path(settings.BASE_DIR) / "travel/data/pdf_destination_photos.json"
                try:
                    photos = json.loads(manifest.read_text(encoding="utf-8")).get("photos", {})
                except (OSError, ValueError, TypeError):
                    return {}
                return {
                    name.casefold(): item["file"].removeprefix("static/")
                    for name, item in photos.items()
                    if item.get("cover_review_status") == "approved"
                    and item.get("file", "").startswith("static/img/pdf_destinations/")
                    and (Path(settings.BASE_DIR) / item["file"]).is_file()
                }

            photos = approved_photos()
            details = self.source_details or {}
            route = details.get("route") or []
            title = self.title.casefold()
            aliases = {
                "new delhi": "delhi",
                "alleppey": "kerala backwaters",
                "alappuzha": "kerala backwaters",
                "havelock island": "andaman islands",
                "neil island": "andaman & nicobar",
                "pondicherry": "mahabalipuram",
                "corbett national park": "nainital",
                "andaman and nicobar": "andaman & nicobar",
            }
            # A title mentioning a specific stop must win (e.g. Coorg
            # instead of a generic Kerala hill photo).
            candidates = []
            for step in route:
                city = str(step.get("city") or "").strip().casefold() if isinstance(step, dict) else ""
                key = city if city in photos else aliases.get(city, "")
                if key in photos and key not in candidates:
                    candidates.append(key)

            # Title themes can spotlight an actual stop without fabricating
            # a destination outside the itinerary.
            theme_hints = {
                "coast": ["kovalam", "kerala backwaters"],
                "beach": ["kovalam", "andaman islands", "diu"],
                "lagoons": ["kumarakom", "kerala backwaters"],
                "venice": ["kerala backwaters", "kumarakom"],
                "backwater": ["kerala backwaters", "kumarakom"],
                "hills": ["munnar", "coorg", "ooty", "kodaikanal"],
                "island": ["andaman islands", "andaman & nicobar"],
                "spiritual": ["varanasi", "ayodhya", "dwarka"],
                "heritage": ["jaipur", "jodhpur", "jaisalmer"],
            }
            preferred = [key for key in candidates if key in title or
                         any(city in title and aliases.get(city) == key for city in aliases)]
            if not preferred:
                for word, keys in theme_hints.items():
                    if word in title:
                        preferred = [key for key in keys if key in candidates]
                        if preferred:
                            break

            # Spread broad multi-city packages across real itinerary photos,
            # rather than repeating one image on every adjacent card.
            eligible = preferred or candidates
            if eligible:
                identity = str(details.get("original_code") or self.tour_code or self.slug)
                index = int(hashlib.sha256(identity.encode("utf-8")).hexdigest()[:8], 16) % len(eligible)
                return static(photos[eligible[index]])

            # Only use a regional picture when there is genuinely no reviewed
            # photo for any named stop. Avoid using an unrelated state's image.
            regional = {
                "andaman & nicobar": "andaman & nicobar",
                "andaman and nicobar": "andaman & nicobar",
                "rajasthan": "rajasthan",
                "kerala": "kerala backwaters",
                "karnataka": "karnataka",
                "uttarakhand": "nainital",
                "uttar pradesh": "uttar pradesh",
                "north east india": "guwahati",
                "himachal pradesh": "shimla",
                "jammu & kashmir": "jammu & kashmir",
                "odisha": "puri",
                "gujarat": "gujarat",
                "west bengal & sikkim": "west bengal & sikkim",
            }
            state = str(self.destination.name or "").casefold()
            region = regional.get(state, state)
            if region in photos:
                return static(photos[region])
        return self.destination.image.url if self.destination.image else photo_url(self.destination.name)

    @property
    def youtube_id(self):
        m = re.search(r"(?:v=|youtu\.be/|embed/|shorts/)([A-Za-z0-9_-]{11})", self.youtube_url or "")
        return m.group(1) if m else ""

    @property
    def inclusion_list(self):
        return _fmt_lines(self.inclusions)

    @property
    def exclusion_list(self):
        return _fmt_lines(self.exclusions)

    @property
    def info_list(self):
        out = []
        for l in _fmt_lines(self.tour_info):
            t, _, d = l.partition(":")
            out.append((t.strip(), d.strip()) if d else ("", l))
        return out

    @property
    def departure_list(self):
        return _fmt_lines(self.departure_dates)

    @property
    def duration_label(self):
        return self.source_details.get("duration") or f"{self.days} days / {self.nights} nights"

    def pricing_config(self):
        return {
            "price_on_request": self.price_on_request,
            "child_price_on_request": bool(self.source_details) and not self.child_price,
            "base": self.base_price, "child": self.child_price or self.base_price,
            "discount": self.effective_discount,
            "tiers": {"standard": 0, "deluxe": self.deluxe_upgrade, "premium": self.premium_upgrade},
            "departures": [{"id": d.id, "city": d.city, "surcharge": d.surcharge} for d in self.departure_cities.all()],
            "activities": [{"id": a.id, "name": a.name, "adult": a.adult_price, "child": a.child_price} for a in self.activities.all()],
        }


class ItineraryDay(models.Model):
    package = models.ForeignKey(Package, on_delete=models.CASCADE, related_name="itinerary")
    day_number = models.PositiveSmallIntegerField(default=1)
    title = models.CharField(max_length=500)
    description = models.TextField()
    meals = models.CharField(max_length=80, blank=True, help_text="e.g. Breakfast, Dinner")
    stay = models.CharField(max_length=120, blank=True, help_text="Overnight stay city / hotel")

    class Meta:
        ordering = ["day_number"]
        verbose_name = "Day-wise itinerary"

    def __str__(self):
        return f"Day {self.day_number}: {self.title}"


class Sightseeing(models.Model):
    package = models.ForeignKey(Package, on_delete=models.CASCADE, related_name="sightseeing")
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    visiting_hours = models.CharField(max_length=200, blank=True)
    closed_days = models.CharField(max_length=120, blank=True)
    admission = models.CharField(max_length=200, blank=True, help_text="Entry fee or ticket information; leave blank if not confirmed.")
    best_time = models.CharField(max_length=200, blank=True)
    website = models.URLField(blank=True)
    youtube_url = models.URLField(blank=True)
    questions = models.TextField(blank=True, help_text="Optional FAQs: one Question | Answer pair per line.")
    image_url = models.URLField(blank=True)
    image = models.ImageField(upload_to="sightseeing/", blank=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "Sightseeing spot"

    def __str__(self):
        return self.name


    @property
    def youtube_id(self):
        match = re.search(r"(?:v=|youtu\.be/|embed/|shorts/)([A-Za-z0-9_-]{11})", self.youtube_url or "")
        return match.group(1) if match else ""

    @property
    def faq_list(self):
        return [tuple(part.strip() for part in line.split("|", 1)) for line in self.questions.splitlines() if "|" in line and all(part.strip() for part in line.split("|", 1))]


class PackageImage(models.Model):
    package = models.ForeignKey(Package, on_delete=models.CASCADE, related_name="gallery")
    image = models.ImageField(upload_to="gallery/")
    caption = models.CharField(max_length=140, blank=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "Gallery photo"

    def __str__(self):
        return self.caption or f"Photo {self.pk}"


class PackagePdfPhoto(models.Model):
    """Manually reviewed scenic image for the *actual* package route.

    Approval is explicit: general gallery photos are never silently treated
    as verified, and unknown people/wrong-city imagery must not enter PDFs.
    """
    package = models.ForeignKey(
        Package, on_delete=models.CASCADE, related_name="pdf_photos"
    )
    image = models.ImageField(upload_to="pdf-reviewed-photos/")
    depicted_place = models.CharField(
        max_length=120,
        help_text="Exact attraction or city on the package route; never just a broad region."
    )
    photo_credit = models.CharField(
        max_length=250,
        help_text="Photographer and source / permission or license reference."
    )
    approved = models.BooleanField(
        default=False,
        help_text="Only tick after opening and checking the actual picture: scenic, clear, correct place, no visible people, watermark or text."
    )
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "Reviewed itinerary PDF photo"

    def __str__(self):
        return self.depicted_place


class Hotel(models.Model):
    TIERS = [("standard", "Standard"), ("deluxe", "Deluxe"), ("premium", "Premium")]
    package = models.ForeignKey(Package, on_delete=models.CASCADE, related_name="hotels")
    tier = models.CharField(max_length=10, choices=TIERS, default="standard")
    name = models.CharField(max_length=120)
    city = models.CharField(max_length=80, blank=True)
    star_rating = models.PositiveSmallIntegerField(default=3)
    room_category = models.CharField(max_length=120, blank=True, help_text="e.g. Deluxe Sea-view Room")
    nights = models.PositiveSmallIntegerField(default=1)
    image = models.ImageField(upload_to="hotels/", blank=True)
    image_url = models.URLField(blank=True)
    website = models.URLField(blank=True)
    description = models.TextField(blank=True)
    room_options = models.TextField(blank=True, help_text="Additional room categories: one room name per line.")
    include_in_pdf = models.BooleanField(
        default=True,
        help_text="Display this hotel in the automatically generated itinerary PDF."
    )

    @property
    def room_list(self):
        return _fmt_lines(self.room_options)

    class Meta:
        ordering = ["tier", "id"]

    def __str__(self):
        return f"{self.name} ({self.tier})"


class OptionalActivity(models.Model):
    package = models.ForeignKey(Package, on_delete=models.CASCADE, related_name="activities")
    name = models.CharField(max_length=120)
    description = models.CharField(max_length=300, blank=True)
    adult_price = models.PositiveIntegerField(default=0)
    child_price = models.PositiveIntegerField(default=0)
    image = models.ImageField(upload_to="activities/", blank=True)
    image_url = models.URLField(blank=True)

    class Meta:
        verbose_name = "Optional experience"
        verbose_name_plural = "Optional experiences"

    def __str__(self):
        return self.name


class DepartureCity(models.Model):
    package = models.ForeignKey(Package, on_delete=models.CASCADE, related_name="departure_cities")
    city = models.CharField(max_length=80)
    surcharge = models.IntegerField(default=0, help_text="Extra per person from this city (0 = same as base)")

    class Meta:
        verbose_name = "Departure city & surcharge"
        verbose_name_plural = "Departure cities & surcharges"

    def __str__(self):
        return self.city


class Enquiry(models.Model):
    STATUS = [("new", "New enquiry"), ("contacted", "Contacted"), ("booked", "Booked / Confirmed"), ("cancelled", "Cancelled")]
    reference = models.CharField(max_length=20, unique=True, null=True, blank=True, editable=False)
    package = models.ForeignKey(Package, on_delete=models.PROTECT, related_name="enquiries")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="enquiries")
    name = models.CharField(max_length=100)
    email = models.EmailField()
    phone = models.CharField(max_length=20)
    travel_date = models.DateField(null=True, blank=True)
    adults = models.PositiveSmallIntegerField(default=2)
    children = models.PositiveSmallIntegerField(default=0)
    hotel_tier = models.CharField(max_length=10, choices=Hotel.TIERS, default="standard")
    departure_city = models.CharField(max_length=80, blank=True)
    activities = models.ManyToManyField(OptionalActivity, blank=True)
    message = models.TextField(blank=True)
    total_price = models.PositiveIntegerField(default=0)
    price_breakdown = models.JSONField(default=dict, blank=True, help_text="Snapshot of the calculator at enquiry time")
    status = models.CharField(max_length=10, choices=STATUS, default="new")
    quote_base_override = models.PositiveIntegerField(null=True, blank=True, help_text="Optional confirmed cost override for a staff quotation.")
    quote_margin_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0, validators=[MinValueValidator(0), MaxValueValidator(100)])
    quoted_price = models.PositiveIntegerField(default=0, editable=False)
    quote_breakdown = models.JSONField(default=dict, blank=True, editable=False)
    quote_notes = models.TextField(blank=True)
    quote_itinerary = models.TextField(blank=True, help_text="Optional tailored itinerary for the quotation. The public package stays unchanged.")
    terms_accepted = models.BooleanField(default=False)
    terms_snapshot = models.TextField(blank=True)
    admin_notes = models.TextField(blank=True)
    created = models.DateTimeField(auto_now_add=True)
    updated = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created"]
        verbose_name_plural = "Enquiries & bookings"

    def __str__(self):
        return f"{self.reference or 'new'} · {self.name} · {self.package.tour_code}"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._orig_status = self.status

    def save(self, *args, **kwargs):
        is_new = self._state.adding
        became_booked = self.status == "booked" and (is_new or self._orig_status != "booked")
        super().save(*args, **kwargs)
        if not self.reference:
            self.reference = f"FT-{timezone.now():%y}{self.pk:05d}"
            Enquiry.objects.filter(pk=self.pk).update(reference=self.reference)
        self._orig_status = self.status
        if became_booked:  # instant booking confirmation by email + WhatsApp
            from .services import notify_booking_confirmed
            notify_booking_confirmed(self)

    @property
    def travellers(self):
        return self.adults + self.children

    def summary_lines(self):
        b = self.price_breakdown or {}
        lines = [
            f"Package: {self.package.title} ({self.package.tour_code})",
            f"Travellers: {self.adults} adult(s), {self.children} child(ren)",
            f"Hotel: {self.get_hotel_tier_display()}",
        ]
        if self.departure_city:
            lines.append(f"Departure city: {self.departure_city}")
        acts = b.get("activities") or []
        if acts:
            lines.append("Optional experiences: " + ", ".join(acts))
        if self.travel_date:
            lines.append(f"Preferred date: {self.travel_date:%d %b %Y}")
        lines.append("Estimated total: Price on request" if b.get("price_on_request") else f"Estimated total: Rs. {self.total_price:,}")
        return lines


class NotificationLog(models.Model):
    """Every email / WhatsApp the system sends, so the owner can see delivery status."""
    CHANNELS = [("email", "Email"), ("whatsapp", "WhatsApp")]
    enquiry = models.ForeignKey(Enquiry, null=True, blank=True, on_delete=models.CASCADE, related_name="notifications")
    channel = models.CharField(max_length=10, choices=CHANNELS)
    recipient = models.CharField(max_length=120)
    subject = models.CharField(max_length=200, blank=True)
    body = models.TextField(blank=True)
    status = models.CharField(max_length=20, default="sent")
    error = models.TextField(blank=True)
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return f"{self.channel} → {self.recipient} ({self.status})"


class SavedPackage(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_packages")
    package = models.ForeignKey(Package, on_delete=models.CASCADE, related_name="saved_by")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "package")
        ordering = ["-created"]


class SavedInternationalTrip(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_international_trips")
    trip_key = models.CharField(max_length=64)
    trip = models.JSONField()
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "trip_key")
        ordering = ["-created"]


class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    phone = models.CharField(max_length=20, blank=True)
    home_city = models.CharField(max_length=80, blank=True)

    def __str__(self):
        return f"Profile of {self.user}"


class HomeSlide(models.Model):
    title = models.CharField(max_length=180)
    eyebrow = models.CharField(max_length=120, blank=True)
    caption = models.CharField(max_length=300, blank=True)
    image = models.ImageField(upload_to="homepage/", blank=True)
    image_url = models.URLField(blank=True)
    built_in_image = models.CharField(max_length=200, blank=True, help_text="Bundled image path; leave unchanged when using an uploaded photo.")
    order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.title

    @property
    def photo(self):
        from django.templatetags.static import static
        return self.image.url if self.image else self.image_url or (static(self.built_in_image) if self.built_in_image else "")


class CorporateService(models.Model):
    title = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to="corporate/", blank=True)
    order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.title


class ContactRequest(models.Model):
    name = models.CharField(max_length=100)
    email = models.EmailField()
    phone = models.CharField(max_length=20)
    message = models.TextField()
    status = models.CharField(max_length=20, choices=[("new", "New"), ("contacted", "Contacted"), ("closed", "Closed")], default="new")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]

    def __str__(self):
        return self.name


class VisitEvent(models.Model):
    EVENTS = [("view", "Tour viewed"), ("pdf", "Itinerary downloaded")]
    package = models.ForeignKey(Package, on_delete=models.CASCADE, related_name="visit_events")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    event = models.CharField(max_length=10, choices=EVENTS)
    visitor = models.CharField(max_length=36, blank=True, help_text="Random consented visitor ID, never an email or phone number.")
    created = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created"]
        indexes = [models.Index(fields=["package", "created"])]


class InternationalGroupLink(models.Model):
    name = models.CharField(max_length=120, help_text="Country, region or collection name shown on International Group Tours")
    url = models.URLField(help_text="Flamingo Travels page opened directly when the visitor clicks this card")
    order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order", "name"]
        verbose_name = "International group tour link"
        verbose_name_plural = "International group tour links"

    def __str__(self):
        return self.name


class CustomerReview(models.Model):
    customer_name = models.CharField(max_length=100)
    review = models.TextField()
    rating = models.PositiveSmallIntegerField(default=5, validators=[MinValueValidator(1), MaxValueValidator(5)])
    source_url = models.URLField(blank=True, help_text="Link to the genuine review, if available.")
    order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.customer_name



class HomeUpdate(models.Model):
    """Posters and announcements for the home page's right-hand carousel."""
    title = models.CharField(max_length=180)
    category = models.CharField(max_length=12, choices=[("update", "Update"), ("event", "Event"), ("offer", "Offer")], default="update")
    description = models.CharField(max_length=300, blank=True)
    image = models.ImageField(upload_to="updates/", blank=True, help_text="Upload a poster; the complete image is displayed without cropping.")
    image_url = models.URLField(blank=True)
    link_url = models.URLField(blank=True, help_text="Optional full URL for details or booking.")
    order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    starts_on = models.DateField(null=True, blank=True)
    ends_on = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["order", "-id"]
        verbose_name = "Home page update"

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if self.starts_on and self.ends_on and self.ends_on < self.starts_on:
            from django.core.exceptions import ValidationError
            raise ValidationError({"ends_on": "End date must be on or after the start date."})

    @property
    def photo(self):
        return self.image.url if self.image else self.image_url
