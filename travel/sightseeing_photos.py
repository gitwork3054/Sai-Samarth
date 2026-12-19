"""Sightseeing photographs: exact supplied attraction keys, no regional fallback."""
import json
import hashlib
import re
from urllib.parse import quote, unquote, urlparse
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
    try:
        seed=json.loads((data/'sightseeing_photo_seed.json').read_text())
    except (OSError,ValueError):
        seed={}
    return index,photos,seed

def attraction_photo(package, spot):
    """Return only a matching named attraction or no photograph."""
    index,photos,seed=_catalogue()
    source=str(package.source_url or '').rstrip('/')
    original=str((package.source_details or {}).get('original_code',''))
    city=index.get((source,spot.name)) or index.get((original,spot.name)) or package.destination.name
    key=city+'|'+spot.name
    priority_seed=seed.get(key, {})
    records=(priority_seed,photos.get(key)) if priority_seed.get('override') else (photos.get(key),priority_seed)
    for row in records:
        if not row:
            continue
        # A photograph taken FROM a fort or temple may actually depict
        # something else. Prefer source-checked selected records.
        title=row.get('title','')
        if spot.name == 'Agra Fort' and 'taj mahal' in title.casefold():
            continue
        relative=row.get('file','')
        if relative.startswith(('img/sightseeing/','img/pdf_destinations/')) and '..' not in Path(relative).parts and (Path(settings.BASE_DIR)/'static'/relative).is_file():
            return {**row,'url':static(relative)}
        # Only the manually reviewed seed may use an exact source photograph
        # directly, while the local catalogue is being populated.
        if row is seed.get(key) and not relative and row.get('method')=='manually source-checked Wikimedia photograph':
            source=urlparse(row.get('source',''))
            if source.hostname=='commons.wikimedia.org' and source.path.startswith('/wiki/File:'):
                explicit=urlparse(row.get('image_url',''))
                if explicit.scheme=='https' and explicit.hostname=='thumb.wikimedia.org' and explicit.path.startswith('/wikipedia/commons/thumb/') and explicit.path.endswith('.jpg'):
                    return {**row,'url':row['image_url']}
                name=unquote(source.path.split('/wiki/File:',1)[1]).replace(' ','_')
                digest=hashlib.md5(name.encode('utf-8')).hexdigest()
                encoded=quote(name,safe='')
                url=f'https://thumb.wikimedia.org/wikipedia/commons/thumb/{digest[0]}/{digest[:2]}/{encoded}/960px-{encoded}'
                return {**row,'url':url}
    # Exact curated landmark only, never the destination-wide fallback.
    from travel.curated_photos import SOURCES, photo_url
    if SOURCES.get(f'{package.destination.name}|{spot.name}'):
        return {'url':photo_url(package.destination.name,spot.name),'source':SOURCES[f'{package.destination.name}|{spot.name}']}
    return {}
