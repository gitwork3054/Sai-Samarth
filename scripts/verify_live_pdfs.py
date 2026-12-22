import hashlib, json, sys, time, re, urllib.request
from pathlib import Path
import fitz
from PIL import Image, ImageDraw
root=Path(__file__).resolve().parents[1]
out=root/'live-pdf-verification'
out.mkdir(exist_ok=True)
base='https://sai-samarth-holidays.onrender.com'
slugs=sorted(json.loads((root/'travel/data/pdf_cover_reviewed.json').read_text()))
assert len(slugs)==105, f'Expected 105 catalogue routes, got {len(slugs)}'
# Wait for the actual deployment, not an old version of the public website.
marker=next(x for x in json.loads((root/'travel/data/pdf_scenic_generated.json').read_text())['photos'] if x['title']=='Vishram Ghat.jpg')
deadline=time.monotonic()+35*60
while True:
    try:
        url=base+'/'+marker['file']+'?audit='+marker['sha256'][:12]
        with urllib.request.urlopen(url, timeout=30) as resp:
            if hashlib.sha256(resp.read()).hexdigest()==marker['sha256']:
                print('New release asset verified on live website.',flush=True)
                break
    except Exception as exc:
        print('Waiting for Render release:',type(exc).__name__,flush=True)
    if time.monotonic()>deadline: raise RuntimeError('New release did not become public in 35 minutes')
    time.sleep(30)
results=[]
for i, slug in enumerate(slugs,1):
    issues=[]
    record={'slug':slug,'url':f'{base}/package/{slug}/pdf/'}
    try:
        for attempt in range(2):
            try:
                req=urllib.request.Request(record['url'], headers={'User-Agent':'SaiSamarth-PDF-Catalogue-Audit/1.0','Cache-Control':'no-cache','Accept':'application/pdf'})
                with urllib.request.urlopen(req,timeout=100) as resp:
                    data=resp.read()
                    record['http']=resp.status
                break
            except Exception:
                if attempt: raise
                time.sleep(2)
        if not data.startswith(b'%PDF'): raise ValueError('Response is not a PDF')
        doc=fitz.open(stream=data,filetype='pdf')
        n=len(doc)
        record['pages']=n
        if not 1<=n<=15: issues.append(f'{n} pages outside allowed range')
        seen=set()
        for page in doc:
            idx=page.number+1; a,b=(2,3) if idx==1 else (35,17)
            matches=[(xref,w,h) for xref,smask,w,h,*_ in page.get_images(full=True) if w>=150 and h>=100 and w*b==h*a]
            if not matches: issues.append(f'Page {idx}: missing aspect-correct photograph')
            for xref,w,h in matches:
                sig=hashlib.sha256(doc.xref_stream(xref)).hexdigest()
                if sig in seen: issues.append(f'Page {idx}: repeated embedded scenic raster')
                seen.add(sig)
        if 'Photo credits.txt' in doc.embfile_names():
            credits=doc.embfile_get('Photo credits.txt').decode('utf-8','replace')
            sources=re.findall(r'https://commons\.wikimedia\.org/wiki/File:[^\s]+',credits)
            sources=[x.rstrip('.') for x in sources]
            record['attributed_source_urls']=len(sources)
            if len(sources)!=len(set(sources)): issues.append('Repeated source URL in attribution')
        else: issues.append('Missing photo attribution attachment')
        # Store compact, individual rendered-page sheets for visual inspection.
        from math import ceil
        sheet=Image.new('RGB',(4*260,ceil(n/4)*390+44),'#182133')
        draw=ImageDraw.Draw(sheet); draw.text((12,12),slug,fill='white')
        for j,page in enumerate(doc):
            pix=page.get_pixmap(matrix=fitz.Matrix(.65,.65),alpha=False)
            im=Image.frombytes('RGB',(pix.width,pix.height),pix.samples); im.thumbnail((248,355))
            x,y=(j%4)*260+6,(j//4)*390+44
            sheet.paste(im,(x+(248-im.width)//2,y)); draw.text((x+6,y+360),f'Page {j+1}',fill='white')
        sheet.save(out/(slug+'.jpg'),quality=90)
        doc.close()
    except Exception as exc: issues.append(type(exc).__name__+': '+str(exc)[:180])
    record['issues']=issues; results.append(record)
    print(f'{i:03}/{len(slugs)} {slug}: {"PASS" if not issues else "FAIL"} ({record.get("pages","?")} pages) '+ '; '.join(issues),flush=True)
    (out/'result.json').write_text(json.dumps(results,indent=2))
print(f'LIVE_AUDIT: {len(results)} checked; {sum(not r["issues"] for r in results)} passed; {sum(len(r["issues"]) for r in results)} issues',flush=True)
sys.exit(any(r['issues'] for r in results))
