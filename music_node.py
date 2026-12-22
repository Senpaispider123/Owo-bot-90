"""Lavalink runs only on loopback, with a fresh password per process."""
import json
import os
import re
import secrets
import subprocess
import time
import threading
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from pathlib import Path
import discord
import catalogs

BASE = 'http://127.0.0.1:2333/v4/'
_key = secrets.token_urlsafe(32)
ready = False


def request(path,body=None,timeout=9):
    return urlopen(Request(BASE+path, data=body, headers={
        'Authorization':_key,'Content-Type':'text/plain'}),timeout=timeout)


def song_title(query):
    words = ' '.join(catalogs.words(query))
    if re.fullmatch(r'kya baat (?:haa|hai|ha|h)(?: (?:by )?bintu pabra)?',words):
        return 'Kya Baat Hai by Bintu Pabra'
    return query


def search(query, video=None, source='ytsearch', probe=False):
    if not ready:
        return []
    term = re.sub(r'\s+by\s+', ' ', query,flags=re.I)
    identifier = 'https://www.youtube.com/watch?v='+video if video else source+':'+term
    with request('loadtracks?'+urlencode({'identifier':identifier})) as response:
        obj=json.loads(response.read(2000000))
    rows = [obj['data']] if obj['loadType']=='track' else obj['data'] if obj['loadType']=='search' else []
    matches=[]
    for row in rows:
        info = row['info']
        if probe:
            print('Pabra search candidate',repr(info['title'][:90]),repr(info['author'][:40]),flush=True)
        if info['isStream'] or not 0<info['length']<=600000:
            continue
        if video and info['identifier']!=video:
            continue
        if not video and not catalogs.matches(term,info['title']+' '+info['author']):
            continue
        if any(encoded==row['encoded'] for _,encoded in matches):
            continue
        matches.append((info['title'][:90]+' · '+info['sourceName'],row['encoded']))
        if len(matches)==2:
            break
    return matches


class Frames(discord.AudioSource):
    def __init__(self, encoded):
        self.decoder=discord.opus.Decoder()
        self.response=request('voice-frames',encoded.encode(),15)
        self.start=[]
        try:
            for _ in range(150):
                pcm=self.next_frame()
                if not pcm:
                    break
                self.start.append(pcm)
                if any(abs(x)>80 for x in memoryview(pcm).cast('h')[::8]):
                    return
            raise ValueError('No audible frames')
        except Exception:
            self.cleanup()
            raise

    def next_frame(self):
        size=int.from_bytes(self.response.read(2),'big')
        if not 0<size<=4096:
            return b''
        data=self.response.read(size)
        if len(data)!=size:
            return b''
        try:
            return self.decoder.decode(data)
        except discord.opus.OpusError as exc:
            raise ValueError('Bad Opus frame') from exc

    def read(self):
        return self.start.pop(0) if self.start else self.next_frame()

    def cleanup(self):
        if hasattr(self,'response'):
            self.response.close()


def run():
    global ready
    env={'PATH':os.environ['PATH'],'MUSIC_PASSWORD':_key,'HOME':'/tmp','LANG':'C.UTF-8'}
    for attempt in range(3):
        proc=subprocess.Popen(['java','-Xmx192m','-XX:ActiveProcessorCount=2','-jar','Lavalink.jar'],
                              cwd='/opt/music',env=env)
        for _ in range(90):
            if proc.poll() is not None:
                break
            try:
                with request('info',timeout=2) as resp:
                    info=json.load(resp)
                print('Music node ready',info['version']['semver'],info['sourceManagers'],flush=True)
                ready=True
                break
            except Exception:
                time.sleep(1)
        if ready and attempt==0:
            marker=Path(os.getenv("RAILWAY_VOLUME_MOUNT_PATH") or "/tmp")/'.voice-kya-baat-1'
            if not marker.exists():
                try:
                    for query in (song_title('kya baat haa by bintu pabra'),'Bintu Pabra'):
                        songs=search(query,source='scsearch',probe=True)
                        print('Music node SoundCloud',query,'results',len(songs),flush=True)
                        for label, encoded in songs:
                            try:
                                audio=Frames(encoded)
                                audio.cleanup()
                                print('Music node SoundCloud audio passed',query,repr(label),flush=True)
                                break
                            except Exception as exc:
                                print('Music node rejected recording',type(exc).__name__,flush=True)
                    marker.touch()
                except Exception as exc:
                    print('Music node sample unavailable',type(exc).__name__,getattr(exc,'code',None),flush=True)
        if not ready and proc.poll() is None:
            proc.terminate()
        proc.wait()
        ready=False
        time.sleep(5)


def start():
    if Path('/opt/music/Lavalink.jar').is_file():
        threading.Thread(target=run,daemon=True).start()
