"""Magazine renderer tests, using only small in-memory colour charts."""
from io import BytesIO
import unittest

from PIL import Image

from app import editorial


def chart(size):
    image = Image.new("RGB", size, "#ff0000")
    image.paste("#0000ff", (0, size[1] // 2, *size))
    stream = BytesIO()
    image.save(stream, "PNG")
    return {"path": stream}


class EditorialTests(unittest.TestCase):
    def setUp(self):
        self.photos = {str(i): chart(size) for i, size in
                       enumerate([(100, 180), (160, 90), (120, 120), (240, 100)], 1)}

    def page(self, shot, project=None, number=107):
        bg, layer, x, y = editorial.build_page(project or {}, shot, self.photos, number)
        self.assertEqual((bg.mode, bg.size), ("RGB", (1920, 1080)))
        if layer is not None:
            self.assertEqual(layer.mode, "RGBA")
            self.assertTrue(0 <= x <= bg.width - layer.width)
            self.assertTrue(0 <= y <= bg.height - layer.height)
        return bg, layer

    def test_cover_and_empty_signoff(self):
        project = {"title": "海边，散步。🌊" * 16, "subtitle": "A walk\n" * 30,
                   "start": "2026-03-01", "end": "2026-04-02"}
        self.page({"t": "cover", "n": 1}, project)
        self.page({"t": "end", "n": 2, "c": ""}, project)
        self.page({"t": "end", "n": 3})

    def test_photo_positions_and_focus(self):
        for style, x in [("left", 300), ("center", 960), ("right", 1620)]:
            frame, _ = self.page({"t": "s", "n": 1, "style": style})
            self.assertEqual(frame.getpixel((x, 285)), (255, 0, 0))
        for focus, color in [(0, (255, 0, 0)), (1, (0, 0, 255))]:
            frame, _ = self.page({"t": "s", "n": 1, "style": "full", "focus": focus})
            self.assertEqual(frame.getpixel((960, 285)), color)

    def test_long_captions_fit(self):
        text = ("夏天的海边 🌊 🇨🇳\n" * 23)[:240]
        for style in ("auto", "paper", "full", "left", "right", "center"):
            with self.subTest(style=style):
                _, layer = self.page({"t": "s", "n": 2, "style": style, "c": text})
                self.assertIsNotNone(layer)
        for layout, count in [("row", 2), ("col", 2), ("hero", 3), ("grid", 4)]:
            with self.subTest(layout=layout):
                _, layer = self.page({"t": "g", "n": list(range(1, count + 1)),
                                      "lay": layout, "c": text})
                self.assertIsNotNone(layer)
