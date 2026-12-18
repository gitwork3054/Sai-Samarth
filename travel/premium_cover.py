"""Photo treatments for the reference-inspired brochure; source pixels only."""
from PIL import Image, ImageOps, ImageEnhance, ImageFilter, ImageChops, ImageDraw, ImageStat
from statistics import median

COVER_SIZE = (900, 1350)
SCENIC_SIZE = (1050, 510)

def colourful(image):
    # Preserve the actual place, avoiding synthetic skies or extreme HDR.
    image = ImageEnhance.Color(image).enhance(1.14)
    return ImageEnhance.Contrast(image).enhance(1.04)

def cover_photo(raw, focus=(.5,.5)):
    image = ImageOps.exif_transpose(raw).convert("RGB")
    image = ImageOps.fit(image, COVER_SIZE, method=Image.Resampling.LANCZOS,
                         centering=(max(0,min(1,focus[0])), max(0,min(1,1-focus[1]))))
    return colourful(image)

def skyline_mask(image):
    """Find a sky-connected skyline with conservative texture analysis.
    A mask is usable only if there is a credible open sky area and landscape
    below it. It uses original photograph pixels, never a generated silhouette.
    """
    w,h = 240,360
    small = image.resize((w,h), Image.Resampling.LANCZOS)
    grey = small.convert("L")
    texture = ImageChops.subtract(grey.filter(ImageFilter.MaxFilter(5)), grey.filter(ImageFilter.MinFilter(5)))
    smooth = texture.point(lambda x: 255 if x < 36 else 0)
    # Join very narrow gaps in smooth sky, without crossing broad textured surfaces.
    smooth = smooth.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))
    p=smooth.load()
    if sum(p[x,y]>0 for x in range(w) for y in range(7)) < w*7*.58:
        return None
    for x in range(w):
        if p[x,0]==255:
            ImageDraw.floodfill(smooth,(x,0),128,thresh=0)
    sky=smooth.point(lambda x:255 if x==128 else 0)
    sky_pixels=sky.load()
    skyline=[]
    for x in range(w):
        # First sustained boundary after sky; ignore tiny holes in cloud texture.
        y0=0
        while y0<20 and not sky_pixels[x,y0]: y0+=1
        if y0>=20:
            skyline.append(0); continue
        y=y0
        while y<h-8:
            if sum(bool(sky_pixels[x,k]) for k in range(y,y+8)) <= 1:
                break
            y+=1
        skyline.append(y)
    skyline=[int(median(skyline[max(0,x-4):min(w,x+5)])) for x in range(w)]
    area=sum(skyline)/(w*h)
    if not .12<area<.85 or max(skyline)<h*.22:
        return None
    mask=Image.new("L",(w,h),0)
    d=ImageDraw.Draw(mask)
    d.polygon([(0,h),(0,skyline[0]),*[(x,skyline[x]) for x in range(w)],(w-1,h)],fill=255)
    return mask.resize(image.size,Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(1.2))

def cover_scrim(image):
    w,h=image.size
    # Deep blue at the top and footer only, leaving daylight and sunset colour.
    band=Image.new("RGBA",(1,h))
    brightness=ImageStat.Stat(image.crop((0,0,w,int(h*.52))).convert("L")).mean[0]
    extra=max(0,min(.48,(brightness-105)/230))
    for y in range(h):
        t=y/(h-1)
        alpha=.10+.23*max(0,1-t/.48)**1.6+extra*max(0,1-abs(t-.29)/.35)+.58*max(0,(t-.78)/.22)**1.1
        band.putpixel((0,y),(19,22,42,round(255*min(.80,alpha))))
    return Image.alpha_composite(image.convert("RGBA"),band.resize(image.size)).convert("RGB")

def scenic_photo(raw):
    image=ImageOps.fit(ImageOps.exif_transpose(raw).convert("RGB"),SCENIC_SIZE,method=Image.Resampling.LANCZOS)
    image=colourful(image)
    # Seamless navy fade at the upper edge; keep the photograph vivid below.
    band=Image.new("RGBA",(1,image.height))
    for y in range(image.height):
        t=y/(image.height-1)
        alpha=max(0,1-t/.34)**1.65 + .58*max(0,(t-.82)/.18)**1.4
        band.putpixel((0,y),(26,26,48,round(255*min(1,alpha))))
    return Image.alpha_composite(image.convert("RGBA"),band.resize(image.size)).convert("RGB")

def title_layout(title, width, font="TripCover"):
    """Balanced editorial line breaks and tall, condensed vector lettering."""
    from reportlab.pdfbase import pdfmetrics
    words=title.split() or ["YOUR","JOURNEY"]
    n=1 if len(title)<=13 else 2 if len(title)<=30 else 3
    n=min(n,len(words))
    # Search the possible partitions and minimize the widest line.
    from itertools import combinations
    partitions=[]
    for breaks in combinations(range(1,len(words)),n-1):
        points=(0,*breaks,len(words))
        lines=[" ".join(words[points[i]:points[i+1]]) for i in range(n)]
        units=[pdfmetrics.stringWidth(x,font,1) for x in lines]
        partitions.append((max(units),max(units)-min(units),lines))
    longest,_,lines=min(partitions,key=lambda p:p[:2])
    size=min({1:156,2:98,3:70}[n],width/(max(.01,longest)*.59))
    scale=min(1,width/(max(.01,longest)*size))
    return lines,size,scale

def register_cover_font():
    from pathlib import Path
    from django.conf import settings
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if "TripCover" not in pdfmetrics.getRegisteredFontNames():
        path = Path(settings.BASE_DIR) / "static/fonts/Oswald-Bold.ttf"
        pdfmetrics.registerFont(TTFont("TripCover", str(path)))
    return "TripCover"
