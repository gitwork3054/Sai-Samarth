#!/usr/bin/env python3
"""Stage real, licensed, route-specific sunset photographs for PDF review.

Run from the repository in the staging workflow. Never use generated pictures
or arbitrary stock images. Candidate photos are metadata- and pixel-screened;
the review sheets still require a visual review before production deployment.
"""
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageStat, ImageFilter
import fetch_pdf_scenic_photos as base

ROOT, DATA, OUT = base.ROOT, base.DATA, base.OUT
MANIFEST = base.MANIFEST
REVIEW_DIR = ROOT / "pdf-sunset-review"
GOLDEN = re.compile(r"\b(sunset|sunrise|dusk|dawn|twilight|golden hour|evening|blue hour|illuminated|night)\b", re.I)
SCENIC = re.compile(r"\b(fort|palace|mahal|temple|mandir|monastery|dzong|memorial|tomb|ghat|lake|river|sea|beach|waterfall|mountains?|hills?|valley|meadows?|tea gardens?|plantations?|wetlands?|forest|backwaters?|bridge|lighthouse|island|garden|desert|dunes|landscape|panorama|national park|waterfront)\b", re.I)
BAD = re.compile(r"\b(portrait|selfie|wedding|people|crowd|procession|devotees|pilgrims|dancers?|festival|group photo|tourist group|market stall|map|drawing|illustration|painting|poster|logo|stamp|watermark|signboard|statue closeup|cityscape|city skyline|city view from)\b", re.I)
ALIASES = {
    "Havelock Island": ("Havelock", "Swaraj Dweep", "Radhanagar"),
    "Neil Island": ("Neill Island", "Shaheed Dweep"),
    "Port Blair": ("Sri Vijaya Puram",), "Cochin": ("Kochi", "Fort Kochi"),
    "Alleppey": ("Alappuzha",), "Bangalore": ("Bengaluru",), "Mysore": ("Mysuru",),
    "Dharamshala": ("Dharamsala",), "Coorg": ("Kodagu", "Madikeri"),
    "Trivandrum": ("Thiruvananthapuram",), "Rameshwaram": ("Rameswaram",),
    "Kovalam": ("Covalam",), "Kumarakom": ("Kumarakom", "Kumarkom"),
    "Corbett National Park": ("Jim Corbett National Park", "Jim Corbett", "Corbett"),
    "Sasan Gir": ("Gir National Park", "Sasan Gir"), "Ranthambore National Park": ("Ranthambore",),
    "Pondicherry": ("Puducherry",), "Varanasi": ("Banaras", "Benares", "Kashi"),
    "Prayagraj": ("Allahabad", "Prayag Raj"), "Pokhara": ("Pokhra",),
    "Delhi": ("New Delhi",), "New Delhi": ("Delhi",),
    "Mahabalipuram": ("Mamallapuram",), "Bhimashankar": ("Bhimashanker",),
    "Badrinath": ("Badarinath",), "Ganga Sagar": ("Gangasagar",),
    "Chitwan National Park": ("Chitwan",), "Kodaikanal": ("Kodailkanal",),
    "Jaisalmer": ("Jaisalmer Fort",), "Kabini": ("Kabini River", "Kabini Reservoir"),
    "Pelling": ("Pelling Sikkim",), "Lachung": ("Lachung Sikkim",),
}
# Exact file titles researched from individual Commons file pages; the API
# verifies their author, licence, resolution and canonical URL again.
SEEDS = {
    "Jaipur": ["Jaipur Albert hall museum.jpg", "Amber fort in Jaipur at night.jpg",
        "Amber Fort at night, Jaipur.jpg", "Albert Hall Museum (Night).jpg",
        "Amer Fort dusk panorama.jpg", "Hawa Mahal Sunset View Jaipur Rajasthan.jpg",
        "Lights of the Hawa Mahal Under Mars - Jaipur.jpg"],
    "Ayodhya": ["A boat in the Sarayu River, Ayodhya.jpg", "Ram Ki Paidi waterfront.jpg"],
    "Jodhpur": ["Mehrangarh Fort sunset.jpg"],
    "Kabini": ["2006-kabini-sunset.jpg", "Sunset at Kabini River, overlooking Nagarhole National Park.jpg"],
    "Kovalam": ["Sunset at Kovalam Beach.jpg", "Sunset at Kovalam beach.jpg",
        "Kovalam beach sunset.jpg", "Kovalam Light house beach evening.jpg",
        "A view from the Covalam Light House during sunset, Kerala.jpg", "Kovalam Beach Sunrise.jpg"],
    "Kumarakom": ["Kumarkom.jpg", "KumarakomHouseBoat.jpg"],
    "Nainital": ["Naini lake - 1.jpg", "Naini lake of Nainital.jpg"],
    "Trimbakeshwar": ["Trimbakeshwar temple front view.jpg", "Trimbakeshwar Temple, Nashik.jpg"],
    "Bhimashankar": ["Bhimashankar temple front.jpg", "Bhimashankar temple.JPG"],
    "Grishneshwar": ["Grishneshwar Temple Shiva Jyotirlinga Maharashtra India.jpg"],
}
# Exact destination-specific source pages for the seven coverage failures.
for city, titles in {
  "Rishikesh": [
    "LaxmanJhoola.jpg",
    "Rishikesh, Lakshman Jhula.jpg",
    "Rishikesh-Lakshman Jhula by Kaustubh Nayyar.jpg",
    "Ganges at Rishikesh from Lakshman Jhula.jpg",
    "Rishikesh Ghat and Ram Jhulla.jpg",
    "Ganga at Rishikesh.jpg",
    "Ram Jhula over the Ganges, Rishikesh, August 2024.jpg",
    "Ganges river in Rishikesh.jpg",
    "Laxman jhulaa.jpg"
  ],
  "Mussoorie": [
    "Sunset at Queen of Hills.JPG",
    "Queen of Mountains, Mussoorie.jpg"
  ],
  "Amritsar": [
    "Golden Temple (Harmandir Sahib) at night, Amritsar, Punjab, India (2017) 1.jpg",
    "Amritsar Golden Temple Night.jpg",
    "Golden Temple at sunset.jpg",
    "Golden Temple - Amritsar India.jpg",
    "The Golden Temple,Amritsar.JPG",
    "Harmandir Sahib Illuminated at Night, Amritsar, Punjab, India.jpg",
    "Harmandir Sahib Reflected in the Amrit Sarovar at Amrit Vela, Amritsar, Punjab, India.jpg",
    "Golden Temple and the Silver Moon.jpg"
  ],
  "Dalhousie": [
    "Dalhousie sunset from the hills.jpg",
    "Khajjiar Dalhousie.jpg",
    "Dainkund Peak Panoramic view.jpg",
    "Dalhousie 2.jpg",
    "Khajjiar, Dalhousie.jpg",
    "Dalhousie Dainkund 01.jpg"
  ],
  "Kovalam": [
    "Kovalam kerala.jpg",
    "Kovalam Lighthouse Beach.JPG",
    "Kovalam lighthouse.JPG",
    "Kovalam Beach , Kerala.jpg",
    "Lighthouse at Kovalam Beach, Thiruvananthapuram.jpg",
    "Kovalam beach 01.JPG",
    "Lighthouse Kovalam.jpg",
    "Thiruvananthapuram Kovalam Beach.jpg",
    "Sunset at Kovalam beach.2.jpg",
    "Kovalam beach(1).jpg",
    "Kovalam Hawa Beach Evening.jpg",
    "Kovalam Beach, Lighthouse.jpg"
  ],
  "Jodhpur": [
    "Mandore Gardens - Jodhpur district - Rajasthan - DSC 3450.jpg",
    "Jaswant Thada.jpg",
    "Jaswant Thada (Jodhpur).jpg",
    "Jaswant thada ,Jodhpur.jpg",
    "Jaswant Thada, Jodhpur,.jpg",
    "Umaid Bhawan, Jodhpur.jpg",
    "Jaswat Thada, Jodhpur, Rajasthan.jpg"
  ],
  "Jaisalmer": [
    "Gadisar Lake, Jaisalamer.jpg",
    "Gadisar Lake - Jaisalmer.jpg",
    "Gadisar lake jaiselmer.jpg",
    "Gadisar Lake Jaisalmer.jpg",
    "Gadisar Lake in Jaisalmer.jpg",
    "JAISLMER GADISAGAR LAKE.jpg",
    "Jaisalmer Sam Sand Dunes.jpg",
    "Sunset over sand dunes of Jaisalmer.jpg",
    "Sunrise over Sand Dunes.jpg",
    "Jaisalmer - sunset over the sand dunes (5317864884).jpg",
    "Sunset Sand Dunes Jaisalmer Dec14 DSC 6540.jpg",
    "Scenic sunset.jpg",
    "Sunset Jaisalmer.jpg",
    "Sunrise over Sand Dunes - Jaisalmer.jpg",
    "Sunset in desert of jaisalmer.jpg",
    "The Sunset At The Desert.jpg",
    "Sunrise at sams sand dunes.JPG",
    "Jaisalmer sunset.jpg"
  ],
  "Lachung": [
    "Yumthang Valley, Lachung Sikkim.jpg",
    "Bhim Nala Waterfall.jpg",
    "Lachung river, lachung, sikkim, India.jpg",
    "A small River near Zero Point, Sikkim.png",
    "Yumthang valley, Lachung Sikkim India 2012.jpg"
  ],
  "Pelling": [
    "Sunrise over Kangchenjunga.jpg",
    "Kunchenjunga.jpg",
    "Kanchenjunga from Pelling.jpg",
    "Kanchenjunga Peak as viewed from Pelling, Sikkim.jpg"
  ],
  "Gangtok": [
    "The Sunrise of the Mountains.jpg",
    "Sunset from Sikkim (18001761232).jpg"
  ],
  "Darjeeling": [
    "Kangchenjunga at Sunrise.jpg",
    "Kanchenjunga from Tiger Hill at dawn.jpg"
  ]
}.items():
    SEEDS.setdefault(city, []).extend(titles)
# Fill coverage gaps found after strict visual screening across all 105 PDFs.
for city, titles in {
  "Ayodhya": [
    "Sarayu River night view, Ayodhya 001.jpg",
    "Ram ki Paidi.jpg",
    "Ram Paidi Ayodhya.jpg",
    "Ayodhya city at night.jpg",
    "Saryu.JPG"
  ],
  "Varanasi": [
    "Varanasi, India, Sunset in Varanasi, Sacred and mystical Ganges.jpg",
    "Sunset over the Ganges ghats, Varanasi, India - October 2014.jpg",
    "Ganges Varanasi at sunset.JPG",
    "Varanasi, India, Sunset in Varanasi on sacred and mystical Ganges.jpg",
    "Varanasi, India, Sunset in Varanasi.jpg",
    "A ghat at Ganga Varanasi.jpg",
    "Varanasi Ganga Ghat.jpg",
    "Varanasi Sunrise.jpg",
    "View of Banaras Ghats from Ganga.jpg",
    "Sunrise at the Ganges near Varanasi.JPG",
    "View of the ghats at Varanasi.jpg",
    "Sunise ganga river from ghats of varanasi.jpg"
  ],
  "Prayagraj": [
    "Sunset at Sangam.jpg",
    "Allahabad (Prayag Sangam).jpg"
  ],
  "Chennai": [
    "Sunrise, Marina Beach.jpg",
    "Sunrise at Chennai Marina beach.jpg",
    "Sunrise at Marina.jpg",
    "Sunset at Marina beach, chennai.JPG",
    "Sunset at Marina beach, chennai1.JPG",
    "Sunset at Marina beach, chennai2.JPG",
    "Sunset at Marina beach, chennai3.JPG",
    "Sunset seen from Marina Beach 1.JPG",
    "Marina beach, Chennai aerial view.jpg",
    "Marina Beach dusk panorama.jpg"
  ],
  "Pondicherry": [
    "Sunrise at Bay of Bengal form Promenade Beach, Puducherry.jpg",
    "Sunrise in pondicherry.jpg",
    "Sunrise of Poducherry.jpg",
    "Sunrise at the Pondicherry shore of happiness,.jpg",
    "Beach Promenade, Pondicherry, India.jpg",
    "Pondicherry Early Morning.jpg"
  ],
  "Diu": [
    "Nagoa beach 1 DIU.jpg",
    "Nagoa Beach 2 DIU.jpg"
  ],
  "Sasan Gir": [
    "Gir National Park 3.jpg",
    "Sunrise over Gir National Park1.jpg",
    "Gir National Park Landscape.jpg",
    "Sunrise over Gir National Park3.jpg",
    "Sunrise over Gir National Park2.jpg",
    "Sunrise over Kamleshwar Reservoir - Gir National Park.jpg",
    "Lions of Gir Forest.jpg"
  ],
  "Corbett National Park": [
    "Grasslands of jim corbett national park.jpg",
    "Jim Corbett National Park River.jpg",
    "Corbett NP 2.JPG",
    "River in Corbett National Park.jpg",
    "Jim corbett national park river 01.jpg",
    "Bengal Tiger resting on river bed in dawn at Jim Corbett National Park.jpg",
    "Water Stream Jim Corbett National Park.jpg",
    "Sun Rays at Jim Corbett National Park.jpg",
    "Sunrise in Jim Corbett.jpg",
    "Sunset at dhikala.jpg",
    "Ramganga.jpg",
    "Elephants - Jim Corbett National Park.jpg",
    "The River Kosi In Corbett National Park.jpg"
  ],
  "Havelock Island": [
    "Havelock Island, Radhanagar Beach at sunset, Andaman Islands.jpg",
    "Havelock Island, Radhanagar Beach sunset, Andaman Islands.jpg",
    "Havelock Island, Sunset at the beach, Andamans.jpg",
    "Havelock Island, Radhanagar Beach before sunset, Andaman Islands.jpg",
    "Sunset at Radhanagar Beach, Havelock Island Andaman, India.jpg",
    "Havelock Sunset.jpg",
    "Sunrise at Radhanagar Beach.jpg",
    "Radha Nagar beach, Havelock Island, Andamn, India- Sun set view.jpg",
    "Havelock Island, Sunset at the beach, Andaman Islands.jpg",
    "SunsetAtRadhanagarBeach.jpg",
    "Sunrise at Havelock Island 2016-06-29 2.jpg",
    "Havelock Island, Bay, Andaman Islands.jpg",
    "Sunset view at Radhanagar beach.jpg",
    "Beautiful sunset at radhanagar beach.jpg"
  ],
  "Kabini": [
    "Sunset Kabini.jpg",
    "Sunset Tree Kabini Reservoir Nagarhole Dec21 D72 21461.jpg"
  ]
}.items():
    SEEDS.setdefault(city, []).extend(titles)
# Final gaps: named pilgrimage landmarks and scenic replacements for rejected assets.
for city, titles in {
  "Mathura": [
    "Vishram Ghat.jpg",
    "Yamuna at Mathura.jpg"
  ],
  "Ayodhya": [
    "Kanak bhawan Ayodhya.jpg",
    "Kanak Bhawan.jpg",
    "Hanuman Mandir , Ayodhya.jpg",
    "Ram Mandir Ayodhya.png",
    "Ram Mandir, Ayodhya.png",
    "Hanuman Garhi Temple, a major religious site in Ayodhya utter pradesh.jpg"
  ],
  "Aundha Nagnath": [
    "Aundha Nagnath Temple.jpg",
    "Aundha Nagnath.jpg",
    "Aundha nagnath temple.jpg",
    "Aundha nagnath.jpg",
    "Nagnath Temple at Aundha, District Hingoli.jpg",
    "Aundha Nagnath Temple, an ancient Shiva temple located at Aundha Nagnath in Hingoli district of Maharashtra state in India.jpg",
    "Nagnath Temple Aundha Nagnath 1.jpg",
    "Aundha Nagnath Shiva Temple Maharashtra India.jpg",
    "Aundha nagnath Shiv temple, hingoli, maharastra, India.jpg"
  ],
  "Parli Vaijnath": [
    "Parli Vaidyanath.jpg"
  ],
  "Ellora": [
    "Kailasa Temple, Ellora.jpg",
    "Kailasha Temple, Ellora.jpg",
    "Ellora , Kailas mandir from top ,Aurangabad,India.jpg",
    "TOP VIEW OF KAILASH TEMPLE ELLORA.jpg",
    "Kailasa Ellora.jpg",
    "Ellora, Aurangabad, Maharashtra.jpg",
    "Kailasa temple Ellora.jpg",
    "Panoramic view of Kailash Temple Ellora.jpg",
    "Ellora Caves, India, Kailasanatha Temple.jpg",
    "Ellora Caves, India, Kailash Temple.jpg",
    "The Legend of Kailasa Temple, Ellora.jpg",
    "Ellora Caves, India, Majestic Kailasa Temple.jpg"
  ],
  "Havelock Island": [
    "Kalapathar Beach.jpg",
    "Andaman Havelok Kalapathar Beach.jpg",
    "Kaala Patthar Beach, Havelock Island, Andaman 1.jpg",
    "Kala Patthar beach in Havelock. Andaman and Nicobar Islands.jpg",
    "Kalapathar Beach (50667938).jpeg",
    "Kala Patthar Beach.jpg"
  ],
  "Sasan Gir": [
    "Kamleshwar dam reservoir, Gir Gujarat.jpg",
    "Sunrise at kamleshwar dam reservoir Gir gujarat.jpg",
    "Sunrise at kamleshwar dam.jpg",
    "Dawn at kamleshwar dam.jpg"
  ],
  "Prayagraj": [
    "Sunrise, Sangam Allahabad.jpg",
    "Prayag Sangam, Allahabad.JPG",
    "Prayagraj Sunrise.jpg",
    "The Golden Hour at Sangam Ghat Prayagraj.jpg"
  ]
}.items():
    SEEDS.setdefault(city, []).extend(titles)
FOCUS = {"Mathura":7,"Ayodhya":15,"Aundha Nagnath":6,"Parli Vaijnath":3,"Ellora":9,"Havelock Island":14,"Sasan Gir":11,"Prayagraj":8,"Chennai":10,"Kabini":12,"Coorg":9,"Bharatpur":7}
BUDGET = 90

def plain_words(value):
    return " ".join(re.findall(r"[a-z0-9]+", str(value or "").casefold()))

def location_matches(city, text):
    text = " " + plain_words(text) + " "
    # The beach on Neil Island is not the Rajasthan city.
    if city == "Bharatpur" and re.search(r"\b(andaman|neil island|havelock)\b", text):
        return False
    if city == "Kovalam" and " kanyakumari " in text and " kerala " not in text:
        return False
    return any(" " + plain_words(alias) + " " in text for alias in (city,) + ALIASES.get(city, ()))

def dhash(path):
    with Image.open(path) as image:
        gray = ImageOps.exif_transpose(image).convert("L").resize((9, 8))
        vals = list(gray.getdata())
    return sum(1 << (y * 8 + x) for y in range(8) for x in range(8)
               if vals[y * 9 + x] > vals[y * 9 + x + 1])

def quality(path):
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        w, h = image.size
        if min(w, h) < 600 or min(w, h * 35 / 17) < 850:
            return False
        sample = image.resize((200, 120))
        gray = sample.convert("L")
        stat = ImageStat.Stat(gray)
        edges = gray.filter(ImageFilter.FIND_EDGES).crop((4, 4, 196, 116))
        return 25 < stat.mean[0] < 235 and stat.stddev[0] > 13 and ImageStat.Stat(edges).mean[0] > 2.5

def queries(city, attractions):
    names = [city] + list(ALIASES.get(city, ()))[:1]
    for name in names:
        yield f'intitle:"{name}" (sunset OR sunrise OR evening OR dusk OR night OR twilight)'
        yield f'intitle:"{name}" (fort OR palace OR temple OR lake OR river OR beach OR mountain OR landscape OR waterfall)'
    for attraction in attractions[:3]:
        if len(attraction) >= 6 and len(attraction) <= 55 and not BAD.search(attraction):
            yield f'intitle:"{attraction}"'

def valid_metadata(city, title, info, seed=False):
    meta = info.get("extmetadata", {})
    def field(key):
        return base.plain(meta.get(key, {}).get("value", ""))
    desc, cats = field("ImageDescription"), field("Categories")
    source = title + " " + desc + " " + cats
    # Seeds are exact sourced filenames, but still require the destination to
    # appear in the metadata unless separately checked by the seed mapping.
    if not seed and not location_matches(city, source):
        return None
    if BAD.search(title) or (not seed and (BAD.search(desc) or not SCENIC.search(title + " " + desc))):
        return None
    if min(info.get("width", 0), info.get("height", 0)) < 900:
        return None
    if info.get("mime") not in ("image/jpeg", "image/png", "image/webp"):
        return None
    licence, artist = field("LicenseShortName"), field("Artist")
    if not artist or not re.match(r"^(?:cc by(?:-sa)?(?: [0-9.]+)?(?: international| unported)?|cc0(?: [0-9.]+)?|public domain)$", licence.casefold()):
        return None
    twilight = bool(GOLDEN.search(title + " " + desc))
    # Prefer wider, true golden-hour photographs depicting a real landmark.
    score = 25 * twilight + 8 * bool(SCENIC.search(title)) + min(info["width"], 3000) / 3000
    return score, twilight

def search(city, attractions):
    results = {}
    for query in queries(city, attractions):
        try:
            data = base.get_json({"action": "query", "format": "json", "generator": "search",
                "gsrsearch": query, "gsrnamespace": "6", "gsrlimit": 40,
                "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1600})
        except Exception as exc:
            print("Commons search unavailable:", city, str(exc)[:100], flush=True)
            continue
        for page in data.get("query", {}).get("pages", {}).values():
            title = page.get("title", "")
            info = (page.get("imageinfo") or [{}])[0]
            check = valid_metadata(city, title, info)
            if check:
                score, twilight = check
                results[base.normalized(title)] = score, twilight, title, info
    seeds = SEEDS.get(city, [])
    if seeds:
        try:
            data = base.get_json({"action": "query", "format": "json",
                "titles": "|".join("File:" + s for s in seeds), "prop": "imageinfo",
                "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1600})
            for page in data.get("query", {}).get("pages", {}).values():
                title = page.get("title", "")
                info = (page.get("imageinfo") or [{}])[0]
                check = valid_metadata(city, title, info, seed=True)
                if check:
                    score, twilight = check
                    results[base.normalized(title)] = score + 15, twilight, title, info
        except Exception as exc:
            print("Explicit source metadata unavailable:", city, str(exc)[:100], flush=True)
    return sorted(results.values(), key=lambda entry: (-entry[0], entry[2]))

def sheets(new):
    REVIEW_DIR.mkdir(exist_ok=True)
    new = sorted(new, key=lambda x: (x["city"], x["title"]))
    font = ImageFont.load_default()
    for first in range(0, len(new), 24):
        rows = new[first:first + 24]
        sheet = Image.new("RGB", (1200, math.ceil(len(rows) / 4) * 204), "#161A2C")
        draw = ImageDraw.Draw(sheet)
        for i, record in enumerate(rows):
            x, y = (i % 4) * 300, (i // 4) * 204
            with Image.open(ROOT / record["file"]) as image:
                thumb = ImageOps.fit(image.convert("RGB"), (288, 142))
                sheet.paste(thumb, (x+6, y+6))
            title = record["title"][:41]
            draw.text((x+6, y+154), record["city"], fill="#ffaf70", font=font)
            draw.text((x+6, y+170), title, fill="white", font=font)
            draw.text((x+6, y+186), Path(record["file"]).stem, fill="#dfe3ee", font=font)
        sheet.save(REVIEW_DIR / f"candidates-{first//24+1:02d}.jpg", quality=88)
    (REVIEW_DIR / "candidates.json").write_text(json.dumps(new, indent=2, ensure_ascii=False)+"\n")

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (ROOT / ".pdf-photo-retry").unlink(missing_ok=True)
    current = json.loads(MANIFEST.read_text()).get("photos", [])
    current = [row for row in current if base.local_record_valid(row)]
    original = json.loads((DATA / "pdf_destination_photos.json").read_text()).get("photos", {})
    reviewed = json.loads((DATA / "pdf_scenic_visual_review.json").read_text()).get("photos", {})
    blocked = {base.normalized(urlparse(x.get("source_url", "")).path.split("/")[-1])
               for x in original.values()}
    already = {base.normalized(x["title"]) for x in current} | blocked
    by_city = defaultdict(list)
    counts = Counter()
    for row in current:
        city, path = row["city"], ROOT / row["file"]
        try:
            by_city[city].append(dhash(path))
        except OSError:
            continue
        if reviewed.get(path.name, {}).get("tier", 2) > 0:
            counts[city] += 1
    for row in original.values():
        city, path = row.get("depicted_place") or row.get("city"), ROOT / row.get("file", "")
        if not city or row.get("cover_review_status") != "approved" or not path.is_file():
            continue
        try:
            by_city[city].append(dhash(path))
            if reviewed.get(path.name, {}).get("tier", 1) > 0:
                counts[city] += 1
        except OSError:
            pass
    private = json.loads((DATA / "flamingo_domestic_private_vans.json").read_text())["packages"]
    group = json.loads((DATA / "akhilbharat_group_tours.json").read_text())["packages"]
    frequency, targets = Counter(), {}
    attractions = defaultdict(list)
    for tour in private:
        cities = list(dict.fromkeys(stop["city"] for stop in tour["route"]))
        for city in cities:
            frequency[city] += 1
            targets[city] = max(targets.get(city, 0), 12 if len(cities) == 1 else 7 if len(cities) == 2 else 5)
        for sight in tour.get("sightseeing", []):
            name = str(sight.get("name", "")).strip()
            city = sight.get("city")
            if city and name and name not in attractions[city] and SCENIC.search(name):
                attractions[city].append(name)
    for city in set(json.loads((DATA / "pdf_scenic_sources.json").read_text())) | set(SEEDS):
        targets.setdefault(city, 5)
        for tour in group:
            if location_matches(city, tour.get("name", "") + " " + tour.get("itinerary", "")):
                frequency[city] += 1
                targets[city] = max(targets[city], 6)
    # Prefer cities needed by many tours and locations with the fewest useful
    # scenic photographs. Candidates are reused across different tours, never
    # on multiple pages of the same brochure.
    targets.update(FOCUS)
    cities = sorted(FOCUS, key=lambda city: (-(targets[city]-counts[city]) * (frequency[city] + 1), city))
    new = []
    for city in cities:
        need = max(0, targets[city] - counts[city])
        if not need or len(new) >= BUDGET or base.MEDIA_RATE_LIMITED:
            continue
        accepted = 0
        for score, twilight, title, info in search(city, attractions[city]):
            key = base.normalized(title)
            if key in already or base.MEDIA_RATE_LIMITED or len(new) >= BUDGET:
                continue
            entry = base.fetch((city, title, info))
            if not entry:
                continue
            path = ROOT / entry["file"]
            try:
                signature = dhash(path)
                if not quality(path) or any((signature ^ old).bit_count() <= 5 for old in by_city[city]):
                    path.unlink(missing_ok=True)
                    continue
            except (OSError, ValueError):
                path.unlink(missing_ok=True)
                continue
            by_city[city].append(signature)
            already.add(key)
            entry["candidate_review"] = "metadata_and_pixel_screened_pending_visual_review"
            entry["twilight_candidate"] = twilight
            new.append(entry)
            accepted += 1
            counts[city] += 1
            # Persist progress so a later rate limit cannot erase downloads.
            MANIFEST.write_text(json.dumps({"photos": sorted(current + new, key=lambda x: (x["city"], x["title"]))}, ensure_ascii=False, indent=2)+"\n")
            if accepted >= need:
                break
        print(f"SUNSET_CITY {city}: added={accepted} target={targets[city]} pool={counts[city]}", flush=True)
    # Include previous staging candidates so reviewers see the whole queue.
    pending = [x for x in current + new if x.get("candidate_review") == "metadata_and_pixel_screened_pending_visual_review" and Path(x["file"]).name not in reviewed]
    sheets(pending)
    print(f"SUNSET_CANDIDATE_TOTAL newly_downloaded={len(new)} pending_visual_review={len(pending)}", flush=True)

if __name__ == "__main__":
    main()
