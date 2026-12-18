"""Review-only catalogue cover contact sheets. No application data is altered."""
import os, json, io, math
from pathlib import Path
os.environ.setdefault("DJANGO_SETTINGS_MODULE","config.settings")
import django
django.setup()
from django.core.management import call_command
from travel.models import Package, SiteSettings
from travel.compact_pdf import CompactBrochure
from travel.pdf_cover_refresh import cover_index
from PIL import Image, ImageDraw, ImageFont, ImageOps
from unittest.mock import patch
import fitz

out=Path("cover-review")
out.mkdir(exist_ok=True)
call_command("migrate",verbosity=0,interactive=False)
call_command("import_flamingo_domestic_private",min_records=60,verbosity=0)
call_command("import_group_tours",verbosity=0)
index=cover_index()
site=SiteSettings.get()
font=ImageFont.truetype("static/fonts/DejaVuSans.ttf",14)
small=ImageFont.truetype("static/fonts/DejaVuSans.ttf",11)
records=[]
tiles=[]
def wrap(draw,text,font,width):
    words=text.split()
    lines=[];line=""
    for word in words:
        candidate=(line+" "+word).strip()
        if line and draw.textlength(candidate,font=font)>width:
            lines.append(line);line=word
        else: line=candidate
    if line: lines.append(line)
    return lines
def save_sheet(items,name,cols,rows):
    tw,th=items[0].size
    for i in range(0,len(items),cols*rows):
        batch=items[i:i+cols*rows]
        sheet=Image.new("RGB",(tw*cols,th*math.ceil(len(batch)/cols)), "#e9e4db")
        for j,img in enumerate(batch):sheet.paste(img,((j%cols)*tw,(j//cols)*th))
        sheet.save(out/f"{name}-{i//(cols*rows)+1:02d}.jpg",quality=88,optimize=True)
with patch("travel.pdf_photo_picker.TourPhotoPicker._commons_photo",return_value=None), patch("travel.pdf_photo_picker.fetch_trusted_photo",return_value=None):
    for i,pkg in enumerate(Package.objects.filter(is_active=True).select_related("destination").order_by("tour_type","slug"),1):
        b=CompactBrochure(pkg,site)
        b.cover(); b.c.save()
        doc=fitz.open(stream=b.buf.getvalue(),filetype="pdf")
        pix=doc[0].get_pixmap(matrix=fitz.Matrix(.8,.8),alpha=False)
        photo=Image.frombytes("RGB",(pix.width,pix.height),pix.samples)
        doc.close()
        photo.save(out/f"cover-{i:03d}.jpg",quality=91)
        item=index.get(Path(b.photo).name,{}) if b.photo else {}
        opts=[]
        for path,credit in b.photos:
            meta=index.get(Path(path).name,{})
            opts.append({"file":Path(path).name,"city":meta.get("depicted_place",meta.get("city","")),"title":meta.get("title",""),"source":meta.get("source_url","")})
        rec={"id":i,"slug":pkg.slug,"package":pkg.title,"destination":pkg.destination.name,
             "type":pkg.tour_type,"cover":Path(b.photo).name if b.photo else "",
             "city":item.get("depicted_place",item.get("city","")),"title":item.get("title",""),
             "source":item.get("source_url",""),"route":[x.get("city") for x in (pkg.source_details or {}).get("route",[]) if isinstance(x,dict)],
             "days":[x.title for x in pkg.itinerary.all()],"alternatives":opts}
        records.append(rec)
        tile=Image.new("RGB",(330,565),"white");draw=ImageDraw.Draw(tile)
        thumb=ImageOps.contain(photo,(312,468));tile.paste(thumb,((330-thumb.width)//2,5))
        y=476
        for line in wrap(draw,f"{i:03d} {pkg.title}",font,314)[:2]:
            draw.text((8,y),line,font=font,fill="#171a2f");y+=17
        for line in wrap(draw,f"{rec['city']} | {rec['title']}",small,314)[:3]:
            draw.text((8,y),line,font=small,fill="#333333");y+=13
        tiles.append(tile)
save_sheet(tiles,"covers",3,3)
(out/"catalogue.json").write_text(json.dumps(records,ensure_ascii=False,indent=2))
# Every alternate is available for visual comparison, with its exact filename.
assets=[]
for i,(filename,meta) in enumerate(sorted(index.items(),key=lambda x:(x[1].get("city",""),x[1].get("title",""))),1):
    path=Path("static/img/pdf_destinations")/filename
    if not path.is_file():continue
    try:
        with Image.open(path) as im:
            im=ImageOps.fit(ImageOps.exif_transpose(im).convert("RGB"),(240,290))
        tile=Image.new("RGB",(250,355),"white");tile.paste(im,(5,5));draw=ImageDraw.Draw(tile)
        y=299
        for line in wrap(draw,meta.get("city","")+" | "+meta.get("title",""),small,240)[:3]:
            draw.text((5,y),line,font=small,fill="#111");y+=13
        draw.text((5,339),filename.replace("scenic-",""),font=small,fill="#111")
        assets.append(tile)
    except OSError:pass
save_sheet(assets,"alternatives",4,3)
print("INDIVIDUAL_COVERS_RENDERED",len(records))
