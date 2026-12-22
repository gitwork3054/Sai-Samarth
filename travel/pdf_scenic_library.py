"""Checksum-verified, explicitly named scenic assets prepared during build."""
import hashlib
import json
import re
from pathlib import Path
from django.conf import settings

# Exact place aliases, not substitutions for nearby destinations or entire states.
ALIASES = {
    "Trimbakeshwar": ("Tryambakeshwar", "Tryambakeshvar", "Trimbak"),
    "Shirdi": ("Shiradi", "Shiridi"),
    "Grishneshwar": ("Dhrushmeshwar", "Ghrishneshwar", "Grushneshwar", "Ghushmeshwar"),
    "Aundha Nagnath": ("Aundhanagnath", "Aundha Nagnath Temple"),
    "Parli Vaijnath": ("ParliVaijnath", "Parli Vaidyanath"),
    "Shani Shingnapur": ("Shanisingalapur", "Shani Shinganapur"),
    "Ellora": ("Ellora Cave", "Ellora Caves"),
    "Pune": ("Puna",),
    "Cochin": ("Kochi", "Fort Kochi"), "Bangalore": ("Bengaluru",),
    "Mysore": ("Mysuru",), "Alleppey": ("Alappuzha",),
    "Havelock Island": ("Havelock", "Havalock", "Swaraj Dweep", "Radhanagar"),
    "Neil Island": ("Neill Island", "Shaheed Dweep"),
    "Port Blair": ("Sri Vijaya Puram",), "Trivandrum": ("Thiruvananthapuram",),
    "Rameshwaram": ("Rameswaram",), "Dharamshala": ("Dharamsala",),
    "Corbett National Park": ("Jim Corbett", "Corbett"),
    "Ranthambore National Park": ("Ranthambore",), "Sasan Gir": ("Gir National Park", "Gir"),
    "Delhi": ("New Delhi",), "New Delhi": ("Delhi",), "Pondicherry": ("Puducherry",),
    "Badrinath": ("Badarinath",), "Chitwan National Park": ("Chitwan Park", "Chitwan"),
    "Ganga Sagar": ("Gangasagar",), "Vaishno Devi": ("Vaishnodevi",),
    "Varanasi": ("Banaras", "Benares", "Kashi"), "Kodaikanal": ("Kodailkanal",),
    "Coorg": ("Kodagu",), "Mahabalipuram": ("Mamallapuram",), "Prayagraj": ("Allahabad", "Prayag Raj"), "Paro": ("Para",), "Bhimashankar": ("Bhima Shankar",), "Kovalam": ("Kovalam Beach",), "Pokhara": ("Pokhra",),
}

def route_context(package):
    stops = (package.source_details or {}).get("route") or []
    parts = [package.title, package.destination.name]
    parts.extend(row.get("city") for row in stops if isinstance(row, dict))
    for day in package.itinerary.all():
        parts.extend([day.title, day.stay, day.description])
    parts.extend(spot.name for spot in package.sightseeing.all())
    return " ".join(str(x or "") for x in parts).casefold()

def place_in_route(place, context):
    # Bharatpur Beach on Neil Island is not Bharatpur/Keoladeo in Rajasthan.
    if place == "Bharatpur" and re.search(r"\bandaman\b|\bneil island\b|\bhavelock\b|\bport blair\b", context):
        if not re.search(r"\brajasthan\b|\bkeoladeo\b", context):
            return False
    return any(re.search(r"(?<![a-z])" + re.escape(x.casefold()) + r"(?![a-z])", context)
               for x in (place,) + ALIASES.get(place, ()) if x)

def supplemental_route_photos(package):
    base = Path(settings.BASE_DIR).resolve()
    manifest = base / "travel/data/pdf_scenic_generated.json"
    root = (base / "static/img/pdf_destinations").resolve()
    try:
        entries = json.loads(manifest.read_text(encoding="utf-8")).get("photos", [])
    except (OSError, ValueError, TypeError):
        return []
    context = route_context(package)
    result = []
    for item in entries:
        place = item.get("depicted_place", "")
        licence = item.get("license", "")
        source = item.get("source_url", "")
        if not place or not place_in_route(place, context):
            continue
        if item.get("review_status") != "identified_location_and_license":
            continue
        if not source.startswith("https://commons.wikimedia.org/wiki/File:") or not re.match(r"^(?:cc by(?:-sa)?(?: [0-9.]+)?(?: international| unported)?|cc0(?: [0-9.]+)?|public domain)$", licence.casefold()):
            continue
        path = (base / item.get("file", "")).resolve()
        try:
            if not path.is_relative_to(root) or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != item.get("sha256"):
                continue
        except OSError:
            continue
        credit = (f"{place}: {item['photographer']} / Wikimedia Commons ({licence}). "
                  f"{source}. Cropped/resized for brochure. {item.get('license_url', '')}")
        result.append((path, credit))
    return result
