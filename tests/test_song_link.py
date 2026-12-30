"""Exercise real HTTP parsing over in-memory TLS substitutes, without network or user data."""
import io
import json
from pathlib import Path
import socket
import ssl
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from app import main, song_link as links, soundtrack, studio as db


def address(ip='93.184.216.34'):
    family = socket.AF_INET6 if ':' in ip else socket.AF_INET
    return (family, socket.SOCK_STREAM, socket.IPPROTO_TCP, '',
            (ip, 443, 0, 0) if family == socket.AF_INET6 else (ip, 443))


def reply(body=b'ID3music', headers='Content-Type: audio/mpeg', status=200):
    return f'HTTP/1.1 {status} Example\r\n{headers}\r\n\r\n'.encode() + body


class SongLinkTests(unittest.TestCase):
    link = 'https://media.example.com:443/track.mp3?signature=private-value'

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.inbox = root / 'music-inbox'
        self.enterContext(patch.object(db, 'LIBRARY', root / '作品'))
        self.decode = self.enterContext(patch.object(soundtrack, 'analyze', return_value=dict(length=42, cue=2)))
        self.lookup = self.enterContext(patch.object(socket, 'getaddrinfo', return_value=[address()]))
        self.raw = self.enterContext(patch.object(socket, 'socket')).return_value.__enter__.return_value
        self.context = self.enterContext(patch.object(ssl, 'create_default_context')).return_value
        self.tls = self.context.wrap_socket
        self.transactions = []

    def respond(self, *responses):
        self.transactions = []
        for response in responses:
            wire = MagicMock()
            wire.makefile.return_value = io.BytesIO(response)
            self.transactions.append(wire)
        self.tls.side_effect = self.transactions

    def post(self, desktop=True, **body):
        data = json.dumps(body).encode()
        server = SimpleNamespace(server_port=4321)
        if desktop:
            server.song_inbox = self.inbox
        editor = SimpleNamespace(path=main.PREFIX + 'song-link', rfile=io.BytesIO(data), server=server,
                                 headers={'Host': '127.0.0.1:4321', 'Content-Length': str(len(data))},
                                 answer=lambda result: result)
        return main.Editor.dispatch(editor, True)

    def test_explicit_desktop_import_uses_validated_address_and_keeps_film_silent(self):
        pid = db.new('测试')
        self.respond(reply(), reply())
        result = self.post(link=self.link, name='海风')
        self.lookup.assert_called_once()
        self.raw.connect.assert_called_once_with(('93.184.216.34', 443))
        self.tls.assert_called_once_with(self.raw, server_hostname='media.example.com')
        request = self.transactions[0].sendall.call_args.args[0]
        self.assertIn(b'GET /track.mp3?signature=private-value HTTP', request)
        self.assertIn(b'Host: media.example.com\r\n', request)
        self.assertNotIn(b'Cookie:', request)
        self.assertNotIn(b'Referer:', request)
        self.assertEqual(result['source'], soundtrack.SITE_HOME)
        self.assertEqual(result['name'], '海风')
        self.assertEqual(result, self.post(link=self.link))
        self.decode.assert_called_once()
        self.assertIsNone(db.get(pid)['project']['music'])
        self.assertEqual(list(self.inbox.iterdir()), [])
        for path in soundtrack.cache().glob('*.json'):
            self.assertNotIn('private-value', path.read_text(encoding='utf8'))
            self.assertNotIn('media.example.com', path.read_text(encoding='utf8'))

    def test_browser_and_simultaneous_transfers_are_refused(self):
        with self.assertRaisesRegex(ValueError, 'Windows'):
            self.post(desktop=False, link=self.link)
        with links._BUSY, self.assertRaisesRegex(ValueError, '正在接收'):
            self.post(link=self.link)
        self.lookup.assert_not_called()

    def test_bad_addresses_never_reach_network(self):
        for link in (None, [], 'file:///song.mp3', 'http://media.example.com/song.mp3',
                     'https://example.com:80/x', 'https://example.com@media.example.com/file.mp3',
                     'https://localhost/song.mp3', 'https://test.local/song.mp3',
                     'https://127.0.0.1/x', 'https://[::ffff:127.0.0.1]/x', 'https://2130706433/x',
                     'https://pan.quark.cn/s/example', 'https://example.com/\r\nsong.mp3'):
            with self.subTest(link=link), self.assertRaises(ValueError):
                self.post(link=link)
        self.lookup.assert_not_called()
        self.raw.connect.assert_not_called()

    def test_all_dns_answers_must_be_public(self):
        for ip in ('127.0.0.1', '10.10.10.10', '169.254.169.254', '168.63.129.16', '100.100.100.200',
                   '192.168.0.1', '224.0.0.1', '192.0.2.1', '::1', '::ffff:93.184.216.34',
                   '2002:7f00:1::', '64:ff9b::a9fe:a9fe', 'fc00::1', 'fe80::1', '2001:db8::1'):
            self.lookup.return_value = [address(), address(ip)]
            with self.subTest(ip=ip), self.assertRaises(ValueError):
                self.post(link=self.link)
        self.raw.connect.assert_not_called()

    def test_fake_ip_requires_consistent_proxy_mapping_and_validates_original_host(self):
        virtual = address('198.18.1.17')
        for other in (virtual, address(), address('10.1.1.1')):
            self.lookup.side_effect = [[virtual], [other]]
            with self.assertRaises(ValueError):
                self.post(link=self.link)
        self.raw.connect.assert_not_called()
        self.lookup.side_effect = [[virtual], [address('198.18.1.18')]]
        self.respond(reply())
        self.post(link=self.link)
        self.raw.connect.assert_called_once_with(('198.18.1.17', 443))
        self.tls.assert_called_once_with(self.raw, server_hostname='media.example.com')

    def test_redirect_rechecks_dns_even_on_same_host(self):
        self.respond(reply(b'', 'Location: /final.mp3', 302))
        self.lookup.side_effect = [[address()], [address('127.0.0.1')]]
        with self.assertRaises(ValueError):
            self.post(link=self.link)
        self.assertEqual(self.lookup.call_count, 2)
        self.assertEqual(self.raw.connect.call_count, 1)

    def test_redirect_to_cdn_does_not_forward_headers_or_query(self):
        self.respond(reply(b'', 'Location: https://cdn.example.org/file\r\nSet-Cookie: test=1', 307), reply())
        result = self.post(link=self.link, name=self.link)
        request = self.transactions[1].sendall.call_args.args[0]
        self.assertIn(b'Host: cdn.example.org', request)
        for marker in (b'Cookie:', b'private-value', b'Referer:'):
            self.assertNotIn(marker, request)
        self.assertTrue(result['name'].startswith('下歌宝歌曲 · '))
        self.assertNotIn('private-value', str(result))

    def test_redirect_limits_scheme_and_share_pages(self):
        for target in ('http://example.com/file.mp3', 'https://pan.quark.cn/s/test', '/again'):
            self.respond(*[reply(b'', 'Location: ' + target, 302)] * 5)
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.post(link=self.link)
            self.transactions[4].sendall.assert_not_called()

    def test_download_endpoint_must_indicate_mp3_and_never_supplies_the_title(self):
        url = 'https://cdn.example.org/download?id=42'
        generic = 'Content-Type: application/octet-stream'
        self.respond(reply(headers=generic),
                     reply(headers=generic + '\r\nContent-Disposition: attachment; filename="private-value.mp3"'))
        with self.assertRaises(ValueError):
            self.post(link=url)
        result = self.post(link=url, name='a' * 32)
        self.assertTrue(result['name'].startswith('下歌宝歌曲 · '))
        self.assertNotIn('private-value', str(result))

    def test_html_bad_lengths_and_oversize_are_rejected_before_decoding(self):
        for data in (reply(b'<html>'), reply(headers='Content-Type: text/html'),
                     reply(headers='Content-Length: 9'), reply(headers='Content-Length: 10'),
                     reply(headers='Content-Encoding: gzip'), reply(b'ID3' + b'x' * 10), reply(status=403)):
            self.respond(data)
            with self.subTest(response=data), patch.object(soundtrack, 'MAX_SIZE', 9), self.assertRaises(ValueError):
                self.post(link=self.link)
        self.decode.assert_not_called()
        self.assertFalse(self.inbox.exists())

    def test_deadline_tls_error_and_signed_query_are_private(self):
        with patch.object(links, '_SECONDS', 0), self.assertRaisesRegex(ValueError, '超时'):
            self.post(link=self.link)
        self.tls.side_effect = ssl.SSLCertVerificationError(self.link)
        with self.assertRaises(ValueError) as caught:
            self.post(link=self.link)
        self.assertNotIn('private-value', str(caught.exception))
        self.decode.assert_not_called()

    def test_decode_failure_cleans_up_single_file(self):
        self.respond(reply(headers='Content-Type: application/octet-stream'))
        self.decode.side_effect = ValueError('音频无效')
        with self.assertRaisesRegex(ValueError, '音频无效'):
            self.post(link=self.link)
        self.assertEqual(list(self.inbox.iterdir()), [])
        self.assertFalse(soundtrack.cache().exists())
