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
            self.assertTrue(v.COMMANDS.issubset({c.to_dict(bot.tree)['name'] for c in bot.tree.get_commands()}))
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
