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
# Native scenic crops with a thin five-percent reference grid for manual contours.
from travel.cinematic_pdf import photo_focal_point
from travel.premium_cover import cover_photo
review=json.loads(Path("travel/data/pdf_cover_reviewed.json").read_text())
files=list(dict.fromkeys(r["file"] for r in review.values()))
record=[]
for i,name in enumerate(files,1):
    path=Path("static/img/pdf_destinations")/name
    with Image.open(path) as im:
        crop=cover_photo(im,photo_focal_point(path))
        original=list(im.size)
    crop=crop.resize((240,360))
    crop.save(out/f"raw-{i:02d}.jpg",quality=91)
    tile=Image.new("RGB",(250,392),"white");tile.paste(crop,(5,5)); d=ImageDraw.Draw(tile)
    for k in range(1,10):
        d.line((5+k*24,5,5+k*24,365),fill="#aa99aa",width=1)
        d.line((5,5+k*36,245,5+k*36),fill="#aa99aa",width=1)
    d.text((5,367),f"{i:02} {index.get(name,{}).get('city','')} {original}",font=small,fill="black")
    tiles.append(tile)
    record.append({"id":i,"file":name,"dimensions":original,"city":index.get(name,{}).get("city","")})
save_sheet(tiles,"raws",4,3)
(out/"raw-index.json").write_text(json.dumps(record,indent=2))
print("RAW_COVER_PHOTOS",len(record))
