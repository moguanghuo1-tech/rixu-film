"""Rebuild the original journal's artwork from a project, with no file writes."""
import math
import os
import random
import re
from datetime import date
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps, ImageStat

if __package__:
    from .art_marks import curve, icon, mount
else:
    from art_marks import curve, icon, mount

W, H = 1920, 1080
LANCZOS = Image.Resampling.LANCZOS
# Stand-in for a regional-indicator pair that the Windows emoji font lacks.
FLAG_CN = '\ue004'
FONTS = Path(os.getenv('WINDIR', 'C:/Windows')) / 'Fonts'
TYPEFACES = {
    'note': ('FZSTK.TTF', 'STXINGKA.TTF', 'simkai.ttf', 'msyh.ttc'),
    'date': ('Inkfree.ttf', 'segoepr.ttf', 'segoeui.ttf'),
    'emoji': ('seguiemj.ttf', 'seguisym.ttf'),
    'title': ('STZHONGS.TTF', 'simsun.ttc', 'msyh.ttc'),
    'label': ('STSONG.TTF', 'simsun.ttc', 'msyh.ttc'),
}


@lru_cache(maxsize=128)
def font(kind, size):
    for filename in TYPEFACES[kind]:
        try:
            return ImageFont.truetype(str(FONTS / filename), size)
        except OSError:
            pass
    raise RuntimeError('找不到字体，请检查 Windows 字体目录中的 ' + ' 或 '.join(TYPEFACES[kind]))


def as_date(value):
    try:
        return date.fromisoformat(str(value).replace('.', '-'))
    except ValueError:
        return None


def book_dates(project):
    """Only print the date range on the cover and end page if requested."""
    if project.get('showDates') is not True:
        return ''
    start, end = as_date(project.get('start')), as_date(project.get('end'))
    if start and end and end > start:
        return start.strftime('%Y.%m.%d') + end.strftime('  —  %Y.%m.%d')
    return (start or end).strftime('%Y.%m.%d') if start or end else ''


def calendar(project, shot, first):
    when = as_date(shot.get('d2')) or (as_date(first.get('date')) if first.get('known') else None)
    start = as_date(project.get('start'))
    stamp = ''
    if when:
        stamp = when.strftime('%m.%d')
        if start and when >= start:
            stamp += f'    /    Day {(when - start).days + 1:02d}'
    return stamp, (when or start or date.min).month


def palette(month):
    if month in (12, 1, 2):
        return '#1e3e56', '#994533', '#7197a1'
    if month in (3, 4, 5, 10):
        return '#263b38', '#a54930', '#bd8c53'
    if month == 11:
        return '#373045', '#a34023', '#c09b55'
    return '#243b50', '#ad4d31', '#d8a264'


def motif(shot, caption):
    if shot.get('icon') not in (None, '', 'auto'):
        return shot['icon']
    for symbol, words in (
        ('flag', '国旗|升旗|国庆|' + FLAG_CN),
        ('ball', '足球|踢球|球赛|世界杯|⚽'),
        ('snow', '雪|❄|☃|⛄'),
        ('food', '美食|吃|饭|餐|火锅|厨房|蛋糕|烧烤|🍜|🍚|🍲'),
        ('plane', '飞机|高铁|出发|出游|出行|启程|行李|✈|🚄'),
        ('leaf', '春天|秋|落叶|树|花|植物|🍃|🌱|🍁'),
        ('sun', '日出|日落|晚霞|阳光|太阳|清晨|傍晚|🌅|☀'),
        ('heart', '喜欢|爱|想念|朋友|家人|舍友|感谢|幸福|合影|合照|❤'),
    ):
        if re.search(words, caption):
            return symbol
    return 'stars'


@lru_cache(maxsize=1)
def paper():
    # Repeatable paper grain makes the preview and the exported frame identical.
    rng = random.Random(927)
    grain = Image.frombytes('L', (W, H), rng.randbytes(W * H)).point(lambda x: 112 + x / 8)
    base = Image.blend(Image.new('RGB', (W, H), '#f7f0df'),
                       ImageOps.colorize(grain, '#cdb893', '#ffffff'), .31)
    d = ImageDraw.Draw(base, 'RGBA')
    for x in range(13, W, 32):
        for y in range(12, H, 32):
            d.ellipse((x, y, x + 2, y + 2), fill=(112, 102, 82, 48))
    for _ in range(4000):
        x, y = rng.randrange(W), rng.randrange(H)
        d.line((x, y, x + rng.randrange(1, 5), y + rng.randrange(-2, 3)),
               (100, 80, 35, rng.randrange(5, 29)))
    return base


def photo(item):
    with Image.open(item['path']) as src:
        src.draft('RGB', (2050, 1250))
        im = ImageOps.exif_transpose(src)
        if 'A' in im.getbands() or 'transparency' in im.info:
            rgba = im.convert('RGBA')
            im = Image.new('RGB', rgba.size, '#fffaf0')
            im.paste(rgba, mask=rgba.getchannel('A'))
        return im if im.mode == 'RGB' else im.convert('RGB')


def is_emoji(ch):
    k = ord(ch)
    return 0x1F000 <= k <= 0x1FAFF or 0x2600 <= k <= 0x27BF or ch in '⭐⭕⌚⏰⏳'


def clean(text):
    # Pillow without libraqm cannot shape joiners or selector code points.
    text = (text or '').replace('🇨🇳', FLAG_CN).replace('\t', ' ')
    return re.sub('[\ufe0e\ufe0f\u200d\U0001f3fb-\U0001f3ff]', '', text.strip()).strip()


def face(ch, size, kind):
    return font('emoji', round(.92 * size)) if is_emoji(ch) else font(kind, size)


@lru_cache(maxsize=8192)
def step(ch, size, kind='note'):
    if ch == FLAG_CN:
        return round(size * 1.25)
    return face(ch, size, kind).getlength(ch) + 1


def glyph(draw, xy, ch, size, kind, ink, stroke=0):
    if ch == FLAG_CN:
        unit = size / 26
        x, y = xy[0] - 15 * unit, xy[1] - 10 * unit
        draw.rectangle((x, y, x + 30 * unit, y + 20 * unit), fill='#de2910')
        for cx, cy in [(5, 5), (10, 2), (12, 4), (12, 7), (10, 9)]:
            start = -math.pi / 2 if cx == 5 else math.atan2(5 - cy, 5 - cx)
            r = unit * (3 if cx == 5 else 1)
            pts = []
            for j in range(10):
                angle = start + math.pi * j / 5
                radius = r if j % 2 == 0 else r * .382
                pts.append((x + cx * unit + radius * math.cos(angle),
                            y + cy * unit + radius * math.sin(angle)))
            draw.polygon(pts, fill='#ffde00')
    elif is_emoji(ch):
        draw.text(xy, ch, font=face(ch, size, kind), anchor='mm', fill=ink, embedded_color=True)
    else:
        draw.text(xy, ch, font=face(ch, size, kind), anchor='mm', fill=ink,
                  stroke_width=stroke, stroke_fill=ink)


def _photo_card(im, dates, colors, closing=False):
    """A full, centred print when no title or handwritten note needs a column."""
    bg = paper().copy()
    draw = ImageDraw.Draw(bg)
    ink, red, tape = colors
    if closing:
        draw.rectangle((44, 44, W-44, H-44), outline=tape, width=2)
        icon(draw, 'heart', W-129, H-118, 32, ink, red)
    available = H - (205 if closing else 135) - (74 if dates else 0)
    scale = min((1560 if closing else 1740) / im.width, available / im.height)
    w, h = max(1, round(im.width * scale)), max(1, round(im.height * scale))
    y = (H - h) // 2 + (9 if not dates else -31)
    mount(bg, im, ((W - w) // 2, y, w, h), -1.25 if closing else .9, 17, True, tape)
    if dates:
        draw.text((W // 2, y + h + 83), dates, anchor='mm', font=font('date', 40), fill=red)
    return bg


def cover(im, project):
    title = clean(project.get('title'))
    subtitle = clean(project.get('subtitle'))
    dates = book_dates(project)
    start, end = as_date(project.get('start')), as_date(project.get('end'))
    colors = palette(start.month if start else 7)
    if not title and not subtitle:
        return _photo_card(im, dates, colors)
    # A vertical cover can lose most of a portrait in a 16:9 centre crop.
    if im.width / im.height < 1.2:
        bg = paper().copy()
        draw = ImageDraw.Draw(bg)
        ink, red, tape = colors
        scale = min(824 / im.width, 914 / im.height)
        w, h = max(1, round(im.width * scale)), max(1, round(im.height * scale))
        mount(bg, im, (490 - w // 2, (H - h) // 2 + 4, w, h), 1.8, 18, True, tape)
        cx = 1415
        icon(draw, 'plane', cx, 155, 56, ink, red)

        def centered(label, y, width, height, kind, color, size):
            text = ' '.join(clean(label).split())
            if not text:
                return
            for pt in range(size, 10, -2):
                lines = wrap(text, pt, width)
                if len(lines) * pt * 1.32 <= height:
                    break
            for k, row in enumerate(lines):
                advances = [step(ch, pt, kind) for ch in row]
                x = cx - sum(advances) / 2
                for ch, advance in zip(row, advances):
                    glyph(draw, (round(x + advance / 2), round(y + (k-(len(lines)-1)/2)*pt*1.32)),
                          ch, pt, kind, color)
                    x += advance

        if title:
            centered(subtitle, 292, 762, 128, 'label', red, 39)
            centered(title, 554 if subtitle else 492, 756, 358, 'note', ink, 113)
        else:
            centered(subtitle, 492, 756, 358, 'label', ink, 68)
        curve(draw, [(1180, 767), (1374, 748), (1578, 763), (1650, 753)], tape, 5)
        if dates:
            draw.text((cx, 862), dates, anchor='mm', font=font('date', 40), fill=red)
        return bg
    bg = ImageOps.fit(im, (W, H), LANCZOS, centering=(.5, .44))
    bg = Image.blend(bg, Image.new('RGB', bg.size, '#0e0e14'), .32)
    layer = Image.new('RGBA', bg.size)
    d = ImageDraw.Draw(layer)

    def line(label, y, size, gap, kind='label', color='#f4edd7'):
        label = ' '.join(clean(label).split())
        if not label:
            return
        width = sum(step(ch, size, kind) + gap for ch in label) - gap
        if width > 1660:
            ratio = 1640 / width
            size, gap = max(8, int(size * ratio)), gap * ratio
            width = sum(step(ch, size, kind) + gap for ch in label) - gap
        x = W / 2 - width / 2
        for ch in label:
            w = step(ch, size, kind)
            glyph(d, (round(x + w / 2), y), ch, size, kind, color)
            x += w + gap

    mid = 482 if dates else 540
    if title:
        line(subtitle, mid - 119, 34, 9)
        line(title, mid, 121, 15, 'title', '#fffcf5')
    else:
        line(subtitle, mid, 72, 9)
    if dates:
        d.line((792, 594, 1128, 594), fill='#e4d2ae', width=2)
        line(dates, 640, 34, 3)
        if start and end and end > start:
            line(f'第 1 天  →  第 {(end - start).days + 1} 天', 704, 27, 4)
    shadow = layer.getchannel('A').filter(ImageFilter.GaussianBlur(11)).point(lambda a: min(176, a * 1.75))
    bg.paste('#080706', (0, 4, W, H + 4), shadow)
    bg.paste(layer, mask=layer)
    return bg


def wrap(text, size, limit):
    """Balance short Chinese lines while leaving explicit line breaks intact."""
    lines = []
    for para in text.splitlines():
        para = para.strip()
        if not para:
            continue
        widths = [step(c, size) for c in para]
        total = sum(widths)
        start = 0
        while total > limit:
            count = math.ceil(total / limit)
            target = total / count
            w = 0
            options = []
            for k in range(start, len(para) - 1):
                w += widths[k]
                if w > limit:
                    break
                a, b = para[k:k + 2]
                penalty = abs(w - target)
                if total - w > limit * (count - 1):
                    penalty += size * 2
                if b in '，。、？！：；）》」】”!?.,:;' or a in '（《「【“':
                    penalty += limit
                if (a.isascii() and b.isascii() and a.isalnum() and b.isalnum()
                        or a.isdigit() and b in '个天时秒分年月日点公里钟元张次趟米人'):
                    penalty += size * 2
                if b in '了的着过吗呀啊':
                    penalty += size * .8
                if a in '，。？！、,.:：； ' or b in '从在和去坐回更真太让':
                    penalty -= size
                if is_emoji(b) and not is_emoji(a) and len(para) - k > 2:
                    penalty -= size * 1.4
                options.append((penalty, -k, w))
            if not options:
                break
            _, neg, width = min(options)
            end = -neg + 1
            lines.append(para[start:end].strip())
            total -= width
            start = end
        lines.append(para[start:].strip())
    return [line for line in lines if line]


def annotation(caption, stamp, symbol, colors, index, limit, on_photo):
    rng = random.Random(index * 233)
    ink, red, tape = ('#fffcef', '#ffdf96', '#ffeeae') if on_photo else colors
    with_icon = not on_photo and caption and symbol != 'none'
    top = 35 + (110 if with_icon else 0) + (62 if stamp else 0)
    large = (79 if len(caption) <= 10 else 70) if on_photo else (88 if limit > 550 else 76)
    best = None
    for size in range(large, 16, -3):
        words = wrap(caption, size, limit)
        h = round(size * 1.24)
        if h * len(words) <= (310 if on_photo else 705) or size < 20:
            # Favor a modest reduction over breaking an extra line mid-sentence.
            cost = large - size + len(words) * large * .21
            cost += 8 * sum(line[0] in '了着过呀啊' for line in words[1:])
            if best is None or cost < best[0]:
                best = cost, size, h, words
            if len(words) < 2 or size <= large * .79:
                break
    _, size, h, words = best
    widths = [sum(step(ch, size) for ch in line) for line in words]
    sf = font('date', 43 if on_photo else 45)
    cw = math.ceil(max([sf.getlength(stamp), 160] + widths))
    im = Image.new('RGBA', (cw + 136, top + h * len(words) + 80))
    d = ImageDraw.Draw(im)
    center = im.width // 2
    if with_icon:
        icon(d, symbol, center, 73, 47, ink, red)
    if stamp:
        d.text((64 if on_photo else center, top - 39), stamp, font=sf,
               anchor='lm' if on_photo else 'mm', fill=red, stroke_width=1, stroke_fill=red)
    for j, (line, w) in enumerate(zip(words, widths)):
        x = 64 if on_photo else center - w / 2
        y = top + j * h + int(size * .51)
        if j == len(words) - 1:
            left, right, base = x + w * .05, x + w * .98, round(y + .63 * size)
            curve(d, [(left, base), (x + w * .37, base - 10),
                      (x + w * .71, base + 4), (right, base - 5)], tape, 5)
            curve(d, [(left + w * .46, base + 6), (right - 26, base + 1),
                      (right + 13, base + 2)], red, 2)
        for ch in line:
            advance = step(ch, size)
            xy = (round(x + advance / 2), y + rng.randint(-3, 3))
            glyph(d, xy, ch, size, 'note', ink, 1 if size > 36 else 0)
            x += advance
    angle = 1.5 if on_photo else rng.uniform(1.05, 3.1)
    im = im.rotate(angle, Image.Resampling.BICUBIC, expand=True)
    im = ImageOps.expand(im.crop(im.getbbox()), 20, (0, 0, 0, 0))
    if on_photo:
        a = im.getchannel('A').filter(ImageFilter.GaussianBlur(6)).point(lambda x: min(230, x * 2.2))
        shadow = Image.new('RGBA', im.size)
        shadow.putalpha(a)
        im = Image.alpha_composite(shadow, im)
    im.thumbnail((limit + 52, 500 if on_photo else 960), LANCZOS)
    return im


def collage(layout, items, tape, has_note):
    bg = paper().copy()
    count = len(items)
    if layout == 'hero':
        boxes = [(60, 129, 981, 797), (1070, 55, 416, 466), (1070, 551, 416, 471)]
        pos = (1700, 535, 355)
    elif layout == 'grid':
        boxes = [(52 + j % 2 * 678, 51 + 498 * (j // 2), 650, 470) for j in range(4)]
        pos = (1640, 542, 441)
    elif layout == 'col':
        height = (954 - 36 * (count - 1)) // count
        width = min(950, int(height * 2.25))
        boxes = [((1260 - width) // 2, 63 + j * (height + 36), width, height) for j in range(count)]
        pos = (1500, 520, 656)
    elif layout == 'row':
        width = (1330 - 36 * (count - 1)) // count
        height = min(930, int(width * 1.3))
        boxes = [(56 + j * (width + 36), (H - height) // 2, width, height) for j in range(count)]
        pos = (1640, 535, 420)
    else:
        raise ValueError('未知拼图布局')
    if len(boxes) != count:
        raise ValueError('照片数量与拼图布局不符')
    offset = 0 if has_note else (W - boxes[0][0] - max(x + w for x, y, w, h in boxes)) // 2
    for j, (item, (x, y, w, h)) in enumerate(zip(items, boxes)):
        im = photo(item)
        # Preserve the grid while avoiding severe cropping of portrait photos.
        ratio = im.width / im.height
        crop = 1.26 if layout in ('row', 'col') else 1.43
        fw, fh = min(w, int(ratio * h * crop)), min(h, int(w / ratio * crop))
        x, y = x + (w - fw) // 2, y + (h - fh) // 2
        w, h = max(1, fw), max(1, fh)
        tilt = (.8 if j % 2 else -.75) if layout in ('row', 'col') else 0
        mount(bg, im, (x + offset, y, w, h), tilt, 9, j == 0 and layout != 'grid', tape)
    return bg, pos


def _closing_page(im, project, shot, first, index):
    """A final postcard with the last photograph, a postmark and a handwritten sign-off."""
    ending = as_date(project.get('end')) or as_date(shot.get('d2'))
    if not ending and first.get('known'):
        ending = as_date(first.get('date'))
    start = as_date(project.get('start'))
    colors = palette((ending or start or date.min).month)
    dates = book_dates(project)
    caption = clean(shot.get('c'))
    if not caption:
        return _photo_card(im, dates, colors, closing=True), None, 0, 0
    ink, red, tape = colors
    bg = paper().copy()
    draw = ImageDraw.Draw(bg, 'RGBA')
    draw.rectangle((46, 43, W - 47, H - 44), outline=(*bytes.fromhex(tape[1:]), 155), width=3)
    draw.line((1026, 135, 1026, 943), fill=(135, 106, 71, 81), width=2)
    # A hand-stamped plane and wavy cancellation lines.
    for r in (74, 64):
        draw.ellipse((1697 - r, 198 - r, 1697 + r, 198 + r), outline=red, width=3)
    icon(draw, 'plane', 1699, 195, 40, red, red)
    for y in (187, 204, 221):
        curve(draw, [(1425, y), (1504, y - 52), (1548, y + 49), (1638, y - 3)], red, 3)
    scale = min(820 / im.width, 812 / im.height)
    w, h = max(1, round(im.width * scale)), max(1, round(im.height * scale))
    mount(bg, im, (537 - w // 2, 539 - h // 2, w, h), -2, 20, True, tape)
    ann = annotation(caption, '', 'none', colors, index, 679, False)
    if len(caption) <= 5 and ann.height < 260:
        ann = ann.resize((round(ann.width * 1.36), round(ann.height * 1.36)), LANCZOS)
    ann.thumbnail((736, 489), LANCZOS)
    if dates:
        draw.text((1440, 873), dates, anchor='mm', font=font('date', 35),
                  fill=red, stroke_width=1, stroke_fill=red)
    icon(draw, 'heart', 1440, 945 if dates else 871, 26, ink, red)
    return bg, ann, 1440 - ann.width // 2, 540 - ann.height // 2


def _footer_height(caption, has_note):
    if not has_note:
        return 80
    if not caption:
        return 142
    return 238 if len(caption) < 20 and '\n' not in caption else 308


def _centered_print(im, tape, caption, has_note):
    """Keep the full photo in a white print and reserve room beneath for the note."""
    bg = paper().copy()
    room = _footer_height(caption, has_note)
    scale = min(1580 / im.width, (H - room - 89) / im.height)
    w, h = max(1, round(im.width * scale)), max(1, round(im.height * scale))
    y = (H - h - room + 76) // 2 if has_note else (H - h - 40) // 2
    # A deeper lower margin gives this print its instant-camera proportions.
    white = 40
    print_im = ImageOps.expand(im.resize((w, h), LANCZOS), (0, 0, 0, white), '#fffcf3')
    mount(bg, print_im, ((W - w) // 2, y, w, h + white), -.55, 17, True, tape)
    return bg, (W // 2, y + h + room // 2 + 19, 1300)


def single(im, style, index, tape, caption, has_note, focus=.46):
    aspect = im.width / im.height
    if style == 'center':
        return _centered_print(im, tape, caption, has_note)
    if style == 'full' or (style == 'auto' and aspect > 1.55):
        return ImageOps.fit(im, (W, H), LANCZOS, centering=(.5, focus)), None
    if style == 'auto' and aspect < 1 and not caption:
        washed = ImageOps.fit(im, (384, 216)).filter(ImageFilter.GaussianBlur(17)).resize((W, H))
        bg = Image.blend(washed, Image.new('RGB', (W, H), '#111519'), .53)
        w = max(1, round(1002 * aspect))
        mount(bg, im, ((W - w) // 2, 39, w, 1002), frame=7)
        return bg, None
    bg = paper().copy()
    left = style == 'left' or (style != 'right' and index % 5 in (1, 2, 4))
    max_w = (1075 if len(caption) > 34 else 1272) if has_note else 1620
    w = min(max(1, round(937 * aspect)), max_w)
    h = max(1, min(937, round(w / aspect)))
    if not has_note:
        x, pos = (W - w) // 2, None
        if style in ('left', 'right'):
            shift = min(205, x - 82)
            x += -shift if left else shift
            cx = (W + x + w) // 2 if left else x // 2
            pos = (cx, 529, 140)
    elif aspect < 1:
        inset = 190 + (705 - w) // 4
        x = inset if left else W - inset - w
        rem = W - w - inset
        pos = (W - rem // 2 - 32 if left else rem // 2 + 28, 525, min(806, rem - 148))
    else:
        x = 67 if left else W - 67 - w
        rem = W - w - 67
        pos = (W - rem // 2 - 5 if left else rem // 2 + 5, 533, rem - 100)
    tilt = (1.5 if left else -1.35) if aspect < 1 else (-.9, .86, -.78, 1.08)[index % 4]
    mount(bg, im, (x, (H - h) // 2 + 6, w, h), tilt, 14, True, tape)
    return bg, pos


def place_on_photo(bg, ann):
    # Prefer the quieter, darker corner and soften only the chosen edge.
    thumb = bg.convert('L').resize((192, 108))
    w, h = max(40, ann.width // 10), max(20, ann.height // 10)

    def cost(point):
        x, y = point
        stats = ImageStat.Stat(thumb.crop((x, y, x + w, y + h)))
        return stats.stddev[0] + stats.mean[0] * .28 + (6 if y < 10 else 0)

    x, y = min(((x, y) for x in (8, 184 - w) for y in (6, 102 - h)), key=cost)
    extent = ann.height + 230
    shade = Image.new('L', (1, H))
    shade.putdata([round(182 * max(0., 1 - a / extent) ** 1.36) for a in range(H)])
    if y != 6:
        shade = ImageOps.flip(shade)
    bg.paste('#0a111b', (0, 0, W, H), shade.resize((W, H)))
    return (80 if x == 8 else W - 80 - ann.width), (66 if y == 6 else H - 66 - ann.height)


def build_page(project, shot, photos, index):
    """Return 1080p RGB page, optional animated RGBA note, and integer offsets."""
    ids = shot['n'] if shot['t'] == 'g' else [shot['n']]
    items = [photos[str(n)] for n in ids]
    if shot['t'] == 'cover':
        return cover(photo(items[0]), project), None, 0, 0
    if shot['t'] == 'end':
        return _closing_page(photo(items[0]), project, shot, items[0], index)
    stamp, month = calendar(project, shot, items[0])
    colors = palette(month)
    caption = clean(shot.get('c'))
    has_note = bool(caption or stamp)
    style = shot.get('style') or 'auto'
    if shot['t'] == 'g':
        bg, pos = collage(shot['lay'], items, colors[2], has_note)
    else:
        im = photo(items[0])
        if style == 'auto':
            ratio = im.width / im.height
            if ratio > 2.08 or (1.05 <= ratio <= 1.55 and index % 5 == 0 and len(caption) <= 25):
                style = 'center'
            elif ratio > 1.55:
                style = 'full' if len(caption) <= 42 else 'paper'
        bg, pos = single(im, style, index, colors[2], caption, has_note, shot.get('focus', .46))
    if not has_note:
        if shot['t'] == 's' and style in ('left', 'right') and shot.get('icon') != 'none':
            icon(ImageDraw.Draw(bg), motif(shot, caption), pos[0], pos[1], 54, colors[0], colors[2])
        return bg, None, 0, 0
    symbol = motif(shot, caption)
    if style == 'center' and shot['t'] != 'g' and caption:
        if symbol != 'none':
            icon(ImageDraw.Draw(bg), symbol, W - 132, 139, 41, colors[0], colors[1])
        symbol = 'none'
    ann = annotation(caption, stamp, symbol, colors, index,
                     pos[2] if pos else 1535, pos is None)
    if pos:
        if style == 'center' and shot['t'] != 'g':
            ann.thumbnail((1350, _footer_height(caption, has_note) - 68), LANCZOS)
        x, y = pos[0] - ann.width // 2, pos[1] - ann.height // 2
    else:
        x, y = place_on_photo(bg, ann)
    return bg, ann, max(0, min(x, W - ann.width)), max(0, min(y, H - ann.height))
