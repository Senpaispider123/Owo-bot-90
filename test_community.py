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
