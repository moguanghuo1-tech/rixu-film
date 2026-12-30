"""导出完成后的重复点击与重试。只使用临时作品和模拟成片。"""
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from app import main, studio as db


class InlineThread(Thread):
    start = Thread.run


class ExportStateTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(db, ROOT=base, LIBRARY=base / "作品", MOVIES=base / "成片"))
        self.enterContext(patch.multiple(main, jobs={}, Thread=InlineThread))
        db.MOVIES.mkdir()
        self.pid = db.new("散步")
        db.write(db.directory(self.pid) / "library.json", {"1": dict(n=1, known=False)})
        state = db.get(self.pid)
        state["shots"] = [dict(t="s", n=1)]
        self.revision = db.save(self.pid, state)["revision"]
        self.render = self.enterContext(patch.object(db, "render", side_effect=self.make_movie))

    def make_movie(self, pid, state, quality, progress, *, preview_path=None):
        path = db.MOVIES / f"散步_20260101_1200{self.render.call_count:02d}_{quality}.mp4"
        path.write_bytes(b"test movie")
        return path

    def export(self, quality="1080p"):
        return main.start_export(self.pid, dict(revision=self.revision, quality=quality))

    def test_repeat_click_reuses_finished_movie(self):
        movie = self.export()["file"]
        self.assertEqual(self.export()["file"], movie)
        self.render.assert_called_once()
        self.assertEqual(list(db.MOVIES.glob("*.mp4")), [db.MOVIES / movie])

    def test_each_quality_keeps_its_own_movie(self):
        hd = self.export()["file"]
        small = self.export("720p")["file"]
        self.assertNotEqual(hd, small)
        self.assertEqual(self.export()["file"], hd)
        self.assertEqual(self.export("720p")["file"], small)
        self.assertEqual(self.render.call_count, 2)

    def test_reopening_the_app_reuses_the_saved_movie(self):
        movie = self.export()["file"]
        main.jobs.clear()
        self.assertEqual(self.export()["file"], movie)
        self.render.assert_called_once()

    def test_legacy_auto_scored_movie_is_preserved_but_not_reused(self):
        # Simulate an old release whose existing movie had an automatic score.
        original = self.export()["file"]
        path = db.directory(self.pid) / "project.json"
        legacy = db.read(path)
        legacy["project"]["autoMusic"] = True
        db.write(path, legacy)
        self.revision = db.get(self.pid)["revision"]
        self.assertEqual(db.read(path), legacy)
        self.assertFalse(main.export_status(self.pid, self.revision))
        silent = self.export()["file"]
        self.assertNotEqual(silent, original)
        self.assertTrue((db.MOVIES / original).is_file())
        state = self.render.call_args.args[1]
        self.assertFalse(state["project"]["autoMusic"])
        self.assertIsNone(state["project"]["music"])
        main.jobs.clear()
        self.assertEqual(db.get(self.pid)["revision"], self.revision)
        self.assertEqual(self.export()["file"], silent)
        self.assertEqual(self.render.call_count, 2)

    def test_moving_the_movie_allows_a_fresh_export(self):
        original = db.MOVIES / self.export()["file"]
        moved = original.rename(db.ROOT / "移走的成片.mp4")
        self.assertTrue((db.MOVIES / self.export()["file"]).is_file())
        self.assertTrue(moved.is_file())
        self.assertEqual(self.render.call_count, 2)

    def test_editing_creates_a_new_movie_and_keeps_the_old_one(self):
        first = self.export()["file"]
        state = db.get(self.pid)
        state["shots"][0]["c"] = "有风的一天"
        self.revision = db.save(self.pid, state)["revision"]
        self.assertNotEqual(self.export()["file"], first)
        self.assertTrue((db.MOVIES / first).is_file())
        self.assertEqual(self.render.call_count, 2)

    def test_failed_export_can_be_retried(self):
        self.render.side_effect = PermissionError()
        with patch.object(main.traceback, "print_exc"):
            self.assertTrue(self.export()["error"])
        self.render.side_effect = self.make_movie
        self.assertTrue((db.MOVIES / self.export()["file"]).is_file())
        self.assertEqual(self.render.call_count, 2)
