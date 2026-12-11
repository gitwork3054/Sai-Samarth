from django.contrib import admin, messages
from django import forms
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.urls import reverse
from django.utils.html import format_html

from . import models as m


class PackagePdfAdminForm(forms.ModelForm):
    """Verify uploaded PDFs by file signature and size, not just extension."""
    class Meta:
        model = m.Package
        fields = "__all__"

    def clean_custom_itinerary_pdf(self):
        uploaded = self.cleaned_data.get("custom_itinerary_pdf")
        if not uploaded or not isinstance(uploaded, UploadedFile):
            return uploaded
        if not uploaded.name.lower().endswith(".pdf"):
            raise ValidationError("Upload a PDF file (.pdf).")
        if uploaded.size > 25 * 1024 * 1024:
            raise ValidationError("PDF files must be 25 MB or smaller.")
        position = uploaded.tell()
        header = uploaded.read(5)
        uploaded.seek(position)
        if header != b"%PDF-":
            raise ValidationError("The uploaded file is not a valid PDF.")
        return uploaded


class ItineraryInline(admin.StackedInline):
    model = m.ItineraryDay
    extra = 1
    classes = ["collapse"]


class SightseeingInline(admin.StackedInline):
    model = m.Sightseeing
    extra = 1
    classes = ["collapse"]


class GalleryInline(admin.TabularInline):
    model = m.PackageImage
    extra = 1
    classes = ["collapse"]


class ReviewedPdfPhotoInline(admin.TabularInline):
    model = m.PackagePdfPhoto
    extra = 1
    classes = ["collapse"]
    readonly_fields = ("preview",)
    fields = ("preview", "image", "depicted_place", "photo_credit", "approved", "order")
    verbose_name_plural = "Approved scenic photos for the generated PDF — upload one UNIQUE real place photo per PDF page"

    @admin.display(description="Look at the actual photograph before approving")
    def preview(self, obj):
        if not obj or not obj.image:
            return "Upload photo"
        return format_html('<a href="{}" target="_blank" rel="noopener"><img src="{}" style="height:80px;width:125px;object-fit:cover"></a>', obj.image.url, obj.image.url)


class HotelInline(admin.StackedInline):
    model = m.Hotel
    extra = 1
    classes = ["collapse"]
    fields = ("name", "city", "tier", "star_rating", "room_category", "nights", "include_in_pdf", "image", "image_url", "website", "description", "room_options")


class ActivityInline(admin.StackedInline):
    model = m.OptionalActivity
    extra = 1
    classes = ["collapse"]


class DepartureInline(admin.TabularInline):
    model = m.DepartureCity
    extra = 1
    classes = ["collapse"]


@admin.register(m.Package)
class PackageAdmin(admin.ModelAdmin):
    form = PackagePdfAdminForm
    list_display = ("thumb", "tour_code", "title", "destination", "tour_type", "days", "base_price", "discount_percent", "is_event", "display_order", "is_featured", "is_active")
    list_display_links = ("thumb", "tour_code", "title")
    list_editable = ("base_price", "discount_percent", "display_order", "is_featured", "is_active")
    list_filter = ("is_active", "destination__region", "tour_type", "themes", "audiences", "is_featured", "is_event", "destination")
    search_fields = ("title", "tour_code", "destination__name", "short_description")
    prepopulated_fields = {"slug": ("title",)}
    filter_horizontal = ("themes", "audiences", "related_packages")
    list_per_page = 25
    save_on_top = True
    actions = ["duplicate", "activate", "deactivate"]
    inlines = [ItineraryInline, SightseeingInline, GalleryInline, ReviewedPdfPhotoInline, HotelInline, ActivityInline, DepartureInline]
    readonly_fields = ("pdf_manager_links", "pdf_photo_coverage")
    fieldsets = (
        ("Basics", {"fields": ("title", "slug", "tour_code", "destination", "tour_type", "themes", "audiences", ("days", "nights"), "short_description", "overview")}),
        ("Pricing (₹ per person)", {"fields": (("base_price", "child_price", "infant_price", "price_on_request"), ("deluxe_upgrade", "premium_upgrade"), ("discount_percent", "offer_label", "offer_valid_till"))}),
        ("Events & group departures", {"classes": ["collapse"], "fields": ("is_event", "event_name", "event_date", "departure_dates")}),
        ("Media & partner source", {"fields": ("cover_image", "cover_url", "youtube_url", "source_url")}),
        ("PDF & Hotel Manager", {"description": "Use the Hotels section below to add or edit accommodation. Upload and manually approve one distinct high-quality, people-free scenic photo for EACH expected PDF page in Reviewed itinerary PDF photos below. Generated PDFs use only verified route photos. Saved itinerary changes automatically update generated PDFs. A custom PDF overrides the generated file until removed.", "fields": ("pdf_manager_links", "pdf_photo_coverage", "pdf_cover_image", "pdf_cover_verified", "custom_itinerary_pdf", "use_custom_pdf")}),
        ("Recommended alternatives", {"classes":["collapse"], "fields":("related_packages",)}),
        ("Inclusions, exclusions & tour information", {"fields": ("inclusions", "exclusions", "tour_info")}),
        ("Visibility", {"fields": ("display_order", "is_featured", "is_active")}),
    )

    @admin.display(description="Itinerary PDF")
    def pdf_manager_links(self, obj):
        if not obj or not obj.pk:
            return "Save the package first to preview or download its PDF."
        url = reverse("package_pdf", kwargs={"slug": obj.slug})
        # This URL is the same public itinerary document used by travellers.
        # It shows the custom upload if one is present, otherwise renders anew.
        mode = "Custom uploaded PDF (static)" if obj.use_custom_pdf and obj.custom_itinerary_pdf else "Automatically generated from the latest tour data"
        return format_html(
            '<strong>{}</strong> &nbsp; <a href="{}?preview=1" target="_blank" rel="noopener">Preview PDF</a> &nbsp; '
            '<a href="{}">Download PDF</a><br>'
            '<small>Hotel visibility is controlled by each hotel\'s "Include in PDF" checkbox below.</small>',
            mode, url, url
        )

    @admin.display(description="Verified PDF photography")
    def pdf_photo_coverage(self, obj):
        if not obj or not obj.pk:
            return "Save this package, then add reviewed images below."
        import math
        from .cinematic_pdf import matched_photo, verified_route_photos
        from .pdf_photo_picker import TourPhotoPicker
        days = obj.itinerary.count()
        expected = 8 + min(7, max(1, math.ceil(days / 4)))
        picker = TourPhotoPicker(obj, verified_route_photos(obj))
        cover, _ = matched_photo(obj)
        available = len(picker.candidates)
        if cover and picker._fingerprint(cover) not in picker.seen:
            available += 1
        deficit = max(0, expected - available)
        if deficit:
            return format_html(
                '<strong>{} distinct approved photos / {} expected PDF pages</strong><br>'
                '<span style="color:#a30">Add and approve at least {} more '
                'different, people-free photos of the actual route below.</span>',
                available, expected, deficit
            )
        return format_html(
            '<strong>{} approved unique photos / {} expected pages.</strong> '
            'Review an actual sample PDF before publishing.', available, expected
        )

    @admin.display(description="")
    def thumb(self, obj):
        return format_html('<img src="{}" style="width:54px;height:38px;object-fit:cover;border-radius:8px">', obj.cover) if obj.cover else "🌅"

    @admin.action(description="Duplicate selected packages (with itinerary, hotels, etc.)")
    def duplicate(self, request, queryset):
        for pkg in queryset:
            related = {n: list(getattr(pkg, n).all()) for n in ("itinerary", "sightseeing", "gallery", "pdf_photos", "hotels", "activities", "departure_cities")}
            themes, auds = list(pkg.themes.all()), list(pkg.audiences.all())
            pkg.pk = None
            pkg.slug, pkg.tour_code = "", None
            pkg.title = f"{pkg.title} (copy)"
            pkg.is_active = False
            pkg.save()
            pkg.themes.set(themes)
            pkg.audiences.set(auds)
            for objs in related.values():
                for o in objs:
                    o.pk, o.package = None, pkg
                    o.save()
        self.message_user(request, "Duplicated. Copies are hidden until you tick 'Active'.", messages.SUCCESS)

    @admin.action(description="Show on website")
    def activate(self, request, queryset):
        queryset.update(is_active=True)

    @admin.action(description="Hide from website")
    def deactivate(self, request, queryset):
        queryset.update(is_active=False)


@admin.register(m.PackagePdfPhoto)
class PackagePdfPhotoAdmin(admin.ModelAdmin):
    list_display = ("thumbnail", "package", "depicted_place", "approved", "order")
    list_editable = ("approved", "order")
    list_filter = ("approved", "package__destination__region", "package__destination")
    search_fields = ("package__title", "depicted_place", "photo_credit")
    list_select_related = ("package",)
    readonly_fields = ("thumbnail",)
    fields = ("package", "image", "thumbnail", "depicted_place", "photo_credit", "approved", "order")

    @admin.display(description="Visual approval preview")
    def thumbnail(self, obj):
        if not obj or not obj.image:
            return "No image"
        return format_html(
            '<a href="{}" target="_blank" rel="noopener">'
            '<img src="{}" style="width:130px;height:84px;object-fit:cover;border-radius:6px"></a>',
            obj.image.url, obj.image.url
        )


@admin.register(m.Hotel)
class HotelAdmin(admin.ModelAdmin):
    """Standalone hotel manager, in addition to hotels inside each package."""
    list_display = ("name", "package", "city", "tier", "star_rating", "nights", "include_in_pdf")
    list_editable = ("include_in_pdf",)
    list_filter = ("tier", "include_in_pdf", "package__destination__region")
    search_fields = ("name", "city", "package__title", "package__tour_code")
    list_select_related = ("package",)
    fields = ("package", "name", "city", "tier", "star_rating", "room_category", "nights",
              "image", "image_url", "website", "description", "room_options", "include_in_pdf")
    list_per_page = 50


@admin.register(m.Destination)
class DestinationAdmin(admin.ModelAdmin):
    list_display = ("name", "region", "state_or_country", "display_order", "is_popular")
    list_filter = ("region", "is_popular")
    search_fields = ("name", "state_or_country")
    prepopulated_fields = {"slug": ("name",)}
    list_editable = ("display_order", "is_popular")


@admin.register(m.Theme)
class ThemeAdmin(admin.ModelAdmin):
    list_display = ("icon", "name", "order")
    list_editable = ("order",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(m.Audience)
class AudienceAdmin(admin.ModelAdmin):
    list_display = ("icon", "name", "order")
    list_editable = ("order",)
    prepopulated_fields = {"slug": ("name",)}


class NotificationInline(admin.TabularInline):
    model = m.NotificationLog
    extra = 0
    can_delete = False
    readonly_fields = ("channel", "recipient", "subject", "status", "error", "created")
    fields = readonly_fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(m.Enquiry)
class EnquiryAdmin(admin.ModelAdmin):
    list_display = ("reference", "created", "name", "phone", "package", "travel_date", "travellers", "total_price", "status")
    list_editable = ("status",)
    list_filter = ("status", "hotel_tier", "package__destination__region", "created")
    search_fields = ("reference", "name", "email", "phone", "package__tour_code", "package__title")
    date_hierarchy = "created"
    readonly_fields = ("reference", "created", "updated", "price_breakdown", "quoted_price", "quote_breakdown", "quote_download", "terms_snapshot")
    inlines = [NotificationInline]
    actions = ["mark_booked", "generate_quote"]
    fieldsets = (
        ("Customer", {"fields": ("reference", "user", "name", "email", "phone")}),
        ("Trip", {"fields": ("package", "travel_date", ("adults", "children"), "hotel_tier", "departure_city", "activities", "message")}),
        ("Estimated price", {"fields": ("total_price", "price_breakdown")}),
        ("Staff quotation", {"description":"Save your selected extras and any confirmed cost override, then use Generate quotation in the enquiry list.", "fields":("quote_base_override", "quote_margin_percent", "quote_notes", "quote_itinerary", "quoted_price", "quote_breakdown", "quote_download")}),
        ("Booking terms", {"classes":["collapse"], "fields":("terms_accepted", "terms_snapshot")}),
        ("Status", {"description": "Setting status to 'Booked / Confirmed' instantly emails and WhatsApps the customer.", "fields": ("status", "admin_notes", "created", "updated")}),
    )

    @admin.display(description="Download quotation")
    def quote_download(self, obj):
        from django.urls import reverse
        return format_html('<a href="{}">Download prepared quotation PDF</a>', reverse('quotation_pdf', args=[obj.reference])) if obj.quote_breakdown else 'Generate the quotation first.'

    @admin.action(description="Generate quotation with selected extras and margin")
    def generate_quote(self, request, queryset):
        from django.core.exceptions import ValidationError
        from .services import prepare_quotation
        count = 0
        for enquiry in queryset:
            try:
                prepare_quotation(enquiry)
                count += 1
            except ValidationError as error:
                self.message_user(request, f'{enquiry.reference}: {error.messages[0]}', messages.WARNING)
        self.message_user(request, f'{count} quotation(s) prepared. Open an enquiry to download its PDF.', messages.SUCCESS)

    @admin.action(description="Mark as Booked and send confirmation (email + WhatsApp)")
    def mark_booked(self, request, queryset):
        n = 0
        for enq in queryset.exclude(status="booked"):
            enq.status = "booked"
            enq.save()
            n += 1
        self.message_user(request, f"{n} booking confirmation(s) sent.", messages.SUCCESS)


@admin.register(m.NotificationLog)
class NotificationLogAdmin(admin.ModelAdmin):
    list_display = ("created", "channel", "recipient", "subject", "status")
    list_filter = ("channel", "status")
    search_fields = ("recipient", "subject", "body")
    readonly_fields = [f.name for f in m.NotificationLog._meta.fields]

    def has_add_permission(self, request):
        return False


@admin.register(m.SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return not m.SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(m.SavedPackage)
class SavedAdmin(admin.ModelAdmin):
    list_display = ("user", "customer_email", "customer_phone", "package", "created")
    search_fields = ("user__email", "user__first_name", "package__title")
    list_select_related = ("user", "user__profile", "package")

    @admin.display(description="Email")
    def customer_email(self, obj):
        return obj.user.email

    @admin.display(description="Phone")
    def customer_phone(self, obj):
        return getattr(getattr(obj.user, 'profile', None), 'phone', '')



admin.site.register(m.Profile)


@admin.register(m.HomeSlide)
class HomeSlideAdmin(admin.ModelAdmin):
    list_display = ("title", "order", "is_active")
    list_editable = ("order", "is_active")
    fields = ("title", "eyebrow", "caption", "image", "image_url", "built_in_image", "order", "is_active")


@admin.register(m.CorporateService)
class CorporateServiceAdmin(admin.ModelAdmin):
    list_display = ("title", "order", "is_active")
    list_editable = ("order", "is_active")


@admin.register(m.InternationalGroupLink)
class InternationalGroupLinkAdmin(admin.ModelAdmin):
    list_display = ("name", "url", "order", "is_active")
    list_editable = ("order", "is_active")
    search_fields = ("name", "url")
    fields = ("name", "url", "order", "is_active")


@admin.register(m.CustomerReview)
class CustomerReviewAdmin(admin.ModelAdmin):
    list_display = ("customer_name", "rating", "order", "is_active")
    list_editable = ("order", "is_active")


@admin.register(m.ContactRequest)
class ContactRequestAdmin(admin.ModelAdmin):
    list_display = ("created", "name", "email", "phone", "status")
    list_editable = ("status",)
    search_fields = ("name", "email", "phone", "message")
    readonly_fields = ("created",)


@admin.register(m.VisitEvent)
class VisitEventAdmin(admin.ModelAdmin):
    list_display = ("created", "package", "event", "user", "visitor")
    list_filter = ("event", "created", "package__destination")
    readonly_fields = ("created", "package", "event", "user", "visitor")
    search_fields = ("package__title", "user__email")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False



@admin.register(m.HomeUpdate)
class HomeUpdateAdmin(admin.ModelAdmin):
    list_display = ("title", "category", "order", "is_active", "starts_on", "ends_on")
    list_editable = ("order", "is_active")
    list_filter = ("category", "is_active")
    search_fields = ("title", "description")
    fields = ("title", "category", "description", "image", "image_url", "link_url", "order", "is_active", "starts_on", "ends_on")
