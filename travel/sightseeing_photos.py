"""Sightseeing photographs: exact supplied attraction keys, no regional fallback."""
import json
from functools import lru_cache
from pathlib import Path
from django.conf import settings
from django.templatetags.static import static

@lru_cache(maxsize=1)
def _catalogue():
    data=Path(settings.BASE_DIR)/'travel/data'
    try:
        rows=json.loads((data/'flamingo_domestic_private_vans.json').read_text())
    except (OSError,ValueError):
        rows={}
    index={}
    for package in rows.get('packages',[]):
        for item in package.get('sightseeing',[]):
            name=item.get('name','')[:120]
            city=item.get('city','')
            if name and city:
                index[(str(package.get('source_url','')).rstrip('/'),name)]=city
                index[(str(package.get('tour_code_supplier','')),name)]=city
    try:
        photos=json.loads((data/'sightseeing_photos.json').read_text())
    except (OSError,ValueError):
        photos={}
    return index,photos

def attraction_photo(package, spot):
    """Return only a matching named attraction or no photograph."""
    index,photos=_catalogue()
    source=str(package.source_url or '').rstrip('/')
    original=str((package.source_details or {}).get('original_code',''))
    city=index.get((source,spot.name)) or index.get((original,spot.name)) or package.destination.name
    row=photos.get(city+'|'+spot.name)
    if row:
        relative=row.get('file','')
        if relative.startswith(('img/sightseeing/','img/pdf_destinations/')) and '..' not in Path(relative).parts and (Path(settings.BASE_DIR)/'static'/relative).is_file():
            return {**row,'url':static(relative)}
    # Exact curated landmark only, never the destination-wide fallback.
    from travel.curated_photos import SOURCES, photo_url
    if SOURCES.get(f'{package.destination.name}|{spot.name}'):
        return {'url':photo_url(package.destination.name,spot.name),'source':SOURCES[f'{package.destination.name}|{spot.name}']}
    return {}
