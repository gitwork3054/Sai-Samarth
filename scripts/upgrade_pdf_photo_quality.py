"""Prepare higher-resolution variants of the *same* licensed route photos.
Existing website/PDF source images stay untouched. Stop on Wikimedia 429.
"""
import hashlib, json, time
from pathlib import Path
from urllib.parse import quote, unquote, urlparse
from io import BytesIO
import requests
from PIL import Image, ImageOps

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'travel/data'
BASE=ROOT/'static/img/pdf_destinations'
OUT=BASE/'hq'
OUT.mkdir(exist_ok=True)
DEST=DATA/'pdf_quality_upgrades.json'
HEADER={'User-Agent':'SaiSamarthHolidaysBrochure/3.0 (https://www.saisamarthholidays.com/; licensed travel photography)'}
sha=lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
def open_rgb(p):
    with Image.open(p) as im: return ImageOps.exif_transpose(im).convert('RGB')
def effective(im, aspect):
    return min(im.width, im.height*aspect)
def urls(source):
    name=unquote(urlparse(source).path.rsplit('/',1)[-1]).removeprefix('File:').replace(' ','_')
    if not name or '.' not in name: return []
    h=hashlib.md5(name.encode()).hexdigest()
    key=f'{h[0]}/{h[:2]}/{quote(name,safe="")}'
    root='https://upload.wikimedia.org/wikipedia/commons/'
    return [root+'thumb/'+key+'/2560px-'+quote(name,safe=''),root+key]
def main():
    reviewed=json.loads((DATA/'pdf_cover_reviewed.json').read_text())
    covers={r['file'] for r in reviewed.values()}
    idx={}
    for r in json.loads((DATA/'pdf_scenic_generated.json').read_text())['photos']:
        idx[Path(r['file']).name]=r
    for r in json.loads((DATA/'pdf_destination_photos.json').read_text())['photos'].values():
        if r.get('cover_review_status')=='approved': idx[Path(r['file']).name]=r
    try: records=json.loads(DEST.read_text())
    except (OSError,ValueError): records={}
    report=[]; candidates=[]
    for name,r in idx.items():
        p=BASE/name
        if not p.is_file(): continue
        im=open_rgb(p)
        cover=effective(im,2/3); scenic=effective(im,35/17)
        report.append({'file':name,'size':list(im.size),'cover_crop_width':round(cover),'strip_crop_width':round(scenic),'is_cover':name in covers})
        if name in covers and cover<1250 or scenic<1000:
            candidates.append((name not in covers,cover if name in covers else scenic,name,r))
    candidates.sort()
    session=requests.Session(); session.headers.update(HEADER)
    # Reuse downloads for aliases which reference the exact same source.
    cache={}
    stop=False
    for _,_,name,r in candidates:
        if stop: break
        source=r.get('source_url','')
        p=BASE/name; old=open_rgb(p)
        orig_hash=sha(p)
        current=records.get(name,{})
        existing=ROOT/current.get('path','') if current else None
        if existing and existing.is_file() and current.get('base_sha256')==orig_hash and sha(existing)==current.get('sha256'): continue
        if source in cache:
            im=cache[source]
        else:
            im=None
            for url in urls(source):
                try:
                    time.sleep(1.8)
                    with session.get(url,timeout=(10,35),stream=True) as response:
                        if response.status_code==429:
                            print('Media rate limited; stopping, retaining successful downloads',flush=True); stop=True; break
                        response.raise_for_status()
                        if urlparse(response.url).hostname!='upload.wikimedia.org': continue
                        buf=bytearray()
                        for chunk in response.iter_content(65536):
                            buf.extend(chunk)
                            if len(buf)>35*1024*1024: raise ValueError('source too large')
                    im=open_rgb(BytesIO(buf))
                    im.thumbnail((3200,3200),Image.Resampling.LANCZOS)
                    if max(im.size)<max(old.size)*1.15: im=None; continue
                    # The photo and its orientation must match the reviewed crop.
                    if abs(im.width/im.height-old.width/old.height)/(old.width/old.height)>.035:
                        im=None;continue
                    break
                except (OSError,ValueError,requests.RequestException) as exc:
                    print('Unavailable',name,str(exc)[:90],flush=True)
            if im is not None: cache[source]=im
        if im is None: continue
        ar=2/3 if name in covers else 35/17
        if effective(im,ar)<effective(old,ar)*1.12: continue
        dest=OUT/name
        im.save(dest,'JPEG',quality=94,subsampling=0,optimize=True)
        records[name]={'path':str(dest.relative_to(ROOT)),'sha256':sha(dest),'base_sha256':orig_hash,'source_url':source,'width':im.width,'height':im.height}
        print('Upgraded',name,old.size,'->',im.size,flush=True)
        DEST.write_text(json.dumps(records,indent=2,ensure_ascii=False)+'\n')
    DEST.write_text(json.dumps(records,indent=2,ensure_ascii=False)+'\n')
    Path('cover-review').mkdir(exist_ok=True)
    Path('cover-review/source-quality.json').write_text(json.dumps(report,indent=2))
    print('HIGH_RES_VARIANTS',len(records),'of',len(candidates),'candidates',flush=True)

if __name__=='__main__':main()
