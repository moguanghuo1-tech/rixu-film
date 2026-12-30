"""Magazine spreads. The caption is a separate alpha layer for the video renderer."""
from functools import lru_cache
import math

from PIL import Image, ImageDraw, ImageFont, ImageOps

if __package__:
    from . import art
else:
    import art


W, H = 1920, 1080
PAPER, INK, RED, WHITE = '#f6f5ef', '#191a17', '#e64625', '#fffef7'
FACES = {
    'title': ('Source Han Serif SC Heavy (TrueType).ttf', 'STZHONGS.TTF', 'msyhbd.ttc', 'simsun.ttc'),
    'serif': ('STZHONGS.TTF', 'simsun.ttc', 'msyh.ttc'),
    'sans': ('msyh.ttc', 'simhei.ttf', 'simsun.ttc'),
    'roman': ('times.ttf', 'georgia.ttf', 'segoeui.ttf'),
    'italic': ('timesi.ttf', 'georgiai.ttf', 'segoeuii.ttf'),
    'display': ('timesbd.ttf', 'georgiab.ttf', 'segoeuib.ttf'),
    'label': ('arialbd.ttf', 'segoeuib.ttf', 'segoeui.ttf'),
}


@lru_cache(maxsize=96)
def _font(role, size):
    for face in FACES[role]:
        try:
            return ImageFont.truetype(str(art.FONTS / face), size)
        except OSError:
            pass
    return ImageFont.truetype(str(art.FONTS / 'segoeui.ttf'), size)


@lru_cache(maxsize=4096)
def _type(ch, role):
    if ch == art.FLAG_CN or art.is_emoji(ch):
        return 'emoji'
    if ord(ch) < 256:
        return {'title': 'display', 'serif': 'roman', 'sans': 'label'}.get(role, role)
    # Some installed display fonts are subsets missing even basic CJK punctuation.
    for candidate in (role, 'serif', 'sans'):
        face = _font(candidate, 32)
        if bytes(face.getmask(ch)) != bytes(face.getmask('\u0378')):
            return candidate
    return 'sans'


@lru_cache(maxsize=8192)
def _advance(ch, role, size):
    face = _type(ch, role)
    if face == 'emoji':
        return art.step(ch, size)
    return _font(face, size).getlength(ch) + size * (.06 if role == 'sans' else .012)


def _wrap(text, role, size, width):
    """Set ragged lines of similar length, favoring whole words and attached punctuation."""
    lines = []
    for para in text.splitlines():
        s = para.strip()
        widths = [_advance(c, role, size) for c in s]
        remaining = sum(widths)
        start = 0
        while remaining > width:
            target = remaining / math.ceil(remaining / width)
            choices = []
            w = 0
            for i in range(start, len(s) - 1):
                w += widths[i]
                if w > width:
                    break
                a, b = s[i:i + 2]
                cost = abs(w - target)
                if b in '，。！？、：；）】》」…,.!?;:%' or a in '“（【《「':
                    cost += width
                if a.isascii() and b.isascii() and a.isalnum() and b.isalnum():
                    cost += size * 3
                if a in '， 。、：；':
                    cost -= size * .7
                if remaining - w > (math.ceil(remaining / width) - 1) * width:
                    cost += size * 2
                choices.append((cost, i + 1, w))
            if not choices:
                break
            _, end, used = min(choices)
            lines.append(s[start:end].strip())
            start, remaining = end, remaining - used
        lines.append(s[start:].strip())
    return [line for line in lines if line]


def _block(text, width, height, size=76, role='serif', color=INK, align='left'):
    """Typeset, then crop the transparent print to its true ink bounds."""
    text = art.clean(text)
    if not text:
        return None
    pitch = 1.19 if role == 'title' else 1.36
    if len(text.splitlines()) > max(8, height // 25):
        text = ' '.join(text.split())
    while True:
        lines = _wrap(text, role, size, width)
        required = (len(lines) - 1) * pitch * size + size
        if required <= height or size <= 16:
            break
        size = max(16, size - max(2, size // 20))
    if not lines:
        return None
    lengths = [sum(_advance(ch, role, size) for ch in line) for line in lines]
    longest = max(lengths)
    im = Image.new('RGBA', (math.ceil(longest + size * 2), math.ceil(required + size * 2)))
    draw = ImageDraw.Draw(im)
    for j, (line, length) in enumerate(zip(lines, lengths)):
        x = size + ((longest - length) / 2 if align == 'center' else 0)
        y = round(size * (1.5 + j * pitch))
        for ch in line:
            advance = _advance(ch, role, size)
            xy = (round(x + advance / 2), y)
            face = _type(ch, role)
            if face == 'emoji':
                art.glyph(draw, xy, ch, size, 'title', color)
            else:
                draw.text(xy, ch, fill=color, font=_font(face, size), anchor='mm')
            x += advance
    bounds = im.getbbox()
    if not bounds:
        return None
    im = im.crop(bounds)
    im.thumbnail((width, height), art.LANCZOS)
    return im


def _place(bg, layer, x, y):
    if layer is None:
        return bg, None, 0, 0
    return bg, layer, int(x), int(y)


def _text(bg, point, value, size, role='label', color=INK, anchor='lm'):
    ImageDraw.Draw(bg).text(point, value, font=_font(role, size), fill=color, anchor=anchor)


def _mark(bg, x, y, radius, color=RED):
    """A small printer's rosette, repeated on cover, running heads and colophon."""
    edge = radius * 2 + 6
    mid = edge * 2
    mark = Image.new('RGBA', (edge * 4, edge * 4))
    draw = ImageDraw.Draw(mark)
    for k in range(5):
        a = math.pi * k / 5
        dx, dy = radius * 4 * math.sin(a), radius * 4 * math.cos(a)
        draw.line((mid - dx, mid - dy, mid + dx, mid + dy), color, radius)
    mark = mark.resize((edge, edge), art.LANCZOS)
    bg.paste(mark, (x - edge // 2, y - edge // 2), mark)


def _folio(bg, box, number, color=INK):
    x, y, w, h = box
    value = f'{number:02d}'
    face = _font('italic', h)
    left, top, right, bottom = face.getbbox(value)
    scale = min(1, w / max(1, right - left))
    if scale < 1:
        face = _font('italic', int(h * scale))
        left, top, right, bottom = face.getbbox(value)
    ImageDraw.Draw(bg).text((x - left, y - top + (h - bottom + top) // 2),
                            value, fill=color, font=face)


def _header(bg, stamp, dark=False):
    ink = PAPER if dark else INK
    _mark(bg, 89, 70, 19)
    _text(bg, (129, 71), 'P H O T O    E S S A Y', 22, color=ink)
    if stamp:
        _text(bg, (W - 72, 71), stamp, 25, color=ink, anchor='rm')
    ImageDraw.Draw(bg).line((72, 112, W - 72, 112), ink, 2)


def _stamp(project, shot, first):
    when = art.as_date(shot.get('d2')) or (art.as_date(first.get('date')) if first.get('known') else None)
    if not when:
        return ''
    start = art.as_date(project.get('start'))
    label = when.strftime('%Y.%m.%d')
    if start and start <= when:
        label += f'     /     DAY {(when - start).days + 1:02d}'
    return label


def _print(bg, im, box, focus, crop=1.13):
    """Constrain cropping on the paper layouts even with panoramas and tall portraits."""
    x, y, w, h = box
    ratio = im.width / im.height
    fw = max(1, min(w, round(h * ratio * crop)))
    fh = max(1, min(h, round(w / ratio * crop)))
    bg.paste(ImageOps.fit(im, (fw, fh), art.LANCZOS, centering=(.5, focus)),
             (x + (w - fw) // 2, y + (h - fh) // 2))


def _photo_plate(im, focus, dates, dark=False):
    """An unbroken full-page print. Only explicit dates get a footer."""
    bg = Image.new('RGB', (W, H), INK if dark else PAPER)
    edge = 104 if dark else 72
    _print(bg, im, (edge, 56, W - edge * 2, H - (176 if dates else 112)), focus, 1.025)
    if dates:
        _text(bg, (W // 2, H - 60), dates, 30, color=PAPER if dark else INK, anchor='mm')
    if dark:
        _mark(bg, W - 52, H - 88, 24)
    else:
        _mark(bg, 36, 78, 20)
    return bg, None, 0, 0


def _cover(project, im, focus):
    dates = art.book_dates(project)
    title, sub = art.clean(project.get('title')), art.clean(project.get('subtitle'))
    if not title and not sub:
        return _photo_plate(im, focus, dates)
    bg = Image.new('RGB', (W, H), PAPER)
    ratio = im.width / im.height
    # Narrow covers shift the spine right to devote more of the sheet to the title.
    split = max(704, min(1060, W - 72 - round(950 * ratio)))
    _print(bg, im, (split, 58, W - 72 - split, 964), focus, 1.2)
    _mark(bg, 113, 107, 39)
    width = split - 151
    sub = _block(sub, width, 142 if title else 540, 40 if title else 78, 'sans')
    title = _block(title, width, 488, 166, 'title')
    if title:
        y = 530 - (title.height + (sub.height + 52 if sub else 0)) // 2
        bg.paste(title, (72, y), title)
        if sub:
            bg.paste(sub, (74, y + title.height + 52), sub)
    elif sub:
        bg.paste(sub, (74, 530 - sub.height // 2), sub)
    if dates:
        ImageDraw.Draw(bg).line((72, 907, split - 80, 907), INK, 3)
        _text(bg, (72, 966), dates, 30)
    return bg, None, 0, 0


def _end(project, shot, im, focus):
    dates = art.book_dates(project)
    note = _block(shot.get('c'), 775, 555, 78, 'serif', PAPER)
    if not note:
        return _photo_plate(im, focus, dates, dark=True)
    bg = Image.new('RGB', (W, H), INK)
    _print(bg, im, (72, 70, 910, 940), focus, 1.04)
    if dates:
        _text(bg, (1060, 966), dates, 30, color=PAPER)
        ImageDraw.Draw(bg).line((1060, 902, 1845, 902), PAPER, 2)
    _mark(bg, 1810, 966, 29)
    return _place(bg, note, 1060, (H - note.height) // 2)


def _bleed(im, index, caption, stamp, focus):
    bg = ImageOps.fit(im, (W, H), art.LANCZOS, centering=(.5, focus))
    note = _block(caption, 1400, 355, 81, color=WHITE)
    bottom = 982
    text_y = bottom - (note.height if note else 0)
    stamp_y = text_y - 50 if note else bottom - 41
    length = min(H, H - min(775, stamp_y) + 204)
    shade = Image.new('L', (1, length))
    shade.putdata([round(204 * min(1.0, 1.5 * (n / length) ** .88)) for n in range(length)])
    bg.paste('#0c0d0d', (0, H - length, W, H), shade.resize((W, length)))
    _folio(bg, (85, 792, 246, 208), index, WHITE)
    if note or stamp:
        ImageDraw.Draw(bg).line((362, 812, 362, bottom), WHITE, 2)
    if stamp:
        _text(bg, (409, stamp_y), stamp, 29, color=WHITE)
    return _place(bg, note, 408, text_y)


def _side_copy(bg, x, w, index, caption, top=182):
    _folio(bg, (x, top, w - 20, 285), index)
    y = top + 315
    ImageDraw.Draw(bg).line((x, y, x + 86, y), RED, 9)
    note = _block(caption, w, 944 - y, 85 if w > 600 else 68)
    return _place(bg, note, x, y + 58)


def _side(im, index, caption, stamp, focus, left, inset=False):
    bg = Image.new('RGB', (W, H), PAPER)
    _header(bg, stamp)
    width = max(802, min(1200, round(863 * im.width / im.height)))
    x = 72 if left else W - 72 - width
    y = 156
    if inset:
        ImageDraw.Draw(bg).rectangle((x, y, x + width - 1, H - 70), INK)
        _print(bg, im, (x + 44, y + 44, width - 88, 767), focus, 1.0)
    else:
        _print(bg, im, (x, y, width, 855), focus)
    return _side_copy(bg, x + width + 87 if left else 80, 1680 - width,
                      index, caption, 217 if inset else 182)


def _center(images, index, caption, stamp, focus):
    bg = Image.new('RGB', (W, H), PAPER)
    _header(bg, stamp)
    note = _block(caption, 1392, 264, 63, align='center')
    h = 866 - (note.height + 51 if note else 0)
    count = len(images)
    gap = 22
    available = 1488 if count == 1 else 1776
    # Variable column widths retain both portrait and wide images in the same row.
    ratios = [max(.56, min(2.1, im.width / im.height)) for im in images]
    unit = (available - gap * (count - 1)) / sum(ratios)
    x = (W - available) // 2
    for im, ratio in zip(images, ratios):
        width = round(ratio * unit)
        _print(bg, im, (x, 152, width, h), focus, 1.12 if count > 1 else 1.02)
        x += width + gap
    if count == 1:
        _folio(bg, (72, 890, 117, 110), index, RED)
    elif note:
        size = min(103, note.height + 26)
        _folio(bg, (72, 1018 - (note.height + size) // 2, 117, size), index, RED)
    return _place(bg, note, (W - note.width) // 2 if note else 0, 1018 - note.height if note else 0)


def _group(layout, images, index, caption, stamp, focus):
    if layout == 'row':
        return _center(images, index, caption, stamp, focus)
    bg = Image.new('RGB', (W, H), PAPER)
    _header(bg, stamp)
    if layout == 'hero':
        boxes = [(72, 156, 777, 854), (867, 156, 420, 418), (867, 592, 420, 418)]
    elif layout == 'grid':
        boxes = [(72 + i % 2 * 617, 156 + i // 2 * 436, 599, 418) for i in range(4)]
    elif layout == 'col':
        h = (854 - 18 * (len(images) - 1)) // len(images)
        boxes = [(72, 156 + (h + 18) * i, 1136, h) for i in range(len(images))]
    else:
        raise ValueError('未知拼图版式')
    if len(boxes) != len(images):
        raise ValueError('拼图与照片数量不一致')
    for box, im in zip(boxes, images):
        _print(bg, im, box, focus, 1.2)
    return _side_copy(bg, 1358, 485, index, caption)


def build_page(project, shot, photos, index):
    """Return the RGB page, optional RGBA caption and the two caption offsets."""
    numbers = shot['n'] if isinstance(shot['n'], list) else [shot['n']]
    items = [photos[str(n)] for n in numbers]
    im = art.photo(items[0])
    focus = shot.get('focus', .46)
    kind = shot['t']
    if kind == 'cover':
        return _cover(project, im, focus)
    if kind == 'end':
        return _end(project, shot, im, focus)
    caption = art.clean(shot.get('c'))
    stamp = _stamp(project, shot, items[0])
    if kind == 'g':
        images = [im] + [art.photo(item) for item in items[1:]]
        return _group(shot['lay'], images, index, caption, stamp, focus)
    style = shot.get('style') or 'auto'
    if style == 'auto':
        aspect = im.width / im.height
        if aspect >= 1.54 and len(caption) <= 45 and index % 5 != 2:
            style = 'full'
        elif aspect >= 1.18 and (not caption or index % 5 == 2):
            style = 'center'
        elif index % 6 == 4:
            style = 'paper'
        else:
            style = 'left' if index % 5 in (0, 1, 3) else 'right'
    if style == 'full':
        return _bleed(im, index, caption, stamp, focus)
    if style == 'center':
        return _center([im], index, caption, stamp, focus)
    left = style == 'left' or (style == 'paper' and index % 3 != 1)
    return _side(im, index, caption, stamp, focus, left, style == 'paper')
