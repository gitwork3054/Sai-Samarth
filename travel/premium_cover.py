"""Native-resolution scenic photograph treatments and editorial cover depth."""
from functools import lru_cache
from pathlib import Path
import hashlib
import json
from PIL import Image, ImageOps, ImageEnhance, ImageFilter, ImageChops, ImageDraw, ImageStat
from statistics import median

# Caps, not required sizes. Retain the actual pixels when a source is smaller.
COVER_SIZE = (1800, 2700)
SCENIC_SIZE = (2100, 1020)

@lru_cache(maxsize=512)
def _quality_source(path):
    from django.conf import settings
    original = Path(path).resolve()
    base = Path(settings.BASE_DIR).resolve()
    root = base / "static/img/pdf_destinations"
    if original.parent != root:
        return path
    try:
        row = json.loads((base/"travel/data/pdf_quality_upgrades.json").read_text()).get(original.name)
        if not row: return path
        variant = (base/row["path"]).resolve()
        if variant.parent != root/"hq": return path
        digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
        if digest(original) == row["base_sha256"] and digest(variant) == row["sha256"]:
            return str(variant)
    except (OSError, ValueError, KeyError):
        pass
    return path

def quality_source(path):
    """Use only a checksum-matched higher-resolution copy of the same photo."""
    return _quality_source(str(path))


def photo_reader(image):
    """Embed photographic JPEG bytes at high quality, not a resized raster."""
    from io import BytesIO
    from reportlab.lib.utils import ImageReader
    buffer=BytesIO()
    image.convert("RGB").save(buffer,"JPEG",quality=94,subsampling=0,optimize=True)
    buffer.seek(0)
    return ImageReader(buffer)

@lru_cache(maxsize=1024)
def strip_native_width(path):
    try:
        with Image.open(quality_source(path)) as raw:
            w,h=ImageOps.exif_transpose(raw).size
        return min(w,h*35/17)
    except (ValueError,OSError):
        return 0

def native_fit(raw, ratio, maximum, focus=(.5,.5)):
    """Aspect-preserving crop, never enlarge beyond the source's native pixels."""
    a,b=ratio
    image=ImageOps.exif_transpose(raw).convert("RGB")
    units=min(image.width//a,image.height//b,maximum[0]//a,maximum[1]//b)
    if units<1: raise ValueError("photograph too small")
    return ImageOps.fit(image,(a*units,b*units),method=Image.Resampling.LANCZOS,
                        centering=(max(0,min(1,focus[0])),max(0,min(1,focus[1]))))

def colourful(image):
    image=ImageEnhance.Color(image).enhance(1.12)
    image=ImageEnhance.Contrast(image).enhance(1.035)
    # Restrained local contrast; no AI enlargement or artificial detail.
    return image.filter(ImageFilter.UnsharpMask(radius=.65,percent=38,threshold=4))

def sunset_grade(image):
    """Golden-hour editorial grade; retain geographic detail and native pixels.

    Warm highlights and peach midtones are balanced with plum-blue shadows.
    No sky replacement, generated scenery or geometric manipulation.
    """
    image = colourful(image)
    r, g, b = image.split()
    r = r.point([min(255, round(v * 1.035 + 15 * (1-v/255))) for v in range(256)])
    g = g.point([round(v * .965) for v in range(256)])
    b = b.point([round(v * .89 + 8 * (1-v/255)) for v in range(256)])
    warmed = Image.merge("RGB", (r, g, b))
    tones = ImageOps.colorize(image.convert("L"), black="#252039",
                              mid="#D48A76", white="#FFF0CA", midpoint=142)
    return Image.blend(warmed, tones, .23)


def cover_photo(raw, focus=(.5,.5)):
    return sunset_grade(native_fit(raw,(2,3),COVER_SIZE,(focus[0],1-focus[1])))

@lru_cache(maxsize=1)
def _reviewed_contours():
    from django.conf import settings
    try:
        return json.loads((Path(settings.BASE_DIR)/"travel/data/pdf_cover_contours.json").read_text())
    except (OSError,ValueError):
        return {}

def reviewed_mask(image, source):
    """Trace the actual ridge / landmark of the reviewed full-bleed crop.
    Null is deliberate: water-only and interior scenes have no credible skyline.
    """
    name=Path(source).name if source else ""
    records=_reviewed_contours()
    if name not in records: return skyline_mask(image)
    points=records[name]
    if not points: return None
    w,h=image.size
    # Draw at native resolution from normalized, image-specific coordinates.
    contour=[(round(x*(w-1)),round(y*(h-1))) for x,y in points]
    mask=Image.new("L",(w,h),0)
    ImageDraw.Draw(mask).polygon([(0,h),*contour,(w-1,h)],fill=255)
    return mask.filter(ImageFilter.GaussianBlur(max(.5,w/1800)))

def skyline_mask(image):
    """Conservative fallback for future/admin covers, not reviewed catalogue photos."""
    w,h=240,360
    small=image.resize((w,h),Image.Resampling.LANCZOS)
    grey=small.convert("L")
    texture=ImageChops.subtract(grey.filter(ImageFilter.MaxFilter(5)),grey.filter(ImageFilter.MinFilter(5)))
    smooth=texture.point(lambda x:255 if x<36 else 0)
    smooth=smooth.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))
    p=smooth.load()
    if sum(p[x,y]>0 for x in range(w) for y in range(7))<w*7*.58:return None
    for x in range(w):
        if p[x,0]==255:ImageDraw.floodfill(smooth,(x,0),128,thresh=0)
    sky=smooth.point(lambda x:255 if x==128 else 0)
    sp=sky.load(); skyline=[]
    for x in range(w):
        y=0
        while y<20 and not sp[x,y]:y+=1
        if y>=20:skyline.append(0);continue
        while y<h-8:
            if sum(bool(sp[x,k]) for k in range(y,y+8))<=1:break
            y+=1
        skyline.append(y)
    skyline=[int(median(skyline[max(0,x-4):min(w,x+5)])) for x in range(w)]
    area=sum(skyline)/(w*h)
    if not .12<area<.85 or max(skyline)<h*.22 or max(skyline)-min(skyline)<h*.025:return None
    mask=Image.new("L",(w,h),0)
    ImageDraw.Draw(mask).polygon([(0,h),*[(x,y) for x,y in enumerate(skyline)],(w-1,h)],fill=255)
    return mask.resize(image.size,Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(max(.7,image.width/1200)))

def cover_scrim(image):
    w,h=image.size
    band=Image.new("RGBA",(1,h))
    brightness=ImageStat.Stat(image.crop((0,0,w,int(h*.52))).convert("L")).mean[0]
    extra=max(0,min(.42,(brightness-105)/240))
    for y in range(h):
        t=y/(h-1)
        alpha=.065+.20*max(0,1-t/.48)**1.6+extra*max(0,1-abs(t-.29)/.35)+.58*max(0,(t-.78)/.22)**1.1
        band.putpixel((0,y),(19,22,42,round(255*min(.80,alpha))))
    return Image.alpha_composite(image.convert("RGBA"),band.resize(image.size)).convert("RGB")

def scenic_photo(raw):
    image=sunset_grade(native_fit(raw,(35,17),SCENIC_SIZE))
    band=Image.new("RGBA",(1,image.height))
    for y in range(image.height):
        t=y/(image.height-1)
        alpha=max(0,1-t/.34)**1.65+.58*max(0,(t-.82)/.18)**1.4
        band.putpixel((0,y),(26,26,48,round(255*min(1,alpha))))
    return Image.alpha_composite(image.convert("RGBA"),band.resize(image.size)).convert("RGB")

def title_layout(title,width,font="TripCover"):
    from reportlab.pdfbase import pdfmetrics
    from itertools import combinations
    words=title.split() or ["YOUR","JOURNEY"]
    n=min(len(words),1 if len(title)<=13 else 2 if len(title)<=30 else 3)
    partitions=[]
    for breaks in combinations(range(1,len(words)),n-1):
        points=(0,*breaks,len(words))
        lines=[" ".join(words[points[i]:points[i+1]]) for i in range(n)]
        units=[pdfmetrics.stringWidth(x,font,1) for x in lines]
        partitions.append((max(units),max(units)-min(units),lines))
    longest,_,lines=min(partitions,key=lambda p:p[:2])
    size=min({1:166,2:108,3:77}[n],width/(max(.01,longest)*.57))
    scale=min(1,width/(max(.01,longest)*size))
    return lines,size,scale

def _depth_position(mask, lines, size, scale, font, page_w, page_h, left, preferred_top):
    """Place real glyphs across a modest foreground overlap. Keep them legible."""
    if mask is None:return preferred_top,False
    from reportlab.pdfbase import pdfmetrics
    from PIL import ImageFont
    from django.conf import settings
    # A small fixed-size analysis plane makes overlap independent of native DPI.
    factor=2
    sky=mask.resize((round(page_w*factor),round(page_h*factor)),Image.Resampling.BILINEAR)
    pil_font=ImageFont.truetype(str(Path(settings.BASE_DIR)/"static/fonts/Oswald-Bold.ttf"),round(size*factor))
    cap=round(size*.81*factor)
    glyph_rows=[]
    for line in lines:
        natural=max(1,round(pdfmetrics.stringWidth(line,font,size)*factor))
        layer=Image.new("L",(natural,cap),0)
        ImageDraw.Draw(layer).text((0,cap),line,font=pil_font,fill=255,anchor="ls")
        width=max(1,round(natural*scale))
        layer=layer.resize((width,cap),Image.Resampling.LANCZOS)
        total=ImageStat.Stat(layer).sum[0]
        chars=[]; xpos=0
        for char in line:
            dx=pdfmetrics.stringWidth(char,font,size)*scale*factor
            if char.strip():chars.append((round(xpos),round(xpos+dx)))
            xpos+=dx
        glyph_rows.append((layer,total,chars))
    step=size*.94
    options=[]
    # Move towards the photographed foreground, but never collide with branding
    # or force the subtitle into the footer.
    for offset in range(-42,223,3):
        top=preferred_top-offset
        last=top-size*.81-(len(lines)-1)*step
        if top>page_h-91 or last<page_h*.36:continue
        ratios=[]; letter_ratios=[]
        for i,(layer,total,chars) in enumerate(glyph_rows):
            y=round((page_h-top+i*step)*factor); x=round(left*factor)
            if total<=0:continue
            area=sky.crop((x,y,x+layer.width,y+layer.height))
            covered=ImageChops.multiply(layer,area)
            ratios.append(ImageStat.Stat(covered).sum[0]/total)
            for x0,x1 in chars:
                if x1<=x0:continue
                box=(x0,0,x1,layer.height)
                denom=ImageStat.Stat(layer.crop(box)).sum[0]
                if denom>0:letter_ratios.append(ImageStat.Stat(covered.crop(box)).sum[0]/denom)
        peak=max(ratios,default=0); glyph=max(letter_ratios,default=0)
        if .025<=peak<=.24 and glyph<=.42:
            # Prefer a noticeable 12–17% overlap of one line and minimal movement.
            options.append((abs(peak-.115)+abs(offset)*.00065,top))
    if options:return min(options)[1],True
    return preferred_top,False


def choose_title_depth(mask, lines, size, scale, font, page_w, page_h, left, preferred_top):
    """Adapt two-line letter height slightly when a high ridge needs more sky."""
    from reportlab.pdfbase import pdfmetrics
    if mask is not None:
        max_width=page_w-2*left
        for factor in (1,.94,.88,.82,.76):
            candidate=size*factor
            if candidate<35:continue
            widest=max(pdfmetrics.stringWidth(line,font,candidate) for line in lines)
            candidate_scale=min(1,max_width/max(.01,widest))
            top,depth=_depth_position(mask,lines,candidate,candidate_scale,font,page_w,page_h,left,preferred_top)
            if depth:
                return top,True,candidate,candidate_scale
    return preferred_top,False,size,scale

def register_cover_font():
    from django.conf import settings
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if "TripCover" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("TripCover",str(Path(settings.BASE_DIR)/"static/fonts/Oswald-Bold.ttf")))
    return "TripCover"

