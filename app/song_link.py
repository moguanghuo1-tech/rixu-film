"""Desktop-only, explicit import of one authorized HTTPS MP3 download."""
from contextlib import closing
from hashlib import sha256
from http.client import HTTPSConnection
from ipaddress import ip_address, ip_network
from queue import Empty, Queue
import re
import secrets
import socket
import ssl
import threading
import time
from urllib.parse import quote, urljoin, urlsplit

if __package__:
    from . import soundtrack
else:
    import soundtrack


_BUSY = threading.Lock()
_DNS = threading.Lock()
_SECONDS = 45
_REDIRECTS = 3
_INVALID = '请粘贴已获授权的 HTTPS MP3 文件直链，网页和网盘分享页无法接收。'
_FAILED = '无法下载歌曲，请检查网络、链接有效期或改用浏览器下载。'
_TOO_BIG = '请选择不超过 32 MB 的 MP3 歌曲。'
_BUSY_MSG = '正在接收上一首歌曲，请稍后重试。'
_DOMAIN = re.compile(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}')
_BLOCKED = ('localhost', 'local', 'localdomain', 'internal', 'lan', 'home', 'arpa', 'onion', 'quark.cn')
# Some supported Python versions classify special-use or translated addresses as global.
_EXCLUDED = tuple(map(ip_network, ('192.0.0.0/24', '192.88.99.0/24', '168.63.129.16/32',
                                   '2001::/23', '2002::/16', '3fff::/20')))
_V6_UNICAST = ip_network('2000::/3')
_FAKE_IP = ip_network('198.18.0.0/15')


class _Rejected(ValueError):
    """Only fixed, local messages may cross the HTTP boundary."""


def _target(link):
    if not isinstance(link, str) or not 0 < len(link) <= 8192 or re.search(r'[\x00-\x20\x7f\\]', link):
        raise _Rejected(_INVALID)
    url = urlsplit(link)
    host = url.hostname or ''
    if (url.scheme != 'https' or not 1 <= len(host) <= 253 or not _DOMAIN.fullmatch(host)
            or url.netloc.lower() not in (host, host + ':443')
            or any(host == d or host.endswith('.' + d) for d in _BLOCKED)):
        raise _Rejected(_INVALID)
    path = quote(url.path or '/', safe="/!$&'()*+,-.:;=@_%~")
    if url.query:
        path += '?' + quote(url.query, safe="/?!$&'()*+,-.:;=@_%~")
    return host, path


def _remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError
    return seconds


def _lookup(host, deadline):
    # getaddrinfo has no timeout. Bound both the wait and the number of outstanding calls.
    answers = Queue()

    def lookup():
        try:
            rows = socket.getaddrinfo(host + '.', 443, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
        except Exception:
            rows = []
        finally:
            _DNS.release()
        answers.put(rows)

    if not _DNS.acquire(blocking=False):
        raise _Rejected(_BUSY_MSG)
    try:
        threading.Thread(target=lookup, daemon=True).start()
    except Exception:
        _DNS.release()
        raise
    try:
        rows = answers.get(timeout=min(10, _remaining(deadline)))
    except Empty:
        raise TimeoutError from None
    return rows


def _resolve(host, deadline):
    rows = _lookup(host, deadline)
    # Some Windows TUN proxies map all public names to synthetic IPv4 addresses.
    # Only accept a distinct, consistent mapping for a reference name as well.
    # Do not relax TLS verification, accept mixed ranges or use a second DNS
    # lookup for the connection. This check never sends the pasted URL.
    synthetic = False
    addresses = {ip_address(row[4][0]) for row in rows}
    if len(addresses) == 1 and next(iter(addresses)) in _FAKE_IP:
        reference = 'xiagebao.com' if host == 'www.xiagebao.com' else 'www.xiagebao.com'
        check = {ip_address(row[4][0]) for row in _lookup(reference, deadline)}
        synthetic = len(check) == 1 and check != addresses and next(iter(check)) in _FAKE_IP
    endpoints = []
    for family, _, _, _, addr in rows:
        ip = ip_address(addr[0])
        if (family not in (socket.AF_INET, socket.AF_INET6)
                or (not ip.is_global and not synthetic) or ip.is_multicast or ip.is_reserved
                or (ip.version == 6 and (ip not in _V6_UNICAST or ip.scope_id or addr[3]))
                or any(ip in network for network in _EXCLUDED)):
            raise _Rejected(_INVALID)
        endpoints.append((family, (str(ip), 443)))
    return endpoints


def _connect(host, deadline):
    endpoints = _resolve(host, deadline)
    context = ssl.create_default_context()
    for family, endpoint in endpoints[:6]:
        # Connect only to the validated numeric address. TLS and Host use the original name.
        with socket.socket(family, socket.SOCK_STREAM) as raw:
            raw.settimeout(min(8, _remaining(deadline)))
            try:
                raw.connect(endpoint)
            except OSError:
                continue
            raw.settimeout(min(10, _remaining(deadline)))
            connection = HTTPSConnection(host, context=context)
            connection.auto_open = False  # Never fall back to another DNS lookup.
            connection.sock = context.wrap_socket(raw, server_hostname=host)
            return connection
    raise _Rejected(_FAILED)


def _abort(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def _body(response, path, deadline):
    mime = response.getheader('Content-Type', '').split(';')[0].strip().lower()
    # Some CDNs use a signed /download endpoint and supply a file extension only in the header.
    mp3 = (path.partition('?')[0].lower().endswith('.mp3')
           or (response.headers.get_filename() or '').lower().endswith('.mp3'))
    if (mime not in ('audio/mpeg', 'audio/mp3', 'audio/x-mp3', 'audio/mpeg3')
            and not (mp3 and mime in ('', 'application/octet-stream', 'binary/octet-stream'))):
        raise _Rejected(_INVALID)
    encoding = response.getheader('Content-Encoding', 'identity').strip().lower()
    transfer = response.getheader('Transfer-Encoding', '').strip().lower()
    length = response.getheader('Content-Length')
    if (encoding != 'identity' or transfer not in ('', 'chunked') or
            (length is not None and (transfer or not re.fullmatch('[0-9]{1,12}', length)))):
        raise _Rejected(_INVALID)
    if length and int(length) > soundtrack.MAX_SIZE:
        raise _Rejected(_TOO_BIG)
    payload = bytearray()
    while True:
        _remaining(deadline)
        chunk = response.read1(min(65536, soundtrack.MAX_SIZE + 1 - len(payload)))
        if not chunk:
            break
        payload.extend(chunk)
        if len(payload) > soundtrack.MAX_SIZE:
            raise _Rejected(_TOO_BIG)
    _remaining(deadline)
    if not payload or (length and len(payload) != int(length)):
        raise _Rejected(_FAILED)
    if not (payload.startswith(b'ID3') or (len(payload) >= 2 and payload[0] == 255 and payload[1] & 224 == 224)):
        raise _Rejected(_INVALID)
    return payload


def _download(link):
    deadline = time.monotonic() + _SECONDS
    for hop in range(_REDIRECTS + 1):
        host, path = _target(link)
        with closing(_connect(host, deadline)) as connection:
            # The socket timeout limits idle gaps. Also stop responses that trickle indefinitely.
            alarm = threading.Timer(_remaining(deadline), _abort, (connection.sock,))
            alarm.daemon = True
            alarm.start()
            try:
                connection.request('GET', path, headers={'Accept': 'audio/mpeg, application/octet-stream',
                                                         'Accept-Encoding': 'identity', 'Connection': 'close'})
                with connection.getresponse() as response:
                    if response.status == 200:
                        return _body(response, path, deadline)
                    location = response.getheader('Location')
                    if (response.status not in (301, 302, 303, 307, 308) or not location or hop >= _REDIRECTS
                            or len(location) > 8192 or re.search(r'[\x00-\x20\x7f\\]', location)):
                        raise _Rejected(_FAILED)
                    link = urljoin(link, location)
            except OSError:
                if time.monotonic() >= deadline:
                    raise TimeoutError from None
                raise
            finally:
                alarm.cancel()


def _title(name, payload):
    # Never infer the display name from a path, signed query or other HTTP metadata.
    if (isinstance(name, str) and 0 < len(name.strip()) <= 80
            and not re.search(r'[:/%?&#=\\]|www\.|(?:token|signature|access[_-]?key)\b|[\w-]+\.[a-z]{2,}\b'
                              r'|[a-f0-9]{24,}|[a-z0-9_-]{36,}',
                              name, re.I)):
        return name.strip()
    return '下歌宝歌曲 · ' + sha256(payload).hexdigest()[:6]


def receive(inbox, link, name=None):
    if inbox is None:
        raise ValueError('请使用 Windows 桌面版接收下歌宝歌曲。')
    if not _BUSY.acquire(blocking=False):
        raise ValueError(_BUSY_MSG)
    try:
        try:
            payload = _download(link)
        except _Rejected:
            raise
        except TimeoutError:
            raise ValueError('下载超时，请重试或改用浏览器下载。') from None
        except Exception:
            # Network and URL exceptions may contain signed links. Never log or echo them.
            raise ValueError(_FAILED) from None
        token = secrets.token_hex(16)
        inbox.mkdir(parents=True, exist_ok=True)
        file = inbox / (token + '.mp3')
        stream = file.open('xb')
        try:
            with stream:
                stream.write(payload)
            title = _title(name, payload)
            del payload
            return soundtrack.receive(inbox, token, title)
        finally:
            file.unlink(missing_ok=True)
    finally:
        _BUSY.release()
