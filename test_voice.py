import asyncio
import shutil
import tempfile
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import MagicMock, AsyncMock
import discord
from discord.ext import commands
import community
import voice_tools as v


class VoiceTests(unittest.IsolatedAsyncioTestCase):
    def test_limits(self):
        for action,arg,file in [('play','',None),('play','',Obj(filename='too.mp3',size=13000000)),
                                ('tts','x'*181,None),('sound','wrong',None)]:
            with self.assertRaises(ValueError):
                v.make_track(action,arg,file,None)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'requires ffmpeg')
    async def test_frames(self):
        clip = Obj(filename='test.wav',size=40000,read=AsyncMock(return_value=v.tone('chime')))
        tracks = [v.make_track('sound',n,None,None) for n in v.SOUNDS]
        tracks += [v.make_track('tts','Hello everyone',None,None),v.make_track('play','',clip,None)]
        for track in tracks:
            src = await v.prepare(track,45)
            try:
                frames = await asyncio.to_thread(lambda: [src.read() for _ in range(5)])
                self.assertEqual(len(frames[0]),3840)
                self.assertTrue(any(any(frame) for frame in frames),track.label)
                self.assertTrue(discord.opus.Encoder().encode(frames[0],960))
                while await asyncio.to_thread(src.read):
                    pass
            finally:
                src.cleanup()

    async def test_controls(self):
        with tempfile.TemporaryDirectory() as d:
            bot = commands.Bot(command_prefix='owo ',intents=discord.Intents.default())
            store = community.Store(d+'/tools.db')
            handle = v.install(bot,store)
            self.assertTrue(v.COMMANDS.isdisjoint({c.to_dict(bot.tree)['name'] for c in bot.tree.get_commands()}))
            channel = MagicMock(spec=discord.VoiceChannel)
            channel.permissions_for.return_value=discord.Permissions.all()
            vc = MagicMock(channel=channel)
            vc.is_connected.return_value=True
            guild = Obj(id=1,voice_client=vc,me=Obj())
            member = Obj(bot=False,voice=Obj(channel=channel,mute=False),guild=guild,guild_permissions=discord.Permissions.none())
            msg = Obj(author=member,guild=guild,webhook_id=None,attachments=[],channel=Obj(send=AsyncMock()))
            async def send(text):
                msg.content='owo '+text
                self.assertTrue(await handle(msg))
                return msg.channel.send.await_args.args[0]
            self.assertIn('owo play',await send('voice'))
            self.assertNotIn('/play',await send('voice'))
            self.assertIn('Manage Server',await send('voicewelcome on'))
            self.assertFalse(store.get(1,'voicewelcome'))
            member.guild_permissions.manage_guild=True
            await send('voicewelcome on')
            self.assertTrue(store.get(1,'voicewelcome'))
            await send('volume 55')
            self.assertEqual(vc.source.volume,0.55)
            self.assertIn('Paused',await send('pause'))
            self.assertIn('Resumed',await send('resume'))
            self.assertIn('cleared',await send('stop'))
            vc.channel = Obj()
            self.assertIn('current voice channel',await send('stop'))
            vc.stop.assert_called_once()

    async def test_named_track(self):
        with tempfile.TemporaryDirectory() as folder:
            bot = commands.Bot(command_prefix='owo ',intents=discord.Intents.default())
            handle = v.install(bot,community.Store(folder+'/db'))
            guild=Obj(id=1,voice_client=None,me=Obj())
            user=Obj(id=10,guild=guild,bot=False,voice=None)
            channel=Obj(id=15,send=AsyncMock(),fetch_message=AsyncMock(),
                        permissions_for=lambda _:discord.Permissions.all())
            msg=Obj(author=user,guild=guild,id=8,channel=channel,webhook_id=None,
                    content='owo save My Song',attachments=[Obj(id=14,filename='track.mp3',size=100)])
            await handle(msg)
            self.assertIn('Saved',channel.send.await_args.args[0])
            channel.fetch_message.return_value=Obj(attachments=msg.attachments)
            msg.attachments=[]
            msg.content='OWO PLAY my    song'
            await handle(msg)
            channel.fetch_message.assert_awaited_once_with(8)
            self.assertIn('Join a regular',channel.send.await_args.args[0])
            with unittest.mock.patch.dict(v.os.environ,{'YOUTUBE_API_KEY':''}):
                msg.content='owo youtube A & B'
                await handle(msg)
                self.assertIn('search_query=A+%26+B',channel.send.await_args.kwargs['view'].children[0].url)
                for command in ('owo yt', 'owo search youtube'):
                    msg.content=command+' Dollar by G Khan'
                    await handle(msg)
                    self.assertIn('watch?v=jdCoUCk6Et0',channel.send.await_args.args[0])
            channel.typing=lambda: MagicMock()
            target=MagicMock(spec=discord.VoiceChannel)
            target.permissions_for.return_value=discord.Permissions.all()
            user.voice=Obj(channel=target,mute=False)
            guild.voice_client=MagicMock(channel=target)
            guild.voice_client.is_connected.return_value=True
            msg.content='owo play https://youtu.be/jdCoUCk6Et0'
            with unittest.mock.patch.object(v,'search_song',return_value=None) as lookup:
                await handle(msg)
                lookup.assert_called_once_with('Dollar by G Khan',channel)
                self.assertIn('No voice catalog match',channel.send.await_args.args[0])
            msg.content='owo play Summer Day'
            with unittest.mock.patch.object(v,'search_song',return_value=None):
                await handle(msg)
                self.assertIn('No streamable',channel.send.await_args.args[0])
                msg.content='owo play dollar by g khan'
                await handle(msg)
                self.assertIn('watch?v=jdCoUCk6Et0',channel.send.await_args.args[0])
                msg.content='owo play Summer Day'
                with unittest.mock.patch.dict(v.os.environ,{'YOUTUBE_API_KEY':'test'}), unittest.mock.patch.object(v,'youtube_result',return_value='https://www.youtube.com/watch?v=abcdefghijk') as lookup:
                    await handle(msg)
                    lookup.assert_awaited_once_with('Summer Day')
                    self.assertIn('watch?v=abcdefghijk',channel.send.await_args.args[0])
            channel.send.reset_mock()
            broken=v.Track('Dollar','node','encoded',channel)
            with unittest.mock.patch.object(v,'search_song',return_value=broken), unittest.mock.patch.object(v.music_node,'Frames',side_effect=ValueError()), unittest.mock.patch.object(v,'time',Obj(monotonic=lambda:10)):
                await handle(msg)
                channel.send.assert_awaited_once()
                self.assertIn('none of the matching',channel.send.await_args.args[0])
                guild.voice_client.play.assert_not_called()
            song=v.Track('Summer Day','audius','ABC',channel)
            with unittest.mock.patch.object(v,'search_song',return_value=song), unittest.mock.patch.object(v,'start_stream') as stream:
                await handle(msg)
                stream.assert_called_once_with('ABC',70)
                guild.voice_client.play.assert_called_once()
                self.assertIn('Waiting',channel.send.await_args.args[0])
                with unittest.mock.patch.object(v,'time',Obj(monotonic=lambda:10**12)):
                    await handle(msg)
                    self.assertIn('Queued',channel.send.await_args.args[0])

    def test_catalog(self):
        row=dict(id='123',title='Morning',duration=130,is_streamable=True,user={'name':'Artist'})
        for changes in [dict(id='../'),dict(is_stream_gated=True),dict(duration=601),dict(access={'stream':False})]:
            self.assertIsNone(v.choose_song([row|changes],'Morning',None))
        match=v.choose_song([row|dict(title='Morning remix',id='1'),row],'morning',None)
        self.assertEqual(match.data,'123')

    async def test_speaker_check(self):
        vc=MagicMock()
        vc._connection.dave_protocol_version=1
        vc._connection.can_encrypt=True
        self.assertTrue(await v.ready_for_audio(vc))
        vc.is_connected.return_value=False
        self.assertFalse(await v.ready_for_audio(vc))
        self.assertIn("server-muted",v.voice_issue(Obj(me=Obj(voice=Obj(mute=True)))))
        src=v.CheckedAudio(await v.prepare(v.Track('test','tone','check'),70))
        try:
            src.volume=0
            self.assertEqual(len(src.read()),3840)
            self.assertFalse(src.audible)
            src.volume=.7
            self.assertEqual(len(src.read()),3840)
            self.assertTrue(src.audible)
            while src.read():
                pass
        finally:
            src.cleanup()

    async def test_catalog_fallback(self):
        from unittest.mock import patch
        rec=v.catalogs.Recording('Test Song','Someone','Wikimedia Commons',
            'https://upload.wikimedia.org/wikipedia/commons/test.ogg','ogg','CC0')
        with patch.object(v,'search_audius',return_value=v.Track('A','audius','ABC')), \
             patch.object(v.catalogs,'jamendo',return_value=[]), \
             patch.object(v.catalogs,'commons',return_value=[rec]), \
             patch.object(v.catalogs,'archive',side_effect=TimeoutError), \
             patch.object(v,'start_stream',side_effect=[OSError(), 'playing']):
            item=v.search_song('Test Song by Someone',None)
            self.assertEqual(await v.prepare(item,70),'playing')
            self.assertEqual(item.data,rec)
            self.assertEqual(v.search_song('wiki: Test Song',None).data,rec)
        self.assertFalse(v.catalogs.matches('Dollar G Khan','Dollar by another artist'))

    async def test_stream_skip(self):
        import io
        class Clip:
            stopped=False
            fmt='wav'
            response=io.BytesIO(v.tone('check')*50)
            def read(self,n):
                return self.response.read(n)
        src=v.LiveAudio(Clip())
        self.assertTrue(src.read())
        src.cleanup()
        self.assertTrue(src.stream.response.closed)

    async def test_artist_retry(self):
        import json
        from unittest.mock import patch
        row=dict(id='123',title='Dollar',duration=130,is_streamable=True,user={'name':'G Khan'})
        with patch.object(v,'urlopen') as fetch:
            fetch.return_value.__enter__.return_value.read.side_effect=[
                json.dumps({'data':items}) for items in (
                    [row | {'user':{'name':'Other'}}], [row | {'is_stream_gated':True}], [row])]
            track=v.search_song('audius: Dollar by G Khan',None)
            self.assertEqual(track.data,'123')
            self.assertEqual(fetch.call_count,3)
            self.assertIn('query=Dollar&',fetch.call_args_list[1].args[0].full_url)
            self.assertIn('query=G+Khan&',fetch.call_args_list[2].args[0].full_url)

    async def test_jamendo_voice(self):
        from unittest.mock import patch
        row=dict(title='Blue Sky',creator='Test Artist',duration=215000,
                 url='https://mp3d.jamendo.com/download/track/1214935/mp32',
                 license_url='https://creativecommons.org/licenses/by/4.0/')
        rows=[row|change for change in [dict(duration=601000),dict(mature=True),
              dict(url='https://example.com/song.mp3'),dict(license_url=''),dict(title='Wrong'),{}]]
        with patch.object(v.catalogs,'get_json',return_value={'results':rows}), patch.object(v,'start_stream',return_value='audio') as start:
            track=v.search_song('jamendo: Blue Sky by Test Artist',None)
            self.assertFalse(track.alternatives)
            self.assertIn('1214935',track.data.credit)
            self.assertEqual(await v.prepare(track,70),'audio')
            start.assert_called_once_with(track.data,70)

    async def test_video_link(self):
        self.assertNotIn('watch',v.COMMANDS)
        self.assertEqual(v.youtube_id('https://youtu.be/M_7TAJ9oqcs?si=example'),'M_7TAJ9oqcs')
        self.assertEqual(v.youtube_id('https://music.youtube.com/watch?v=jdCoUCk6Et0'),'jdCoUCk6Et0')
        self.assertIsNone(v.youtube_id('https://youtube.com.example/watch?v=jdCoUCk6Et0'))
        self.assertEqual(await v.video_title('jdCoUCk6Et0'),'Dollar by G Khan')

    async def test_node(self):
        from unittest.mock import patch
        with patch.object(v.music_node,'ready',True), patch.object(v.music_node,'search',return_value=[('Dollar','encoded')]) as search:
            track=v.search_song('https://youtu.be/jdCoUCk6Et0',None)
            self.assertEqual(track.fmt,'node')
            self.assertEqual(search.call_args.args[1],'jdCoUCk6Et0')
            track.alternatives=[v.Track('backup','audius','ABC')]
            with patch.object(v.music_node,'Frames',side_effect=ValueError()), patch.object(v,'start_stream',return_value='ok'):
                self.assertEqual(await v.prepare(track,70),'ok')
                self.assertEqual(track.label,'backup')

    async def test_node_frames(self):
        from unittest.mock import patch
        from io import BytesIO
        encoder=discord.opus.Encoder()
        sample=v.tone('chime')
        data=b''
        for pos in range(44,len(sample)-3840,3840):
            frame=encoder.encode(sample[pos:pos+3840],960)
            data+=len(frame).to_bytes(2,'big')+frame
        with patch.object(v.music_node,'request',return_value=BytesIO(data)):
            audio=v.music_node.Frames('test')
            self.assertEqual(len(audio.read()),3840)
            audio.cleanup()

    def test_title_spelling(self):
        from unittest.mock import patch
        for query in ('kya baat haa','kya baat haa by bintu pabra','Kya Baat Hai by Bintu Pabra'):
            with patch.object(v.music_node,'ready',True), patch.object(v.music_node,'search',return_value=[('Kya Baat Hai','id')]) as lookup:
                result=v.search_song('soundcloud: '+query,None)
                self.assertEqual(result.data,'id')
                self.assertEqual(lookup.call_args.args[0],'Kya Baat Hai by Bintu Pabra')
        other='Kya Baat Hai by another artist'
        self.assertEqual(v.music_node.song_title(other),other)
