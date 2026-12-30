"""在项目根目录运行 python -m unittest discover -s tests -v。"""

import io
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from app import studio as db


def photo(color="red", taken=None):
    """在内存中构造小照片，不依赖本地照片库。"""
    exif = db.Image.Exif()
    if taken:
        exif[34665] = {36867: taken}
        exif[306] = "2023:01:02 01:02:03"
    stream = io.BytesIO()
    with db.Image.new("RGB", (8, 6), color) as image:
        image.save(stream, "JPEG", exif=exif)
    return stream.getvalue()


class StudioTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        paths = patch.multiple(db, LIBRARY=base / "作品", MOVIES=base / "成片")
        paths.start()
        self.addCleanup(paths.stop)
        self.pid = db.new("测试手账")

    def test_new_name_is_private_and_can_change_independently(self):
        first, second = db.new(""), db.new("")
        state = db.get(first)
        self.assertNotEqual(state["project"]["title"], db.get(second)["project"]["title"])
        self.assertFalse(state["project"]["autoMusic"])
        self.assertIsNone(state["project"]["music"])
        self.assertFalse(state["project"]["showDates"])
        self.assertEqual(db.metadata(state)["title"], "")
        state["project"].update(coverTitle="八月", title="素材整理")
        db.save(first, state)
        self.assertEqual(db.metadata(db.get(first))["title"], "八月")
        self.assertEqual(db.get(first)["project"]["title"], "素材整理")

    def test_legacy_title_and_music_load_without_rewriting_file(self):
        from app import soundtrack
        root = db.directory(self.pid)
        file = root / "project.json"
        content = db.read(file)
        for key in ("coverTitle", "showDates", "autoMusic"):
            del content["project"][key]
        key = "a"*32+".mp3"
        (root/"audio"/key).write_bytes(b"legacy")
        content["project"]["music"] = dict(key=key, name="配乐")
        for name, expected in (("我的手账", ""), ("新手账", ""), ("八月的风", "八月的风")):
            content["project"]["title"] = name
            db.write(file, content)
            state = db.get(self.pid)
            self.assertEqual(db.metadata(state)["title"], expected)
            self.assertFalse(state["project"]["autoMusic"])
            song = soundtrack.selected(state["project"], 18)
            self.assertEqual(soundtrack.path(root, song["key"]), root/"audio"/key)
            self.assertEqual(content, db.read(file))

    def test_restore_legacy_auto_setting_cannot_reactivate_music(self):
        from app import soundtrack
        state = db.get(self.pid)
        state["project"].update(autoMusic=True)
        saved = db.save(self.pid, state)
        loaded = db.get(self.pid)
        self.assertEqual(loaded["revision"], saved["revision"])
        self.assertFalse(loaded["project"]["autoMusic"])
        self.assertIsNone(soundtrack.selected(loaded["project"], 15))
        song = soundtrack.bundled()[-1]
        loaded["project"].update(music=song)
        db.save(self.pid, loaded)
        self.assertEqual(soundtrack.selected(db.get(self.pid)["project"], 15), song)

    def test_same_title_and_number_are_independent(self):
        other = db.new("测试手账")
        self.assertNotEqual(self.pid, other)
        for pid, color in [(self.pid, "red"), (other, "blue")]:
            row = db.import_photo(pid, "同名.jpg", photo(color), 0)
            self.assertEqual(row["photo"]["n"], 1)
            self.assertFalse(row["duplicate"])
        state = db.get(self.pid)
        state["shots"] = [dict(t="s", n=1, c="第一天")]
        db.save(self.pid, state)
        self.assertEqual(db.get(other)["shots"], [])
        self.assertNotEqual(state["photos"]["1"]["hash"], db.get(other)["photos"]["1"]["hash"])
        self.assertEqual({p["id"]: p["count"] for p in db.projects()}, {self.pid: 1, other: 0})

    def test_missing_saved_track_does_not_block_edits_or_allow_wrong_export(self):
        root = db.directory(self.pid)
        content = db.read(root / "project.json")
        content["project"].update(autoMusic=False, music=dict(key="b"*32+".mp3", name="配乐"))
        db.write(root / "project.json", content)
        state = db.get(self.pid)
        state["project"]["coverTitle"] = "海边"
        db.save(self.pid, state)
        self.assertEqual(db.get(self.pid)["project"]["coverTitle"], "海边")
        with self.assertRaisesRegex(ValueError, "找不到配乐"):
            db.validate(state["project"], [], {}, root)

    def test_duplicate_and_damaged_files_do_not_renumber_photos(self):
        raw = photo()
        db.import_photo(self.pid, "甲.jpg", raw, 0)
        before = db.get(self.pid)
        again = db.import_photo(self.pid, "改名.jpg", raw, 0)
        self.assertTrue(again["duplicate"])
        self.assertEqual(again["photo"], before["photos"]["1"])
        with self.assertRaises(ValueError):
            db.import_photo(self.pid, "损坏.jpg", raw[:30], 0)
        self.assertEqual(db.get(self.pid), before)
        second = db.import_photo(self.pid, "乙.jpg", photo("blue"), 0)
        self.assertEqual(second["photo"]["n"], 2)

    def test_wrong_project_id_cannot_overwrite_matching_revision(self):
        other = db.new("测试手账")
        db.import_photo(self.pid, "甲.jpg", photo(), 0)
        db.import_photo(other, "乙.jpg", photo("blue"), 0)
        saved, incoming = db.get(self.pid), db.get(other)
        self.assertEqual(saved["revision"], incoming["revision"])
        incoming["shots"] = [dict(t="s", n=1, c="另一本手账")]
        with self.assertRaises(ValueError):
            db.save(self.pid, incoming)
        self.assertEqual(db.get(self.pid), saved)

    def test_capture_prefers_original_exif_over_filename_and_mtime(self):
        raw = photo(taken="2024:02:29 16:17:18")
        row = db.import_photo(self.pid, "IMG_20250701.jpg", raw, 0)["photo"]
        self.assertEqual((row["source"], row["stamp"]), ("exif", "2024-02-29T16:17:18"))
        self.assertTrue(row["known"])

    def test_filename_date_and_unconfirmed_fallback(self):
        modified = int(datetime(2025, 8, 1, 12).timestamp() * 1000)
        row = db.import_photo(self.pid, "IMG_2023-03-06.jpg", photo(), modified)["photo"]
        self.assertEqual((row["source"], row["date"]), ("filename", "2023.03.06"))
        bad = db.import_photo(self.pid, "IMG_20230229.jpg", photo("blue"), modified)["photo"]
        self.assertEqual((bad["source"], bad["date"]), ("unknown", "2025.08.01"))
        self.assertFalse(bad["known"])
        state = db.get(self.pid)
        state["shots"] = [dict(t="s", n=1), dict(t="s", n=2)]
        self.assertEqual(db.metadata(state)["start"], "2023-03-06")
        state["shots"][1]["d2"] = "2023-02-28"
        self.assertEqual(db.metadata(state)["start"], "2023-02-28")
        self.assertEqual(db.metadata(state)["end"], "2023-03-06")

    def test_stale_revision_cannot_overwrite_empty_board(self):
        db.import_photo(self.pid, "甲.jpg", photo(), 0)
        state = db.get(self.pid)
        state["shots"] = [dict(t="s", n=1, c="初稿")]
        db.save(self.pid, state)
        stale = db.get(self.pid)
        # 编辑器保存时允许作品编号仅出现在请求地址中。
        db.save(self.pid, dict(revision=stale["revision"], project=stale["project"], shots=[]))
        stale["project"]["title"] = "过期存档"
        with self.assertRaises(ValueError):
            db.save(self.pid, stale)
        current = db.get(self.pid)
        self.assertEqual(current["revision"], stale["revision"] + 1)
        self.assertEqual(current["project"]["title"], "测试手账")
        self.assertEqual(current["shots"], [])

    def test_invalid_backup_keeps_saved_collage_and_original_pages(self):
        db.import_photo(self.pid, "甲.jpg", photo(), 0)
        db.import_photo(self.pid, "乙.jpg", photo("blue"), 0)
        parts = [dict(t="s", n=1, d=1.4, c="第一天", d2="2023-03-06"), dict(t="s", n=2)]
        group = dict(t="g", lay="row", n=[1, 2], d=3.2, parts=parts)
        state = db.get(self.pid)
        state["shots"] = [group]
        db.save(self.pid, state)
        saved = db.get(self.pid)
        self.assertEqual(saved["shots"], [group])
        for invalid in [
            None, {}, [dict(t="s", n=3)], [dict(t="s", n=True)],
            [dict(group, lay="hero")], [dict(group, parts=parts[::-1])],
            [dict(group, parts=[group, parts[1]])], [dict(group, d=9.1)],
            [dict(group, tr=31)], [dict(group, c=123)], [dict(group, d2="2023-02-29")],
            [dict(group, d2=[])], [dict(group, d2=0)],
        ]:
            with self.subTest(shots=invalid):
                with self.assertRaises(ValueError):
                    db.save(self.pid, dict(saved, shots=invalid))
                self.assertEqual(db.get(self.pid), saved)

    def test_invalid_project_settings_preserve_current_revision(self):
        saved = db.get(self.pid)
        for change in [
            dict(start="2023-11-02", end="2023-11-01"), dict(cover=1),
            dict(music={"key": "a" * 32 + ".mp3", "name": "缺失配乐"}),
            dict(transition=1.1), dict(title="长" * 51),
            dict(showCover="false"), dict(showCover=1), dict(start=[]), dict(end=0),
        ]:
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    db.save(self.pid, dict(saved, project={**saved["project"], **change}))
                self.assertEqual(db.get(self.pid), saved)

    def test_cover_and_overlap_are_counted_once(self):
        state = db.get(self.pid)
        self.assertEqual(db.timeline(state), [])
        state["project"].update(showCover=True, cover=2, coverSeconds=4.6, transition=0.6)
        state["shots"] = [dict(t="s", n=1), dict(t="s", n=2, d=3)]
        seq = db.timeline(state)
        self.assertEqual(seq[0]["shot"]["n"], 2)
        self.assertEqual([x["index"] for x in seq], [0, 1, 2])
        self.assertEqual([x["duration"] for x in seq], [138, 78, 90])
        self.assertEqual([x["transition"] for x in seq], [0, 18, 18])
        self.assertEqual(sum(x["duration"] - x["transition"] for x in seq), 9 * db.FPS)

    def test_short_page_limits_both_overlaps_and_zero_disables_transition(self):
        state = db.get(self.pid)
        state["project"].update(showCover=False, transition=1)
        state["shots"] = [
            dict(t="s", n=1, d=2.25), dict(t="s", n=2, d=0.8),
            dict(t="s", n=3, d=2), dict(t="s", n=4, d=2, tr=0),
            dict(t="s", n=5, d=2, tr=7),
        ]
        seq = db.timeline(state)
        self.assertEqual([x["duration"] for x in seq], [68, 24, 60, 60, 60])
        self.assertEqual([x["transition"] for x in seq], [0, 12, 12, 0, 7])


if __name__ == "__main__":
    unittest.main()
