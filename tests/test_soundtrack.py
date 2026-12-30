"""Music tests use the shipped catalogs, no internet and no real projects."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import soundtrack as music, studio as db


class SoundtrackTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(db,'LIBRARY',self.root/'作品'))
        self.web = self.enterContext(patch.object(music,'fetch',side_effect=AssertionError('unexpected network')))

    def test_no_selection_stays_silent_at_any_length_including_legacy_auto(self):
        for project in ({}, {'autoMusic':False}, {'autoMusic':True}, {'music':None}):
            for seconds in (0,10,58,125,182,245,1000):
                self.assertIsNone(music.selected(project,seconds))
        self.web.assert_not_called()

    def test_only_manually_selected_music_is_used(self):
        songs = music.bundled()
        self.assertEqual(len(songs),5)
        for i,seconds in enumerate([10,58,125,182,245]):
            song = music.selected({'music':songs[i]},seconds)
            self.assertEqual(song,songs[i])
            self.assertEqual(music.prepare(song['key']),song)
            self.assertTrue(music.path(self.root,song['key']).is_file())
            self.assertLessEqual(music.offset(song,seconds)+seconds,song['length'])
            self.assertIn(song['source'],music.credit(song))
        self.assertEqual(music.selected({'music':songs[0]},1000),songs[0])
        self.assertEqual(music.offset(songs[-1],1000),0)
        self.assertEqual(music.selected({'music':songs[-1]},10),songs[-1])
        self.web.assert_not_called()

    def test_local_search_matches_both_catalogs_and_keeps_builtins_first(self):
        self.assertEqual(music.search('')['items'],music.bundled())
        self.assertEqual(music.search('舒缓')['items'][:5],music.bundled())
        for artist in ('Josh Woodward','Kevin MacLeod'):
            items = music.search(artist.lower())['items']
            self.assertTrue(items)
            self.assertTrue(all(s['artist']==artist for s in items))
        item = music.search('  CiPHer ')['items'][0]
        self.assertTrue(item['source'].endswith('/Cipher2.mp3'))
        self.assertIn('Kevin MacLeod (incompetech.com)',music.credit(item))
        self.assertEqual(music.search('morning BLUE')['items'][0]['title'],'Morning Blue')
        self.assertTrue(music.search('钢琴')['items'])
        self.assertFalse(music.search('No such track abcdefg')['items'])
        self.web.assert_not_called()

    def test_only_known_https_urls(self):
        self.assertGreater(len(music.online()),1500)
        for track,_ in music.online().values():
            self.assertTrue(music.allowed(track['source']))
            self.assertEqual(track['licenseURL'],music.LICENSE)
        for url in ('file:///C:/track.mp3','https://example.org/audio.mp3',
                    music.WOODWARD+'mp3/../file.mp3',music.INCOMPETECH+'%2Fbad.mp3',
                    music.INCOMPETECH+'song.mp3?redirect=bad',music.WOODWARD+'mp3/file.m3u8'):
            self.assertFalse(music.allowed(url))
        for invalid in ('a'*32+'.mp3','../file.mp3','http://invalid.test/a.mp3',None):
            with self.assertRaises(ValueError):
                music.prepare(invalid)
        self.web.assert_not_called()

    def test_song_page_checks_author_license_and_audio_origin(self):
        song=music.search('Circles')['items'][0]
        sound=music.WOODWARD+'mp3/JoshWoodward-Circles.mp3'
        info={'@type':'MusicRecording','license':music.LICENSE,'name':song['title'],
              'byArtist':{'name':song['artist']},'url':song['source']}
        def page(metadata,src):
            return (f'<script type="application/ld+json">{json.dumps(metadata)}</script>'
                    f'<audio controls src="{src}"></audio>').encode()
        self.web.side_effect=None
        self.web.return_value=page(info,sound)
        self.assertEqual(music.download_url(song),sound)
        for meta,url in ((dict(info,license='restricted'),sound),
                         (dict(info,name='unrelated'),sound),
                         (dict(info,byArtist={'name':'unknown'}),sound),
                         (info,'https://example.org/track.mp3')):
            self.web.return_value=page(meta,url)
            with self.assertRaises(ValueError):
                music.download_url(song)

    def test_first_use_verifies_audio_once_and_reuses_across_projects(self):
        key=music.search('Carefree')['items'][0]['key']
        self.web.side_effect=None
        self.web.return_value=b'ID3sample'
        with patch.object(music,'analyze',return_value={'length':205.14,'cue':98}) as decoded:
            with ThreadPoolExecutor(2) as pool:
                a,b=pool.map(music.prepare,[key,key])
            self.assertEqual(a,b)
            decoded.assert_called_once()
        self.web.assert_called_once()
        self.assertTrue(a['saved'])
        self.assertEqual(music.search('Carefree')['items'][0],a)
        self.assertEqual(music.path(self.root,key).read_bytes(),b'ID3sample')
        self.assertEqual(music.selected({'music':{'key':key}},40),a)
        self.assertEqual(music.prepare(key),a)
        self.web.assert_called_once()
        (music.cache()/key).write_bytes(b'')
        self.assertFalse(music.cached())

    def test_bad_download_does_not_create_playable_track(self):
        key=music.search('Carefree')['items'][0]['key']
        self.web.side_effect=None
        for payload in (b'<html>error</html>',b'ID3broken'):
            self.web.return_value=payload
            with patch.object(music,'analyze',side_effect=ValueError('bad audio')):
                with self.assertRaises(ValueError):
                    music.prepare(key)
        self.assertEqual(music.cached(),[])
        self.assertFalse(list(music.cache().glob('*')))

    def test_legacy_track_is_project_scoped(self):
        key='a'*32+'.wav'
        (self.root/'audio').mkdir()
        audio=self.root/'audio'/key
        audio.write_bytes(b'legacy')
        self.assertEqual(music.path(self.root,key),audio)
        self.assertIsNone(music.path(self.root/'other',key))
        self.assertFalse(any(s['key']==key for s in music.search('')['items']))
        self.assertEqual(music.credit(music.selected({'music':{'key':key}},60)),'')


if __name__=='__main__':
    unittest.main()
