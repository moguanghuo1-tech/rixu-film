"""手账的手绘装饰、相纸和胶带效果。"""
import math
import random

from PIL import Image, ImageDraw, ImageFilter, ImageOps


def curve(d, p, c, width=4):
    points = []
    for j in range(61):
        t = j / 60
        points.append(tuple((sum((a * (1 - t) ** (len(p) - k - 1) * t ** k * math.comb(len(p) - 1, k) for k, a in enumerate(v))) for v in zip(*p))))
    d.line(points, fill=c, width=width, joint='curve')


def stroke(d, p, c, width):
    d.line(p, fill=c, width=width, joint='curve')


def icon(d, typ, x, y, b, ink, accent):

    def pts(a):
        return [(round(x + b * j), round(y + b * k)) for j, k in a]

    def l(a, c=ink, w=4):
        stroke(d, pts(a), c, w)

    def bez(a, c=ink, w=4):
        curve(d, pts(a), c, w)

    def star(u, v, sc, col=accent):
        l([(u + i * sc, v + j * sc) for i, j in [(0, -1), (0.2, -0.22), (0.8, 0.04), (0.16, 0.19), (-0.05, 0.94), (-0.19, 0.11), (-0.84, -0.03), (-0.17, -0.24), (0, -1)]], col, 3)
    if typ == 'plane':
        l([(-0.96, -0.13), (0.89, -0.63), (0.35, 0.72), (-0.16, 0.18), (0.89, -0.63), (-0.38, 0.04), (-0.96, -0.13)])
        l([(-0.38, 0.04), (-0.29, 0.63), (-0.02, 0.35)])
        for k in range(3):
            l([(-0.6 - k * 0.31, 0.4 + k * 0.08), (-0.78 - k * 0.33, 0.5 + k * 0.08)], accent, 3)
        star(0.84, 0.35, 0.17)
    elif typ == 'snow':
        for a in range(6):
            t = a * math.pi / 3 + 0.1
            xy = lambda r, f=0: (r * math.cos(t) - f * math.sin(t), r * math.sin(t) + f * math.cos(t))
            l([(0, 0), xy(0.9)], accent)
            l([xy(0.8, 0.21), xy(0.55), xy(0.8, -0.21)], accent, 3)
        star(1, -0.72, 0.26, ink)
        star(-1, 0.56, 0.15, ink)
    elif typ == 'heart':
        bez([(0.03, 0.76), (-1.71, -0.35), (-0.61, -1.45), (-0.03, -0.32)], accent, 5)
        bez([(-0.03, -0.32), (0.45, -1.38), (1.51, -0.58), (0.03, 0.76)], accent, 5)
        l([(0.87, -0.51), (1.16, -0.7)], ink, 3)
        l([(0.96, -0.17), (1.25, -0.21)], ink, 3)
    elif typ == 'leaf':
        bez([(-0.61, 0.49), (-0.96, -0.56), (0.27, -0.65), (0.79, -0.82)], accent, 4)
        bez([(0.79, -0.82), (0.51, 0.17), (0.34, 0.7), (-0.61, 0.49)], accent, 4)
        bez([(-1, 0.88), (-0.29, 0.13), (0.36, -0.28)], ink, 3)
        l([(-0.26, -0.2), (-0.33, 0.23), (0.12, 0.2)], ink, 3)
    elif typ == 'ball':

        def ring(r, t=0.03):
            return [(r * math.sin(2 * math.pi * i / 5 + t), -r * math.cos(2 * math.pi * i / 5 + t)) for i in range(5)]
        d.ellipse(pts([(-0.83, -0.83), (0.83, 0.83)]), outline=ink, width=4)
        d.polygon(pts(ring(0.37)), fill=ink)
        for j, (a, z) in enumerate(zip(ring(0.37), ring(0.65))):
            l([a, z])
            l([ring(0.83, -0.25)[j], z, ring(0.83, 0.32)[j]], ink, 4)
        l([(-0.99, -0.25), (-1.55, -0.25)], accent)
        l([(-0.97, 0.08), (-1.26, 0.08)], accent)
    elif typ == 'sun':
        bez([(-0.55, 0.26), (-0.55, -0.6), (0.53, -0.6), (0.53, 0.26)], accent, 5)
        l([(-1, 0.25), (0.15, 0.28), (1, 0.23)], ink, 4)
        l([(-0.57, 0.52), (0.41, 0.51)], ink, 3)
        l([(-0.13, 0.72), (0.17, 0.69)], ink, 3)
        for a in range(7):
            t = math.pi * (a / 6)
            l([(r * math.cos(t), 0.22 - r * math.sin(t)) for r in [0.79, 1.02]], accent, 4)
    elif typ == 'food':
        bez([(-0.94, -0.04), (-0.72, 1.02), (0.72, 1.02), (0.94, -0.04)])
        l([(-0.94, -0.04), (-0.06, 0.0), (0.94, -0.04)])
        l([(-0.32, 0.85), (0.32, 0.85)])
        for k in [-0.48, 0, 0.46]:
            bez([(k, -0.26), (k - 0.32, -0.52), (k + 0.17, -0.68), (k, -0.94)], accent, 3)
    elif typ == 'flag':
        l([(-0.58, 0.87), (-0.55, -0.89)])
        bez([(-0.55, -0.81), (0.23, -1.07), (0.39, -0.44), (0.88, -0.76)], accent)
        l([(0.88, -0.76), (0.8, 0.11)], accent)
        bez([(0.8, 0.11), (0.25, 0.41), (0.22, -0.19), (-0.54, 0.05)], accent)
        l([(-0.91, 0.85), (-0.25, 0.85)])
    else:
        star(0.15, -0.12, 0.68)
        star(-0.68, 0.35, 0.29, ink)
        star(0.88, -0.69, 0.23, ink)


def mount(canvas, im, box, tilt=0, frame=13, tape=False, shade='#c7aa75', align=(0.5, 0.5)):
    x, y, w, h = map(int, box)
    fg = ImageOps.fit(im, (w, h), method=Image.Resampling.LANCZOS, centering=align)
    fg = ImageOps.expand(fg, frame, '#fffcf3')
    fg = fg.convert('RGBA')
    if tilt:
        fg = fg.rotate(tilt, resample=Image.Resampling.BICUBIC, expand=True)
    x = int(x + w / 2 - fg.width / 2)
    y = int(y + h / 2 - fg.height / 2)
    a = ImageOps.expand(fg.getchannel('A'), 32, 0).filter(ImageFilter.GaussianBlur(12)).point(lambda x: int(x * 0.29))
    canvas.paste('#372612', (x - 28, y - 21, x - 28 + a.width, y - 21 + a.height), a)
    canvas.paste(fg, (x, y), fg)
    if tape:
        r = random.Random(x + y * 10)
        w2 = 175 if w > 600 else 116
        t = Image.new('RGBA', (w2, 53), (0, 0, 0, 0))
        p = ImageDraw.Draw(t)
        p.polygon([(r.randint(0, 7), y) for y in range(0, 52, 3)] + [(w2 - r.randint(0, 7), y) for y in range(51, -1, -3)], shade + 'c8')
        for z in range(-60, w2, 15):
            p.line((z, 0, z + 35, 53), fill=(255, 255, 252, 55), width=4)
        t = t.rotate(tilt + r.uniform(-7, 5), resample=Image.Resampling.BICUBIC, expand=True)
        canvas.paste(t, (x + fg.width // 2 - t.width // 2, y + int(abs(math.sin(tilt * 0.01745)) * w * 0.5) - t.height // 2 + 7), t)
