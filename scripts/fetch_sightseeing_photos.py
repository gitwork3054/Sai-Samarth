#!/usr/bin/env python3
"""Build a local, licensed, attraction-specific sightseeing photograph catalogue.
Never substitute a region or city photo for a named landmark. Ambiguous matches
are left empty. Each selected photograph retains the Commons source and licence.
"""
import hashlib, html, json, re, time, threading, unicodedata
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote, unquote, urlparse
from io import BytesIO
import requests
from PIL import Image, ImageOps
from bs4 import BeautifulSoup

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'travel/data'
OUTPUT=ROOT/'static/img/sightseeing'
MANIFEST=DATA/'sightseeing_photos.json'
OUTPUT.mkdir(parents=True,exist_ok=True)
CAT=json.loads((DATA/'flamingo_domestic_private_vans.json').read_text())
ALIASES=json.loads((DATA/'sightseeing_photo_aliases.json').read_text())
API='https://commons.wikimedia.org/w/api.php'
UA={'User-Agent':'SaiSamarthHolidaysSightseeing/1.0 (https://www.saisamarthholidays.com/; licensed attraction photography)'}
MEDIA={'upload.wikimedia.org','thumb.wikimedia.org'}
LOCK=threading.Lock()
STOP=threading.Event()
last=0
DEADLINE=time.monotonic()+18*60
REJECT=re.compile(r'\b(?:logo|poster|map|diagram|stamp|painting|illustration|selfie|portrait|watermark|ticket|signboard|flag|coin|drawing)\b',re.I)
CITY_ALIASES={'New Delhi':['Delhi'],'Port Blair':['Sri Vijaya Puram','Andaman'],'Havelock Island':['Swaraj Dweep','Andaman'],'Neil Island':['Shaheed Dweep','Andaman'],'Dharamshala':['Dharamsala','Kangra'],'Gangtok':['Sikkim'],'Kalimpong':['Kalimpong'],'Mysore':['Mysuru'],'Bangalore':['Bengaluru'],'Cochin':['Kochi','Ernakulam'],'Trivandrum':['Thiruvananthapuram'],'Rameshwaram':['Rameswaram'],'Pondicherry':['Puducherry'],'Thekkady':['Periyar','Kumily'],'Coorg':['Kodagu','Madikeri'],'Sasan Gir':['Gir'],'Pahalgam':['Anantnag'],'Katra':['Jammu','Reasi'],'Bodhgaya':['Bodh Gaya'],'Prayagraj':['Allahabad'],'Corbett National Park':['Jim Corbett','Ramnagar'],'Nainital':['Naini Tal'],'Puri':['Odisha'],'Shillong':['Meghalaya'],'Darjeeling':['Darjeeling'],'Lachung':['Sikkim'],'Pelling':['Sikkim'],'Varanasi':['Banaras','Benares','Kashi'],'Tawang':['Arunachal Pradesh'],'Uttarakhand':['Uttaranchal']}
SPECIAL={'Gangtok|Tshangu Lake - The glacial lake of Sikkim':'Tsomgo Lake (Changu Lake) in Gangtok district.jpg','Gangtok|Baba Mandir':'Baba Mandir - View Outside.jpg'}
def norm(s):
    s=unicodedata.normalize('NFKD',str(s)).casefold()
    return ' '.join(re.findall(r'[a-z0-9]+',s))
def plain(s): return BeautifulSoup(s or '', 'html.parser').get_text(' ',strip=True)
def contains(hay,needle):
    return (' '+norm(needle)+' ') in (' '+norm(hay)+' ')
def call(params):
    global last
    if STOP.is_set() or time.monotonic()>DEADLINE: return {}
    with LOCK:
        delay=.38-(time.monotonic()-last)
        if delay>0: time.sleep(delay)
        last=time.monotonic()
    try:
        r=requests.get(API,params={'format':'json','formatversion':2,'action':'query',**params},headers=UA,timeout=(8,20))
        if r.status_code in (429,503):
            print('Commons API temporarily unavailable; stop and retain confirmed files',flush=True); STOP.set();return {}
        r.raise_for_status(); j=r.json()
        if j.get('error',{}).get('code') in ('ratelimited','maxlag'): STOP.set()
        return j
    except (requests.RequestException,ValueError): return {}
def pages(params):
    return call(params).get('query',{}).get('pages',[])
II={'prop':'imageinfo','iiprop':'url|size|mime|extmetadata','iiurlwidth':960,'iiextmetadatafilter':'Artist|LicenseShortName|LicenseUrl|ImageDescription|ObjectName|Categories'}
def match_title(title, aliases):
    title=re.sub(r'^File:','',title,flags=re.I)
    title=re.sub(r'\.[a-z0-9]+$','',title,flags=re.I)
    return max((len(norm(x)) for x in aliases if len(norm(x))>=5 and contains(title,x)),default=0)
def aliases_for(name):
    return ALIASES.get(name,[name])
def metadata(p, city, aliases, forced=False):
    title=p.get('title','')
    if REJECT.search(title):return None
    i=(p.get('imageinfo') or [{}])[0]; md=i.get('extmetadata',{})
    if i.get('mime') not in ('image/jpeg','image/png','image/webp') or min(i.get('width',0),i.get('height',0))<420:return None
    desc=plain(md.get('ImageDescription',{}).get('value','')); obj=plain(md.get('ObjectName',{}).get('value',''))
    cats=plain(md.get('Categories',{}).get('value',''))
    context=' '.join([title,desc,obj,cats])
    matching=match_title(title,aliases) or match_title(obj,aliases)
    if not matching and forced: matching=100
    if not matching:return None
    # Require place context from the actual file, not search rank.
    if not forced and not any(contains(context,x) for x in [city,*CITY_ALIASES.get(city,[])]):return None
    license=plain(md.get('LicenseShortName',{}).get('value',''))
    license_url=md.get('LicenseUrl',{}).get('value','')
    author=plain(md.get('Artist',{}).get('value',''))
    if not re.match(r'^(?:CC BY(?:-SA)?\s+[234]\.\d|CC0|Public domain)',license,re.I):return None
    if license.upper().startswith('CC BY') and (not author or not license_url):return None
    return matching,i,license,license_url,author,title
# Existing repository files are already licensed; only reuse when an actual
# file title matches the attraction AND the manifest's exact city matches.
existing=[]
for p in json.loads((DATA/'pdf_scenic_generated.json').read_text())['photos']:
    if (ROOT/p['file']).is_file() and p.get('source_url') and p.get('license'):existing.append(p)
for p in json.loads((DATA/'pdf_destination_photos.json').read_text())['photos'].values():
    if p.get('cover_review_status')=='approved' and (ROOT/p['file']).is_file():
        p=dict(p,title=unquote(urlparse(p['source_url']).path).split('File:')[-1].replace('_',' '));existing.append(p)
def fixed(city, name, alias):
    options=[(match_title(p.get('title',''),alias),p) for p in existing if norm(p.get('city',''))==norm(city)]
    options=[x for x in options if x[0] and not REJECT.search(x[1].get('title',''))]
    if not options:return None
    _,p=max(options,key=lambda x:x[0])
    return {'file':p['file'].removeprefix('static/'),'title':p.get('title',''),'source':p['source_url'],'author':p.get('photographer',''),'license':p['license'],'license_url':p.get('license_url',''),'city':city,'name':name,'method':'existing licensed exact title and city'}
def download(candidate, city, name):
    _,i,license,license_url,author,title=candidate
    filehash=hashlib.sha256(title.encode()).hexdigest()[:20]
    target=OUTPUT/(filehash+'.jpg')
    if not target.exists():
        for url in [i.get('thumburl'),i.get('url')]:
            if not url or urlparse(url).hostname not in MEDIA or STOP.is_set() or time.monotonic()>DEADLINE: continue
            try:
                with requests.get(url,headers=UA,timeout=(8,18),stream=True) as r:
                    if r.status_code==429:
                        STOP.set();print('Media rate limited; retained completed photos',flush=True);return None
                    r.raise_for_status()
                    buf=bytearray()
                    for chunk in r.iter_content(65536):
                        buf.extend(chunk)
                        if len(buf)>18*1024*1024:raise ValueError('too large')
                im=ImageOps.exif_transpose(Image.open(BytesIO(buf))).convert('RGB')
                if min(im.size)<350 or max(im.size)<700:continue
                im.thumbnail((1280,1000),Image.Resampling.LANCZOS)
                tmp=target.with_name(target.stem+'-'+str(threading.get_ident())+'.tmp')
                im.save(tmp,format='JPEG',quality=89,optimize=True);tmp.replace(target);break
            except (ValueError,OSError,requests.RequestException):continue
    if not target.is_file():return None
    return {'file':str(target.relative_to(ROOT/'static')),'title':title,'source':i.get('descriptionurl') or 'https://commons.wikimedia.org/wiki/'+quote(title.replace(' ','_')),'author':author,'license':license,'license_url':license_url,'city':city,'name':name,'method':'Commons exact attraction title and locality metadata'}
def resolve(pair):
    city,name=pair;key=city+'|'+name;alias=aliases_for(name)
    if key in SPECIAL:
        results=pages({'titles':'File:'+SPECIAL[key],**II})
        for p in results:
            m=metadata(p,city,alias,True)
            if m:
                x=download(m,city,name)
                if x:return key,x
    x=fixed(city,name,alias)
    if x:return key,x
    # Search for exact named site, never use general city fallback.
    if STOP.is_set() or time.monotonic()>DEADLINE:return key,None
    for word in alias[:2]:
        queries=[f'intitle:"{word}" {city}',f'intitle:"{word}"']
        for query in queries:
            results=pages({'generator':'search','gsrnamespace':6,'gsrsearch':query,'gsrlimit':8,**II})
            candidates=[m for p in results if (m:=metadata(p,city,alias))]
            candidates.sort(key=lambda x:(x[0],min(x[1].get('width',0),x[1].get('height',0))),reverse=True)
            for m in candidates[:2]:
                x=download(m,city,name)
                if x:return key,x
            if STOP.is_set() or time.monotonic()>DEADLINE:return key,None
    return key,None
def main():
    pairs=sorted({(s['city'],s['name'][:120]) for p in CAT['packages'] for s in p.get('sightseeing',[]) if s.get('city') and s.get('name')})
    try: rows=json.loads(MANIFEST.read_text())
    except (OSError,ValueError):rows={}
    rows={k:v for k,v in rows.items() if (ROOT/'static'/v['file']).is_file()}
    missing=[]; ordered=sorted(pairs,key=lambda p:(p[0] not in ('Gangtok','Kalimpong','Darjeeling'),p[0],p[1]))
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures=[pool.submit(resolve,p) for p in ordered if '|'.join(p) not in rows]
        for f in as_completed(futures):
            try:
                key,result=f.result()
                if result:
                    rows[key]=result
                    print('PHOTO',key,result['title'],flush=True)
                else:missing.append(key)
            except Exception as e:print('Skipped',str(e)[:160],flush=True)
            MANIFEST.write_text(json.dumps(rows,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
    missing=sorted(set('|'.join(p) for p in pairs)-set(rows))
    report={'catalogue_attractions':len(pairs),'matched':len(rows),'missing':missing}
    (ROOT/'sightseeing-review.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print('SIGHTSEEING_REVIEW',json.dumps(report,ensure_ascii=False),flush=True)
if __name__=='__main__':main()
