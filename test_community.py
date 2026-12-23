import tempfile
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock
import discord
from discord.ext import commands
from discord import app_commands
from community import Store, install, can_act, safe_role
from game import run


class ServerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = folder.name+'/community.db'
        self.game = folder.name+'/game.db'
        self.db = Store(self.path)
        self.bot = commands.Bot(command_prefix='owo ', intents=discord.Intents.default())
        self.handler = install(self.bot,self.db,self.game,run,{'cash','owner'})
        self.g = Obj(id=1,name='Park',owner_id=100,me=Obj(id=200,top_role=5))
        self.user = Obj(id=11,guild=self.g,mention='<@11>',bot=False,top_role=4)
        self.channel = Obj(id=7,send=AsyncMock())
        self.i = Obj(guild=self.g,guild_id=1,user=self.user,permissions=discord.Permissions.none(),
                     response=Obj(send_message=AsyncMock()))
        self.msg = Obj(guild=self.g,author=self.user,channel=self.channel,content='Hello',webhook_id=None)

    async def test_permissions(self):
        for name in ['ban','kick','purge','timeout','setup','giveaway','reaction-role','reply']:
            cmd = self.bot.tree.get_command(name)
            with self.assertRaises(app_commands.MissingPermissions):
                await cmd._check_can_run(self.i)
        self.assertTrue(can_act(self.g,self.user,Obj(id=2,top_role=1)))
        self.assertFalse(can_act(self.g,self.user,Obj(id=2,top_role=4)))
        self.assertFalse(can_act(self.g,self.user,Obj(id=100,top_role=1)))
        role = Obj(is_assignable=lambda:True,permissions=discord.Permissions.all(),guild=Obj(channels=[]))
        self.assertFalse(safe_role(role))
        role.permissions=discord.Permissions.none()
        self.assertTrue(safe_role(role))

    async def test_replies(self):
        save = self.bot.tree.get_command('reply').callback
        await save(self.i,'command','cash','override')
        self.assertIsNone(self.db.get(1,'command'))
        await save(self.i,'command','hello','Hi {user} in {server}')
        self.assertEqual(Store(self.path).get(1,'command')['hello'],'Hi {user} in {server}')
        self.assertIsNone(self.db.get(2,'command'))
        self.msg.content='OwO HELLO'
        self.assertTrue(await self.handler(self.msg))
        self.assertEqual(self.channel.send.await_args.args[0],'Hi <@11> in Park')
        self.msg.content='owo cash'
        self.assertFalse(await self.handler(self.msg))
        await save(self.i,'auto','Hello','Hi!')
        self.msg.content='hello'
        await self.handler(self.msg)
        await self.handler(self.msg)
        self.assertEqual(self.channel.send.await_count,2)

    async def test_auto_prefix(self):
        async def send(line):
            self.msg.content=line
            await self.handler(self.msg)
            return self.channel.send.await_args.args[0]
        self.user.guild_permissions=discord.Permissions.none()
        self.assertIn('Manage Server',await send('owo ar add Hi | no'))
        self.assertIsNone(self.db.get(1,'auto'))
        self.user.guild_permissions.manage_guild=True
        await send('OwO autoresponder add Good Day | Hey {user} in {server}!')
        self.assertEqual(Store(self.path).get(1,'auto')['good day'],'Hey {user} in {server}!')
        self.assertIsNone(self.db.get(2,'auto'))
        self.assertIn('good day',await send('owo ar list'))
        self.assertEqual(await send('GOOD day'),'Hey <@11> in Park!')
        self.assertFalse(self.channel.send.await_args.kwargs['allowed_mentions'].everyone)
        await send('owo ar edit good day | Hello!')
        self.assertEqual(await send('owo ar show Good Day'),'Hello!')
        await send('owo ar remove good day')
        self.assertEqual(self.db.get(1,'auto'),{})

    async def test_chat(self):
        self.bot._connection.user=Obj(id=200)
        async def send(line):
            self.msg.content=line
            self.assertTrue(await self.handler(self.msg))
            return self.channel.send.await_args.args[0]
        self.assertIn('Tum kaise ho',await send('<@!200> kaise ho?'))
        self.assertIn('Glad',await send('OwO chat mast'))
        self.assertIn('owo play',await send('<@200>, Dollar'))
        await send('owo chat hi')
        self.user.id=12
        self.assertNotIn('Glad',await send('owo chat good'))
        self.msg.content='<@201> hello'
        self.assertFalse(await self.handler(self.msg))
        self.msg.content='<@200> hello'
        self.user.bot=True
        self.assertFalse(await self.handler(self.msg))
        self.assertEqual(self.channel.send.await_count,5)

    async def test_ai_isolation(self):
        import ai_chat
        from unittest.mock import patch
        with patch.object(ai_chat,'process',Obj(returncode=None)), patch.object(ai_chat,'history',{}), patch.object(ai_chat,'generate',new_callable=AsyncMock) as model:
            model.return_value='Hello!'
            self.msg.content='OwO chat My name is Sam'
            await self.handler(self.msg)
            self.assertEqual(model.call_args.args[0][0]['content'],'My name is Sam')
            self.assertEqual(self.channel.send.await_args.args[0],'Hello!')
            self.assertFalse(self.channel.send.await_args.kwargs['allowed_mentions'].everyone)
            self.msg.content='owo chat who am I?'
            await self.handler(self.msg)
            self.assertEqual(len(model.call_args.args[0]),3)
            self.user.id=20
            await self.handler(self.msg)
            self.assertEqual(len(model.call_args.args[0]),1)
            self.msg.content='owo chat reset'
            await self.handler(self.msg)
            self.assertNotIn((1,7,20),ai_chat.history)
            self.msg.content='owo cash'
            self.assertFalse(await self.handler(self.msg))
            model.assert_awaited()
            self.assertEqual(model.await_count,3)
            model.side_effect=TimeoutError()
            self.msg.content='owo chat kaise ho'
            await self.handler(self.msg)
            self.assertIn('Tum kaise ho',self.channel.send.await_args.args[0])

    async def test_chat_xp(self):
        await self.handler(self.msg)
        self.assertEqual(run(1,11,'rank-xp',self.game),0)
        self.db.put(1,'chat-xp',True)
        await self.handler(self.msg)
        await self.handler(self.msg)
        self.assertEqual(run(1,11,'rank-xp',self.game),5)
        self.assertEqual(run(2,11,'rank-xp',self.game),0)

    async def test_draw_restart(self):
        self.db.put(1,'draw:12',[7,123,'Badge',None])
        self.assertEqual(Store(self.path).entries('draw:'),[(1,'draw:12',[7,123,'Badge',None])])
