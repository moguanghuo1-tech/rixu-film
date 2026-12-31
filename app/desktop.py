"""Single-file Windows build. User projects live outside the extracted application."""
import ctypes
from editor_server import EditorServer
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
import time

import studio as db

HERE = Path(__file__).resolve().parent
NAME = '日序 · Rixu'


def data_root():
    # Reuse the existing installation on upgrade, including custom photo locations.
    base = videos()
    legacy = base / '手账分镜板'
    return legacy if (legacy / '作品').is_dir() else base / '日序'


def videos():
    path = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 0x000e, None, 0, path) == 0 and path.value:
        return Path(path.value)
    return Path.home() / 'Videos'


def use_directory(root):
    db.ROOT = root
    db.LIBRARY = root / '作品'
    db.MOVIES = root / '成片'
    db.LIBRARY.mkdir(parents=True, exist_ok=True)
    db.MOVIES.mkdir(parents=True, exist_ok=True)


def check_export():
    # Run the actual encoder on disposable, anonymous test frames.
    from PIL import Image
    import gallery, soundtrack
    if not db.pillow_heif:
        return 21
    project = db.new('测试')
    for i, color in enumerate(('#539987', '#e2c39a'), 1):
        stream = io.BytesIO()
        Image.new('RGB', (480, 360), color).save(stream, 'JPEG')
        db.import_photo(project, f'{i}.jpg', stream.getvalue(), 0)
    heic = io.BytesIO()
    Image.new('RGB', (160, 120), '#c86d51').save(heic, 'HEIF')
    if db.import_photo(project, 'apple_sample.heic', heic.getvalue(), 0)['duplicate']:
        return 29
    items = gallery.list_photos()
    if (len(items) != 3 or not any(p['ext'] == 'heic' for p in items)
            or not all(p['original'] and gallery.preview(p['hash']).is_file() for p in items)):
        return 24
    other = db.new('')
    gallery.attach(other, items[0]['hash'])
    if len(db.get(other)['photos']) != 1 or len(db.get(project)['photos']) != 3:
        return 25
    if not soundtrack.search('Kevin MacLeod')['items'] or not soundtrack.search('Circles')['items']:
        return 26
    state = db.get(project)
    state['project'].update(coverSeconds=1.0)
    state['shots'] = [dict(t='s', n=1, d=1., c='预览'), dict(t='s', n=2, d=1.)]
    quiet = db.render(project, state, '720p', lambda value, text: None)
    if b'mp4a' in quiet.read_bytes() or quiet.with_suffix('.配乐署名.txt').exists():
        return 28
    state['project'].update(music=soundtrack.bundled()[0], showEnd=True)
    for theme in db.THEMES:
        state['project'].update(theme=theme, title=theme)
        state['revision'] = db.save(project, state)['revision']
        if not db.still(project, state, 1).startswith(b'\xff\xd8'):
            return 22
        movie = db.render(project, state, '1080p', lambda value, text: None)
        data = movie.read_bytes()
        if b'avc1' not in data or b'mp4a' not in data or b'Josh Woodward' not in data:
            return 23
        if not movie.with_suffix('.配乐署名.txt').exists():
            return 27
    return 0


def check_phone(receiver):
    """Exercise the packaged sender and receiver with a disposable loopback-only project."""
    import http.client
    from PIL import Image
    receiver.addresses = lambda: ['127.0.0.1']
    pid = db.new('测试')
    start = receiver.start(pid, 0)
    session = receiver.current
    if not start['qr'].startswith('data:image/png;base64,'):
        return 31

    def request(path, client='', data=b''):
        conn = http.client.HTTPConnection(session.host, timeout=20)
        try:
            conn.request('POST' if client else 'GET', path, data, {
                'X-Pair':session.pair, 'X-Client':client*32, 'Origin':session.origin})
            response = conn.getresponse()
            response.read()
            return response.status
        finally:
            conn.close()
    if any(request(path)!=200 for path in ('/', '/phone.css', '/phone.js')):
        return 32
    if request('/claim','a')!=200 or request('/claim','b')!=409:
        return 33
    for mode, client in [('hd','a'),('fast','b')]:
        stream = io.BytesIO()
        Image.new('RGB',(3200,1200),'orange' if client=='a' else 'green').save(stream,'JPEG')
        if request('/photo?quality='+mode+'&item='+client*32, 'a', stream.getvalue())!=200:
            return 34
    result = receiver.stop(pid, start['sid'])
    state = db.get(pid)
    return 0 if (result['hd']==result['fast']==1 and len(state['shots'])==2 and
                 [v['width'] for v in state['photos'].values()]==[2880,1600]) else 35


def open_window(handler, prefix, jobs, smoke, receiver):
    with EditorServer(('127.0.0.1', 0), handler) as server:
        address = f'http://127.0.0.1:{server.server_port}{prefix}'
        profile = Path(tempfile.mkdtemp(prefix='Journal-'))
        server.song_inbox = profile / 'music-inbox'
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            args = [str(HERE / 'tools' / 'Window.exe'), address, str(profile)]
            if smoke:
                args.append('--smoke')
            result = subprocess.run(args, cwd=HERE/'tools', timeout=60 if smoke else None).returncode
            receiver.close()
            # A render can still be running if another project is selected.
            while any(job['running'] for job in list(jobs.values())):
                time.sleep(.3)
            return result
        finally:
            server.shutdown()
            thread.join()
            # WebView2 releases its temporary data shortly after the window closes.
            for _ in range(30):
                if not profile.exists():
                    break
                shutil.rmtree(profile, ignore_errors=True)
                if profile.exists():
                    time.sleep(.15)


def run(handler, prefix, jobs, receiver):
    test = any(k in sys.argv for k in ('--smoke','--check-export','--check-phone'))
    try:
        if test:
            with tempfile.TemporaryDirectory(prefix='JournalTest-') as folder:
                use_directory(Path(folder))
                if '--check-export' in sys.argv:
                    return check_export()
                if '--check-phone' in sys.argv:
                    return check_phone(receiver)
                return open_window(handler, prefix, jobs, True, receiver)
        use_directory(data_root())
        result = open_window(handler, prefix, jobs, False, receiver)
    except Exception:
        result = 20
    if result and not test:
        message = ('无法启动编辑窗口。请检查系统是否已安装 Microsoft Edge WebView2 运行时。'
                   if result in (3, 4, 5) else
                   '窗口意外关闭，请重新打开。' if result != 20 else
                   '无法启动程序，请检查视频文件夹的读写权限和磁盘空间。')
        ctypes.windll.user32.MessageBoxW(None, message + f'\n错误代码 {result}', NAME, 0x10)
    return result
