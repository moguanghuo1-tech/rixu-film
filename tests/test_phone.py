"""Test a disposable, loopback-only upload session. No private data or LAN listener."""
import http.client
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from PIL import Image
from app import lan_address, phone, studio as db


def picture(color, size=(60,40), fmt='JPEG'):
    buf = io.BytesIO()
    Image.new('RGB', size, color).save(buf, fmt)
    return buf.getvalue()


class PhoneTransfer(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(db,'LIBRARY',Path(tmp)/'作品'))
        self.pid = db.new('测试')
        self.session = phone.Session(self.pid, 0, 0, '127.0.0.1')
        self.addCleanup(self.session.close)
        self.session.thread.start()

    def request(self, path, body=b'', client='a', **headers):
        c = http.client.HTTPConnection(self.session.host, timeout=10)
        try:
            h = {'X-Pair':self.session.pair,'X-Client':client*32,'Origin':self.session.origin}
            h.update(headers)
            c.request('POST',path,body,h)
            r = c.getresponse()
            return r.status,json.loads(r.read())
        finally:
            c.close()

    def photo(self, body, key='1', quality='hd', extra='', **headers):
        return self.request('/photo?item='+key*32+'&quality='+quality+extra,body,**headers)

    def test_only_first_client_can_send(self):
        self.assertEqual(self.photo(b'file')[0],403)
        self.assertEqual(self.request('/claim',**{'X-Pair':'wrong'})[0],403)
        self.assertEqual(self.request('/claim',Origin='http://example.invalid')[0],403)
        self.assertEqual(self.request('/claim')[0],200)
        self.assertEqual(self.request('/claim')[0],200)
        self.assertEqual(self.request('/claim',client='b')[0],409)
        self.assertEqual(self.photo(b'file',client='b')[0],409)
        self.assertEqual(self.request('/open')[0],404)
        self.assertEqual(self.request('/export')[0],404)
        self.assertEqual(self.request('/save')[0],404)
        self.assertEqual(db.get(self.pid)['photos'],{})

    def test_bad_file_and_retries(self):
        self.request('/claim')
        self.assertEqual(self.photo(b'not a photo')[0],400)
        self.assertEqual(self.photo(b'',key='2')[0],413)
        self.assertEqual(self.photo(b'bad',quality='other')[0],400)
        data = picture('red')
        accepted = self.photo(data)
        self.assertEqual(accepted,(200,{'ok':True,'duplicate':False}))
        self.assertEqual(self.photo(data),accepted)
        self.assertTrue(self.photo(data,'2')[1]['duplicate'])
        status = self.session.status()
        self.assertEqual((status['hd'],status['fast'],status['duplicates'],status['busy']),(1,0,1,''))
        self.assertEqual(len(db.get(self.pid)['shots']),1)

    def test_resolution_dates_and_order(self):
        self.request('/claim')
        self.assertEqual(self.photo(picture('orange',(3600,900)),extra='&name=20260813.jpg')[0],200)
        self.assertEqual(self.photo(picture('gray',(900,3600)), '2','fast',
                                    '&taken=2026-08-09T09:30:23&name=20260815.jpg')[0],200)
        state = db.get(self.pid)
        self.assertEqual([s['n'] for s in state['shots']],[2,1])
        self.assertEqual(state['photos']['1']['width'],2880)
        self.assertEqual(state['photos']['2']['height'],1600)
        self.assertEqual(state['photos']['2']['stamp'],'2026-08-09T09:30:23')
        p = state['project']
        self.assertEqual((p['start'],p['end'],p['cover']),('2026-08-09','2026-08-13',2))

    def test_stale_editor_changes_are_preserved(self):
        self.request('/claim')
        state=db.get(self.pid)
        state['project']['title']='修改后的标题'
        db.save(self.pid,state)
        self.assertEqual(self.photo(picture('yellow'))[0],410)
        self.assertEqual(db.get(self.pid)['photos'],{})
        self.assertEqual(db.get(self.pid)['project']['title'],'修改后的标题')

    def test_existing_sequence_and_cover_are_untouched(self):
        db.import_photo(self.pid,'20260814.jpg',picture('blue'),0)
        state=db.get(self.pid)
        state['project'].update(theme='film',cover=1)
        state['shots']=[dict(t='s',n=1,d=6.5,c='保留')]
        rev = db.save(self.pid,state)['revision']
        db.append_mobile(self.pid,rev,1,'20260701.jpg',picture('red'),0,'hd','')
        out = db.get(self.pid)
        self.assertEqual(out['shots'][0],state['shots'][0])
        self.assertEqual((out['project']['theme'],out['project']['cover']),('film',1))
        self.assertEqual(out['project']['start'],'2026-07-01')

    def test_timeout_and_close_during_upload(self):
        self.request('/claim')
        client = self.session.client
        self.session.begin(client,'hd')
        self.assertTrue(self.session.close(force=False)['active'])
        self.assertFalse(self.session.close(force=True)['active'])
        with self.assertRaises(phone.Failed):
            self.session.commit('a'*32,'test.jpg',picture('red'),0,'hd','')
        self.assertFalse(db.get(self.pid)['shots'])

    def test_expired_pairing(self):
        self.session.deadline=time.monotonic()-1
        with self.assertRaises(phone.Failed) as e:
            self.session.claim(('127.0.0.1','0'*32))
        self.assertEqual(e.exception.code,410)
        self.assertFalse(self.session.status()['active'])

    @unittest.skipUnless(db.pillow_heif,'HEIC support not installed')
    def test_hd_heic(self):
        self.request('/claim')
        self.assertEqual(self.photo(picture('orange',(96,64),'HEIF'),extra='&name=photo.heic')[0],200)
        self.assertEqual(db.get(self.pid)['photos']['1']['width'],96)


class AddressChoices(unittest.TestCase):
    def test_only_private_ipv4(self):
        for ip in ('192.168.0.15','10.1.2.3','172.31.255.10'):
            self.assertTrue(lan_address.is_lan_ip(ip))
        for ip in ('127.0.0.1','0.0.0.0','::1','169.254.1.1','172.32.0.1','8.8.8.8','bad'):
            self.assertFalse(lan_address.is_lan_ip(ip))

    def test_prefer_physical_networks(self):
        self.assertLess(lan_address._rank(71,'Wi-Fi',True,30),lan_address._rank(6,'Hyper-V',True,1))
        self.assertLess(lan_address._rank(6,'Ethernet',True,30),lan_address._rank(71,'Wi-Fi',False,5))
