"""Loopback editor with a separate, opt-in LAN receiver for mobile photos."""
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit, parse_qs, quote
from pathlib import Path
from threading import Thread, Lock
import json
import mimetypes
import os
import re
import secrets
import sys
import tempfile
import traceback
import webbrowser
if __package__:
    from . import studio as db
    from . import gallery, song_link, soundtrack
    from .editor_server import EditorServer
    from .phone import Receiver
else:
    import studio as db
    import gallery, song_link, soundtrack
    from editor_server import EditorServer
    from phone import Receiver

WEB = Path(__file__).parent / 'web'
PREFIX = '/' + secrets.token_urlsafe(24) + '/'
jobs = {}
job_lock = Lock()
art_lock = Lock()
preview_dir = None
previews = {}
receiver = Receiver()

def display_error(error):
    if isinstance(error, (FileNotFoundError, PermissionError)):
        return '无法访问所需文件，请检查数据文件夹和读写权限。'
    if isinstance(error, ValueError):
        return str(error).splitlines()[0] if str(error) else '输入内容无效'
    if isinstance(error, RuntimeError):
        return str(error).splitlines()[0].split('。')[0] + '。请检查素材后重试。'
    return '操作未完成，请检查素材、可用空间和数据文件夹。'


def export_records(pid):
    """Only the last successfully written movie of each quality is relevant."""
    try:
        data = db.read(db.directory(pid) / 'exports.json')
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def existing_movie(row):
    name = row.get('file')
    if (not isinstance(name, str) or Path(name).name != name or ':' in name or
            not name.endswith('.mp4') or row.get('quality') not in ('1080p', '720p')):
        return False
    try:
        path = db.MOVIES / name
        stat = path.stat()
        return (path.is_file() and not path.is_symlink() and stat.st_size > 0 and
                stat.st_size == row.get('size') and str(stat.st_mtime_ns) == row.get('modified'))
    except (OSError, ValueError):
        return False


def export_status(pid, revision=None, quality=None, filename=None):
    current = jobs.get(pid, {})
    if current.get('running') and not filename:
        return current
    rows = []
    for row in [current, *export_records(pid).values()]:
        if (not isinstance(row, dict) or (revision is not None and row.get('revision') != revision)
                or (quality and row.get('quality') != quality)
                or (filename and row.get('file') != filename)):
            continue
        if row is current and row.get('error') and not filename:
            return row
        if existing_movie(row):
            rows.append(row)
    return max(rows, key=lambda r: int(r['modified']), default={})


def render_job(pid, state, quality, key, preview_path):
    base = dict(revision=state['revision'], quality=quality)
    def progress(value, label):
        jobs[key] = dict(base, percent=round(value*100), text=label, running=True)
    try:
        result = db.render(pid, state, quality, progress, preview_path=preview_path)
        row = dict(base, percent=100, text='试映就绪' if preview_path else '成片已保存',
                   running=False, file=result.name)
        if not preview_path:
            stat = result.stat()
            row.update(size=stat.st_size, modified=str(stat.st_mtime_ns))
            try:
                records = export_records(pid)
                records[quality] = row
                db.write(db.directory(pid) / 'exports.json', records)
            except OSError:
                # A completed video is still usable even if the index cannot be saved.
                row['warning'] = '本次成片已保存，但未能记录导出状态。'
        jobs[key] = row
    except Exception as e:
        traceback.print_exc()
        jobs[key] = dict(base, percent=0, text='试映失败' if preview_path else '导出失败',
                         error=display_error(e), running=False)


def start_export(pid, data, preview=False):
    global preview_dir
    with job_lock:
        with db.LOCK:
            state = db.get(pid)
        db.check(state['revision'] == data['revision'], '作品已更新，请刷新后再导出')
        db.check(state['shots'], '请先添加照片')
        key, target = pid, None
        if preview:
            theme = data.get('theme')
            db.check(theme in db.THEMES, '无法识别模板')
            state['project']['theme'] = theme
            key = (pid, state['revision'], theme)
            if key in jobs and not jobs[key].get('error'):
                return jobs[key]
        quality = '720p' if preview else data.get('quality', '1080p')
        db.check(quality in ('1080p', '720p'), '请选择画质')
        if not preview:
            found = export_status(pid, state['revision'], quality)
            if found.get('file') or (found.get('running') and found.get('quality') == quality
                                      and found.get('revision') == state['revision']):
                return found
        db.check(not any(row['running'] for row in jobs.values()), '正在合成另一段视频，请稍后再试')
        db.validate(state['project'], state['shots'], state['photos'], db.directory(pid))
        if preview:
            if preview_dir is None:
                preview_dir = tempfile.TemporaryDirectory(prefix='JournalPreview-', ignore_cleanup_errors=True)
            for old in list(previews):
                if old[:2] != key[:2] or old == key:
                    jobs.pop(old, None)
                    try:
                        previews.pop(old).unlink(missing_ok=True)
                    except PermissionError:
                        pass  # A previous player can briefly retain its file handle.
            target = Path(preview_dir.name) / (secrets.token_hex(12)+'.mp4')
            previews[key] = target
        jobs[key] = dict(percent=0, text='准备中', running=True, quality=quality, revision=state['revision'])
        Thread(target=render_job, args=(pid, state, quality, key, target), daemon=True).start()
        return jobs[key]


class Editor(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def headers_for(self, status, size, mime, cache=False, extra=None):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(size))
        self.send_header('Cache-Control', 'private, max-age=86400' if cache else 'no-store')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; media-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        for key, val in (extra or {}).items():
            self.send_header(key, val)
        self.end_headers()

    def answer(self, obj, status=200, mime='application/json; charset=utf-8'):
        body = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode()
        self.headers_for(status, len(body), mime)
        self.wfile.write(body)

    def file(self, path, cache=False, attachment=False):
        size = path.stat().st_size
        mime = mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
        if path.suffix == '.js':
            mime = 'text/javascript; charset=utf-8'
        if path.suffix == '.css':
            mime = 'text/css; charset=utf-8'
        headers = {'Accept-Ranges': 'bytes'}
        if attachment:
            headers['Content-Disposition'] = "attachment; filename*=UTF-8''" + quote(path.name)
        start, end, status = 0, size-1, 200
        rng = re.fullmatch(r'bytes=(\d+)-(\d*)', self.headers.get('Range', ''))
        if rng:
            start, end = int(rng[1]), min(size-1, int(rng[2] or size-1))
            if not 0 <= start <= end:
                self.headers_for(416, 0, mime, extra={'Content-Range': f'bytes */{size}'})
                return
            headers['Content-Range'] = f'bytes {start}-{end}/{size}'
            status = 206
        length = end - start + 1
        with path.open('rb') as f:
            self.headers_for(status, length, mime, cache, headers)
            f.seek(start)
            while length > 0:
                data = f.read(min(length, 262144))
                if not data:
                    break
                self.wfile.write(data)
                length -= len(data)

    def dispatch(self, post):
        url = urlsplit(self.path)
        host = '127.0.0.1:' + str(self.server.server_port)
        origin = self.headers.get('Origin')
        if self.headers.get('Host') != host or not url.path.startswith(PREFIX) or (origin and origin != 'http://' + host):
            return self.answer({'error': '请重新打开日序 · Rixu'}, 403)
        path = url.path[len(PREFIX):]
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        pid = q.get('id', '')
        if not post:
            if path in ('', 'index.html', 'editor.css', 'studio.js', 'board.js', 'themes.js', 'player.js', 'receive.js',
                        'gallery.js','music.js','gallery.css','music.css'):
                return self.file(WEB / (path or 'index.html'))
            if path == 'open':
                with db.LOCK:
                    listing = db.projects()
                    if not listing:
                        db.new('')
                        listing = db.projects()
                    if not any(v['id'] == pid for v in listing):
                        pid = listing[0]['id']
                    state = db.get(pid)
                    state.update(projects=listing)
                    state['rhythm'] = db.read(WEB.parent / 'rhythm.json')
                    state['tracks'] = soundtrack.bundled()
                    track = state['project'].get('music')
                    if track and not soundtrack.path(db.directory(pid), track.get('key')):
                        state['missingMusic'] = track.get('key')
                    return self.answer(state)
            root = db.directory(pid)
            if path == 'gallery':
                migrated = gallery.migrate()
                return self.answer(dict(photos=gallery.list_photos(),folder=str(gallery.folder()),**migrated))
            if path == 'gallery-preview':
                return self.file(gallery.preview(q['hash']),cache=True)
            if path == 'gallery-thumb':
                return self.file(gallery.thumb(q['hash']),cache=True)
            if path == 'songs':
                return self.answer(soundtrack.search(q.get('q',''), browse=q.get('browse')=='1',
                                                     page=int(q.get('page','0')),scope=q.get('scope')))
            if path == 'phone-status':
                return self.answer(receiver.status(pid, q['sid']))
            if path in ('thumb', 'media'):
                return self.file(root / path / (str(int(q['n']))+'.jpg'))
            if path == 'music' and re.fullmatch(db.MUSIC, q.get('key', '')):
                audio = soundtrack.path(root, q['key'])
                db.check(audio is not None,'未找到配乐，请重新选歌')
                return self.file(audio)
            if path == 'job':
                rev = int(q['revision']) if 'revision' in q else None
                return self.answer(export_status(pid, rev, q.get('quality')))
            if path in ('preview-job','preview-video'):
                key = (pid, int(q['revision']), q['theme'])
                job = jobs.get(key)
                db.check(job, '试映已失效，请重新生成')
                if path == 'preview-job':
                    return self.answer(job)
                db.check(job.get('file'), '试映生成中')
                return self.file(previews[key])
            if path == 'video':
                row = export_status(pid, filename=q.get('v'))
                db.check(row.get('file'), '成片已移动或更新，请重新打开导出窗口')
                return self.file(db.MOVIES / row['file'], attachment='download' in q)
            if path == 'still':
                with db.LOCK:
                    state = db.get(pid)
                if 'theme' in q:
                    state['project']['theme'] = q['theme']
                with art_lock:
                    pic = db.still(pid, state, int(q['i']))
                return self.answer(pic, mime='image/jpeg')
        else:
            length = int(self.headers.get('Content-Length', 0))
            if path == 'song-link':
                db.check(0 < length <= 65536, '请只粘贴一个 MP3 文件链接')
                data = json.loads(self.rfile.read(length))
                db.check(isinstance(data, dict), '请粘贴 MP3 文件链接')
                return self.answer(song_link.receive(getattr(self.server, 'song_inbox', None),
                                                     data.get('link'), data.get('name')))
            db.check(0 < length <= (268435456 if path == 'photo' else 8388608), '文件过大或是空文件')
            raw = self.rfile.read(length)
            if path == 'photo':
                return self.answer(db.import_photo(pid, q['name'][:255], raw, int(q.get('mtime', 0))))
            data = json.loads(raw)
            if path == 'new':
                with db.LOCK:
                    return self.answer({'id': db.new(data['title'])})
            if path == 'save':
                return self.answer(db.save(pid, data))
            if path == 'song-prepare':
                return self.answer(soundtrack.prepare(data['key']))
            if path == 'song-receive':
                return self.answer(soundtrack.receive(getattr(self.server,'song_inbox',None),
                                                       data['token'],data['name'],data.get('source','')))
            if path == 'gallery-attach':
                return self.answer(gallery.attach(pid, data['hash']))
            if path == 'gallery-open':
                os.startfile(gallery.folder())
                return self.answer({})
            if path == 'gallery-location':
                return self.answer(dict(folder=str(gallery.relocate(data['path']))))
            if path == 'phone-start':
                return self.answer(receiver.start(pid, data['revision'], data.get('address','')))
            if path == 'phone-stop':
                return self.answer(receiver.stop(pid, data['sid'], data.get('force') is True))
            if path == 'export':
                return self.answer(start_export(pid, data))
            if path == 'preview':
                return self.answer(start_export(pid, data, preview=True))
            if path == 'folder' and db.MOVIES.is_dir():
                os.startfile(db.MOVIES)
                return self.answer({})
            if path == 'data-folder' and db.ROOT.is_dir():
                os.startfile(db.ROOT)
                return self.answer({})
        self.answer({'error': '没有找到内容'}, 404)

    def do_GET(self):
        try:
            self.dispatch(self.command == 'POST')
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass
        except (ValueError, KeyError, TypeError, FileNotFoundError) as e:
            self.answer({'error': display_error(e)}, 400)
        except Exception as e:
            traceback.print_exc()
            self.answer({'error': display_error(e)}, 500)

    do_POST = do_GET


def serve():
    server = EditorServer(('127.0.0.1', 0), Editor)
    url = f'http://127.0.0.1:{server.server_port}{PREFIX}'
    print('日序 · Rixu已在本机启动。编辑和导出期间请保留此窗口。')
    print('浏览器没有自动打开时，可将下方地址复制到浏览器中。')
    print(url, flush=True)
    if '--no-browser' not in sys.argv:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        receiver.close()
        server.server_close()


if __name__ == '__main__':
    if getattr(sys, 'frozen', False):
        import desktop
        try:
            raise SystemExit(desktop.run(Editor, PREFIX, jobs, receiver))
        finally:
            receiver.close()
    elif '--check' in sys.argv:
        import art
        import encoder
        assert len(db.read(WEB.parent / 'rhythm.json')) == 89
        assert all((WEB / name).is_file() for name in ['index.html','editor.css','board.js','player.js','studio.js','themes.js','gallery.js','music.js','gallery.css','music.css','receive.js'])
        print('手账模板检查通过。视频编码器', encoder.find_ffmpeg())
    else:
        serve()
