from datetime import date, timedelta
from hashlib import sha1
import json
from urllib.parse import unquote, urlparse

from django.conf import settings

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, JsonResponse, FileResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST
from django.utils import timezone

from . import models as m
from .domestic_states import domestic_groups, international_groups
from .enhancements import record_event, relevant_tours, sightseeing_schema
from .curated_photos import SOURCES
from .flamingo_catalog import FLAMINGO_COUNTRIES, flamingo_grouped_countries
from .flamingo_cards import load_catalog, trip_key, partner_trips
from .forms import EnquiryForm
from .pdf import build_itinerary_pdf
from .services import calculate_price, notify_enquiry_received

ACTIVE = m.Package.objects.filter(is_active=True).select_related("destination").prefetch_related("themes", "audiences")

PRESETS = {
    "domestic": ("Domestic tour packages", {"region": "domestic"}),
    "international": ("International tour packages", {"region": "international"}),
    "group": ("Group tours", {"tour_type": "group"}),
    "corporate": ("Corporate tours", {"tour_type": "corporate"}),
    "corporate_catalogue": ("Corporate tour packages", {"tour_type": "corporate"}),
    "offers": ("Offers & discounts", {"offers": "1"}),
    "events": ("Events & festival tours", {"events": "1"}),
}
DURATIONS = {"1-3": (1, 3), "4-6": (4, 6), "7-9": (7, 9), "10-14": (10, 14), "15+": (15, 99)}
BUDGETS = {"0-20000": (0, 20000), "20000-40000": (20000, 40000), "40000-80000": (40000, 80000), "80000-150000": (80000, 150000), "150000+": (150000, 10**9)}
BUDGET_LABELS = {"0-20000": "Under ₹20k", "20000-40000": "₹20k – 40k", "40000-80000": "₹40k – 80k", "80000-150000": "₹80k – 1.5L", "150000+": "Above ₹1.5L"}


def photo_credits(request):
    path = settings.MEDIA_ROOT / "photo-credits.json"
    credits = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    known = {entry.get("source") for entry in credits.values()}
    for source in set(SOURCES.values()) - known:
        title = unquote(urlparse(source).path).split("/File:", 1)[-1].replace("_", " ")
        credits["curated/" + sha1(source.encode("utf-8")).hexdigest()[:12]] = {
            "source": source, "title": title,
            "author": "Creator listed on the file page", "license": "View license",
            "license_url": source,
        }
    from .website_cover import website_cover_credits
    for filename, credit in website_cover_credits():
        credits["reviewed-card/" + filename] = credit
    return render(request, "travel/photo_credits.html", {"credits": sorted(credits.items())})


def _filter(qs, p):
    q = (p.get("q") or "").strip()
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(tour_code__iexact=q) | Q(destination__name__icontains=q)
                       | Q(destination__state_or_country__icontains=q) | Q(short_description__icontains=q))
    if p.get("region") in ("domestic", "international"):
        qs = qs.filter(destination__region=p["region"])
    if p.get("state"):
        selected = next((g for g in domestic_groups(m.Package.objects.filter(is_active=True, destination__region="domestic").select_related("destination")) if g["slug"] == p["state"]), None)
        qs = qs.filter(destination__region="domestic", pk__in=selected["package_ids"] if selected else [])
    if p.get("country"):
        selected = next((g for g in international_groups(m.Package.objects.filter(is_active=True, destination__region="international").select_related("destination")) if g["slug"] == p["country"]), None)
        qs = qs.filter(destination__region="international", destination_id__in=selected["destination_ids"] if selected else [])
    if p.get("destination"):
        qs = qs.filter(Q(destination__slug=p["destination"]) | Q(destination__state_or_country__iexact=p["destination"]))
    if p.get("tour_type") in ("individual", "group", "corporate"):
        qs = qs.filter(tour_type=p["tour_type"])
    if p.get("theme"):
        qs = qs.filter(themes__slug=p["theme"])
    if p.get("audience"):
        qs = qs.filter(audiences__slug=p["audience"])
    if p.get("duration") in DURATIONS:
        lo, hi = DURATIONS[p["duration"]]
        qs = qs.filter(days__gte=lo, days__lte=hi)
    if p.get("budget") in BUDGETS:
        lo, hi = BUDGETS[p["budget"]]
        qs = qs.filter(price_on_request=False, base_price__gte=lo, base_price__lt=hi)
    today = date.today()
    if p.get("offers"):
        qs = qs.filter(discount_percent__gt=0).filter(Q(offer_valid_till__isnull=True) | Q(offer_valid_till__gte=today))
    if p.get("events"):
        qs = qs.filter(is_event=True)
    sort = p.get("sort")
    qs = qs.distinct()
    return {"price_low": qs.order_by("base_price"), "price_high": qs.order_by("-base_price"),
            "duration": qs.order_by("days"), "newest": qs.order_by("-created")}.get(sort, qs)


def home(request):
    today = timezone.localdate()
    base = ACTIVE
    offers = base.filter(discount_percent__gt=0).filter(Q(offer_valid_till__isnull=True) | Q(offer_valid_till__gte=today)).order_by("-discount_percent")[:6]
    events = base.filter(is_event=True).order_by("event_date")[:6]
    updates = list(m.HomeUpdate.objects.filter(is_active=True).filter(
        Q(starts_on__isnull=True) | Q(starts_on__lte=today)
    ).filter(Q(ends_on__isnull=True) | Q(ends_on__gte=today)))
    # Keep the card useful before the owner uploads announcement posters.
    if not updates:
        seen = set()
        for category, packages in (("offer", offers), ("event", base.filter(is_event=True).filter(Q(event_date__isnull=True) | Q(event_date__gte=today)).order_by("event_date")[:6]),
                                   ("update", base.order_by("-created")[:4])):
            for package in packages:
                if package.pk in seen:
                    continue
                seen.add(package.pk)
                updates.append({"title": package.title, "category": category,
                                "description": package.short_description, "photo": package.cover,
                                "link_url": package.get_absolute_url()})
    ctx = {
        "home_updates": updates,
        "offers": offers, "events": events, "customer_reviews": m.CustomerReview.objects.filter(is_active=True)[:12],
        "domestic": base.filter(destination__region="domestic", is_featured=True)[:6] or base.filter(destination__region="domestic")[:6],
        "international": base.filter(destination__region="international", is_featured=True)[:6] or base.filter(destination__region="international")[:6],
        "group_tours": base.filter(tour_type="group")[:3],
        "audiences": m.Audience.objects.annotate(n=Count("packages")),
        "popular": m.Destination.objects.filter(is_popular=True).annotate(n=Count("packages"))[:8],
        "destinations": m.Destination.objects.annotate(n=Count("packages")).filter(n__gt=0),
        "total_packages": base.count(),
        "durations": DURATIONS.keys(), "budgets": [(k, v) for k, v in BUDGET_LABELS.items()],
    }
    return render(request, "travel/home.html", ctx)



def international_trip_list(request, params):
    """Browse partner trips locally; only individual trip links leave the site."""
    countries = sorted(FLAMINGO_COUNTRIES, key=lambda country: country["name"].lower())
    country_slug = params.get("country", "")
    selected = next((country for country in countries if country["slug"] == country_slug), None)
    if country_slug and not selected:
        raise Http404("Country not found")
    if not country_slug and not request.GET:
        return render(request, "travel/international_countries.html", {
            "countries": countries, "country_groups": flamingo_grouped_countries(),
            "group_only": False, "title": "International tour packages",
        })
    catalogue = load_catalog()
    cards = []
    for country in ([selected] if selected else countries):
        for card in catalogue["countries"].get(country["slug"], []):
            cards.append({**card, "country": country["name"], "save_key": trip_key(card["url"])})
    # A shared itinerary can appear under several destinations.
    cards = list({card["url"]: card for card in cards}.values())
    query = params.get("q", "").strip().casefold()
    if query:
        cards = [card for card in cards if query in " ".join(str(card.get(key, "")) for key in ("title", "code", "cities", "country")).casefold()]
    if params.get("tour_type") in ("group", "individual"):
        cards = [card for card in cards if card["style"] == params["tour_type"]]
    if params.get("duration") in DURATIONS:
        low, high = DURATIONS[params["duration"]]
        cards = [card for card in cards if low <= card["days"] <= high]
    if params.get("budget") in BUDGETS:
        low, high = BUDGETS[params["budget"]]
        cards = [card for card in cards if card["price"] > 0 and low <= card["price"] <= high]
    if params.get("sort") == "price_low":
        cards.sort(key=lambda card: (not card["price"], card["price"]))
    elif params.get("sort") == "price_high":
        cards.sort(key=lambda card: (not card["price"], -card["price"]))
    elif params.get("sort") == "duration":
        cards.sort(key=lambda card: (not card["days"], card["days"]))
    page = Paginator(cards, 12).get_page(request.GET.get("page"))
    keep = request.GET.copy()
    keep.pop("page", None)
    return render(request, "travel/international_trips.html", {
        "title": (selected["name"] + " tour packages") if selected else "International tour packages",
        "selected_country": selected, "countries": countries, "params": params,
        "page": page, "count": page.paginator.count, "qs_keep": keep.urlencode(),
        "durations": DURATIONS, "budgets": BUDGET_LABELS.items(),
        "active_filters": any(params.get(key) for key in ("q", "tour_type", "duration", "budget", "sort")),
    })


def package_list(request, preset=None):
    params = request.GET.copy()
    title = "All tour packages"
    if preset:
        title, forced = PRESETS[preset]
        for k, v in forced.items():
            params.setdefault(k, v)
    states = domestic_groups(ACTIVE.filter(destination__region="domestic")) if preset == "domestic" else []
    selected_state = next((g for g in states if g["slug"] == params.get("state")), None)
    if preset == "domestic":
        params["region"] = "domestic"
        if params.get("state") and not selected_state:
            raise Http404("State not found")
        if selected_state:
            title = selected_state["name"] + " tour packages"
        elif not any(params.get(k) for k in ("q", "destination", "theme", "audience", "duration", "budget", "tour_type", "offers", "events")):
            return render(request, "travel/domestic_states.html", {"states": states, "title": "Domestic tour packages"})
    selected_country = None
    if preset == "international":
        return international_trip_list(request, params)

    if preset in ("international", "group") and (preset == "international" or params.get("region") == "international"):
        params["region"] = "international"
        country_base = ACTIVE.filter(destination__region="international")
        if preset == "group":
            params["tour_type"] = "group"
            external_links = m.InternationalGroupLink.objects.filter(is_active=True)
            if not any(params.get(k) for k in ("q","destination","theme","audience","duration","budget","offers","events","country")):
                return render(request, "travel/international_countries.html", {"countries": [], "external_links": external_links, "group_only": True, "title": "International group tours"})
            country_base = country_base.filter(tour_type="group")
        countries = international_groups(country_base)
        if params.get("country"):
            selected_country = next((g for g in countries if g["slug"] == params["country"]), None)
            if not selected_country:
                raise Http404("Country not found")
            title = selected_country["name"] + (" group tours" if preset == "group" else " tour packages")
        elif not any(params.get(k) for k in ("q","destination","theme","audience","duration","budget","offers","events")):
            return render(request, "travel/international_countries.html", {"countries":countries,"group_only":preset=="group","title":title})
    if preset == "group":
        params["tour_type"] = "group"
    if preset in ("corporate", "corporate_catalogue"):
        params["tour_type"] = "corporate"
    qs = _filter(ACTIVE, params)
    destination_filter = Q(packages__is_active=True)
    if preset == "corporate_catalogue":
        destination_filter &= Q(packages__tour_type="corporate")
    page = Paginator(qs, 12).get_page(request.GET.get("page"))
    keep = request.GET.copy()
    keep.pop("page", None)
    ctx = {
        "corporate_services": m.CorporateService.objects.filter(is_active=True) if preset == "corporate" else [], "selected_state": selected_state, "selected_country": selected_country, "page": page, "count": page.paginator.count, "title": title, "preset": preset, "params": params,
        "themes": m.Theme.objects.all(), "audiences": m.Audience.objects.all(),
        "destinations": m.Destination.objects.annotate(n=Count("packages", filter=destination_filter)).filter(n__gt=0),
        "durations": DURATIONS.keys(), "budgets": BUDGET_LABELS.items(), "qs_keep": keep.urlencode(),
        "active_filters": any(request.GET.get(k) for k in ("q", "destination", "theme", "audience", "duration", "budget", "region", "state", "country", "tour_type", "offers", "events")),
    }
    return render(request, "travel/corporate_landing.html" if preset == "corporate" else "travel/package_list.html", ctx)


def package_detail(request, slug):
    pkg = get_object_or_404(ACTIVE.prefetch_related("itinerary", "sightseeing", "gallery", "hotels", "activities", "departure_cities"), slug=slug)
    gallery = list(pkg.gallery.all())
    used_sources = {SOURCES.get(f"{pkg.destination.name}|{g.caption}") for g in gallery}
    gallery_fallback = []
    for spot in pkg.sightseeing.all():
        source = SOURCES.get(f"{pkg.destination.name}|{spot.name}") or SOURCES.get(f"{pkg.destination.name}|")
        if source and source not in used_sources and len(gallery) + len(gallery_fallback) < 6:
            gallery_fallback.append(spot)
            used_sources.add(source)
    similar, more_here = relevant_tours(pkg, ACTIVE)
    record_event(request, pkg, "view")
    hotels_by_tier = {}
    for h in pkg.hotels.all():
        hotels_by_tier.setdefault(h.get_tier_display(), []).append(h)
    ctx = {
        "pkg": pkg, "similar": similar, "more_here": more_here, "hotels_by_tier": hotels_by_tier,
        "gallery_fallback": gallery_fallback, "sightseeing_schema": sightseeing_schema(pkg),
        "places": m.Destination.objects.filter(region=pkg.region).exclude(pk=pkg.destination_id).annotate(n=Count("packages")).filter(n__gt=0).order_by("-is_popular", "display_order", "name")[:8],
        "config": pkg.pricing_config(), "tiers_available": [("standard", "Standard", 0), ("deluxe", "Deluxe", pkg.deluxe_upgrade), ("premium", "Premium", pkg.premium_upgrade)],
        "is_saved": request.user.is_authenticated and pkg.saved_by.filter(user=request.user).exists(),
    }
    return render(request, "travel/package_detail.html", ctx)


def package_pdf(request, slug):
    allowed = m.Package.objects.all() if request.user.is_staff and request.user.has_perm("travel.view_package") else ACTIVE
    pkg = get_object_or_404(allowed, slug=slug)
    record_event(request, pkg, "pdf")
    inline = request.GET.get("preview") == "1"
    filename = f"{pkg.tour_code or 'tour'}-{pkg.slug}.pdf"
    if pkg.use_custom_pdf and pkg.custom_itinerary_pdf:
        # FileResponse streams large uploads without loading the entire file
        # into server memory; the storage backend handles the file location.
        return FileResponse(
            pkg.custom_itinerary_pdf.open("rb"),
            as_attachment=not inline,
            filename=filename,
            content_type="application/pdf",
        )
    resp = HttpResponse(build_itinerary_pdf(pkg, m.SiteSettings.get()), content_type="application/pdf")
    disposition = "inline" if inline else "attachment"
    resp["Content-Disposition"] = f'{disposition}; filename="{filename}"'
    return resp


@require_POST
def customized_package_pdf(request, slug):
    """Generate a per-visitor PDF from validated calculator options.

    No customer selection is written back to the package or to other users.
    A separately uploaded standard PDF is never modified by this endpoint.
    """
    from .services import calculate_price
    from .cinematic_pdf import build_cinematic_pdf

    pkg = get_object_or_404(ACTIVE.prefetch_related("itinerary", "sightseeing", "hotels", "activities"), slug=slug)
    try:
        adults = int(request.POST.get("adults", 2))
        children = int(request.POST.get("children", 0))
    except (TypeError, ValueError):
        return HttpResponse("Invalid traveller counts.", status=400)
    if not 1 <= adults <= 40 or not 0 <= children <= 20:
        return HttpResponse("Invalid traveller counts.", status=400)

    tier = request.POST.get("hotel_tier", "standard")
    if tier not in {"standard", "deluxe", "premium"}:
        return HttpResponse("Invalid hotel category.", status=400)
    city = request.POST.get("departure_city", "")
    if len(city) > 80 or (city and not pkg.departure_cities.filter(city=city).exists()):
        return HttpResponse("Invalid departure city.", status=400)

    raw_ids = request.POST.get("activities", "")
    try:
        ids = [int(i) for i in raw_ids.split(",") if i.strip()]
    except ValueError:
        return HttpResponse("Invalid selected activities.", status=400)
    if len(ids) > 30 or len(ids) != len(set(ids)) or any(
        not pkg.activities.filter(pk=pk).exists() for pk in ids
    ):
        return HttpResponse("Invalid selected activities.", status=400)

    quote = calculate_price(pkg, adults, children, tier, city, ids)
    choices = {
        "adults": adults, "children": children,
        "tier": tier, "tier_label": tier.title(),
        "departure_city": city, "quote": quote,
    }
    data = build_cinematic_pdf(pkg, m.SiteSettings.get(), customization=choices)
    record_event(request, pkg, "pdf")
    response = HttpResponse(data, content_type="application/pdf")
    tour_code = pkg.tour_code or "tour"
    response["Content-Disposition"] = (
        f'attachment; filename="{tour_code}-{pkg.slug}-customized.pdf"'
    )
    response["Cache-Control"] = "private, no-store"
    return response


@require_POST
def toggle_save(request, slug):
    if not request.user.is_authenticated:
        return JsonResponse({"login": True}, status=401)
    pkg = get_object_or_404(m.Package, slug=slug, is_active=True)
    obj, created = m.SavedPackage.objects.get_or_create(user=request.user, package=pkg)
    if not created:
        obj.delete()
    return JsonResponse({"saved": created})


@require_POST
def toggle_international_save(request, key):
    if not request.user.is_authenticated:
        return JsonResponse({"login": True}, status=401)
    saved = m.SavedInternationalTrip.objects.filter(user=request.user, trip_key=key).first()
    if saved:
        saved.delete()
        return JsonResponse({"saved": False})
    trip = partner_trips().get(key)
    if not trip:
        raise Http404("Trip not found")
    _, created = m.SavedInternationalTrip.objects.get_or_create(
        user=request.user, trip_key=key, defaults={"trip": trip})
    return JsonResponse({"saved": True})


@require_POST
def create_enquiry(request, slug):
    pkg = get_object_or_404(ACTIVE, slug=slug)
    form = EnquiryForm(request.POST)
    if not form.is_valid():
        return JsonResponse({"ok": False, "errors": {k: v[0] for k, v in form.errors.items()}}, status=400)
    d = form.cleaned_data
    site_settings = m.SiteSettings.get()
    if site_settings.booking_terms and not d["terms_accepted"]:
        return JsonResponse({"ok":False,"errors":{"terms_accepted":"Please read and accept the booking terms."}}, status=400)
    if d["website"]:  # honeypot tripped: pretend success
        return JsonResponse({"ok": True, "reference": "—"})
    valid_ids = set(pkg.activities.values_list("id", flat=True))
    act_ids = [i for i in d["activities"] if i in valid_ids]
    if d["departure_city"] and not pkg.departure_cities.filter(city=d["departure_city"]).exists():
        d["departure_city"] = ""
    calc = calculate_price(pkg, d["adults"], d["children"], d["hotel_tier"], d["departure_city"], act_ids)
    enq = m.Enquiry.objects.create(
        package=pkg, user=request.user if request.user.is_authenticated else None,
        name=d["name"], email=d["email"], phone=d["phone"], travel_date=d["travel_date"], adults=d["adults"], children=d["children"],
        hotel_tier=d["hotel_tier"], departure_city=d["departure_city"], message=d["message"], total_price=calc["total"], price_breakdown=calc, terms_accepted=d["terms_accepted"], terms_snapshot=site_settings.booking_terms if d["terms_accepted"] else "")
    enq.activities.set(act_ids)
    notify_enquiry_received(enq)
    return JsonResponse({"ok": True, "reference": enq.reference, "total": calc["total"]})

