"""Source-reviewed replacements for named sightseeing photographs."""
import concurrent.futures, hashlib, io, json, re, time, threading, subprocess, tempfile
from pathlib import Path
from urllib.parse import urlparse
import requests
from PIL import Image, ImageOps
from bs4 import BeautifulSoup

root=Path('travel/data')
manifest=root/'sightseeing_photos.json'
rows=json.loads(manifest.read_text())
seed=json.loads((root/'sightseeing_photo_seed.json').read_text())
out=Path('static/img/sightseeing'); out.mkdir(parents=True,exist_ok=True)
choices=json.loads((root/'sightseeing_final_choices.json').read_text())
for key in choices['reject']:
    rows.pop(key,None)
lock=threading.Lock()
last=0
def get(url, **kw):
    global last
    if urlparse(url).hostname not in ('commons.wikimedia.org','upload.wikimedia.org','en.wikipedia.org'):
        raise ValueError('unexpected host')
    for attempt in range(3):
        with lock:
            time.sleep(max(0,0.3-(time.monotonic()-last)))
            last=time.monotonic()
        try:
            r=requests.get(url,headers={'User-Agent':'SaiSamarthHolidaysSightseeing/1.0 (https://sai-samarth-holidays.onrender.com; licensed travel photo collection)'},timeout=20,**kw)
            if r.status_code in (429,503):
                time.sleep(min(10,2**attempt+1)); continue
            r.raise_for_status()
            return r
        except requests.RequestException:
            if attempt==2: raise
            time.sleep(1)
    raise ValueError('rate limit')
def metadata(filename):
    data=get('https://commons.wikimedia.org/w/api.php',params={'action':'query','format':'json','titles':'File:'+filename.removeprefix('File:'),'redirects':1,'prop':'imageinfo','iiprop':'url|size|mime|extmetadata','iiurlwidth':960}).json()
    page=next(iter(data['query']['pages'].values()))
    info=page['imageinfo'][0]
    md=info['extmetadata']
    def field(name):
        return BeautifulSoup(md.get(name,{}).get('value',''),'html.parser').get_text(' ',strip=True)
    license=field('LicenseShortName')
    if not (re.fullmatch(r'CC BY(?:-SA)? [234]\.[05]',license) or license in ('CC0','Public domain','PDM')):
        raise ValueError('unsupported license '+license)
    return page['title'],info,field('Artist'),license,field('LicenseUrl')
def convert(info,target):
    urls=list(dict.fromkeys([info.get('thumburl'),info.get('url')]))
    for u in urls:
        if not u: continue
        try:
            r=get(u,stream=True)
            buf=bytearray()
            for chunk in r.iter_content(65536):
                buf+=chunk
                if len(buf)>32*1024*1024: raise ValueError('too large')
            try:
                img=ImageOps.exif_transpose(Image.open(io.BytesIO(buf))).convert('RGB')
            except Exception:
                if not info.get('mime','').startswith('video/'): raise
                with tempfile.TemporaryDirectory() as d:
                    video=Path(d)/'video.webm';video.write_bytes(buf)
                    jpg=Path(d)/'frame.jpg'
                    subprocess.run(['ffmpeg','-loglevel','error','-ss','2','-i',str(video),'-frames:v','1',str(jpg)],check=True,timeout=30)
                    img=Image.open(jpg).convert('RGB')
            if min(img.size)<300 or max(img.size)<500: raise ValueError('small image')
            img.thumbnail((1280,1280),Image.Resampling.LANCZOS)
            img.save(target,'JPEG',quality=88,optimize=True)
            return
        except Exception as e:
            err=e
    raise ValueError(str(err))
def work(pair):
    key,filename=pair
    try:
        title,info,author,lic,lic_url=metadata(filename)
        dest=out / (hashlib.sha256(title.encode()).hexdigest()[:20]+'.jpg')
        if not dest.exists(): convert(info,dest)
        city,name=key.split('|',1)
        row={'file':str(dest.relative_to('static')),'title':title,'source':info['descriptionurl'],'author':author,'license':lic,'license_url':lic_url,'city':city,'name':name,'method':'manually source-checked Wikimedia photograph'}
        if key in choices.get('captions',{}): row['caption']=choices['captions'][key]
        return key,row,None
    except Exception as e: return key,None,str(e)
with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
    for key,row,error in pool.map(work,choices['photos'].items()):
        if row:
            rows[key]=row
        print(key, 'OK' if row else 'FAILED '+error,flush=True)
# Exact same source attraction across supplier spelling variants.
for dst,src in choices.get('aliases',{}).items():
    if src in rows:
        city,name=dst.split('|',1)
        rows[dst]={**rows[src],'city':city,'name':name}
for key in choices['reject']:
    if key not in rows and key in seed:
        print('Seed may supply exact photo:',key)
manifest.write_text(json.dumps(rows,ensure_ascii=False,indent=2,sort_keys=True)+'\n')
# Verify all local files and source/licence fields.
for key,row in rows.items():
    assert (Path('static')/row['file']).is_file(),key
    assert row.get('source') and row.get('license'),key
print('Final local attraction records',len(rows))
