"""One local photo collection. Projects keep their existing, numbered JPEGs."""
from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import tempfile
import time

from PIL import Image

if __package__:
    from . import studio as db
else:
    import studio as db


def _config():
    return db.LIBRARY.parent / '照片库位置.json'


def folder():
    with db.LOCK:
        config = _config()
        if config.is_file():
            path = Path(db.read(config)['folder'])
            db.check(path.is_absolute() and path.name == '照片库' and path.is_dir(),
                     '照片库暂时不可用，请确认保存照片的磁盘已连接。')
            return path
        path = config.parent / '照片库'
        path.mkdir(exist_ok=True, parents=True)
        return path


def _digest(value):
    db.check(isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value), '照片标识无效')
    return value


def _hash_file(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


@contextmanager
def _index(root):
    base = root / '资料'
    base.mkdir(exist_ok=True)
    with closing(sqlite3.connect(base / '照片索引.db')) as conn, conn:
        conn.execute('CREATE TABLE IF NOT EXISTS photos (digest TEXT PRIMARY KEY, info TEXT NOT NULL)')
        yield conn


def _lookup(conn, digest):
    row = conn.execute('SELECT info FROM photos WHERE digest = ?', (_digest(digest),)).fetchone()
    return json.loads(row[0]) if row else None


def _record(conn, item):
    conn.execute('INSERT OR REPLACE INTO photos VALUES (?, ?)',
                 (item['hash'], json.dumps(item, ensure_ascii=False)))


def _image_path(root, item, *, media=False):
    day, digest = item['day'], _digest(item['hash'])
    db.check(re.fullmatch(r'\d{4}-\d\d-\d\d', day), '照片日期无效')
    if media:
        root, suffix, mark = root / '制作副本', 'jpg', ''
    else:
        suffix = item['ext']
        db.check(re.fullmatch('[a-z0-9]{2,6}', suffix), '照片类型无效')
        mark = '_快速' if item['kind']=='fast' else ''
    return root / day[:4] / day[5:7] / f'{day}{mark}_{digest[:20]}.{suffix}'


def _thumb(root, digest):
    return root / '资料' / '缩略图' / (_digest(digest)+'.jpg')


def preview(digest):
    with db.LOCK:
        root = folder()
        with _index(root) as conn:
            item = _lookup(conn, digest)
        db.check(item, '没有找到这张照片')
        return _image_path(root, item, media=True)


def thumb(digest):
    return _thumb(folder(), digest)


@contextmanager
def _new_file(dest):
    """Publish only finished files so a failed copy cannot poison a subsequent retry."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix='.import-') as temporary:
        candidate = Path(temporary) / dest.name
        with candidate.open('xb') as stream:
            yield stream
        db.check(not dest.exists() and not dest.is_symlink(), '目标文件已存在，已保留原文件')
        candidate.rename(dest)


def _copy(src, dest, link=False):
    """Never replace a project file. New projects may share immutable cached files."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if link:
        try:
            dest.hardlink_to(src)
            return
        except OSError:
            pass  # A relocated archive can be on a different drive.
    with src.open('rb') as source, _new_file(dest) as target:
        shutil.copyfileobj(source, target)


def _catalog(root, conn, project, row):
    digest = _digest(row['hash'])
    item = _lookup(conn, digest)
    n = row['n']
    db.check(type(n) is int and n > 0, '照片编号无效')
    source = project / 'media' / f'{n}.jpg'
    if not item:
        added = source.stat().st_mtime
        stamp = datetime.fromisoformat(row['stamp'])
        day = stamp if row.get('known') or stamp.year > 1970 else datetime.fromtimestamp(added)
        with Image.open(source) as image:
            w, h = image.size
            image.verify()
        item = dict(hash=digest, date=row['date'], md=row.get('md', stamp.strftime('%m.%d')),
                    stamp=row['stamp'], known=bool(row.get('known')), width=w, height=h,
                    source=row.get('source', 'unknown'), day=day.date().isoformat(),
                    kind='legacy', original=False, added=added)
    media = _image_path(root, item, media=True)
    preview = _thumb(root, digest)
    if not media.is_file():
        _copy(source, media)
    if not preview.is_file():
        old = project / 'thumb' / f'{n}.jpg'
        if old.is_file():
            _copy(old, preview)
        else:
            with Image.open(media) as img, _new_file(preview) as stream:
                img.thumbnail((510,510), Image.Resampling.LANCZOS)
                img.convert('RGB').save(stream, 'JPEG', quality=85)
    return item


def store(pid, row, raw, name, *, quality='hd'):
    """Archive received bytes exactly. An existing 1.1 entry can acquire its original."""
    with db.LOCK:
        root = folder()
        with _index(root) as conn:
            item = _catalog(root, conn, db.directory(pid), row)
            if item['kind'] != 'legacy' and (item['original'] or quality == 'fast'):
                if _image_path(root, item).is_file():
                    return item
            db.check(hashlib.sha256(raw).hexdigest()==item['hash'], '原始照片与索引不一致')
            # A phone can send JPEG bytes using the name of the original HEIC.
            with Image.open(io.BytesIO(raw)) as image:
                fmt = image.format
            ext = {'JPEG':'jpg', 'MPO':'jpg', 'PNG':'png', 'HEIF':'heic', 'AVIF':'avif', 'TIFF':'tif',
                   'GIF':'gif', 'BMP':'bmp', 'WEBP':'webp'}.get(fmt, 'img')
            if fmt == 'HEIF' and Path(name).suffix.lower() == '.heif':
                ext = 'heif'
            item.update(kind=quality, original=quality=='hd', ext=ext, added=time.time())
            dest = _image_path(root, item)
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                db.check(_hash_file(dest)==item['hash'], '已有同名文件，原文件已保留')
            else:
                with _new_file(dest) as out:
                    out.write(raw)
            _record(conn, item)
            return item


def migrate():
    """Index old per-project JPEGs without editing any existing project."""
    with db.LOCK:
        root = folder()
        added = skipped = 0
        with _index(root) as conn:
            for file in db.LIBRARY.glob('*/library.json'):
                try:
                    project = db.directory(file.parent.name)
                    rows = db.read(file).values()
                except (OSError, ValueError, AttributeError):
                    skipped += 1
                    continue
                for row in rows:
                    try:
                        if _lookup(conn, row['hash']):
                            continue
                        item = _catalog(root, conn, project, row)
                    except (ValueError, KeyError, TypeError, FileNotFoundError,
                            Image.DecompressionBombError, Image.UnidentifiedImageError):
                        skipped += 1
                        continue
                    except OSError as error:
                        if error.errno is not None:
                            raise  # Disk or permission failure, not a damaged JPEG.
                        skipped += 1
                        continue
                    _record(conn, item)
                    added += 1
        return dict(added=added, skipped=skipped)


def list_photos():
    with db.LOCK:
        root = folder()
        with _index(root) as conn:
            items = [json.loads(row[0]) for row in conn.execute('SELECT info FROM photos')]
        for item in items:
            if item['original'] and not _image_path(root, item).is_file():
                item['original'] = False
        return sorted(items, key=lambda item: item['added'], reverse=True)


def attach(pid, digest):
    """Register a library image in a project, without changing the storyboard."""
    with db.LOCK:
        project = db.directory(pid)
        rows = db.read(project / 'library.json')
        _digest(digest)
        for row in rows.values():
            if row['hash'] == digest:
                return dict(photo=row, duplicate=True)
        root = folder()
        with _index(root) as conn:
            item = _lookup(conn, digest)
        db.check(item, '照片库中找不到这张照片，请刷新')
        n = max(map(int, rows), default=0)+1
        while any((project / sub / f'{n}.jpg').exists() for sub in ('media','thumb')):
            n += 1
        for src, sub in [(_image_path(root,item,media=True),'media'), (_thumb(root,digest),'thumb')]:
            _copy(src, project / sub / f'{n}.jpg', link=True)
        row = {k:item[k] for k in ('hash','width','height','date','md','known','source','stamp')}
        row['n'] = n
        rows[str(n)] = row
        db.write(project / 'library.json', rows)
        return dict(photo=row, duplicate=False)


def relocate(path):
    """Copy to a fresh child of the chosen parent, verify, then change the pointer."""
    with db.LOCK:
        parent = Path(path)
        db.check(parent.is_absolute() and parent.is_dir(), '请选择已有的本地文件夹')
        parent = parent.resolve(strict=True)
        source = folder().resolve(strict=True)
        dest = parent / '照片库'
        if dest == source:
            return source
        db.check(not dest.is_relative_to(source) and not source.is_relative_to(dest)
                 and not dest.is_relative_to(db.LIBRARY.resolve()), '不能将照片库放在已有照片库或作品中')
        db.check(not dest.exists() and not dest.is_symlink(), '所选目录已含照片库，请选择其他文件夹')
        with tempfile.TemporaryDirectory(prefix='.gallery-', dir=parent) as temp:
            staged = Path(temp) / '照片库'
            staged.mkdir()
            for src in source.rglob('*'):
                attrs = getattr(src.lstat(), 'st_file_attributes', 0)
                db.check(not src.is_symlink() and not attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                         '照片库包含链接，请先移出链接再切换位置')
                target = staged / src.relative_to(source)
                if src.is_dir():
                    target.mkdir(exist_ok=True)
                else:
                    # The entire tree is already in the unpublished staging folder.
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(src, target)
                    db.check(_hash_file(src)==_hash_file(target), '照片校验未通过，原照片库仍在使用')
            db.check(not dest.exists(), '目标照片库已存在')
            staged.rename(dest)
        db.write(_config(), dict(folder=str(dest)))
        return dest
