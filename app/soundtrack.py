"""User-selected music from public catalogs or an explicit website download."""
from __future__ import annotations
import array
import hashlib
import json
import re
import secrets
import subprocess
import threading
from functools import lru_cache
from http.client import HTTPException
from pathlib import Path
from urllib import parse, request

if __package__:
    from . import studio as db
    from .encoder import find_ffmpeg, HIDDEN
else:
    import studio as db
    from encoder import find_ffmpeg, HIDDEN

SONGS = Path(__file__).parent / 'songs'
WOODWARD = 'https://www.joshwoodward.com/'
INCOMPETECH = 'https://incompetech.com/music/royalty-free/mp3-royaltyfree/'
LICENSE = 'https://creativecommons.org/licenses/by/4.0/'
LIMIT = 60
# Prevent simultaneous requests for a track from downloading it twice.
DOWNLOAD_LOCKS = [threading.Lock() for _ in range(16)]
MAX_SIZE = 32 * 1024 * 1024
SITE = '下歌宝'
SITE_HOME = 'https://www.xiagebao.com/'


def site_track(key, name, source):
    # The name is for display only. Web content never chooses a local path,
    # a URL for the server to fetch or the licensing terms for a recording.
    name = re.sub(r'[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]', '', str(name or ''))
    title = ' '.join(name.split())[:160] or '下歌宝歌曲'
    if not isinstance(source, str) or not re.fullmatch(r'https://www\.xiagebao\.com/music/[0-9]{1,24}',source):
        source = SITE_HOME
    return dict(key=key,title=title,name=title,artist='',source=source,provider=SITE)


def bundled():
    return db.read(SONGS / 'catalog.json')


def cache():
    return db.LIBRARY.parent / '音乐缓存'


def cached_song(key):
    if not isinstance(key,str) or not re.fullmatch(r'[0-9a-f]{32}\.mp3',key):
        return
    try:
        dest = cache()/key
        data = db.read(dest.with_suffix('.json'))
        size = dest.stat().st_size
        if (data['key']==key and 0<size<=MAX_SIZE and size==data.get('size',size)
                and 4<=data['length']<899 and 0<=data['cue']<data['length']):
            if key in online():
                item = online()[key][0]
            elif data.get('provider') == SITE:
                item = site_track(key,data['name'],data.get('source',''))
            else:
                return
            return dict(item,length=data['length'],cue=data['cue'],saved=True)
    except (OSError,KeyError,TypeError,ValueError):
        pass


def cached():
    return [song for f in cache().glob('*.json') if (song:=cached_song(f.stem+'.mp3'))]


def receive(inbox, token, name, source=''):
    """Accept one completed download from the desktop picker. Never edit a project here."""
    db.check(inbox is not None and isinstance(token,str) and re.fullmatch('[0-9a-f]{32}',token),
             '下载已过期，请重新选歌')
    file = inbox / (token + '.mp3')
    db.check(file.is_file() and not file.is_symlink() and file.resolve().parent==inbox.resolve(),
             '下载未完成，请回到下歌宝重试')
    try:
        db.check(0 < file.stat().st_size <= MAX_SIZE,'请选择不超过 32 MB 的 MP3 歌曲')
        with file.open('rb') as f:
            payload = f.read(MAX_SIZE+1)
        db.check(len(payload)<=MAX_SIZE and (payload.startswith(b'ID3') or
                 (len(payload)>=2 and payload[0]==255 and payload[1]&224==224)),
                 '收到的文件不是有效的 MP3 歌曲，请回到下载页重试')
        key = hashlib.sha256(b'xiagebao\x00'+payload).hexdigest()[:32]+'.mp3'
        with DOWNLOAD_LOCKS[int(key[0],16)]:
            existing = cached_song(key)
            if existing:
                return existing
            song = site_track(key,name,source)
            song.update(analyze(file),saved=True)
            root = cache()
            root.mkdir(exist_ok=True,parents=True)
            dest = root/key
            # The temp profile and Windows Videos folder can be on different drives.
            temp = root/(secrets.token_hex(16)+'.part')
            try:
                temp.write_bytes(payload)
                temp.replace(dest)
                db.write(dest.with_suffix('.json'),dict(song,size=len(payload)))
            finally:
                temp.unlink(missing_ok=True)
            return song
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise ValueError('无法读取这首歌，请检查存储空间或重试') from exc
    finally:
        file.unlink(missing_ok=True)


def path(project, key):
    if not isinstance(key,str) or not re.fullmatch(db.MUSIC,key):
        return None
    for p in (SONGS/key, cache()/key, project/'audio'/key):
        if p.is_file():
            return p


def selected(p, seconds):
    # A legacy automatic choice must stay silent even for a raw backup.
    if p.get('autoMusic'):
        return None
    current = p.get('music')
    if current:
        for item in bundled():
            if item['key']==current['key']:
                return item
        return cached_song(current['key']) or {'name':current.get('name','原作品配乐'), 'key':current['key']}


def offset(song, seconds):
    if not song or not song.get('cue') or seconds >= song['length']*.8:
        return 0
    return round(max(0,min(song['length']-seconds-1, song['cue']-min(8,seconds*.3))),3)


def credit(song):
    if not song or not song.get('licenseURL'):
        return ''
    if song.get('provider') == 'Incompetech':
        text = (f'"{song["title"]}" Kevin MacLeod (incompetech.com)\n'
                f'Licensed under Creative Commons: By Attribution 4.0 License\n{LICENSE}\n{song["source"]}\n')
    else:
        text = (f"{song['title']} — {song['artist']}  |  {song['source']}\n"
                f"{song['license']}  {song['licenseURL']}\n")
    return (text + "Adapted for video: transcoding, excerpt or loop, fades.  音频已按片长转码、剪辑或循环并淡入淡出。")


def analyze(file):
    """Decode mono samples and locate a sustained, clear phrase away from the intro."""
    proc = subprocess.run([find_ffmpeg(),'-nostdin','-v','error','-protocol_whitelist','file',
                           '-f','mp3','-i',file,'-t','900','-vn','-ac','1','-ar','2000',
                           '-f','s16le','pipe:1'], stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          creationflags=HIDDEN, timeout=35)
    samples=array.array('h',proc.stdout)
    length=len(samples)/2000
    db.check(not proc.returncode and 4 <= length < 899, '此音频无法解码或时长不适合，请换一首')
    levels=[]
    for i in range(int(length)):
        block=samples[i*2000:i*2000+2000]
        levels.append((sum(n*n for n in block)/2000)**.5)
    start=int(length*.13)
    end=min(int(length*.72),len(levels)-9)
    def score(i):
        interval=levels[i:i+9]
        return sum(interval)+4*min(interval)-max(interval)
    cue=max(range(start,end),key=score)+1 if start<end else 0
    return {'cue':cue, 'length':round(length,3)}


def allowed(url):
    """Accept only official HTTPS pages and MP3s, including after a redirect."""
    if not isinstance(url,str) or '..' in url or re.search(r'[\x00-\x20\x7f]',url):
        return False
    if url.startswith(WOODWARD):
        return bool(re.fullmatch(r'song/[A-Za-z0-9]+|mp3/[A-Za-z0-9_-]+\.mp3',url[len(WOODWARD):]))
    if url.startswith(INCOMPETECH):
        name = url[len(INCOMPETECH):]
        return bool(re.fullmatch(r"[A-Za-z0-9_'.,()&! -]+\.mp3",parse.unquote(name))
                    and parse.quote(parse.unquote(name),safe='') == name)
    return False


class SafeRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        db.check(allowed(newurl) and parse.urlsplit(req.full_url).netloc == parse.urlsplit(newurl).netloc,
                 '音乐地址已变更，请换一首')
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def fetch(url, cap):
    db.check(allowed(url),'音乐来源无效')
    headers = {'User-Agent':'Rixu/1.2.5 (desktop photo video editor)'}
    with request.build_opener(SafeRedirect).open(request.Request(url,headers=headers),timeout=15) as res:
        size = res.headers.get('Content-Length')
        db.check(not size or (size.isdigit() and int(size) <= cap), '文件过大，请换一首')
        payload = res.read(cap + 1)
    db.check(0 < len(payload) <= cap and (not size or len(payload) == int(size)),
             '未能完整获取音乐，请重试或换一首')
    return payload


@lru_cache(maxsize=1)
def online():
    # Only non-production songs from joshwoodward.com, matched to its sitemap.
    # Incompetech rows come from /music/royalty-free/pieces.json (CC BY 4.0).
    # Keep searches local. Only the selected song is requested from its author.
    catalog = db.read(SONGS/'online.json')
    songs = {}
    for provider,artist,rows in (('官网','Josh Woodward',catalog['woodward']),
                                 ('Incompetech','Kevin MacLeod',catalog['incompetech'])):
        for title,slug,length,tags in rows:
            url = (WOODWARD+'song/'+slug if provider == '官网' else INCOMPETECH+parse.quote(slug,safe=''))
            if not allowed(url):
                continue
            key = hashlib.sha256(url.encode()).hexdigest()[:32]+'.mp3'
            item = dict(key=key,title=title,artist=artist,name=title+' · '+artist,source=url,
                        license='CC BY 4.0',licenseURL=LICENSE,length=length,provider=provider)
            songs[key] = (item,tags)
    return songs


def search(query, *, browse=False, page=0, scope=None):
    query=' '.join(str(query or '').split())[:80].casefold()
    local = {t['key']:t for t in bundled()+cached()}
    if not query and not browse:
        return dict(items=list(local.values()),warning='')
    terms={'民谣':'folk','舒缓':'slow','吉他':'guitar','钢琴':'piano','海边':'ocean','英文':'english',
           '旅行':'travel','轻音乐':'instrumental','慢歌':'slow','夏天':'summer','安静':'calm','日落':'sunset',
           '纯音乐':'instrumental','小提琴':'violin','爵士':'jazz','钢琴曲':'piano','欢快':'bright'}
    q=terms.get(query,query).replace('’',"'")
    words=q.split()
    songs=online()
    matches=[]
    for key in dict.fromkeys([*local,*songs]):
        item, tags = songs.get(key,(None,'folk english acoustic guitar slow'))
        item = local.get(key,item)
        if scope=='saved' and not item.get('saved'):
            continue
        if scope=='catalog' and not item.get('licenseURL'):
            continue
        if item.get('provider')==SITE:
            tags=''
        name = item['name'].casefold()
        if item.get('provider')==SITE and query in name:
            rank=0
        elif query in terms and q in tags:
            rank=0
        elif item['title'].casefold() == q:
            rank=0
        elif q in name or q in name.replace(' ',''):
            rank=1
        elif all(t in name+' '+tags for t in words):
            rank=2
        else:
            continue
        matches.append((rank,item))
    matches.sort(key=lambda pair:pair[0])
    start = max(0,page)*LIMIT
    end = start+LIMIT
    return dict(items=[dict(t) for _,t in matches[start:end]],warning='',
                total=len(matches),more=end<len(matches))


def download_url(song):
    if song['provider']=='Incompetech':
        return song['source']
    # Recheck the machine-readable license and artist on the individual song
    # page before requesting its audio. Do not follow arbitrary embedded links.
    error='无法确认这首歌的来源或授权，请换一首'
    page=fetch(song['source'],1024*1024).decode('utf-8','replace')
    schema=re.search(r'<script type="application/ld\+json">(.+?)</script>',page,re.S)
    audio=re.search(r'<audio\b[^>]*\bsrc="([^"]+)"',page)
    db.check(schema and audio,error)
    try:
        info=json.loads(schema[1])
        db.check(info['@type']=='MusicRecording' and info['license']==LICENSE
                 and info['name']==song['title'] and info['byArtist']['name']==song['artist']
                 and info['url']==song['source'] and audio[1].startswith(WOODWARD+'mp3/')
                 and allowed(audio[1]),error)
    except (KeyError,TypeError,json.JSONDecodeError) as exc:
        raise ValueError(error) from exc
    return audio[1]


def prepare(key):
    db.check(isinstance(key,str) and re.fullmatch(db.MUSIC,key),'请重新搜索歌曲')
    for song in bundled():
        if song['key']==key:
            return song
    with DOWNLOAD_LOCKS[int(key[0],16)]:
        ready = cached_song(key)
        if ready:
            return ready
        db.check(key in online(),'歌曲已不在电脑上，请重新搜索下载')
        return _download(key)


def _download(key):
    song=dict(online()[key][0])
    root=cache()
    tmp=root/(secrets.token_hex(16)+'.part')
    try:
        payload=fetch(download_url(song),MAX_SIZE)
        db.check(payload.startswith(b'ID3') or (len(payload)>=2 and payload[0]==255 and payload[1]&224==224),
                 '未收到有效的 MP3 文件，请换一首')
        root.mkdir(exist_ok=True,parents=True)
        tmp.write_bytes(payload)
        song.update(analyze(tmp),saved=True)
        dest=root/key
        tmp.replace(dest)
        db.write(dest.with_suffix('.json'),dict(song,size=len(payload)))
        return song
    except (OSError,HTTPException,subprocess.TimeoutExpired) as exc:
        raise ValueError('暂时无法获取此曲，请检查网络或换一首') from exc
    finally:
        tmp.unlink(missing_ok=True)
