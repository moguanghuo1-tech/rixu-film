"""The desktop song picker supplies a single-use capability, never a path or a fetch URL."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app import studio as db, soundtrack as music


class SiteMusicTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(db,'LIBRARY',self.root/'作品'))
        self.enterContext(patch.object(music,'fetch',side_effect=AssertionError('unexpected fetch')))
        self.decode=self.enterContext(patch.object(music,'analyze',return_value={'length':71.3,'cue':6}))
        self.inbox=self.root/'music-inbox'
        self.inbox.mkdir()
        self.token='8'*32
        self.path=self.inbox/(self.token+'.mp3')
        self.src='https://www.xiagebao.com/music/123'
        self.name='海风 - 演唱者'
        self.pid=db.new('海边')

    def receive(self):
        self.path.write_bytes(b'ID3test')
        return music.receive(self.inbox,self.token,self.name,self.src)

    def test_download_does_not_score_a_film(self):
        result=self.receive()
        self.assertFalse(self.path.exists())
        self.assertIsNone(db.get(self.pid)['project']['music'])
        self.assertEqual(music.prepare(result['key']),result)
        self.assertEqual(music.search('海风',browse=True,scope='saved')['items'],[result])
        self.assertEqual(music.search('海风',browse=True,scope='catalog')['items'],[])
        self.assertEqual(music.credit(result),'')
        self.assertEqual(result['source'],self.src)
        self.assertEqual(result['provider'],'下歌宝')
        self.assertNotIn('license',result)
        self.assertEqual(self.receive(),result)
        self.decode.assert_called_once()
        state=db.get(self.pid)
        state['project']['music']=result
        db.save(self.pid,state)
        self.assertEqual(music.selected(db.get(self.pid)['project'],45),result)
        self.assertEqual(music.selected(db.get(self.pid)['project'],1200),result)

    def test_token_is_single_use_and_restricted_to_its_own_inbox(self):
        self.receive()
        for token in (self.token, '../'+self.token,'../../bad',None,{'file':'data'}):
            with self.assertRaises(ValueError):
                music.receive(self.inbox,token,'foo')
        with self.assertRaises(ValueError):
            music.receive(None,self.token,'foo')

    def test_failed_download_leaves_no_song(self):
        for payload in (b'<html>denied',b'ID3bad',b''):
            self.path.write_bytes(payload)
            self.decode.side_effect=ValueError('bad audio')
            with self.assertRaises(ValueError):
                music.receive(self.inbox,self.token,'foo')
            self.assertFalse(self.path.exists())
        self.assertEqual(music.cached(),[])

    def test_no_external_metadata_trust(self):
        self.src='https://example.com/song.mp3'
        self.name='test\r\n\u202egnp'
        result=self.receive()
        self.assertEqual(result['source'],music.SITE_HOME)
        self.assertEqual(result['title'],'testgnp')
        self.assertEqual(result,music.cached_song(result['key']))

    def test_catalog_pages_can_reach_every_track(self):
        titles=set()
        page=0
        while True:
            result=music.search('',browse=True,page=page,scope='catalog')
            previous=len(titles)
            titles.update(item['key'] for item in result['items'])
            self.assertGreater(len(titles),previous)
            if not result['more']:
                break
            page+=1
        self.assertEqual(len(titles),result['total'])
        self.assertGreater(len(titles),1500)
        self.assertEqual(music.search('',browse=True,scope='saved')['total'],0)
