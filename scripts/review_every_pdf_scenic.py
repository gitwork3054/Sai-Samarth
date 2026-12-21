"""Generate actual photo-bearing page previews of every imported itinerary."""
import os
import sys
import json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from unittest.mock import patch
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
# Use manage.py's settings module, not an assumed name.
import re
manage = Path("manage.py").read_text()
settings_module = re.search(r"DJANGO_SETTINGS_MODULE['\"]\s*,\s*['\"]([^'\"]+)", manage)
if settings_module:
    os.environ["DJANGO_SETTINGS_MODULE"] = settings_module.group(1)
import django
django.setup()
from django.core.management import call_command
from travel.models import Package, SiteSettings
from travel.compact_pdf import CompactBrochure
from travel.pdf_cover_refresh import cover_index
from PIL import Image, ImageDraw, ImageFont
import fitz

out = Path("docs/scenic-review-20261221")
out.mkdir(parents=True, exist_ok=True)
call_command("migrate", interactive=False, verbosity=0)
call_command("import_flamingo_domestic_private", min_records=60, verbosity=0)
call_command("import_group_tours", verbosity=0)
site = SiteSettings.get()
packages = list(Package.objects.filter(is_active=True).select_related("destination").order_by("tour_type", "slug"))
index = cover_index()
font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 11)
records = []
sheets = []
def save_sheet():
    if not sheets:
        return
    sheet = Image.new("RGB", (1280, len(sheets)*272), "#111827")
    for i, row in enumerate(sheets):
        sheet.paste(row, (0,i*272))
    sheet.save(out / f"review-{(len(records)+2)//3:03d}.jpg", quality=88, optimize=True)
    sheets.clear()

with patch("travel.pdf_photo_picker.TourPhotoPicker._commons_photo", return_value=None), patch("travel.pdf_photo_picker.fetch_trusted_photo", return_value=None):
    for n, pkg in enumerate(packages, 1):
        brochure = CompactBrochure(pkg,site)
        observed = []
        original = brochure.scenic_footer
        def capture():
            observed.append(str(brochure._page_photo or ""))
            original()
        brochure.scenic_footer = capture
        data = brochure.render()
        doc = fitz.open(stream=data,filetype="pdf")
        paths=[str(brochure.photo or "")]+observed
        assert len(paths)==len(doc), (pkg.slug, len(paths), len(doc))
        assert all(paths), (pkg.slug,"missing photo")
        row=Image.new("RGB",(1280,272),"#171e2f")
        draw=ImageDraw.Draw(row)
        title=f"{n:03d} {pkg.title} | {pkg.tour_type} | {len(doc)} pages"
        draw.text((8,5),title,fill="#ffffff",font=font)
        pages=[]
        for i,(page,source) in enumerate(zip(doc,paths)):
            # Full cover and the actual scenic footer from each rendered PDF.
            box=page.rect if i==0 else fitz.Rect(0,page.rect.height-page.rect.width*17/35,page.rect.width,page.rect.height)
            pix=page.get_pixmap(matrix=fitz.Matrix(.55,.55),clip=box,alpha=False)
            im=Image.frombytes("RGB",(pix.width,pix.height),pix.samples)
            im.thumbnail((150,111),Image.Resampling.LANCZOS)
            x=(i%8)*160+4
            y=(i//8)*119+23
            row.paste(im,(x+(150-im.width)//2,y))
            draw.text((x,y+110),str(i+1),font=font,fill="#ffffff")
            name=Path(source).name
            meta=index.get(name,{})
            pages.append({"page":i+1,"file":name,"title":meta.get("title") or meta.get("source_url",""),"place":meta.get("depicted_place") or meta.get("city","")})
        doc.close()
        records.append({"number":n,"slug":pkg.slug,"title":pkg.title,"category":str(pkg.tour_type),"pages":pages})
        sheets.append(row)
        print(f"SCENIC_REVIEW {n} {pkg.slug} {len(paths)} pages",flush=True)
        if len(sheets)==3:
            save_sheet()
    save_sheet()
assert len(records)==105, len(records)
(out/"page-sources.json").write_text(json.dumps(records,indent=2,ensure_ascii=False))
print(f"COMPLETE: {len(records)} itineraries, {sum(len(r['pages']) for r in records)} pages")
