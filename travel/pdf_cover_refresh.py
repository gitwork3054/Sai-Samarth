"""PDF-only cover refresh using the existing checksum-verified route library."""
import json
import re
from pathlib import Path
from django.conf import settings
from PIL import Image, ImageOps, ImageStat, ImageFilter
from .pdf_scenic_library import place_in_route

SCENIC = re.compile(r"mountain|valley|hill|himalaya|meadow|tea garden|tea plantation|fort|mahal|palace|temple|monastery|memorial|waterfall|lighthouse|backwater|sea view|lake|river|beach|gopuram|ghat|dzong|tomb", re.I)
GENERIC = re.compile(r"sunset|sunrise|night|wildlife|zoo|deer|elephant|lion|tiger|crowd|portrait|selfie|watermark", re.I)
# Distinctive places for the two multi-stop regional tours flagged by staff.
# Only a listed place already in the package's eligible pool can be selected.
REGIONAL_PREFS = {
    "jammu & kashmir": {"Gulmarg": 34, "Pahalgam": 32, "Srinagar": 12, "Katra": -10, "Jammu": -10},
    "uttarakhand": {"Nainital": 32, "Mussoorie": 28, "Kausani": 26, "Kedarnath": 24, "Badrinath": 24,
                    "Rishikesh": 18, "Haridwar": 8, "Corbett National Park": -15},
}
# Well-identified landscape compositions rather than generic sunset/wildlife.
PREFERRED_TITLES = {
    "Lush green meadows of Gulmarg, J&K, India.jpg",
    "The river Lidder flows through the Pahalgam valley.jpg",
    "Dal lake mountain view.jpg",
    "Landscape reflection in Dal Lake, Srinagar, Kashmir, India.jpg",
    "Lakeview of Nainital- Uttarakhand.jpg",
    "Panorama of Nainital town and lake.jpg",
    "Mussoorie Mountains.jpg",
    "Mussoorie (Mountain view).jpg",
}

def cover_index():
    base=Path(settings.BASE_DIR)
    result={}
    try:
        raw=json.loads((base/"travel/data/pdf_scenic_generated.json").read_text())["photos"]
        for row in raw:
            result[Path(row["file"]).name]=row
    except (OSError, ValueError, KeyError):
        pass
    try:
        raw=json.loads((base/"travel/data/pdf_destination_photos.json").read_text())["photos"]
        for city,row in raw.items():
            if row.get("cover_review_status")=="approved":
                result[Path(row["file"]).name]=dict(row, city=city, title=row.get("reviewed_filename") or row.get("source_url","").rsplit("/",1)[-1])
    except (OSError, ValueError, KeyError):
        pass
    return result

def visual_score(path):
    """Reject unreadable/low-detail crops and rank colour, clarity and portrait fit."""
    try:
        with Image.open(path) as raw:
            rgb=ImageOps.exif_transpose(raw).convert("RGB")
            w,h=rgb.size
            if min(w,h)<360:
                return None
            sample=ImageOps.fit(rgb,(180,270),method=Image.Resampling.LANCZOS)
        gray=sample.convert("L")
        stat=ImageStat.Stat(gray)
        mean,contrast=stat.mean[0],stat.stddev[0]
        if mean<30 or mean>235 or contrast<12:
            return None
        saturation=ImageStat.Stat(sample.convert("HSV").getchannel("S")).mean[0]
        # Interior edge response avoids scoring the artificial image border.
        edge=gray.filter(ImageFilter.FIND_EDGES).crop((4,4,176,266))
        detail=ImageStat.Stat(edge).mean[0]
        portrait_fit=min(1,(w/h)/.667,.667/(w/h))
        return (min(contrast,65)/8 + min(saturation,110)/18
                + min(detail,25)/4 + 5*portrait_fit
                + min(w,h,1500)/300 - abs(mean-130)/45)
    except (OSError, ValueError, ZeroDivisionError):
        return None

def refresh_cover(package, previous, eligible):
    """Choose a different route-verified cover where an adequate alternative exists.

    Do not alter the page-photo picker's sequence or any website image. Keep an
    explicitly approved manual cover, or the existing cover if no safe alternative.
    """
    if package.pdf_cover_verified and package.pdf_cover_image:
        return previous
    index=cover_index()
    from .pdf_photo_picker import visually_reviewed_photos
    reviews=visually_reviewed_photos()
    def permitted(path):
        return path is not None and reviews.get(Path(path).name, {}).get("tier") != -1
    # Explicitly reviewed portrait crops for every currently published itinerary.
    # The live route-approved pool remains authoritative: never use a stale or
    # unrelated image when an administrator changes a tour's route.
    try:
        reviewed=json.loads((Path(settings.BASE_DIR)/"travel/data/pdf_cover_reviewed.json").read_text()).get(package.slug)
    except (OSError, ValueError):
        reviewed=None
    if reviewed:
        for path,_credit in eligible:
            if permitted(path) and Path(path).name == reviewed["file"] and Path(path).name in index:
                return path
    title=str(package.title or "").casefold()
    destination=str(package.destination.name or "").casefold()
    region=str(package.destination.state_or_country or "").casefold()
    prefs=REGIONAL_PREFS.get(region, REGIONAL_PREFS.get(destination, {}))
    stops=[str(r.get("city") or "").casefold() for r in (package.source_details or {}).get("route",[]) if isinstance(r,dict)]
    days=list(package.itinerary.all())
    overnight=" ".join(str(getattr(d,"stay","") or "") for d in days).casefold()
    ranked=[]
    for path,_credit in eligible:
        if not permitted(path) or str(path)==str(previous):
            continue
        row=index.get(Path(path).name)
        if not row:
            continue
        city=row.get("depicted_place") or row.get("city") or ""
        label=row.get("title","").replace("_"," ")
        if not city:
            continue
        score=visual_score(path)
        if score is None:
            continue
        named=place_in_route(city,title)
        actual_stop=city.casefold() in stops or place_in_route(city,overnight)
        # Recognisable places, not a generic transit city or dark sunset.
        score+= (23 if named else 0)+(10 if actual_stop else 0)+(12 if city.casefold()==destination else 0)
        score+= (9 if SCENIC.search(label) else 0)-(14 if GENERIC.search(label) else 0)
        score+=prefs.get(city,0)+(10 if label in PREFERRED_TITLES else 0)
        # A wildlife-only tour should still represent that experience.
        if city in ("Corbett National Park","Sasan Gir","Kaziranga","Ranthambore National Park","Chitwan National Park"):
            if any(w in title for w in ("wildlife","safari")):
                score+=20
        ranked.append((score,str(path),path))
    return max(ranked)[2] if ranked else (previous if permitted(previous) else None)
