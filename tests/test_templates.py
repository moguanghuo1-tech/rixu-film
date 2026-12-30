"""模板、片尾和试映的回归测试。使用临时目录，不运行视频编码器。"""
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from PIL import Image
from app import art, editorial, encoder, film, main, soundtrack, studio as db


class InlineThread(Thread):
    """同步执行后台任务，便于直接检查试映和导出结果。"""
    start = Thread.run


def frames(rows):
    return sum(row["duration"] - row["transition"] for row in rows)


class TemplateTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(db, LIBRARY=base / "作品", MOVIES=base / "成片"))
        self.pid = db.new("散步")
        root = db.directory(self.pid)
        # 第二张模拟旧照片库，只有缩略图能提供横竖信息。
        db.write(root / "library.json", {
            "1": dict(n=1, width=16, height=9, known=False),
            "2": dict(n=2, known=False),
        })
        Image.new("RGB", (9, 16)).save(root / "thumb" / "2.jpg")
        self.state = db.get(self.pid)
        self.state["shots"] = [dict(t="s", n=1) for _ in range(11)]
        self.state["shots"][2] = dict(t="g", lay="row", n=[1, 2])
        self.state["shots"][4]["n"] = 2
        self.state["shots"][8]["c"] = "今天有风"

    def test_legacy_project_and_switching_templates_preserve_shots(self):
        state = self.state
        self.assertEqual(state["project"]["theme"], "journal")
        for field in ("theme", "showEnd", "ending"):
            del state["project"][field]
        for theme, renderer in [(None, art), ("film", film), ("editorial", editorial), ("journal", art)]:
            with self.subTest(theme=theme), patch.object(renderer, "build_page") as build:
                if theme:
                    state["project"]["theme"] = theme
                db.save(self.pid, state)
                state = db.get(self.pid)
                self.assertEqual(state["shots"], self.state["shots"])
                self.assertEqual(db.timeline(state)[-1]["index"], 11)
                db.artwork(self.pid, state["project"], state["shots"][2], 3, state["photos"])
                build.assert_called_once()
                self.assertEqual(build.call_args.args[-1], 3)

    def test_invalid_template_or_ending_cannot_overwrite_saved_work(self):
        saved = db.get(self.pid)
        for change in (dict(theme="unknown"), dict(showEnd=1), dict(ending="长" * 41)):
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    db.save(self.pid, dict(self.state, project={**self.state["project"], **change}))
                self.assertEqual(db.get(self.pid), saved)

    def test_end_uses_last_photo_of_collage_and_is_optional(self):
        project = self.state["project"]
        project.update(showCover=False, showEnd=True, ending="  下次见  ")
        self.assertEqual(db.timeline(dict(self.state, shots=[])), [])
        self.state["shots"] = self.state["shots"][:3]
        end = db.timeline(self.state)[-1]
        self.assertEqual((end["index"], end["duration"], end["transition"]), (4, 90, 18))
        self.assertEqual((end["shot"]["t"], end["shot"]["n"], end["shot"]["c"]), ("end", 2, "下次见"))
        project["ending"] = " "
        self.assertEqual(db.timeline(self.state)[-1]["shot"]["c"], "")
        project["showEnd"] = False
        self.assertEqual(db.highlights(self.pid, self.state), db.timeline(self.state))
        self.assertEqual(len(db.timeline(self.state)), 3)

    def test_highlights_keep_original_indices_and_representative_pages(self):
        self.state["project"]["showEnd"] = True
        full = db.timeline(self.state)
        sample = db.highlights(self.pid, self.state)
        indices = [row["index"] for row in sample]
        self.assertEqual(len(indices), 8)
        self.assertEqual(indices, sorted(set(indices)))
        # 封面、首张横图、拼图、旧竖图、带字页、末张照片、片尾。
        self.assertTrue({0, 1, 3, 5, 9, 11, 12}.issubset(indices))
        self.assertEqual(frames(sample), 450)
        self.assertGreater(frames(full), 450)
        self.assertEqual(db.timeline(self.state), full)

    def test_preview_cache_is_scoped_to_revision_and_theme_not_export(self):
        preview = tempfile.TemporaryDirectory()
        self.addCleanup(preview.cleanup)
        self.enterContext(patch.multiple(main, jobs={}, previews={}, preview_dir=preview, Thread=InlineThread))
        self.enterContext(patch.object(db, "artwork", return_value=(Image.new("RGB", (4, 4)), None, 0, 0)))
        calls = []

        def encode(rows, path, *, quality, **kwargs):
            self.assertIsNone(kwargs["music"])
            self.assertEqual(kwargs["credit"], "")
            calls.append((rows[0]["theme"], quality, frames(rows)))
            path.write_bytes(b"test")

        self.enterContext(patch.object(encoder, "encode", side_effect=encode))
        saved = db.save(self.pid, self.state)
        for theme in ("film", "film", "editorial"):
            job = main.start_export(self.pid, dict(saved, theme=theme), preview=True)
            self.assertIn("file", job)
        self.assertEqual(calls, [("film", "720p", 450), ("editorial", "720p", 450)])
        self.assertEqual(db.get(self.pid)["project"]["theme"], "journal")
        movie = main.start_export(self.pid, saved)
        self.assertEqual(calls[-1], ("journal", "1080p", frames(db.timeline(self.state))))
        self.assertTrue((db.MOVIES / movie["file"]).is_file())
        updated = db.save(self.pid, db.get(self.pid))
        main.start_export(self.pid, dict(updated, theme="film"), preview=True)
        self.assertEqual(len(calls), 4)
        self.assertEqual(main.jobs[self.pid], movie)
        video = db.MOVIES / movie["file"]
        self.assertEqual(set(db.MOVIES.iterdir()), {video})

    def test_handpicked_music_has_audio_and_credit_on_export(self):
        song = soundtrack.bundled()[0]
        self.state["project"]["music"] = song
        self.enterContext(patch.object(db, "artwork", return_value=(Image.new("RGB", (4, 4)), None, 0, 0)))
        def encode(rows, path, **kwargs):
            self.assertEqual(kwargs["music"], soundtrack.SONGS / song["key"])
            self.assertEqual(kwargs["credit"], soundtrack.credit(song))
            path.write_bytes(b"test")
        self.enterContext(patch.object(encoder, "encode", side_effect=encode))
        video = db.render(self.pid, self.state, "1080p", lambda *args: None)
        credits = video.with_suffix(".配乐署名.txt")
        self.assertEqual(set(db.MOVIES.iterdir()), {video, credits})
        self.assertIn("Josh Woodward", credits.read_text("utf-8-sig"))
