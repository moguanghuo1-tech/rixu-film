"""Exercise the film renderer with in-memory test exposures."""

from io import BytesIO
import unittest

from PIL import Image, ImageChops

from app import film


class FilmTests(unittest.TestCase):
    def setUp(self):
        self.photos = {}
        for i, size in enumerate([(90, 160), (128, 96), (160, 90), (100, 100)], 1):
            target = Image.new('RGB', size, 'red')
            target.paste('blue', (0, size[1] // 2, *size))
            stream = BytesIO()
            target.save(stream, 'PNG')
            self.photos[str(i)] = dict(path=stream, date='2026.01.02', known=True)

    def render(self, shot, project=None):
        bg, layer, x, y = film.build_page(project or {}, shot, self.photos, 106)
        self.assertEqual((bg.mode, bg.size), ('RGB', (1920, 1080)))
        if layer is not None:
            self.assertEqual(layer.mode, 'RGBA')
            self.assertTrue(0 <= x <= bg.width - layer.width)
            self.assertTrue(0 <= y <= bg.height - layer.height)
        return bg, layer

    def test_position_and_focus(self):
        for style, x in [('left', 450), ('center', 960), ('right', 1470)]:
            frame, _ = self.render(dict(t='s', n=1, style=style))
            self.assertGreater(frame.getpixel((x, 300))[0], 160)
        for focus, channel in [(0, 0), (1, 2)]:
            frame, _ = self.render(dict(t='s', n=1, style='full', focus=focus))
            self.assertGreater(frame.getpixel((960, 540))[channel], 160)

    def test_repeatable_date_and_grain(self):
        shot = dict(t='s', n=2, style='paper')
        first, _ = self.render(shot)
        self.photos['2']['known'] = False
        unknown, _ = self.render(shot)
        override, _ = self.render(dict(shot, d2='2026-01-02'))
        self.assertIsNone(ImageChops.difference(first, override).getbbox())
        # Without a known date only the strip above the perforations should change.
        bounds = ImageChops.difference(first, unknown).getbbox()
        self.assertIsNotNone(bounds)
        self.assertLess(bounds[3], 75)

    def test_long_text_and_captions(self):
        text = '一封没有寄出的信。📷☀️🇨🇳\n' * 14
        project = dict(title=text, subtitle=text, start='2026.01.01', end='2026.01.29')
        for kind, n in [('cover', 3), ('cover', 1), ('end', 2)]:
            self.render(dict(t=kind, n=n, c=''), project)
        for style in ('left', 'right', 'auto', 'center', 'paper', 'full'):
            _, words = self.render(dict(t='s', n=3, style=style, c=text), project)
            self.assertIsNotNone(words)
        for lay, n in [('row', [1, 2]), ('col', [3, 2, 4]), ('hero', [1, 2, 3]),
                       ('grid', [1, 2, 3, 4])]:
            _, words = self.render(dict(t='g', n=n, lay=lay, c=text), project)
            self.assertIsNotNone(words)
