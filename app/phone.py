"""Temporary upload-only LAN endpoint. The editor always stays on loopback."""
import json
import math
import re
import secrets
import socket
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore, RLock, Thread
from urllib.parse import parse_qs, urlsplit

if __package__:
    from . import lan_address, studio as db
else:
    import lan_address
    import studio as db

WEB = Path(__file__).parent / 'web'
MAX_BYTES = 80 * 1024 * 1024
PAIR_SECONDS, IDLE_SECONDS = 300, 900
ASSETS = {'/': ('phone.html','text/html'), '/phone.css': ('phone.css','text/css'),
          '/phone.js': ('phone.js','text/javascript')}


class Failed(Exception):
    def __init__(self, code, message):
        self.code, self.message = code, message


class UploadServer(ThreadingHTTPServer):
    allow_reuse_address = False
    timeout = .25

    def server_bind(self):
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        self.slots = BoundedSemaphore(10)
        super().server_bind()

    def verify_request(self, request, client_address):
        return (client_address[0] == self.server_address[0] or
                lan_address.is_lan_ip(client_address[0]))

    def process_request(self, request, client_address):
        if not self.slots.acquire(False):
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


class Upload(BaseHTTPRequestHandler):
    server_version = 'Journal'
    sys_version = ''
    timeout = 30

    def log_message(self, *args):
        pass

    def reply(self, code, data, mime='application/json'):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', mime+'; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Connection', 'close')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "img-src 'self' data: blob:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)
        self.close_connection = True
        # Windows may reset a connection closed with unread POST bytes, hiding
        # the rejection message on the phone. Drain only a small declared body.
        if (code >= 400 and self.command == 'POST' and not getattr(self, 'reading_body', False)
                and 'Transfer-Encoding' not in self.headers):
            size = self.headers.get('Content-Length', '')
            if re.fullmatch(r'[0-9]{1,5}', size) and 0 < int(size) <= 65536:
                self.connection.settimeout(.35)
                self.rfile.read(int(size))

    def dispatch(self):
        session = self.server.session
        if (self.headers.get('Host') != session.host or
                self.headers.get('Origin', session.origin) != session.origin):
            raise Failed(403, '请使用电脑上显示的二维码')
        url = urlsplit(self.path)
        if self.command == 'GET':
            if url.path not in ASSETS:
                raise Failed(404, '未找到页面')
            name, mime = ASSETS[url.path]
            return self.reply(200, (WEB / name).read_bytes(), mime)
        if url.path not in ('/claim','/photo'):
            raise Failed(404, '未找到页面')
        client = self.headers.get('X-Client', '')
        pair = self.headers.get('X-Pair','')
        if (not re.fullmatch('[0-9a-f]{32}',client) or not pair.isascii()
                or not secrets.compare_digest(pair, session.pair)):
            raise Failed(403, '二维码已更新，请重新扫码')
        identity = (self.client_address[0], client)
        if url.path == '/claim':
            session.claim(identity)
            return self.reply(200, {'ok':True})
        q = {k:v[0] for k,v in parse_qs(url.query, max_num_fields=8).items()}
        if 'Transfer-Encoding' in self.headers or len(self.headers.get_all('Content-Length', [])) != 1:
            raise Failed(400, '请重新选择照片')
        length = int(self.headers['Content-Length'])
        if not 0 < length <= MAX_BYTES:
            raise Failed(413, '单张照片需在 80 MB 以内')
        key = q.get('item', '')
        quality = q.get('quality', 'hd')
        if not re.fullmatch('[0-9a-f]{32}',key) or quality not in ('hd','fast'):
            raise Failed(400, '请重新选择照片和画质')
        mtime = int(q.get('mtime',0))
        if not 0 <= mtime < 32503680000000:
            mtime = 0
        session.begin(identity, quality)
        self.reading_body = True
        try:
            buf = bytearray()
            start = time.monotonic()
            while len(buf) < length:
                session.ensure_active()
                if time.monotonic()-start > 300:
                    raise Failed(408, '传输超时，请重试')
                chunk = self.rfile.read(min(131072, length-len(buf)))
                if not chunk:
                    raise Failed(400, '照片传输中断，请重试')
                buf.extend(chunk)
                session.percent = len(buf)*100//length
        except Exception:
            session.end()
            raise
        with session.lock:
            try:
                result = session.commit(key, q.get('name','')[:255], buf, mtime, quality, q.get('taken','')[:19])
            finally:
                session.end()
        self.reply(200, result)

    def do_GET(self):
        try:
            try:
                self.dispatch()
            except Failed as e:
                self.reply(e.code, {'error':e.message})
            except (ConnectionError, TimeoutError):
                pass
            except OSError:
                self.reply(500, {'error':'保存失败，请检查电脑上的剩余空间'})
            except Exception:
                self.reply(400, {'error':'无法处理这张照片，请使用 JPG、PNG 或 HEIC 等图片'})
        except OSError:
            pass

    do_POST = do_GET


class Session:
    def __init__(self, pid, revision, first, ip):
        self.pid, self.revision, self.first = pid, revision, first
        self.sid = secrets.token_hex(16)
        self.pair = secrets.token_urlsafe(24)
        self.lock = RLock()
        self.client = None
        self.receipts, self.recent = {}, []
        self.hd = self.fast = self.duplicates = 0
        self.active, self.busy, self.percent = True, '', 0
        self.last_seen = time.monotonic()
        self.deadline = self.last_seen+PAIR_SECONDS
        self.server = UploadServer((ip,0), Upload)
        self.server.session = self
        self.host = f'{ip}:{self.server.server_port}'
        self.origin = 'http://' + self.host
        self.url = self.origin + '/#' + self.pair
        self.thread = Thread(target=self.listen, daemon=True)

    def listen(self):
        try:
            while self.live():
                self.server.handle_request()
        finally:
            self.server.server_close()
            with self.lock:
                self.active = False

    def live(self):
        with self.lock:
            now = time.monotonic()
            if now >= self.deadline or now-self.last_seen > 90:
                self.active = False
            return self.active

    def ensure_active(self):
        if not self.live():
            raise Failed(410, '本次接收已结束，请在电脑上重新打开扫码导入')

    def verify(self, client):
        self.ensure_active()
        if self.client and self.client != client:
            raise Failed(409, '已连接另一部手机。请在电脑上重新配对。')

    def claim(self, client):
        with self.lock:
            self.verify(client)
            self.client = client
            self.deadline = time.monotonic()+IDLE_SECONDS

    def begin(self, client, quality):
        with self.lock:
            self.verify(client)
            if not self.client:
                raise Failed(403, '请先扫码连接电脑')
            if self.busy:
                raise Failed(429, '请稍后再传下一张')
            self.busy, self.percent = quality, 0
            self.deadline = time.monotonic()+IDLE_SECONDS

    def commit(self, key, name, raw, mtime, quality, taken):
        with self.lock:
            self.ensure_active()
            if key in self.receipts:
                return self.receipts[key]
            try:
                self.revision, n = db.append_mobile(self.pid, self.revision, self.first, name,
                                                    raw, mtime, quality, taken)
            except ValueError as e:
                if str(e).startswith('作品已在别处修改'):
                    self.active = False
                    raise Failed(410, str(e)) from e
                raise Failed(400, '照片无法读取，请检查文件格式和尺寸') from e
            if n is None:
                self.duplicates += 1
            else:
                self.recent = (self.recent+[n])[-5:]
                if quality == 'hd':
                    self.hd += 1
                else:
                    self.fast += 1
            self.receipts[key] = dict(ok=True, duplicate=n is None)
            return self.receipts[key]

    def end(self):
        with self.lock:
            self.busy = ''
            self.deadline = time.monotonic()+IDLE_SECONDS

    def status(self):
        with self.lock:
            active = self.live()
            self.last_seen = time.monotonic()
            return dict(sid=self.sid, active=active, paired=self.client is not None,
                        seconds=max(0, math.ceil(self.deadline-self.last_seen)) if active else 0,
                        hd=self.hd, fast=self.fast, duplicates=self.duplicates, recent=self.recent,
                        busy=self.busy, percent=self.percent, revision=self.revision)

    def close(self, force=True):
        with self.lock:
            if self.busy and self.live() and not force:
                return self.status()
            self.active = False
        if self.thread.is_alive():
            self.thread.join(timeout=2)
        else:
            self.server.server_close()
        return self.status()


class Receiver:
    def __init__(self):
        self.lock = RLock()
        self.current = None
        self.addresses = lan_address.addresses

    def start(self, pid, revision, address=''):
        import segno
        with self.lock:
            choices = self.addresses()
            db.check(choices, '未找到局域网地址。请把电脑和手机连到同一个 Wi-Fi 后重试。')
            ip = address or choices[0]
            db.check(ip in choices, '当前网络已改变，请重新连接')
            if self.current:
                self.current.close()
                self.current = None
            with db.LOCK:
                state = db.get(pid)
                db.check(state['revision'] == revision, '作品已更新，请重新打开作品后再试')
            try:
                session = Session(pid, revision, len(state['shots']), ip)
            except OSError as e:
                raise ValueError('无法在此网络接收照片，请换一个本机地址或重新连接 Wi-Fi。') from e
            try:
                qr = segno.make_qr(session.url, error='m').png_data_uri(scale=8, border=4)
                session.thread.start()
            except Exception:
                session.close()
                raise
            self.current = session
            return dict(session.status(), qr=qr, addresses=choices, address=ip)

    def check_session(self, pid, sid):
        session = self.current
        db.check(session and session.pid==pid and session.sid==sid, '接收已结束，请重新打开扫码导入')
        return session

    def status(self, pid, sid):
        with self.lock:
            return self.check_session(pid, sid).status()

    def stop(self, pid, sid, force=False):
        with self.lock:
            session = self.check_session(pid, sid)
            return session.close(force)

    def close(self):
        with self.lock:
            if self.current:
                self.current.close()
                self.current = None
