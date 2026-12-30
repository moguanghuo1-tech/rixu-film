"""Warm photochemical prints, contact sheets and cinema titles for a 16:9 frame."""
import math
import random
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

if __package__:
    from .art import FONTS, as_date, book_dates, clean, glyph, photo, step
else:
    from art import FONTS, as_date, book_dates, clean, glyph, photo, step


W, H = 1920, 1080
BLACK = '#11110f'
IVORY = '#fff4db'
AMBER = '#ffab60'
EDGE = '#b38a54'
LANCZOS = Image.Resampling.LANCZOS


@lru_cache(maxsize=20)
def _face(size, italic=False):
    names = ('georgiai.ttf', 'timesi.ttf') if italic else ('consola.ttf', 'cour.ttf')
    for item in (*names, 'segoeui.ttf'):
        try:
            return ImageFont.truetype(str(FONTS / item), size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


@lru_cache(maxsize=1)
def _texture():
    """Reuse the same fine emulsion in preview and encoded frames."""
    rng = random.Random(2237)
    noise = Image.frombytes('L', (W, H), rng.randbytes(W*H))
    grain = noise.point(lambda v: 128 + (v - 128)*.049)
    radius = Image.radial_gradient('L').resize((W, H), Image.Resampling.BILINEAR)
    shade = radius.point(lambda v: 255 - 46*(v/255)**2)
    return Image.merge('RGB', (grain,)*3), Image.merge('RGB', (shade,)*3)


def _expose(bg):
    # Lift shadows, warm bright tones and take the edge off saturated colours.
    bg = bg.convert('RGB', (.90, .09, .03, 6, .034, .91, .05, 7, .025, .075, .844, 9))
    grain, shade = _texture()
    return ImageChops.add(ImageChops.multiply(bg, shade), grain, offset=-128)


def _print(bg, im, box, focus=.46, margin=0):
    """Place a positive print inside an aperture. Limit cropping on contact sheets."""
    x, y, w, h = box
    if margin:
        ratio = im.width / im.height
        fw = max(1, min(w, round(h * ratio / (1-margin))))
        fh = max(1, min(h, round(w / ratio / (1-margin))))
        x, y, w, h = x+(w-fw)//2, y+(h-fh)//2, fw, fh
    positive = ImageOps.fit(im, (w, h), LANCZOS, centering=(.5, focus))
    radius = min(w, h, 16)//2
    if radius > 0 and (w < W or h < H):
        mask = Image.new('L', (w, h))
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w-1, h-1), radius, fill=255)
        bg.paste(positive, (x, y), mask)
    else:
        bg.paste(positive, (x, y))
    return x, y, w, h


def _holes(draw, rect, vertical=False):
    """Die-cut edge on two sides, with a whole number of evenly pitched holes."""
    x, y, w, h = rect
    length = h if vertical else w
    count = max(1, round(length/89))
    for j in range(count):
        p = round((j+.5)*length/count)
        for side in (-1, 1):
            if vertical:
                a, b = x-32 if side<0 else x+w+32, y+p
                box = (a-11, b-15, a+11, b+15)
            else:
                a, b = x+p, y-28 if side<0 else y+h+28
                box = (a-15, b-11, a+15, b+11)
            draw.rounded_rectangle(box, 4, fill='#696051')


def _strip_number(d, x, y, number):
    label = f'{number:02d}  A'
    d.text((x, y), label, font=_face(24), fill=EDGE, anchor='lm')
    a = x+round(_face(24).getlength(label))+24
    d.polygon([(a-5, y-6), (a+5, y), (a-5, y+6)], fill=EDGE)


def _split(text, size, kind, track, limit):
    """Balance Chinese lines and keep short Latin words and punctuation together."""
    lines = []
    for part in text.splitlines():
        part = part.strip()
        if not part:
            continue
        widths = [step(c, size, kind) + track for c in part]
        start, total = 0, sum(widths)
        while total > limit:
            target = total / math.ceil(total/limit)
            width, options = 0, []
            for n in range(start, len(part)-1):
                width += widths[n]
                if width > limit:
                    break
                a, b = part[n:n+2]
                penalty = abs(target-width)
                if b in '。！、.？」】》，,?!:：)）' or a in '《「【（(':
                    penalty += limit
                if a.isascii() and b.isascii() and a.isalnum() and b.isalnum():
                    penalty += size*2
                if a in ' ,，。、':
                    penalty -= .8*size
                options.append((penalty, n, width))
            if not options:
                break
            _, n, width = min(options)
            lines.append(part[start:n+1].strip())
            start = n+1
            total -= width
        lines.append(part[start:].strip())
    return [s for s in lines if s]


def _type(text, size, maxw, maxh, tracking=.055, color=IVORY, kind='title'):
    text = clean(text)
    if not text:
        return None
    if len(text.splitlines()) > max(8, maxh//23):
        text = ' '.join(text.splitlines())
    while True:
        spacing = size*tracking
        lines = _split(text, size, kind, spacing, maxw-8)
        pitch = round(size*1.39)
        if pitch*len(lines) <= maxh or size <= 20:
            break
        size -= 2
    widths = [sum(step(c, size, kind)+spacing for c in s)-spacing for s in lines]
    if not widths:
        return None
    sheet = Image.new('RGBA', (math.ceil(max(widths))+32, len(lines)*pitch+24))
    draw = ImageDraw.Draw(sheet)
    for i, (line, width) in enumerate(zip(lines, widths)):
        x = (sheet.width-width)/2
        for c in line:
            adv = step(c, size, kind)
            glyph(draw, (round(x+adv/2), 12+round(pitch*(i+.5))), c, size, kind, color,
                  stroke=1 if size >= 48 else 0)
            x += adv+spacing
    bounds = sheet.getbbox()
    if not bounds:
        return None
    sheet = sheet.crop(bounds)
    sheet.thumbnail((maxw, maxh), LANCZOS)
    return sheet


def _centre(bg, layer, x, y):
    if layer is not None:
        pos = x-layer.width//2, y-layer.height//2
        if bg.mode == 'RGBA':
            bg.alpha_composite(layer, pos)
        else:
            bg.paste(layer, pos, layer)


def _shade(bg, height, reverse=False):
    fade = Image.new('L', (1, height))
    fade.putdata([round(184*(k/height)**1.45) for k in range(height)])
    if reverse:
        fade = ImageOps.flip(fade)
    bg.paste('#120d07', (0, 0 if reverse else H-height, W, height if reverse else H),
             fade.resize((W, height)))


def _date(project, shot, item):
    when = as_date(shot.get('d2')) or (as_date(item.get('date')) if item.get('known') else None)
    start = as_date(project.get('start'))
    if not when:
        return None
    day = f'  /  DAY {(when-start).days+1:02d}' if start and when>=start else ''
    return when.strftime("%Y.%m.%d") + day


def _stamp(text):
    if not text:
        return None
    font = _face(36)
    size = math.ceil(font.getlength(text))+36, 68
    mask = Image.new('L', size)
    ImageDraw.Draw(mask).text((size[0]//2, 34), text, font=font, anchor='mm', fill=255)
    layer = Image.new('RGBA', size, '#150a03')
    layer.putalpha(mask.filter(ImageFilter.GaussianBlur(3)).point(lambda v: min(212, 3*v)))
    layer.paste('#f47132', mask=mask.filter(ImageFilter.GaussianBlur(2)))
    layer.paste(AMBER, mask=mask)
    return layer


def _titles(project, shot, im):
    """A centred film gate when there is no title to set over the image."""
    bg = Image.new('RGB', (W, H), BLACK)
    stamp = _stamp(book_dates(project))
    title = clean(project.get('title'))
    subtitle = clean(project.get('subtitle'))
    focus = shot.get('focus', .46)
    closing = shot['t']=='end'
    if closing or not (title or subtitle):
        msg = _type(shot.get('c'), 58, 1540, 164, .095) if closing else None
        margin = 110 if closing else 60
        top = 82 if closing else 60
        bottom = top + (msg.height+48 if msg else 0) + (78 if stamp else 0)
        rect = _print(bg, im, (margin, top, W-2*margin, H-top-bottom), focus, margin=.035)
        bg = _expose(bg)
        _holes(ImageDraw.Draw(bg), rect, closing or rect[2] < rect[3])
        if msg:
            _centre(bg, msg, W//2, H-bottom+48+msg.height//2)
        _centre(bg, stamp, W//2, H-top)
        return bg
    portrait = im.width/im.height < 1.16
    if portrait:
        rect = _print(bg, im, (122, 76, 824, 928), focus, margin=.06)
        _holes(ImageDraw.Draw(bg), rect, True)
        centre, limit, size = 1395, 804, 95
    else:
        _print(bg, im, (0, 94, W, 892), focus)
        bg = Image.blend(bg, Image.new('RGB', (W,H), '#090706'), .39)
        centre, limit, size = 960, 1630, 133
    bg = _expose(bg)
    lead = _type(subtitle, 38, limit, 112, .18, AMBER) if title else None
    headline = _type(title or subtitle, size if title else 68, limit, 387, .12)
    extent = headline.height//2 if headline else 0
    layer = Image.new('RGBA', (W,H))
    _centre(layer, headline, centre, 520)
    _centre(layer, lead, centre, 520-extent-101)
    _centre(layer, stamp, centre, 520+extent+111)
    bg.paste('#110804', (0, 4, W, H+4),
             layer.getchannel('A').filter(ImageFilter.GaussianBlur(7)).point(lambda v: min(200, 2*v)))
    bg.paste(layer, mask=layer)
    return bg


def _side(bg, im, shot, stamp, caption, index, left):
    """A vertical film gate, or a wide still with dedicated intertitle space."""
    ratio = im.width/im.height
    width = min(1108, max(650, round(924*ratio)))
    rect = _print(bg, im, (124 if left else W-width-124, 78, width, 924),
                  shot.get('focus', .46), margin=.08)
    _holes(ImageDraw.Draw(bg), rect, True)
    return _side_words(bg, rect, stamp, caption, index, left)


def _side_words(bg, rect, stamp, caption, index, left):
    x, _, w, _ = rect
    bg = _expose(bg)
    free = W-x-w if left else x
    centre = W-free//2 if left else free//2
    words = _type(caption, 62, free-165, 628, .095)
    body = words.height if words else 0
    y = 519-body//2 + (61 if stamp else 0)
    _centre(bg, stamp, centre, y-105 if words else 656)
    d = ImageDraw.Draw(bg)
    if stamp:
        rule_y = y-54 if words else 606
        d.line((centre-32,rule_y,centre+32,rule_y), fill=EDGE, width=2)
    if not words:
        d.text((centre, 515), f'{index:02d}', font=_face(116, True), anchor='mm', fill=IVORY)
    else:
        _strip_number(d, centre-48, H-112, index)
    return (bg, words, centre-words.width//2, y) if words else (bg, None, 0, 0)


def _sheet(bg, images, shot, area):
    """Compose neighbouring negatives in the order chosen by the editor."""
    n, layout, gap = len(images), shot['lay'], 16
    # Preserve a common edge even when portrait and landscape prints alternate.
    ratios = [max(.52, min(2.25, im.width/im.height)) for im in images]
    if layout == 'grid' and n == 4:
        widths = [math.sqrt(a*b) for a,b in zip(ratios[:2], ratios[2:])]
        aspect = sum(widths)/2
    elif layout == 'hero' and n == 3:
        widths = [ratios[0], 1/(1/ratios[1]+1/ratios[2])]
        aspect = sum(widths)
    elif layout == 'row':
        aspect = sum(ratios)
    elif layout == 'col':
        aspect = 1/sum(1/r for r in ratios)
    else:
        raise ValueError('拼图张数与布局不符')
    ax, ay, aw, ah = area
    w, h = min(aw, round(ah*aspect/.76)), min(ah, round(aw/aspect/.76))
    x, y = ax+(aw-w)//2, ay+(ah-h)//2
    if layout == 'grid':
        a, b = round((w-gap)*widths[0]/sum(widths)), (h-gap)//2
        boxes = [(px, y+j*(b+gap), pw,b) for j in range(2)
                 for px,pw in [(x,a), (x+a+gap,w-a-gap)]]
    elif layout == 'hero':
        a, b = round((w-gap)*min(.78, max(.5, widths[0]/aspect))), (h-gap)//2
        boxes = [(x,y,a,h)] + [(x+a+gap,y+j*(b+gap),w-a-gap,b) for j in range(2)]
    elif layout == 'col':
        boxes, top = [], y
        for r in ratios:
            b = round((h-gap*(n-1))*aspect/r)
            boxes.append((x,top,w,b))
            top += b+gap
    else:
        boxes, start = [], x
        for r in ratios:
            a = round((w-gap*(n-1))*r/aspect)
            boxes.append((start,y,a,h))
            start += a+gap
    for im, box in zip(images, boxes):
        _print(bg, im, box, shot.get('focus', .46), margin=.32)
    _holes(ImageDraw.Draw(bg), (x,y,w,h), layout=='col')
    return x,y,w,h


def build_page(project, shot, photos, index):
    """Deliver the same RGB plate and optional RGBA annotation used by the encoder."""
    numbers = shot['n'] if isinstance(shot['n'],list) else [shot['n']]
    items = [photos[str(n)] for n in numbers]
    images = [photo(item) for item in items]
    im = images[0]
    if shot['t'] in ('cover','end'):
        return _titles(project, shot, im), None, 0, 0
    caption = clean(shot.get('c'))
    stamp = _stamp(_date(project, shot, items[0]))
    bg = Image.new('RGB', (W,H), BLACK)
    layout = shot.get('style') or 'auto'
    if shot['t']=='g':
        if shot['lay']=='col' and (caption or stamp):
            rect = _sheet(bg, images, shot, (124,78,1108,924))
            return _side_words(bg, rect, stamp, caption, index, True)
        layout = 'sheet'
    elif layout=='auto':
        ratio = im.width/im.height
        if not caption and ratio < 1.62:
            layout = ('paper', 'center', 'center')[index%3]
        elif ratio < 1.1 or len(caption)>44:
            side = 'left' if index%7 in (1,2,4,6) else 'right'
            layout = side
        elif ratio > 1.62:
            layout = 'full' if index%5 in (2,4) else 'scope'
        else:
            layout = ('paper','left','center','right','paper','scope','center')[index%7]
    if layout in ('left','right'):
        return _side(bg, im, shot, stamp, caption, index, layout=='left')
    words = _type(caption, 55, 1630, 232)
    text_h = words.height if words else 0
    focus = shot.get('focus', .46)
    if layout in ('full','scope'):
        pad = 0 if layout=='full' else max(60, min(122, 145-text_h//3))
        _print(bg, im, (0,pad,W,H-2*pad), focus)
        bg = _expose(bg)
        if stamp:
            _shade(bg, 252, True)
            _centre(bg, stamp, W-73-stamp.width//2, pad//2 if pad else 79)
        if words:
            _shade(bg, 330+text_h)
        baseline = H-86-text_h//2 if not pad else H-pad-51-text_h//2
    else:
        height = 831-text_h if words else 852
        area = (104,114,W-208,height)
        if layout=='sheet':
            _sheet(bg, images, shot, area)
        else:
            rect = _print(bg, im, area, focus, margin=.08 if layout=='center' else .2)
            if layout=='paper':
                _holes(ImageDraw.Draw(bg), rect)
            elif layout=='center':
                _holes(ImageDraw.Draw(bg), rect, True)
        bg = _expose(bg)
        _strip_number(ImageDraw.Draw(bg), 104, 42, index)
        if stamp:
            _centre(bg, stamp, W-104-stamp.width//2, 42)
        baseline = H-54-text_h//2
    if not words:
        return bg, None, 0, 0
    return bg, words, (W-words.width)//2, baseline-text_h//2
