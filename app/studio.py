"""Local project storage and film timeline. One directory per project."""
from __future__ import annotations

import hashlib
import io
import json
import math
import re
import secrets
import tempfile
from datetime import date, datetime
from pathlib import Path
from threading import RLock

from PIL import Image, ImageOps
try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pillow_heif = None

ROOT = Path(__file__).resolve().parents[1] / '手账数据'
LIBRARY = ROOT / '作品'
MOVIES = ROOT / '成片'
LOCK = RLock()
FPS = 30
MUSIC = r'[0-9a-f]{32}\.(mp3|wav|flac|m4a|aac|ogg|mp4)'
ICONS = 'auto none plane sun leaf heart flag ball food snow stars'.split()
THEMES = ('journal', 'film', 'editorial')


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text('utf-8-sig'))


def write(path, obj):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), 'utf-8')
    tmp.replace(path)


def directory(pid):
    check(isinstance(pid, str) and re.fullmatch(r'[a-z0-9_-]{1,40}', pid), '作品编号无效')
    return LIBRARY / pid


def new(title):
    if not title.strip():
        used = {r['title'] for r in projects()}
        number = 1
        while f'未命名作品 {number:02d}' in used:
            number += 1
        title = f'未命名作品 {number:02d}'
    pid = secrets.token_hex(6)
    root = directory(pid)
    for item in ['media', 'thumb', 'audio']:
        (root / item).mkdir(parents=True, exist_ok=True)
    write(root / 'library.json', {})
    project = dict(title=title.strip()[:50], coverTitle='', subtitle='', showDates=False, autoMusic=False,
                   start='', end='', autoStart=True, autoEnd=True,
                   cover=None, showCover=True, coverSeconds=4.6, transition=0.6, music=None,
                   theme='journal', showEnd=False, ending='')
    write(root / 'project.json', dict(id=pid, revision=0, project=project, shots=[]))
    return pid


def projects():
    entries = []
    for item in sorted(LIBRARY.glob('*/project.json'), key=lambda p: p.stat().st_mtime_ns, reverse=True):
        try:
            p = read(item)
            if directory(p['id']) == item.parent:
                entries.append(dict(id=p['id'], title=p['project']['title'], count=len(p['shots'])))
        except (ValueError, KeyError, OSError, TypeError):
            print('暂时无法读取作品', item, flush=True)
    return entries


def get(pid):
    root = directory(pid)
    p = read(root / 'project.json')
    settings = p['project']
    if 'coverTitle' not in settings:
        name = settings.get('title','')
        settings['coverTitle'] = '' if name in ('我的手账','新手账') else name
    settings.setdefault('showDates',False)
    # Legacy automatic scores were never explicit user selections.  Give the
    # silent edit its own revision so it cannot reuse an old scored export.
    # Keep the project file untouched until the user actually saves a change.
    if settings.get('autoMusic'):
        settings['music'] = None
        p['revision'] += 1
    settings['autoMusic'] = False
    p['photos'] = read(root / 'library.json')
    return p


def iso(value):
    check(isinstance(value, str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', value), '日期格式应为 YYYY-MM-DD')
    return date.fromisoformat(value)


def valid_number(value, low, high):
    return type(value) in (int, float) and low <= value <= high


def validate_shot(s, photos, child=False):
    check(isinstance(s, dict) and s.get('t') in ('s', 'g'), '无法识别镜头类型')
    if s['t'] == 's':
        check(not s.get('lay'), '单张照片不能带拼图版式')
        ids = [s.get('n')]
    else:
        ids = s.get('n')
        limits = dict(row=(2, 3, 4), col=(2, 3), hero=(3,), grid=(4,))
        check(not child and isinstance(ids, list) and isinstance(s.get('lay'), str) and
              len(ids) in limits.get(s['lay'], ()), '拼图张数和版式不匹配')
    check(all(type(n) is int and str(n) in photos for n in ids), '分镜引用了照片库中不存在的照片')
    check(valid_number(s.get('d', 2.6), .8, 9), '单页时长应在 0.8 至 9 秒之间')
    check(isinstance(s.get('c', ''), str) and len(s.get('c', '')) <= 240, '单页文字请控制在 240 字以内')
    check(isinstance(s.get('d2', ''), str), '请选择有效日期')
    if s.get('d2'):
        iso(s['d2'])
    check(valid_number(s.get('focus', .46), 0, 1), '取景位置无效')
    check(s.get('style', 'auto') in ('auto', 'full', 'paper', 'left', 'right', 'center')
          and s.get('icon', 'auto') in ICONS, '无法识别手账样式')
    if 'tr' in s:
        check(type(s['tr']) is int and 0 <= s['tr'] <= 30, '转场时长无效')
    if 'parts' in s:
        parts = s['parts']
        check(not child and s['t'] == 'g' and isinstance(parts, list) and len(parts) == len(ids), '拼图的原始分镜缺失')
        for part, n in zip(parts, ids):
            validate_shot(part, photos, True)
            check(part['n'] == n, '拼图的照片编号不匹配')


def validate(p, shots, photos, root, *, existing_music=None):
    check(isinstance(p, dict) and isinstance(shots, list), '分镜格式错误')
    check(type(p.get('showCover')) is bool, '请确认是否显示封面')
    check(isinstance(p.get('coverTitle',''),str) and len(p.get('coverTitle','')) <= 50, '封面标题最多 50 字')
    check(all(type(p.get(k,False)) is bool for k in ('showDates','autoMusic')), '请检查日期和配乐设置')
    check(p.get('theme', 'journal') in THEMES, '无法识别模板')
    check(type(p.get('showEnd', False)) is bool, '请确认是否显示片尾')
    check(isinstance(p.get('ending', ''), str) and len(p.get('ending', '')) <= 40, '片尾文字最多 40 字')
    check(all(isinstance(p.get(k),str) for k in ['start','end']), '请选择有效日期')
    for k in ['title', 'subtitle']:
        check(isinstance(p.get(k), str) and len(p[k]) <= 50, '封面文字最多 50 字')
    if p.get('start'):
        iso(p['start'])
    if p.get('end'):
        iso(p['end'])
    if p.get('start') and p.get('end'):
        check(p['end'] >= p['start'], '结束日期不能早于第一天')
    check(p.get('cover') is None or (type(p['cover']) is int and str(p['cover']) in photos), '找不到封面照片')
    check(valid_number(p.get('coverSeconds'), .8, 12) and valid_number(p.get('transition'), 0, 1), '时长设置超出范围')
    if p.get('music'):
        if __package__:
            from . import soundtrack
        else:
            import soundtrack
        music = p['music']
        # Don't block edits when a previously saved track is on a disconnected
        # drive. New selections and all exports still need a playable file.
        check(isinstance(music,dict) and isinstance(music.get('name'),str) and
              isinstance(music.get('key'),str) and re.fullmatch(MUSIC, music['key']) and
              (music == existing_music or soundtrack.path(root,music['key']) is not None),
              '找不到配乐，请重新选歌')
    for i, shot in enumerate(shots, 1):
        try:
            validate_shot(shot, photos)
        except ValueError as e:
            raise ValueError(f'第 {i} 页，{e}') from e


def save(pid, data):
    with LOCK:
        check(data.get('id', pid) == pid, '作品编号不匹配')
        root = directory(pid)
        cur = get(pid)
        check(cur['revision'] == data['revision'], '该作品已在别处修改，请先备份当前分镜再刷新')
        validate(data['project'], data['shots'], cur['photos'], root, existing_music=cur['project'].get('music'))
        settings = dict(data['project'], autoMusic=False)
        if data['project'].get('autoMusic'):
            settings['music'] = None
        out = dict(id=pid, revision=cur['revision']+1, project=settings, shots=data['shots'])
        write(root / 'project.json', out)
        return {'revision': out['revision']}


def capture(image, filename):
    exif = image.getexif()
    try:
        nested = exif.get_ifd(34665)
    except Exception:
        nested = {}
    for key in (36867, 36868, 306):
        for record in (nested, exif):
            try:
                raw = str(record.get(key, '')).strip().replace('-', ':')
                return datetime.strptime(raw[:19], '%Y:%m:%d %H:%M:%S'), 'exif'
            except ValueError:
                continue
    found = re.search(r'(?<!\d)((?:19|20)\d{2})[._-]?([01]\d)[._-]?([0-3]\d)(?!\d)', filename)
    if found:
        try:
            return datetime(*map(int, found.groups())), 'filename'
        except ValueError:
            pass
    return None, 'unknown'


def import_photo(pid, name, raw, modified, *, quality='hd', taken='', mobile=False):
    if __package__:
        from . import gallery
    else:
        import gallery
    root = directory(pid)
    check(quality in ('hd', 'fast'), '请选择高清或快速')
    edge = 2880 if quality == 'hd' else 1600
    digest = hashlib.sha256(raw).hexdigest()
    with LOCK:
        entries = read(root / 'library.json')
        for row in entries.values():
            if row['hash'] == digest:
                gallery.store(pid, row, raw, name, quality=quality)
                return dict(photo=row, duplicate=True)
    try:
        allowed = ('JPEG','PNG','HEIF','AVIF','WEBP','TIFF','BMP','GIF') if mobile else None
        with Image.open(io.BytesIO(raw), formats=allowed) as original:
            check(original.width * original.height <= 100_000_000, '照片像素过大')
            when, source = capture(original, name)
            if quality == 'fast' and taken and source != 'exif':
                try:
                    when = datetime.strptime(taken, '%Y-%m-%dT%H:%M:%S')
                    source = 'exif'
                except ValueError:
                    pass
            original.draft('RGB', (2600, 2600))
            image = ImageOps.exif_transpose(original).convert('RGB')
            image.thumbnail((edge, edge), Image.Resampling.LANCZOS)
    except (OSError, Image.DecompressionBombError) as e:
        note = '，请安装 pillow-heif' if not pillow_heif and name.lower().endswith(('heic', 'heif')) else ''
        raise ValueError('无法读取照片' + note) from e
    when = when or datetime.fromtimestamp(modified/1000 if modified else 0)
    with LOCK:
        entries = read(root / 'library.json')
        for row in entries.values():
            if row['hash'] == digest:
                gallery.store(pid, row, raw, name, quality=quality)
                return dict(photo=row, duplicate=True)
        n = max(map(int, entries), default=0)+1
        # Skip any uncommitted files left by a previously interrupted import.
        while any((root/sub/f'{n}.jpg').exists() for sub in ('media','thumb')):
            n += 1
        image.info.clear()
        image.save(root / 'media' / f'{n}.jpg', quality=95, subsampling=0)
        width, height = image.size
        image.thumbnail((510, 510), Image.Resampling.LANCZOS)
        image.save(root / 'thumb' / f'{n}.jpg', quality=85)
        row = dict(n=n, hash=digest, width=width, height=height, date=when.strftime('%Y.%m.%d'), md=when.strftime('%m.%d'),
                   stamp=when.isoformat(), known=source != 'unknown', source=source)
        entries[str(n)] = row
        gallery.store(pid, row, raw, name, quality=quality)
        write(root / 'library.json', entries)
        return dict(photo=row, duplicate=False)


def append_mobile(pid, revision, first, name, raw, modified, quality, taken):
    """Persist each receipt before acknowledging it, sorting only this session's new tail."""
    with LOCK:
        state = get(pid)
        check(state['revision'] == revision, '作品已在别处修改，请在电脑上结束接收后重新扫码')
        p, shots = state['project'], state['shots']
        result = import_photo(pid, name, raw, modified, quality=quality, taken=taken, mobile=True)
        if result['duplicate']:
            return revision, None
        row = result['photo']
        n = row['n']
        photos = state['photos']
        photos[str(n)] = row
        shots.append(dict(t='s', n=n, d=2.6))
        def order(s):
            entry = photos[str(s['n'])]
            return entry['stamp'] if entry['known'] else '9999-12-31T23:59:59'
        shots[first:] = sorted(shots[first:], key=order)
        if not p.get('cover') or (not first and any(s['n']==p['cover'] for s in shots[1:])):
            p['cover'] = numbers(shots[0])[0]
        days = []
        for s in shots:
            item = photos[str(numbers(s)[0])]
            day = s.get('d2') or (item['date'].replace('.', '-') if item['known'] else '')
            if day:
                days.append(day)
        if days:
            if p.get('autoStart') or not p.get('start'):
                p['autoStart'] = True
                p['start'] = min(days)
            if p.get('autoEnd') or not p.get('end'):
                p['autoEnd'] = True
                p['end'] = max(days)
            if p['end'] < p['start']:
                if p.get('autoEnd'):
                    p['end'] = p['start']
                else:
                    p['start'] = p['end']
        return save(pid, state)['revision'], n


def numbers(s):
    return s['n'] if isinstance(s['n'], list) else [s['n']]


def metadata(state):
    p = state['project'].copy()
    p['title'] = p.get('coverTitle','').strip()
    photos = state['photos']
    days = []
    for s in state['shots']:
        first = photos[str(numbers(s)[0])]
        day = s.get('d2') or (first['date'].replace('.', '-') if first['known'] else '')
        if day:
            days.append(day)
    if not p.get('start') and days:
        p['start'] = min(days)
    if not p.get('end') and days:
        p['end'] = max(days + [p['start']])
    return p


def timeline(state):
    """The overlap belongs to both pages. Times are rounded to video frames."""
    p, shots = state['project'], state['shots']
    items = list(enumerate(shots, 1))
    if items and p.get('showCover', True):
        n = p.get('cover') or numbers(shots[0])[0]
        items.insert(0, (0, dict(t='cover', n=n, d=p['coverSeconds'])))
    if items and p.get('showEnd'):
        note = p.get('ending', '').strip()
        items.append((len(shots)+1, dict(t='end', n=numbers(shots[-1])[-1], d=3, c=note)))
    out = []
    for index, shot in items:
        frames = math.floor(shot.get('d', 2.6)*FPS+.5)
        tr = shot.get('tr', math.floor(p['transition']*FPS+.5))
        tr = min(tr, frames//2, out[-1]['duration']//2) if out else 0
        out.append(dict(index=index, shot=shot, duration=frames, transition=tr))
    return out


def highlights(pid, state):
    """A short audition. Keep page numbers so auto layouts match the full edit."""
    rows = timeline(state)
    if sum(r['duration']-r['transition'] for r in rows) <= FPS*15:
        return rows
    body = [r for r in rows if r['shot']['t'] in ('g', 's')]
    if len(body) > 6:
        chosen = {body[0]['index'], body[-1]['index']}
        traits = set()
        for row in body:
            s = row['shot']
            flags = {'caption'} if s.get('c', '').strip() else set()
            if s['t'] == 'g':
                flags.add('group')
            else:
                item = state['photos'][str(s['n'])]
                w, h = item.get('width'), item.get('height')
                if not w or not h:
                    with Image.open(directory(pid) / 'thumb' / f"{s['n']}.jpg") as im:
                        w, h = im.size
                flags.add('portrait' if w < h else 'landscape')
            if flags - traits:
                chosen.add(row['index'])
                traits.update(flags)
            if len(traits) == 4 or len(chosen) == 6:
                break
        while len(chosen) < 6:
            chosen.add(max(range(1, len(body)+1), key=lambda n: min(abs(n-i) for i in chosen)))
        rows = [r for r in rows if r['index'] in chosen or r['shot']['t'] in ('cover','end')]
    span, extra = divmod(15*FPS, len(rows))
    for i, row in enumerate(rows):
        row['duration'] = span + (i < extra) + row['transition']
    return rows


def artwork(pid, p, s, index, photos):
    if __package__:
        from . import art, film, editorial
    else:
        import art, film, editorial
    theme = p.get('theme', 'journal')
    check(theme in THEMES, '无法识别模板')
    template = {'journal': art, 'film': film, 'editorial': editorial}[theme]
    source = directory(pid) / 'media'
    data = {str(n): dict(photos[str(n)], path=str(source/f'{n}.jpg')) for n in numbers(s)}
    return template.build_page(p, s, data, index)


def still(pid, state, number):
    seq = timeline(state)
    row = next((x for x in seq if x['index'] == number), None)
    check(row is not None, '镜头不存在')
    bg, layer, x, y = artwork(pid, metadata(state), row['shot'], number, state['photos'])
    if layer is not None:
        bg.paste(layer, (x, y), layer)
    stream = io.BytesIO()
    bg.resize((1280, 720), Image.Resampling.LANCZOS).save(stream, 'JPEG', quality=90)
    return stream.getvalue()


def render(pid, state, quality, progress, *, preview_path=None):
    if __package__:
        from .encoder import encode
        from . import soundtrack
    else:
        from encoder import encode
        import soundtrack
    seq = highlights(pid, state) if preview_path else timeline(state)
    check(seq, '请先添加照片')
    p = metadata(state)
    root = directory(pid)
    seconds = sum(r['duration']-r['transition'] for r in timeline(state))/FPS
    song = soundtrack.selected(p,seconds)
    audio = soundtrack.path(root,song['key']) if song else None
    check(not song or audio, '配乐不可用，请重新选歌')
    attribution = soundtrack.credit(song)
    if preview_path:
        dest = preview_path
    else:
        MOVIES.mkdir(exist_ok=True)
        safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', state['project']['title']).strip(' .') or '手账'
        dest = MOVIES / f"{safe}_{datetime.now():%Y%m%d_%H%M%S}_{quality}.mp4"
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix='.render-') as work:
        frames = []
        tmp = Path(work)
        for j, row in enumerate(seq):
            progress(.24*j/len(seq), f'排版中  {j+1} / {len(seq)}')
            bg, layer, x, y = artwork(pid, p, row['shot'], row['index'], state['photos'])
            bg.save(tmp / f'{j}.jpg', quality=96, subsampling=0)
            overlay = None
            if layer is not None:
                overlay = str(tmp / f'{j}.png')
                layer.save(overlay, compress_level=1)
            frames.append(dict(bg=str(tmp / f'{j}.jpg'), overlay=overlay, x=x, y=y,
                              theme=p.get('theme','journal'),
                              duration=row['duration'], transition=row['transition']))
        progress(.24, '正在合成视频')
        encode(frames, tmp / 'film.mp4', music=audio, quality=quality,
               offset=soundtrack.offset(song,seconds),credit=attribution,
               progress=lambda f: progress(.24+.75*f, '正在合成视频'))
        (tmp / 'film.mp4').rename(dest)
    if attribution and not preview_path:
        dest.with_suffix('.配乐署名.txt').write_text(attribution+'\n',encoding='utf-8-sig')
    return dest
