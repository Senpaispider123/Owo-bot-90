"""One playback queue per Discord server. No incoming voice is recorded."""
import asyncio
import catalogs
import music_node
from concurrent.futures import ThreadPoolExecutor, wait
import json
from importlib.metadata import version
from http.client import HTTPException
from urllib.request import Request, urlopen
import os
from urllib.parse import urlencode, urlsplit, parse_qs
import aiohttp
import io
import math
import re
import shutil
import subprocess
import tempfile
import time
import wave
from array import array
from collections import deque
from dataclasses import dataclass, field

import discord
from discord.ext import tasks

SOUNDS = {
    "check": (440, 554, 659, 880, 659, 554, 440, 554, 659, 880, 659, 554),
    "chime": (659, 988, 1319),
    "laser": (1400, 1000, 710, 480, 280, 160),
    "win": (523, 659, 784, 1047, 1319),
    "sad": (392, 370, 349, 330),
    "pop": (310, 760),
    "drum": (130, 92, 74, 65),
}
FORMATS = {"mp3":"mp3", "wav":"wav", "ogg":"ogg", "opus":"ogg", "flac":"flac"}
COMMANDS = set("soundcheck join leave play pause resume stop skip volume queue sound tts voicewelcome voice save youtube yt search".split())
GUIDE = ("🎵 **Voice controls** · Join voice, then try `owo soundcheck`.\n"
         "`owo play Song Name` · `owo queue` · `owo skip`\n"
         "`owo pause` · `owo resume` · `owo stop` · `owo volume 50`\n"
         "`owo join` · `owo leave` · `owo tts Hello everyone`\n"
         "**Soundboard** · `owo sound chime` · laser · win · sad · pop · drum\n"
         "**Managers** · `owo voicewelcome on` or `off`\n"
         "`owo play YouTube-link` · Try the video, then other sources.\n"
         "Sources · Lavalink, Audius, Jamendo, Wikimedia Commons, Internet Archive. Try `owo play wiki: Moonlight Sonata`.\n `owo youtube Song Name` opens YouTube separately.")


def tone(name):
    output = io.BytesIO()
    with wave.open(output, 'wb') as w:
        w.setparams((1,2,24000,0,'NONE',''))
        for hz in SOUNDS[name]:
            frames = 1152 if name in ('laser','pop','drum') else 3840
            samples = array('h',(int(12500 * math.sin(math.tau*hz*n/24000)
                        * min(1,n/100) * (1-n/frames)**1.5) for n in range(frames)))
            w.writeframes(samples.tobytes())
    return output.getvalue()


def speech(text):
    # Keep user text out of shell arguments and filter expressions.
    if shutil.which("espeak-ng"):
        return subprocess.run(["espeak-ng","--stdin","--stdout","-s","155"],
                              input=text.encode(),capture_output=True,check=True,timeout=8).stdout
    with tempfile.NamedTemporaryFile() as f:
        f.write(text.encode())
        f.flush()
        return subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i",
            f"flite=textfile={f.name}:voice=slt","-t","25","-f","wav","pipe:1"],
            capture_output=True,check=True,timeout=8).stdout


class AudioPipe(discord.FFmpegPCMAudio):
    def cleanup(self):
        # discord.py 2.7 drops its reference to stdout on normal EOF.
        output = getattr(self, "_stdout", None)
        try:
            super().cleanup()
        finally:
            if output:
                output.close()


def source(data, fmt, volume):
    pcm = AudioPipe(io.BytesIO(data),pipe=True,
        before_options=f"-nostdin -protocol_whitelist pipe,fd -f {fmt} -threads 1",
        options="-loglevel error -vn -sn -dn -t 600")
    return discord.PCMVolumeTransformer(pcm,volume=volume/100)


@dataclass
class Track:
    label: str
    fmt: str
    data: object
    channel: object = None
    alternatives: list = field(default_factory=list)
    fallback_title: str = ''


@dataclass
class Room:
    pending: deque = field(default_factory=deque)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    current: object = None
    volume: int = 70
    idle: float = field(default_factory=time.monotonic)
    last_welcome: float = -100
    last_request: float = -100


API = "https://api.audius.co/v1/"
AGENT = "OwO-Discord-Music/1.0 (https://github.com/Senpaispider123/Owo-bot-90)"


def choose_song(items, query, channel):
    choices = []
    for row in items:
        if (not re.fullmatch('[A-Za-z0-9_-]{1,48}',str(row.get('id') or ''))
                or not row.get('is_streamable') or row.get('is_stream_gated')
                or row.get('is_unlisted') or row.get('is_available') is False
                or row.get('stream_conditions') or (row.get('access') or {}).get('stream') is False
                or not 0 < (row.get('duration') or 0) <= 600):
            continue
        title = row.get('title') or 'Untitled'
        artist = (row.get('user') or {}).get('name') or 'Unknown artist'
        if not catalogs.matches(query,title+' '+artist):
            continue
        label = ' '.join(f'{title[:54]} — {artist[:32]} · Audius'.split())
        label = discord.utils.escape_markdown(discord.utils.escape_mentions(label))
        item = Track(label,'audius',row['id'],channel)
        if title_key(title) == title_key(query):
            return item
        choices.append(item)
    return choices[0] if choices else None


def search_audius(query, channel):
    parts = re.split(r'\s+by\s+',query,maxsplit=1,flags=re.I)
    full = ' '.join(parts)
    for term in dict.fromkeys([full, *parts]):
        params = urlencode({'query':term,'limit':30})
        request = Request(API+'tracks/search?'+params, headers={'User-Agent':AGENT})
        with urlopen(request,timeout=5) as response:
            rows = json.loads(response.read(3000000))['data']
        if len(parts)==2:
            title, artist = parts
            rows = [r for r in rows if catalogs.matches(title,r.get('title') or '')
                    and catalogs.matches(artist,(r.get('title') or '')+' '+((r.get('user') or {}).get('name') or ''))]
            rows.sort(key=lambda r: catalogs.words(r['title'])!=catalogs.words(title))
        match = choose_song(rows,full,channel)
        if match:
            return match
    return None


SEARCH_POOL = ThreadPoolExecutor(max_workers=6, thread_name_prefix='catalog')


def catalog_track(recording, channel):
    title = ' '.join(recording.title.split())[:54]
    artist = ' '.join(recording.artist.split())[:32]
    label = ' — '.join(filter(None,(title,artist))) + ' · ' + recording.provider
    label = discord.utils.escape_markdown(discord.utils.escape_mentions(label))
    return Track(label,'catalog',recording,channel)


def node_tracks(query, channel, video=None, source='ytsearch'):
    return [Track(discord.utils.escape_markdown(discord.utils.escape_mentions(label)),
                  'node',encoded,channel)
            for label,encoded in music_node.search(query,video,source)]


def search_song(query, channel, *, exclude_youtube=False):
    video = youtube_id(query)
    if video:
        direct = next(iter(node_tracks(query,channel,video)),None)
        if direct:
            direct.fallback_title = 'Dollar by G Khan' if video in ('jdCoUCk6Et0','KxW0Xt_KJTM') else direct.label.rsplit(' · ',1)[0]
        return direct
    source, sep, rest = query.partition(':')
    source = source.strip().lower()
    if sep and source in ('audius','wiki','archive','jamendo','soundcloud','youtube'):
        query = rest.strip()
    else:
        source = 'auto'
    query = music_node.song_title(query)
    original = query
    query = re.sub(r'\s+by\s+', ' ', query,flags=re.I)
    if not catalogs.words(query):
        return None
    providers = {'audius':lambda:search_audius(original,channel),
                 'jamendo':lambda:[catalog_track(r,channel) for r in catalogs.jamendo(query)],
                 'wiki':lambda:[catalog_track(r,channel) for r in catalogs.commons(query)],
                 'archive':lambda:[catalog_track(r,channel) for r in catalogs.archive(query)]}
    if music_node.ready:
        providers = {'soundcloud':lambda:node_tracks(original,channel,source='scsearch'),
                     'youtube':lambda:node_tracks(original,channel),**providers}
    if exclude_youtube:
        providers.pop("youtube",None)
    jobs = {k:SEARCH_POOL.submit(fn) for k,fn in providers.items() if source in ('auto',k)}
    if not jobs:
        return None
    # Limit the wait for slower providers.
    done, pending = wait(jobs.values(),timeout=16 if source!='auto' else 5)
    if pending:
        has_result = any(not f.exception() and f.result() for f in done)
        extra, pending = wait(pending,timeout=1 if has_result else 11)
        done.update(extra)
    for future in pending:
        future.cancel()
    options = []
    secondary = []
    successes = 0
    for key,job in jobs.items():
        if job not in done:
            continue
        try:
            items = job.result()
            if key=='audius':
                items = [items] if items else []
            options.extend(items[:1])
            secondary.extend(items[1:2])
            successes += 1
        except Exception as exc:
            print('Catalog unavailable',key,type(exc).__name__,flush=True)
    if not successes:
        raise OSError('Music catalogs unavailable')
    if not options:
        return None
    # Prefer one result from each provider before trying a second recording.
    options.sort(key=lambda x: len(x.label.split(' — ')[0]) if x.fmt=='catalog' else 0)
    first = options[0]
    other = [t for t in options[1:] if t.fmt!=first.fmt or t.fmt=='node' or
             (t.fmt=='catalog' and t.data.provider!=first.data.provider)]
    first.alternatives = (other+[t for t in options[1:] if t not in other]+secondary)[:5]
    return first


class Stream:
    # The FFmpeg feeder thread pulls small chunks as playback advances.
    def __init__(self, track_id):
        if isinstance(track_id,catalogs.Recording):
            url, self.fmt = track_id.url, track_id.fmt
            if not (catalogs.jamendo_url(url) or url.startswith(('https://upload.wikimedia.org/wikipedia/commons/','https://archive.org/download/'))) or self.fmt not in ('ogg','mp3','wav','flac'):
                raise ValueError("Unexpected catalog address or format")
        else:
            if not re.fullmatch('[A-Za-z0-9_-]{1,48}',track_id):
                raise ValueError('Invalid catalog ID')
            url, self.fmt = API+'tracks/'+track_id+'/stream','mp3'
        request = Request(url, headers={'User-Agent':AGENT,'Range':'bytes=0-'})
        self.response = urlopen(request,timeout=20)
        self.stopped = False
        mime = self.response.headers.get_content_type()
        if not (mime.startswith('audio/') or mime in ('application/ogg','application/octet-stream')):
            self.response.close()
            raise ValueError('Stream unavailable')

    def read(self, size):
        try:
            data = b'' if self.stopped else self.response.read(min(size,32768))
        except (OSError,HTTPException,ValueError):
            data = b''
        if not data:
            self.response.close()
        return data


class LiveAudio(AudioPipe):
    def __init__(self, stream):
        self.stream = stream
        self.first_frame = None
        super().__init__(stream,pipe=True,
            before_options=f"-nostdin -protocol_whitelist pipe,fd -f {stream.fmt} -threads 1",
            options="-loglevel error -vn -sn -dn -t 600")

    def _pipe_writer(self, source):
        # Capture stdin before a concurrent stop clears discord.py's references.
        pipe = self._stdin
        try:
            if pipe:
                with pipe:
                    while not source.stopped:
                        chunk = source.read(self.BLOCKSIZE)
                        if not chunk or source.stopped:
                            break
                        pipe.write(chunk)
        except (OSError, ValueError):
            pass  # FFmpeg stopped or the track was skipped.
        finally:
            source.response.close()

    def read(self):
        if self.first_frame:
            data,self.first_frame = self.first_frame,None
            return data
        return super().read()

    def cleanup(self):
        self.stream.stopped = True
        proc = getattr(self,'_process',None)
        writer = getattr(self,'_pipe_writer_thread',None)
        super().cleanup()
        if proc and proc.poll() is None:
            proc.kill()
            proc.wait(timeout=2)
        if writer:
            writer.join(timeout=0.2)


def start_stream(track_id,volume):
    stream = Stream(track_id)
    try:
        audio = LiveAudio(stream)
    except Exception:
        stream.response.close()
        raise
    try:
        audio.first_frame = audio.read()
        if not audio.first_frame:
            raise ValueError("No playable audio")
        return discord.PCMVolumeTransformer(audio,volume=volume/100)
    except Exception:
        audio.cleanup()
        raise


async def prepare(track, volume):
    if track.fmt in ("audius","catalog","node"):
        while True:
            try:
                if track.fmt=='node':
                    pcm=await asyncio.to_thread(music_node.Frames,track.data)
                    return discord.PCMVolumeTransformer(pcm,volume=volume/100)
                return await asyncio.to_thread(start_stream,track.data,volume)
            except (OSError, HTTPException, ValueError):
                if not track.alternatives and track.fallback_title:
                    title,track.fallback_title=track.fallback_title,''
                    fallback=await asyncio.to_thread(search_song,title,track.channel,exclude_youtube=True)
                    if fallback:
                        track.alternatives=[fallback,*fallback.alternatives]
                if not track.alternatives:
                    raise
                backup = track.alternatives.pop(0)
                track.label, track.fmt, track.data = backup.label, backup.fmt, backup.data
    if track.fmt == 'speech':
        data = await asyncio.to_thread(speech, track.data)
        fmt = 'wav'
    elif track.fmt == 'tone':
        data = await asyncio.to_thread(tone, track.data)
        fmt = 'wav'
    else:
        data = await asyncio.wait_for(track.data.read(), 20)
        fmt = track.fmt
    return source(data,fmt,volume)


class CheckedAudio(discord.AudioSource):
    """Measure outgoing PCM only. Do not store samples or read incoming audio."""
    def __init__(self, source):
        self.source = source
        self.frames = 0
        self.audible = False
        self.ended = False

    @property
    def volume(self):
        return self.source.volume

    @volume.setter
    def volume(self, value):
        self.source.volume = value

    def read(self):
        data = self.source.read()
        if not data:
            self.ended = True
            return data
        self.frames += 1
        if not self.audible and any(abs(x)>80 for x in memoryview(data).cast('h')[::8]):
            self.audible = True
        return data

    def cleanup(self):
        self.source.cleanup()


def voice_issue(guild):
    state = getattr(guild.me,'voice',None)
    if state and state.mute:
        return "I'm server-muted. A moderator needs to unmute me in voice."
    if state and (state.suppress or state.self_mute):
        return "Discord has muted my voice connection. Try `owo leave`, then `owo soundcheck`."
    return None


async def ready_for_audio(vc):
    # Allow discord.py to finish Discord's voice session setup before sending.
    connection = getattr(vc, '_connection', None)
    for _ in range(60):
        if not vc.is_connected():
            return False
        if not getattr(connection,'dave_protocol_version',0) or connection.can_encrypt:
            return True
        await asyncio.sleep(0.1)
    return False


async def playback_report(vc, audio, track):
    for _ in range(50):
        if audio.audible or audio.ended:
            break
        await asyncio.sleep(.1)
    print("Voice output",track.fmt,"frames",audio.frames,"audible",audio.audible,
          "connected",vc.is_connected(),flush=True)
    if not audio.audible and track.channel:
        message = ("No audible audio yet. Try `owo stop` then `owo soundcheck`."
                   if audio.volume else "Volume is zero. Use `owo volume 70`.")
        try:
            await track.channel.send(message)
        except discord.HTTPException:
            pass


async def advance(guild, room, requested=None):
    # Caller holds the room lock. Ignore stale callbacks after stop or leave.
    vc = guild.voice_client
    loop = asyncio.get_running_loop()
    while room.pending and not room.current and vc and vc.is_connected():
        item = room.pending.popleft()
        audio = None
        try:
            if not await ready_for_audio(vc):
                print("Voice setup pending",flush=True)
                if item is requested:
                    return "Voice setup is still pending. Use `owo leave` then `owo soundcheck`."
                if item.channel:
                    await item.channel.send("Voice setup is still pending. Use `owo leave` then `owo soundcheck`.")
                return
            print("Voice session ready",flush=True)
            audio = CheckedAudio(await prepare(item,room.volume))
            room.current = item

            def finished(error, track=item):
                if not loop.is_closed():
                    asyncio.run_coroutine_threadsafe(complete(guild,room,track,error),loop)

            vc.play(audio,after=finished)
            if item.fmt=='catalog' and item.channel:
                try:
                    await item.channel.send(f"🎼 {item.label}\n{item.data.credit}",allowed_mentions=discord.AllowedMentions.none())
                except discord.HTTPException:
                    pass
            asyncio.create_task(playback_report(vc,audio,item))
            for _ in range(12):
                if audio.audible or audio.ended:
                    break
                await asyncio.sleep(.05)
            return audio.audible
        except Exception as exc:
            room.current = None
            if audio:
                audio.cleanup()
            if item is requested:
                print("Voice start failed",item.fmt,type(exc).__name__,flush=True)
                room.idle=time.monotonic()
                if item.fmt in ('node','catalog','audius'):
                    return "I found the song, but none of the matching recordings could play in voice."
                return "Playback couldn’t start."
            await failed(item,exc)
    room.idle = time.monotonic()


async def failed(track, error):
    print("Voice playback error",type(error).__name__,flush=True)
    if track.channel:
        try:
            await track.channel.send("That audio stream was unavailable. Try another track or version.")
        except discord.HTTPException:
            pass


async def complete(guild, room, track, error):
    async with room.lock:
        if room.current is not track:
            return
        room.current = None
        if error:
            await failed(track,error)
        await advance(guild,room)


def make_track(action, arg, attachment, channel):
    if action == 'play':
        if not attachment:
            if not arg.strip():
                raise ValueError("Try `owo play lofi` or type a song name and artist.")
            return Track(arg,'search',arg,channel)
        fmt = FORMATS.get(attachment.filename.rsplit('.',1)[-1].lower())
        if not fmt or not 0 < attachment.size <= 12*1024*1024:
            raise ValueError("Use MP3, WAV, OGG, Opus or FLAC up to 12 MiB.")
        label = discord.utils.escape_markdown(discord.utils.escape_mentions(attachment.filename[:60]))
        return Track(label,fmt,attachment,channel)
    if action == 'tts':
        if not 1 <= len(arg.strip()) <= 180:
            raise ValueError("Use `owo tts Hello everyone` with 1–180 characters.")
        return Track("Spoken message","speech",arg,channel)
    if action == 'sound':
        if arg.lower() not in SOUNDS:
            raise ValueError("Choose a sound · " + " · ".join(SOUNDS))
        return Track(arg.lower(),"tone",arg.lower(),channel)


def title_key(value):
    return ' '.join(value.casefold().split())


def youtube_id(url):
    try:
        parts = urlsplit(url.strip('<>'))
    except ValueError:
        return None
    if parts.scheme not in ('http','https'):
        return None
    if parts.netloc.lower()=='youtu.be':
        video = parts.path.strip('/')
    elif parts.netloc.lower() in ('youtube.com','www.youtube.com','music.youtube.com','m.youtube.com'):
        if parts.path=='/watch':
            video = parse_qs(parts.query).get('v',[''])[0]
        elif parts.path.startswith(('/shorts/','/live/','/embed/')):
            video = parts.path.split('/',2)[2]
        else:
            return None
    else:
        return None
    return video if re.fullmatch(r'[a-zA-Z0-9_-]{11}',video) else None


async def video_title(video):
    if video in ('jdCoUCk6Et0','KxW0Xt_KJTM'):
        return 'Dollar by G Khan'
    params = {'url':'https://www.youtube.com/watch?v='+video,'format':'json'}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=6)) as session:
            async with session.get('https://www.youtube.com/oembed',params=params,allow_redirects=False) as response:
                if response.status != 200:
                    return None
                data = await response.json()
                title = re.sub(r'(?i)[(\[](?:official )?(?:music video|video|audio|lyrics?)[)\]]',' ',data['title'])
                artist = data.get('author_name','')
                if artist.endswith(' - Topic'):
                    title += ' by '+artist[:-8]
                return ' '.join(title.split())[:120] or None
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError, TypeError, AttributeError):
        return None


def youtube_search(query):
    return "https://www.youtube.com/results?" + urlencode({"search_query":query})


async def youtube_result(query):
    key = os.getenv('YOUTUBE_API_KEY')
    if not key:
        return None
    params = dict(part='snippet',type='video',q=query,maxResults=1,
                  videoEmbeddable='true',videoSyndicated='true',safeSearch='strict')
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=7)) as session:
            async with session.get("https://youtube.googleapis.com/youtube/v3/search",
                                   params=params,headers={"X-Goog-Api-Key":key},allow_redirects=False) as response:
                if response.status != 200:
                    return None
                video = (await response.json())['items'][0]['id']['videoId']
                if re.fullmatch('[A-Za-z0-9_-]{11}',video):
                    return f"https://www.youtube.com/watch?v={video}"
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, IndexError, KeyError, TypeError):
        return None


def install(bot, store):
    rooms = {}
    print("Voice library",version("davey"),flush=True)
    print("Audio tools",bool(shutil.which('ffmpeg')),bool(shutil.which('espeak-ng')),
          discord.voice_client.has_nacl,discord.voice_client.has_dave,flush=True)

    async def verify_audio():
        try:
            def check():
                encoder = discord.opus.Encoder()
                for data in (tone("chime"),speech("Ready")):
                    audio = source(data,"wav",45)
                    try:
                        frame = audio.read()
                        if not frame or not encoder.encode(frame,960):
                            raise RuntimeError("Missing audio")
                        while audio.read():
                            pass
                    finally:
                        audio.cleanup()
            await asyncio.wait_for(asyncio.to_thread(check),20)
            print("Voice audio check passed",flush=True)
        except Exception as exc:
            print("Voice audio check failed",type(exc).__name__,flush=True)

    async def control(user, channel, action, arg='', attachment=None):
        guild = user.guild
        if action == 'voice':
            return GUIDE
        if action == 'voicewelcome':
            if not user.guild_permissions.manage_guild:
                return "Manage Server is required to change voice welcomes."
            if arg.lower() not in ('on','off'):
                return "Use `owo voicewelcome on` or `owo voicewelcome off`."
            store.put(guild.id,'voicewelcome',arg.lower()=='on')
            return f"Voice welcomes are **{arg.lower()}** for the bot’s current voice channel."
        if action == 'sound' and not arg:
            return "🎛️ Try `owo sound win` · " + " · ".join(SOUNDS)
        track = Track('Speaker test','tone','check',channel) if action=='soundcheck' else make_track(action,arg,attachment,channel)
        room = rooms.setdefault(guild.id, Room())
        async with room.lock:
            target = user.voice and user.voice.channel
            if not isinstance(target,discord.VoiceChannel):
                return "Join a regular voice channel first."
            vc = guild.voice_client
            if vc and vc.channel != target:
                return "Join my current voice channel to use playback controls."
            if track or action=='join':
                if getattr(user.voice,'deaf',False) or getattr(user.voice,'self_deaf',False):
                    return "You're deafened in Discord. Turn off Deafen before testing audio."
                if voice_issue(guild):
                    return voice_issue(guild)
                if not vc and not room.volume:
                    room.volume = 70
                if track and not room.volume:
                    return "Bot volume is zero. Use `owo volume 70` first." 
                perms = target.permissions_for(guild.me)
                if not (perms.view_channel and perms.connect and perms.speak):
                    return "I need View Channel, Connect and Speak in that voice channel."
                if not target.permissions_for(user).speak or user.voice.mute:
                    return "You need permission to speak in this channel."
            if track and track.fmt == 'search':
                if len(room.pending)>=10:
                    return "The queue is full."
                if time.monotonic()-room.last_request<2:
                    return "Wait two seconds before another search."
                try:
                    track = await asyncio.to_thread(search_song,arg,channel)
                except (OSError,HTTPException,ValueError,KeyError,TypeError):
                    return "Music search is temporarily unavailable. Try again shortly."
                if not track:
                    return ("youtube", arg)
                if not user.voice or user.voice.channel != target:
                    return "Join the same voice channel to start playback."
            if not vc:
                if not track and action!='join':
                    return "I'm not in voice. Use `owo join` or `owo play`."
                room.pending.clear()
                room.current = None
                vc = await target.connect(timeout=18,reconnect=True,self_deaf=True)
                room.idle = time.monotonic()
            if track and voice_issue(guild):
                return voice_issue(guild)
            if action=='soundcheck' and room.current:
                return "Use `owo stop` before the speaker test. Your current track is still active."
            if action=='join':
                return f"🔊 Connected to {target.mention}. Try `owo voice`."
            if action in ('stop','leave'):
                room.pending.clear()
                room.current = None
                room.idle = time.monotonic()
                vc.stop()
                if action=='leave':
                    await vc.disconnect(force=True)
                    return "Disconnected from voice."
                return "⏹️ Playback stopped and queue cleared."
            if not vc.is_connected():
                return "Voice is reconnecting. Try `owo leave` and `owo join`."
            if action=='queue':
                rows = [f"**Now** · {room.current.label}"] if room.current else []
                rows.extend(f"{n}. {t.label}" for n,t in enumerate(room.pending,1))
                return '\n'.join(rows) or "The queue is empty."
            if action=='volume':
                if not arg:
                    return f"Volume · {room.volume}%"
                if not re.fullmatch(r'[0-9]{1,3}',arg) or int(arg)>100:
                    return "Use a volume from 0 to 100."
                room.volume = int(arg)
                if vc.source:
                    vc.source.volume = room.volume/100
                return f"🔊 Volume · {room.volume}%"
            if action=='pause' and vc.is_playing():
                vc.pause()
                return "⏸️ Paused."
            if action=='resume' and vc.is_paused():
                vc.resume()
                return "▶️ Resumed."
            if action=='skip' and room.current:
                vc.stop()
                return "⏭️ Skipped."
            if not track:
                return "Nothing to do. Check `owo queue`."
            if len(room.pending)>=10:
                return "The queue is full. Wait for a track to finish."
            if time.monotonic()-room.last_request < 2:
                return "Wait two seconds before adding another clip."
            room.last_request = time.monotonic()
            room.pending.append(track)
            if room.current:
                return f"Queued **{track.label}** · #{len(room.pending)}"
            audible = await advance(guild,room,requested=track)
            if isinstance(audible,str):
                return audible
            if not room.current:
                return "Playback couldn’t start."
            if not audible:
                return "Waiting for audible audio…"
            if action=='soundcheck':
                return f"🔊 Test tones generated at {room.volume}%. If silent, check my user volume and local mute in Discord."
            return f"🎵 Playing **{track.label}** · {room.volume}%"

    async def request(*args):
        try:
            return await control(*args)
        except ValueError as exc:
            return str(exc)
        except Exception as exc:
            print('Voice request error',type(exc).__name__,flush=True)
            return "Voice connection failed. Check Connect and Speak permissions, then try again."

    search_times = {}

    async def song_command(message,action,title,attachment):
        channel = message.channel
        gid = message.guild.id
        name = title_key(title)
        if not name or len(name)>120:
            return "Enter a song title of up to 120 characters."
        key = f"song:{channel.id}:{name}"
        if action == 'save':
            if not attachment:
                return "Attach audio you can share to `owo save Song Name`. Keep the message for playback."
            try:
                make_track('play','',attachment,channel)
            except ValueError as exc:
                return str(exc)
            old = store.get(gid,key)
            if old and old[2]!=message.author.id and not message.author.guild_permissions.manage_messages:
                return "That title is taken. Choose another title."
            store.put(gid,key,[message.id,attachment.id,message.author.id])
            return "🎵 Saved in this text channel. Use `owo play` followed by the same title. Delete the original message to remove the audio."
        entry = store.get(gid,key) if action=='play' else None
        if entry:
            if not channel.permissions_for(message.author).read_message_history:
                return await request(message.author,channel,action,title)
            try:
                original = await channel.fetch_message(entry[0])
                saved = next((a for a in original.attachments if a.id==entry[1]),None)
            except discord.NotFound:
                saved = None
            except discord.HTTPException:
                return await request(message.author,channel,action,title)
            if saved:
                return await request(message.author,channel,'play',title,saved)
            if store.get(gid,key)==entry:
                store.put(gid,key,None)
        if action=='play':
            async with channel.typing():
                return await request(message.author,channel,'play',title)
        return ("youtube", title)

    async def video_link(gid, query):
        normalized = " ".join(re.findall(r"\w+", query.casefold()))
        result = None
        if music_node.song_title(query)=='Kya Baat Hai by Bintu Pabra':
            return 'https://www.youtube.com/watch?v=uPEW0H0J-YQ'
        if normalized in {"dollar by g khan", "dollar g khan", "g khan dollar"}:
            result = "https://www.youtube.com/watch?v=jdCoUCk6Et0"
        elif os.getenv('YOUTUBE_API_KEY') and time.monotonic()-search_times.get(gid,-30)>=8:
            search_times[gid]=time.monotonic()
            result = await youtube_result(query)
        return result

    async def youtube_reply(gid, query, missed):
        intro = "No streamable match in voice. " if missed else ""
        result = await video_link(gid, query)
        view = discord.ui.View(timeout=None)
        view.add_item(discord.ui.Button(label="Search YouTube",url=youtube_search(query)))
        if result:
            return intro + "Open on YouTube (outside voice)\n" + result, view
        return intro + "Search YouTube outside voice for **" + discord.utils.escape_markdown(query) + "**.", view

    async def prefix(message):
        if not message.guild or message.author.bot or message.webhook_id:
            return False
        parts = message.content.strip().split(maxsplit=2)
        if len(parts)<2 or parts[0].lower()!='owo' or parts[1].lower() not in COMMANDS:
            return False
        action = parts[1].lower()
        title = parts[2].strip() if len(parts)>2 else ''
        attachment = next(iter(message.attachments),None)
        if action in ('yt','search'):
            if action=='search':
                title = re.sub(r'^youtube(?:\s+|$)', '', title, flags=re.I)
            action='youtube'
        video = None
        if action=='play' and not attachment and title.strip('<>').lower().startswith(('http://','https://')):
            video = youtube_id(title)
            error = None
            if not video:
                error = "Use a YouTube video link or type the song and artist."
            elif not isinstance(getattr(message.author.voice,'channel',None), discord.VoiceChannel):
                error = "Join a regular voice channel first."
            else:
                title = ('https://www.youtube.com/watch?v='+video if music_node.ready
                         else await video_title(video))
                if not title:
                    error = "I couldn't read the video title. Try `owo play Song by Artist`."
            if error:
                await message.channel.send(error)
                return True
        if action in ('save','youtube') or (action=='play' and title and not attachment):
            text = await song_command(message,action,title,attachment)
        else:
            text = await request(message.author,message.channel,action,title,attachment)
        view = None
        if isinstance(text, tuple) and text[0]=='youtube':
            if video:
                if music_node.ready:
                    fallback = await video_title(video)
                    if fallback:
                        text = await song_command(message,'play',fallback,None)
                if isinstance(text,tuple):
                    text = "No voice catalog match. Open outside voice: https://www.youtube.com/watch?v="+video
            else:
                text, view = await youtube_reply(message.guild.id,text[1],action=='play')
        await message.channel.send(text,view=view,allowed_mentions=discord.AllowedMentions.none())
        return True

    @bot.listen()
    async def on_voice_state_update(member,before,after):
        guild = member.guild
        room = rooms.get(guild.id)
        if not room or before.channel == after.channel:
            return
        if member.id==bot.user.id and not after.channel:
            if guild.voice_client is None or not guild.voice_client.is_connected():
                room.pending.clear()
                room.current = None
            return
        if member.bot or not after.channel or not guild.voice_client or guild.voice_client.channel!=after.channel:
            return
        if not store.get(guild.id,'voicewelcome'):
            return
        async with room.lock:
            if room.current or time.monotonic()-room.last_welcome<12:
                return
            room.last_welcome = time.monotonic()
            name = re.sub('[^a-zA-Z0-9 ]','',member.display_name).strip()[:24]
            room.pending.append(Track('Voice welcome','speech','Welcome '+(name or 'friend')))
            await advance(guild,room)

    @tasks.loop(seconds=30)
    async def idle_check():
        for vc in list(bot.voice_clients):
            room = rooms.get(vc.guild.id)
            if not room or room.lock.locked():
                continue
            async with room.lock:
                alone = vc.channel and not any(uid!=bot.user.id for uid in vc.channel.voice_states)
                if alone or (not room.current and time.monotonic()-room.idle>300):
                    room.pending.clear()
                    room.current = None
                    try:
                        await vc.disconnect(force=True)
                    except discord.DiscordException:
                        pass

    @bot.listen()
    async def on_ready():
        if not idle_check.is_running():
            idle_check.start()
            await verify_audio()

    return prefix
