"""Cover, closing note, and running dates are independent in all three templates."""
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

from app import art, editorial, film


class CoverTests(unittest.TestCase):
    def render(self, engine, kind, *, portrait=False, caption='', **fields):
        photo = Image.new('RGB', (90, 160) if portrait else (160, 90), '#1010ff')
        project = dict(start='2026-02-14', end='2026-02-19', **fields)
        shot = dict(t=kind, n=1, c=caption)
        photos = {'1': dict(known=True, date='2026.02.18')}
        words = []
        original = ImageDraw.ImageDraw.text

        def capture(draw, xy, value, *args, **kwargs):
            words.append(value)
            return original(draw, xy, value, *args, **kwargs)

        with patch.object(engine if engine is not editorial else art, 'photo', return_value=photo), \
                patch.object(ImageDraw.ImageDraw, 'text', capture):
            page, note, x, y = engine.build_page(project, shot, photos, 1)
        if note is not None:
            self.assertTrue(0 <= x <= page.width - note.width)
            self.assertTrue(0 <= y <= page.height - note.height)
        return page, ''.join(words)

    def test_empty_cover_and_end_are_centered_with_no_generated_text(self):
        for engine in (art, film, editorial):
            for kind in ('cover', 'end'):
                for portrait in (False, True):
                    with self.subTest(engine=engine.__name__, kind=kind, portrait=portrait):
                        page, words = self.render(engine, kind, portrait=portrait, caption=' ',
                                                  title='Not a sign-off' if kind == 'end' else '  ')
                        self.assertEqual(words, '')
                        # A centre column of blue all the way up and down the frame
                        # checks that title space was released on both orientations.
                        for y in (180, 540, 900):
                            r, g, b = page.getpixel((960, y))
                            self.assertGreater(b - max(r, g), 90)
                        if not portrait:
                            for x in (320, 1600):
                                r, g, b = page.getpixel((x, 540))
                                self.assertGreater(b - max(r, g), 90)

    def test_only_requested_words_are_printed(self):
        for engine in (art, film, editorial):
            with self.subTest(engine=engine.__name__):
                for portrait in (False, True):
                    _, words = self.render(engine, 'cover', subtitle='Beach', portrait=portrait)
                    self.assertEqual(words, 'Beach')
                _, words = self.render(engine, 'cover', title='Summer')
                self.assertEqual(words, 'Summer')
                _, words = self.render(engine, 'end', title='Summer', caption='Again')
                self.assertEqual(words, 'Again')

    def test_date_opt_in_is_separate_from_body_stamps(self):
        for engine in (art, film, editorial):
            with self.subTest(engine=engine.__name__):
                for kind in ('cover', 'end'):
                    _, words = self.render(engine, kind, showDates=True)
                    self.assertIn('2026.02.14', words)
                    self.assertIn('2026.02.19', words)
                _, words = self.render(engine, 's', showDates=False)
                self.assertIn('02.18', words)
