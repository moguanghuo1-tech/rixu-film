"""Shared library tests. Every input, project and archive is disposable."""
import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from app import gallery, studio as db


class GalleryTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(db,'LIBRARY',self.base / '作品'))
        self.pid = db.new('图库测试')
        self.other = db.new('第二部作品')

    def legacy(self, pid, n=1, color='red'):
        root = db.directory(pid)
        raw = io.BytesIO()
        with Image.new('RGB',(73,50),color) as img:
            img.save(raw, 'PNG')
            img.save(root / 'media' / f'{n}.jpg')
        data = raw.getvalue()
        row = dict(n=n, hash=hashlib.sha256(data).hexdigest(), md='11.25',
                   date='2024.11.25', stamp='2024-11-25T12:13:14', known=True, source='exif')
        entries = db.read(root / 'library.json')
        entries[str(n)] = row
        db.write(root / 'library.json', entries)
        return row,data

    def test_migrate_old_copies_once_and_keep_projects_unchanged(self):
        row,raw = self.legacy(self.pid)
        self.legacy(self.other,5)
        saved = db.get(self.pid)
        self.assertEqual(gallery.migrate(),{'added':1,'skipped':0})
        self.assertEqual(gallery.migrate(),{'added':0,'skipped':0})
        item, = gallery.list_photos()
        self.assertEqual((item['kind'],item['original'],item['width'],item['height']),('legacy',False,73,50))
        self.assertTrue(gallery.thumb(item['hash']).is_file())
        # Re-importing an old original upgrades the copy without adding a new entry.
        gallery.store(self.pid, row, raw, 'old.png')
        gallery.store(self.other, {**row,'n':5}, raw, 'renamed.png')
        self.assertEqual(db.get(self.pid),saved)
        self.assertEqual(len(gallery.list_photos()),1)
        self.assertTrue(gallery.list_photos()[0]['original'])
        file, = list((gallery.folder()/'2024'/'11').glob('*.png'))
        self.assertEqual(file.read_bytes(),raw)

    def test_attach_reuses_hash_keeps_unindexed_files_and_survives_project_loss(self):
        row,raw = self.legacy(self.pid)
        gallery.store(self.pid, row, raw, 'photo.png')
        # Simulate a project no longer present, leaving the independent library.
        db.directory(self.pid).rename(self.base / 'archived')
        existing = db.directory(self.other) / 'media' / '1.jpg'
        existing.write_bytes(b'existing')
        result = gallery.attach(self.other, row['hash'])
        self.assertFalse(result['duplicate'])
        self.assertEqual(result['photo']['n'],2)
        self.assertTrue(gallery.attach(self.other,row['hash'])['duplicate'])
        self.assertEqual(existing.read_bytes(),b'existing')
        self.assertEqual(db.get(self.other)['shots'],[])
        self.assertEqual(len(db.get(self.other)['photos']),1)
        for sub in ('media','thumb'):
            with Image.open(db.directory(self.other) / sub / '2.jpg') as img:
                img.verify()

    def test_fast_copy_label_and_order(self):
        row,raw = self.legacy(self.pid)
        gallery.store(self.pid,row,raw,'old.png')
        other,raw2 = self.legacy(self.pid,2,'blue')
        with patch.object(gallery.time, 'time', return_value=9_000_000_000):
            gallery.store(self.pid,other,raw2,'photo.heic',quality='fast')
        recent,earlier = gallery.list_photos()
        self.assertEqual((recent['kind'],recent['original']),('fast',False))
        self.assertEqual(earlier['hash'],row['hash'])
        compressed, = list((gallery.folder()/'2024'/'11').glob('*快速*.png'))
        self.assertEqual(compressed.read_bytes(),raw2)

    def test_relocate_validates_and_keeps_source(self):
        row,raw = self.legacy(self.pid)
        gallery.store(self.pid, row, raw, 'photo.png')
        old = gallery.folder()
        target = self.base/'new'
        target.mkdir()
        for illegal in (old,db.LIBRARY,db.directory(self.pid)):
            with self.assertRaises(ValueError):
                gallery.relocate(illegal)
        with patch.object(gallery, '_hash_file', side_effect=['a','b']):
            with self.assertRaises(ValueError):
                gallery.relocate(target)
        self.assertEqual(gallery.folder(),old)
        self.assertFalse((target/'照片库').exists())
        new = gallery.relocate(str(target))
        self.assertEqual(gallery.folder(),new)
        self.assertEqual(new, (target/'照片库').resolve())
        self.assertTrue(old.is_dir())
        self.assertEqual(len(gallery.list_photos()),1)
        self.assertTrue(gallery.thumb(row['hash']).is_relative_to(new))
        self.assertFalse(gallery.attach(self.other, row['hash'])['duplicate'])
        with self.assertRaises(ValueError):
            gallery.relocate(self.base)
        self.assertEqual(gallery.folder(),new)

    def test_migration_ignores_missing_legacy_files_and_malformed_hashes(self):
        self.legacy(self.pid)
        self.legacy(self.other,2,'blue')
        (db.directory(self.pid)/'media'/'1.jpg').unlink()
        self.assertEqual(gallery.migrate(),dict(added=1,skipped=1))
        for invalid in [None,'../photo','image','0'*65]:
            with self.assertRaises(ValueError):
                gallery.thumb(invalid)
            with self.assertRaises(ValueError):
                gallery.attach(self.pid,invalid)

    def test_interrupted_copy_does_not_leave_partial_files(self):
        row,raw = self.legacy(self.pid)
        def failed_copy(src,dest):
            dest.write(src.read(4))
            raise OSError(28, 'disk full')
        with patch.object(gallery.shutil,'copyfileobj',side_effect=failed_copy):
            with self.assertRaises(OSError):
                gallery.store(self.pid,row,raw,'x.png')
        self.assertFalse(list(gallery.folder().rglob('*.jpg')))
        self.assertFalse(gallery.list_photos())
        gallery.store(self.pid,row,raw,'x.png')
        self.assertTrue(gallery.list_photos()[0]['original'])

    def test_import_archive_bytes_and_upgrade_legacy_duplicate(self):
        row,raw = self.legacy(self.pid)
        gallery.migrate()
        result = db.import_photo(self.pid,'original.png', raw, 0)
        self.assertTrue(result['duplicate'])
        self.assertTrue(gallery.list_photos()[0]['original'])
        self.assertEqual(result['photo'],row)
