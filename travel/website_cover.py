"""Reviewed landscape photography for website package cards only.

Use existing licensed local assets; do not change PDF photographs or the
administrator's explicit package image/URL. Map exact destination names only.
"""
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from django.conf import settings
from django.templatetags.static import static

DESTINATION_COVERS = {
    "Darjeeling & Gangtok": "scenic-dc809a76b62d5488311f.jpg",
    "Jaipur": "scenic-5a4d5179fdcd505ab0b0.jpg",
    "Lakshadweep": "scenic-6913874e5194b96dc542.jpg",
    "Jodhpur": "scenic-48feca0667bb443e9248.jpg",
    "Amritsar": "scenic-292e50810838654d7206.jpg",
    "Jim Corbett": "scenic-4c5c55de9c86c4002ff7.jpg",
    "Andaman Islands": "scenic-7c42896f5abccc83509f.jpg",
    "Jaisalmer": "scenic-2ab3021f2f78308b162d.jpg",
    "Kaziranga": "scenic-ed8ffa621ce87b2b9641.jpg",
    "Manali": "scenic-845a46eb72e1b7f5a0cd.jpg",
    "Mysore & Coorg": "scenic-000e4de84395600b20da.jpg",
    "Pondicherry": "scenic-e4abc5def7da7b6430a3.jpg",
    "Ranthambore": "scenic-53280faf25280dbf0b24.jpg",
    "Gir & Somnath": "scenic-da40bd0edea3868256fa.jpg",
    "Shimla": "scenic-1692987fd848c6591c35.jpg",
    "Kashmir": "scenic-445ba318b61b49c9accf.jpg",
    "Meghalaya": "scenic-aecceac75734d62c3f79.jpg",
    "Udaipur": "scenic-e7f7d83f3d1b77044698.jpg",
    "Varanasi": "scenic-207670c7e6d665efeac7.jpg",
    "Ooty & Coonoor": "scenic-f03fc66a56c8aa64bf8d.jpg",
    "Golden Triangle": "scenic-030b121fdd6cea690ba8.jpg",
    "Rishikesh": "scenic-7bf15dab9bc8d2d70e3b.jpg",
    "Goa": "scenic-f689130149e034bd3da7.jpg"
}

@lru_cache(maxsize=4)
def _index(base):
    """Read attribution metadata for the already bundled photo assets."""
    result = {}
    data = Path(base) / "travel/data"
    try:
        for row in json.loads((data / "pdf_scenic_generated.json").read_text())["photos"]:
            if row.get("review_status") == "identified_location_and_license":
                result[Path(row["file"]).name] = row
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        for row in json.loads((data / "pdf_destination_photos.json").read_text())["photos"].values():
            if row.get("cover_review_status") == "approved":
                result[Path(row["file"]).name] = row
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return result

@lru_cache(maxsize=4)
def _reviewed_routes(base):
    try:
        return json.loads((Path(base) / "travel/data/website_cover_reviewed.json").read_text())
    except (OSError, ValueError, TypeError):
        return {}

@lru_cache(maxsize=512)
def _verified_file(base, filename):
    row = _index(base).get(filename, {})
    rel = row.get("file", "")
    if not rel.startswith("static/img/pdf_destinations/") or not row.get("sha256"):
        return ""
    root = (Path(base) / "static/img/pdf_destinations").resolve()
    path = (Path(base) / rel).resolve()
    try:
        if path.is_relative_to(root) and hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"]:
            return rel.removeprefix("static/")
    except OSError:
        pass
    return ""

def is_imported_cover_default(package):
    """Replace only the exact known imported URL, never arbitrary owner URLs."""
    route = _reviewed_routes(str(settings.BASE_DIR)).get(package.slug, {})
    return bool(package.cover_url and package.cover_url == route.get("legacy_url"))


def reviewed_website_cover(package):
    """Return a vetted local image, or let the legacy cover logic run."""
    base = str(settings.BASE_DIR)
    route = _reviewed_routes(base).get(package.slug)
    if route:
        # Route assignments are tied to the exact slug; require the location
        # still appears in the current title, destination or structured stops.
        from .pdf_scenic_library import place_in_route, route_context
        stops = (package.source_details or {}).get("route") or []
        context = " ".join([package.title, package.destination.name] +
                           [str(row.get("city") or "") for row in stops if isinstance(row, dict)]).casefold()
        city = route.get("city")
        # Some older imports omit structured stops; use the itinerary only
        # for an existing package when the quick context cannot locate it.
        if city and not place_in_route(city, context) and package.pk:
            context = route_context(package)
        if city and place_in_route(city, context):
            path = _verified_file(base, route.get("file", ""))
            if path:
                return static(path)
    filename = DESTINATION_COVERS.get(package.destination.name)
    if filename:
        path = _verified_file(base, filename)
        if path:
            return static(path)
    return ""

def website_cover_credits():
    base = str(settings.BASE_DIR)
    selected = set(DESTINATION_COVERS.values())
    selected.update(row.get("file", "") for row in _reviewed_routes(base).values())
    for filename in sorted(selected):
        row = _index(base).get(filename)
        if row and row.get("source_url"):
            yield filename, {
                "source": row["source_url"], "title": row.get("title") or row.get("reviewed_filename") or filename,
                "author": row.get("photographer", "Wikimedia Commons contributor"),
                "license": row.get("license", "View license"), "license_url": row.get("license_url") or row["source_url"],
            }
