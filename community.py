"""Server tools for the OwO client. All stored keys are scoped to one guild."""
import asyncio
import ai_chat
import json
import random
import re
import sqlite3
import time
from contextlib import closing
from datetime import timedelta
from typing import Literal

import discord
from discord import app_commands as app
from discord.ext import tasks

BLUE = 0x82BDEA
NO_PINGS = discord.AllowedMentions.none()


class Store:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS settings (guild INTEGER, key TEXT, value TEXT, PRIMARY KEY(guild,key))")

    def get(self, guild, key, default=None):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT value FROM settings WHERE guild=? AND key=?", (guild,key)).fetchone()
            return json.loads(row[0]) if row else default

    def put(self, guild, key, value):
        with closing(sqlite3.connect(self.path)) as db, db:
            if value is None:
                db.execute("DELETE FROM settings WHERE guild=? AND key=?", (guild,key))
            else:
                db.execute("INSERT OR REPLACE INTO settings VALUES (?,?,?)", (guild,key,json.dumps(value)))

    def entries(self, prefix):
        with closing(sqlite3.connect(self.path)) as db:
            return [(g,k,json.loads(v)) for g,k,v in db.execute(
                "SELECT guild,key,value FROM settings WHERE key LIKE ?", (prefix+'%',))]


def can_act(guild, actor, target):
    return (actor.id != target.id and target.id not in (guild.owner_id, guild.me.id)
            and (actor.id == guild.owner_id or actor.top_role > target.top_role)
            and guild.me.top_role > target.top_role)


def safe_role(role):
    # Self-assignable badges must never confer server or channel access.
    return (role is not None and role.is_assignable() and not role.permissions.value
            and not any(c.overwrites_for(role).pair()[0].value for c in role.guild.channels))


def render(template, member):
    return template.replace('{server}', discord.utils.escape_markdown(member.guild.name)).replace(
        '{user}', member.mention)[:1900]


def rank_card(user, xp):
    level, progress = divmod(xp, 50)
    card = discord.Embed(title=f"Level {level+1}  ·  {xp:,} XP", color=BLUE,
                         description='🟦'*(progress//5)+'⬜'*(10-progress//5)+f"\n{50-progress} XP to the next level")
    card.set_author(name=user.display_name, icon_url=str(user.display_avatar.url))
    return card


def chat_reply(text, previous=None):
    """Return a reply and an optional follow-up topic. Never store message text."""
    q = ' '.join(re.findall(r'\w+',text.casefold()))
    if not q or q in ('help','commands','what can you do'):
        return "💬 Say `owo chat hello`, ask for a joke, or mention me and say `kaise ho`.", None
    if q in ('bye','goodbye','good night','gn','alvida'):
        return "See you later! 🌙", None
    if q in ('thanks','thank you','ty','shukriya'):
        return "You're welcome! 😊", None
    if re.search(r'\b(joke|jokes|jokes suna|chutkula)\b',q) or (previous=='joke' and q in ('another','one more','again','aur')):
        return random.choice((
            "Why did the computer get cold? It left its Windows open. 🥶",
            "Why was the math book upset? It had too many problems.",
            "What do you call a sleeping dinosaur? A dino-snore. 🦖",
            "Why did the keyboard take a break? It needed some space."
        )), 'joke'
    if q in ('kaise ho','kaisa hai','kaise ho bhai','kya haal hai','kya haal h','kya hal hai'):
        return "Sab badhiya! 😄 Tum kaise ho?", 'mood'
    if q in ('how are you','how are u','how r u','how are you doing','whats up','what s up'):
        return "Ready to chat! How's your day going?", 'mood'
    if q in ('hi','hey','hello','hii','heya','yo','hello owo','hi owo','good morning','gm','namaste','hey owo','hello bhai'):
        return random.choice(("Hey! 👋 How's your day going?", "Hi there! 😊 How are you?")), 'mood'
    if q in ('who are you','what is your name','your name','tum kon ho','tum kaun ho'):
        return "I'm OwO, this server's bot. I can play music, tell jokes and help with commands.", None
    if q in ('music','song','songs','play music','how to play music','gaana','gana'):
        return "🎵 Join a voice channel and try `owo play Dollar by G Khan`. Which song do you like?", 'music'
    if q in ('bored','i am bored','im bored','i m bored','bore ho raha hu'):
        return "Want a joke or some music? Say `owo chat joke` or `owo chat music`.", None
    if previous=='mood':
        if q in ('good','great','fine','awesome','nice','im good','i m fine','i am fine','i m good','i am good','mast','badhiya','theek hu'):
            return "Glad to hear it! 😊 What's your favorite song right now?", 'music'
        if q in ('bad','sad','not good','not great','rough','not fine'):
            return "Sorry it's been a rough day. Would a joke or some music help?", None
    if previous=='music':
        return "You can try it in voice with `owo play` followed by the song name and artist.", None
    return "I don't know that one yet. Try asking me for a joke, music, or `owo help` for commands.", None


def install(bot, store, game_path, run, reserved):
    reserved = reserved | {'chat','ticket','ar','autoresponder','autoreply'}
    tree = bot.tree
    locks = {}
    cooldowns = {}
    chats = {}
    ai_task = None

    @bot.listen()
    async def on_ready():
        nonlocal ai_task
        if ai_task is None:
            ai_task = asyncio.create_task(ai_chat.start())

    async def log(guild, text):
        ch = guild.get_channel(store.get(guild.id,'logs',0))
        if ch:
            try:
                await ch.send(text[:1900], allowed_mentions=NO_PINGS)
            except discord.HTTPException:
                pass

    @tree.error
    async def error(i, exc):
        cause = getattr(exc, 'original', exc)
        if isinstance(cause, app.MissingPermissions):
            msg = "You need " + ", ".join(cause.missing_permissions).replace('_',' ') + " for this command."
        elif isinstance(cause, (discord.Forbidden, app.BotMissingPermissions)):
            msg = "Check my permissions in this channel and my role position."
        elif isinstance(cause, discord.NotFound):
            msg = "That member, message or channel is no longer available."
        else:
            print('Command error', type(cause).__name__, flush=True)
            msg = "I couldn't complete that action. Check the target and permissions."
        send = i.followup.send if i.response.is_done() else i.response.send_message
        await send(msg, ephemeral=True)

    @tree.command(name='features', description='Explore OwO and server tools')
    @app.guild_only()
    async def features(i: discord.Interaction):
        e = discord.Embed(title='OwO  ·  Server tools', color=BLUE,
                          description='Use `owo help` for animals, Cowoncy and the original game.')
        for title, body in [
            ('🌱 Progress','`/rank` · `/pray` · `/cash` · `owo top`'),
            ('🎫 Support','`owo ticket setup` · `owo ticket` · `/ticket` · `/close-ticket`'),
            ('💬 Custom replies','`/custom` · `/run` · `owo name`'),
            ('🛡️ Moderation','`/ban` · `/kick` · `/timeout` · `/purge`'),
            ('🎉 Community','`/giveaway` · `/reaction-role`'),
            ('⚙️ Server managers','`/setup` for greetings, logs, tickets and chat XP.\n`owo ar` for automatic replies. `/reply` for custom commands.')]:
            e.add_field(name=title,value=body,inline=False)
        await i.response.send_message(embed=e, ephemeral=True)

    @tree.command(name='setup',description='Configure this server. Omit a channel to disable a channel feature.')
    @app.guild_only()
    @app.checks.has_permissions(manage_guild=True)
    @app.default_permissions(manage_guild=True)
    async def setup(i: discord.Interaction, feature: Literal['status','welcome','goodbye','logs','tickets','chat-xp'],
                    channel: discord.TextChannel=None, message: app.Range[str,1,500]=None,
                    staff: discord.Role=None, enabled: bool=None):
        g = i.guild
        if feature == 'status':
            lines = [f"**{key}** · {'On' if store.get(g.id,key) else 'Off'}"
                     for key in ('welcome','goodbye','logs','tickets','chat-xp')]
            lines.append(f"**Member events** · {'Ready' if bot.intents.members else 'Enable Server Members Intent and restart'}")
            return await i.response.send_message('\n'.join(lines),ephemeral=True)
        if feature == 'tickets':
            if staff and (staff.is_default() or staff.managed):
                return await i.response.send_message("Choose a dedicated staff role.",ephemeral=True)
            value = staff.id if staff else None
        elif feature == 'chat-xp':
            if enabled is None:
                return await i.response.send_message("Set enabled to true or false.",ephemeral=True)
            value = enabled or None
        else:
            if channel and (not channel.permissions_for(i.user).view_channel or not channel.permissions_for(g.me).send_messages or not channel.permissions_for(g.me).view_channel):
                return await i.response.send_message("Choose a channel you can see where I can post.",ephemeral=True)
            value = channel.id if channel else None
            if channel and feature != 'logs':
                default = 'Welcome to {server}, {user}! 🌱' if feature=='welcome' else '👋 {user} left {server}.'
                value = [channel.id,message or default]
        store.put(g.id,feature,value)
        note = f"**{feature}** · {'enabled' if value else 'disabled'}"
        if feature in ('welcome','goodbye') and value and not bot.intents.members:
            note += '\nEnable Server Members Intent in Discord and restart the bot to activate greetings.'
        await i.response.send_message(note,ephemeral=True)

    async def greeting(member, key):
        config = store.get(member.guild.id,key)
        await log(member.guild,f"{key} · <@{member.id}>")
        if config:
            channel = member.guild.get_channel(config[0])
            if channel:
                await channel.send(render(config[1],member),allowed_mentions=NO_PINGS)

    @bot.listen()
    async def on_member_join(member):
        await greeting(member,'welcome')

    @bot.listen()
    async def on_member_remove(member):
        await greeting(member,'goodbye')

    @bot.listen()
    async def on_guild_channel_create(channel):
        await log(channel.guild,f"Channel created · {channel.id}")

    @bot.listen()
    async def on_guild_channel_delete(channel):
        await log(channel.guild,f"Channel deleted · {channel.id}")

    async def moderate(i, member, action, reason, minutes=None):
        if not can_act(i.guild,i.user,member) or (minutes and member.guild_permissions.administrator):
            return await i.response.send_message("That target is protected by role hierarchy.",ephemeral=True)
        await i.response.defer(ephemeral=True)
        audit = f"{i.user.id} · {reason}"[:450]
        if action == 'Ban':
            await member.ban(reason=audit,delete_message_seconds=0)
        elif action == 'Kick':
            await member.kick(reason=audit)
        else:
            await member.timeout(timedelta(minutes=minutes),reason=audit)
        text = f"{action} · <@{member.id}> by <@{i.user.id}>"
        if minutes:
            text += f" · {minutes} min"
        await i.followup.send(text,ephemeral=True)
        await log(i.guild,text)

    @tree.command(name='ban',description='Ban a member without deleting message history')
    @app.guild_only()
    @app.default_permissions(ban_members=True)
    @app.checks.has_permissions(ban_members=True)
    async def ban(i: discord.Interaction, member: discord.Member, reason: str):
        await moderate(i,member,'Ban',reason)

    @tree.command(name='kick',description='Remove a member from the server')
    @app.guild_only()
    @app.default_permissions(kick_members=True)
    @app.checks.has_permissions(kick_members=True)
    async def kick(i: discord.Interaction, member: discord.Member, reason: str):
        await moderate(i,member,'Kick',reason)

    @tree.command(name='timeout',description='Temporarily mute a member for 1 to 40320 minutes')
    @app.guild_only()
    @app.default_permissions(moderate_members=True)
    @app.checks.has_permissions(moderate_members=True)
    async def timeout(i: discord.Interaction, member: discord.Member, minutes: app.Range[int,1,40320], reason: str):
        await moderate(i,member,'Timeout',reason,minutes)

    @tree.command(name='purge',description='Remove unpinned messages among the last 1–100 messages here')
    @app.guild_only()
    @app.default_permissions(manage_messages=True)
    @app.checks.has_permissions(manage_messages=True)
    async def purge(i: discord.Interaction, count: app.Range[int,1,100]):
        await i.response.defer(ephemeral=True)
        deleted = await i.channel.purge(limit=count,check=lambda m: not m.pinned)
        text = f"Removed {len(deleted)} messages in <#{i.channel_id}> by <@{i.user.id}>"
        await i.followup.send(text,ephemeral=True)
        await log(i.guild,text)

    def save_staff(guild, role):
        if not role or role.is_default() or role.managed:
            return "Choose a dedicated staff role. Everyone and managed roles cannot be used."
        store.put(guild.id,'tickets',role.id)
        return f"🎫 New tickets will be visible to {role.mention} and administrators. Members can type `owo ticket`."

    class TicketSetup(discord.ui.View):
        def __init__(self, manager_id):
            super().__init__(timeout=120)
            self.manager_id = manager_id

        @discord.ui.select(cls=discord.ui.RoleSelect, placeholder="Choose the support staff role")
        async def choose(self, interaction, menu):
            if interaction.user.id != self.manager_id or not interaction.permissions.manage_guild:
                return await interaction.response.send_message("Only the manager who opened this menu can set the role.", ephemeral=True)
            role = interaction.guild.get_role(menu.values[0].id)
            if not role or role.is_default() or role.managed:
                return await interaction.response.send_message("Choose a dedicated staff role.", ephemeral=True)
            await interaction.response.edit_message(content=save_staff(interaction.guild,role),view=None,allowed_mentions=NO_PINGS)
            self.stop()

    async def prefix_ticket(message, args):
        g, user, channel = message.guild, message.author, message.channel
        if not args or args == ['open']:
            try:
                result = await open_ticket(g,user)
            except discord.Forbidden:
                result = "Check my Manage Channels, Manage Roles and channel messaging permissions."
            except discord.HTTPException:
                result = "I couldn't open your ticket. Please try again."
            return await channel.send(result,allowed_mentions=NO_PINGS)
        if args[0] != 'setup':
            return await channel.send("Use `owo ticket`, `owo ticket setup` or `/close-ticket`.")
        if not user.guild_permissions.manage_guild:
            return await channel.send("You need Manage Server to configure tickets.")
        if len(args)==1:
            role = g.get_role(store.get(g.id,'tickets',0))
            current = role.mention if role else "Not configured"
            return await channel.send(
                f"🎫 **Ticket setup** · Current staff: {current}\nChoose a role within 2 minutes or type `owo ticket setup @Staff`. This affects new tickets only.",
                view=TicketSetup(user.id), allowed_mentions=NO_PINGS)
        match = re.fullmatch(r'<@&([0-9]{1,20})>',args[1]) if len(args)==2 else None
        if not match:
            return await channel.send("Mention one staff role, like `owo ticket setup @Staff`.")
        await channel.send(save_staff(g,g.get_role(int(match[1]))),allowed_mentions=NO_PINGS)

    async def open_ticket(g,user):
        staff = g.get_role(store.get(g.id,'tickets',0))
        if not staff or staff.is_default() or staff.managed:
            return "Ask a server manager to run `owo ticket setup` first."
        key = f'open:{user.id}'
        async with locks.setdefault(g.id,asyncio.Lock()):
            ch = g.get_channel(store.get(g.id,key,0))
            if not ch:
                allow = discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True)
                ch = await g.create_text_channel(f'ticket-{user.id}', overwrites={
                    g.default_role:discord.PermissionOverwrite(view_channel=False),
                    staff:allow, user:allow, g.me:allow},reason='Support ticket')
                store.put(g.id,key,ch.id)
                store.put(g.id,f'ticket:{ch.id}',[user.id,staff.id])
                await ch.send("🎫 **Support ticket**\nDescribe your issue here. Staff and administrators can read this channel. Use `/close-ticket` to close it.")
                await log(g,f"Ticket opened · {ch.id}")
        return f"Your ticket · {ch.mention}"

    @tree.command(name='ticket',description='Open a private support channel with staff')
    @app.guild_only()
    async def ticket(i: discord.Interaction):
        await i.response.defer(ephemeral=True)
        await i.followup.send(await open_ticket(i.guild,i.user),ephemeral=True)

    @tree.command(name='close-ticket',description='Close this ticket and keep its history for staff')
    @app.guild_only()
    async def close_ticket(i: discord.Interaction):
        g = i.guild
        key = f'ticket:{i.channel_id}'
        async with locks.setdefault(g.id,asyncio.Lock()):
            data = store.get(g.id,key)
            if not data or not (i.user.id==data[0] or i.user.get_role(data[1]) or i.permissions.manage_channels):
                return await i.response.send_message("Only the requester or staff can close an open ticket here.",ephemeral=True)
            await i.response.defer(ephemeral=True)
            overwrites = {k:v for k,v in i.channel.overwrites.items() if k.id != data[0]}
            await i.channel.edit(name=f'closed-{i.channel_id}',overwrites=overwrites)
            store.put(g.id,key,None)
            store.put(g.id,f'open:{data[0]}',None)
            await log(g,f"Ticket closed · {i.channel_id} by <@{i.user.id}>")
            await i.followup.send("Ticket closed. Staff retain access.",ephemeral=True)

    @tree.command(name='reply',description='Save a custom command or exact automatic reply. Omit response to remove.')
    @app.guild_only()
    @app.default_permissions(manage_guild=True)
    @app.checks.has_permissions(manage_guild=True)
    async def reply(i: discord.Interaction, kind: Literal['command','auto'], trigger: app.Range[str,1,80],
                    response: app.Range[str,1,1000]=None):
        key = trigger.strip().casefold()
        if not key or (kind=='command' and (not re.fullmatch('[a-z0-9_-]{1,32}',key) or key in reserved)):
            return await i.response.send_message("Choose an unused command name with letters, digits, - or _.",ephemeral=True)
        mapping = store.get(i.guild_id,kind,{})
        if response:
            mapping[key] = response
        else:
            mapping.pop(key,None)
        store.put(i.guild_id,kind,mapping)
        await i.response.send_message("Reply saved." if response else "Reply removed.",ephemeral=True)

    @tree.command(name='custom',description='List custom commands for this server')
    @app.guild_only()
    async def custom(i: discord.Interaction):
        names = sorted(store.get(i.guild_id,'command',{}))
        text = ' '.join(f'`owo {n}`' for n in names) or 'No custom commands yet.'
        await i.response.send_message(text[:1900],ephemeral=True)

    @tree.command(name='run',description='Run a server custom command by name')
    @app.guild_only()
    async def run_custom(i: discord.Interaction, name: str):
        text = store.get(i.guild_id,'command',{}).get(name.strip().casefold())
        if not text:
            return await i.response.send_message('Use `/custom` to see available commands.',ephemeral=True)
        await i.response.send_message(render(text,i.user),allowed_mentions=NO_PINGS)

    @tree.command(name='rank',description='View your level and progress to the next level')
    @app.guild_only()
    async def rank(i: discord.Interaction):
        xp = await asyncio.to_thread(run,i.guild_id,i.user.id,'rank-xp',game_path)
        await i.response.send_message(embed=rank_card(i.user,xp))

    def manage_auto(message):
        if not message.author.guild_permissions.manage_guild:
            return "You need Manage Server to configure automatic replies."
        parts = message.content.strip().split(maxsplit=3)
        action = parts[2].casefold() if len(parts)>2 else ''
        arg = parts[3].strip() if len(parts)>3 else ''
        gid = message.guild.id
        rules = store.get(gid, 'auto', {})
        if action == 'list':
            if not rules:
                return "No automatic replies yet. Try `owo ar add hello | Hi {user}!`"
            pages = (len(rules)+9)//10
            if arg and (not re.fullmatch('[0-9]{1,6}',arg) or not 1<=int(arg)<=pages):
                return f"Choose a page from 1 to {pages}."
            page = int(arg or 1)
            names = sorted(rules)[10*(page-1):10*page]
            return f"**Automatic replies · {page}/{pages}**\n"+'\n'.join(
                '• '+discord.utils.escape_markdown(name) for name in names)
        if action in ('remove','delete','show'):
            key = arg.casefold()
            if key not in rules:
                return "Trigger not found. Use `owo ar list`."
            if action=='show':
                return rules[key]
            del rules[key]
            store.put(gid,'auto',rules)
            return "Automatic reply removed."
        if action in ('add','edit','set'):
            trigger, sep, response = arg.partition('|')
            key = trigger.strip().casefold()
            response = response.strip()
            if not sep or not key or not response:
                return "Try `owo ar add hello | Hi {user}!`"
            if len(key)>80 or len(response)>1000 or '\n' in key:
                return "Use one line up to 80 characters for the trigger and up to 1,000 for the reply."
            if key.startswith('owo ') or key=='balance':
                return "Choose a trigger outside the bot commands."
            if action=='edit' and key not in rules:
                return "Trigger not found. Use `owo ar add` first."
            if action=='add' and key in rules:
                return "That trigger exists. Use `owo ar edit trigger | new reply`."
            rules[key] = response
            store.put(gid,'auto',rules)
            return "Automatic reply saved. Send the trigger by itself to test it."
        return ("**Automatic replies** · Exact match, ignoring capitalization.\n"
                "`owo ar add hello | Hi {user}! Welcome to {server}.`\n"
                "`owo ar edit hello | Hey!` · `owo ar list`\n"
                "`owo ar show hello` · `owo ar remove hello`")

    async def message_handler(message):
        g, user = message.guild, message.author
        if not g or user.bot or message.webhook_id or not message.content:
            return
        line = message.content.strip().casefold()
        words = line.split()
        bot_user = bot.user
        mention = re.match(rf'^<@!?{bot_user.id}>[,:]?\s*', line) if bot_user else None
        if words[:2]==['owo','chat'] or mention:
            raw = message.content.strip()
            prompt = raw[mention.end():] if mention else (raw.split(None,2)+['',''])[2]
            key = (g.id,message.channel.id,user.id)
            now = time.monotonic()
            expires,topic = chats.pop(key,(0,None))
            response,followup = chat_reply(prompt,topic if expires>now else None)
            if followup:
                if len(chats)>=1000:
                    chats.pop(next(iter(chats)))
                chats[key]=(now+180,followup)
            response = await ai_chat.reply(key,prompt,response)
            await message.channel.send(response,allowed_mentions=NO_PINGS,suppress_embeds=True)
            return True
        if len(words)>=2 and words[0]=='owo' and words[1] in ('ar','autoresponder','autoreply'):
            await message.channel.send(manage_auto(message),allowed_mentions=NO_PINGS)
            return True
        if words[:2] == ['owo','ticket']:
            await prefix_ticket(message,words[2:])
            return True
        if line.startswith('owo '):
            text = store.get(g.id,'command',{}).get(line[4:].strip())
            if text:
                await message.channel.send(render(text,user),allowed_mentions=NO_PINGS)
                return True
        else:
            if store.get(g.id,'chat-xp') and len(line)>=3:
                await asyncio.to_thread(run,g.id,user.id,'chat-xp',game_path)
            text = store.get(g.id,'auto',{}).get(line)
            if text and cooldowns.get(message.channel.id,0)<=time.monotonic():
                cooldowns[message.channel.id] = time.monotonic()+5
                await message.channel.send(render(text,user),allowed_mentions=NO_PINGS)
        return False

    @tree.command(name='reaction-role',description='Post a ⭐ panel for a cosmetic role with no permissions')
    @app.guild_only()
    @app.default_permissions(manage_roles=True)
    @app.checks.has_permissions(manage_roles=True)
    async def reaction_role(i: discord.Interaction, role: discord.Role):
        if not safe_role(role) or (i.user.id != i.guild.owner_id and i.user.top_role <= role):
            return await i.response.send_message("Choose a badge below both roles with no permissions or channel access.",ephemeral=True)
        await i.response.defer(ephemeral=True)
        post = await i.channel.send(f"⭐ **{discord.utils.escape_markdown(role.name)}**\nReact with ⭐ to get this badge. Remove your reaction to give it back.",allowed_mentions=NO_PINGS)
        await post.add_reaction('⭐')
        store.put(i.guild_id,f'badge:{post.id}',role.id)
        await i.followup.send("Badge panel posted. Delete the panel to stop new assignments.",ephemeral=True)

    async def badge(event, add):
        if not event.guild_id or str(event.emoji)!='⭐' or event.user_id==bot.user.id:
            return
        g = bot.get_guild(event.guild_id)
        if not g:
            return
        role = g.get_role(store.get(g.id,f'badge:{event.message_id}',0))
        if not safe_role(role):
            return
        try:
            member = event.member or await g.fetch_member(event.user_id)
            if not member.bot:
                change = member.add_roles if add else member.remove_roles
                await change(role,reason='Self-service badge')
        except discord.HTTPException:
            await log(g,'Badge change failed. Check role position and permissions.')

    @bot.listen()
    async def on_raw_reaction_add(payload):
        await badge(payload,True)

    @bot.listen()
    async def on_raw_reaction_remove(payload):
        await badge(payload,False)

    @bot.listen()
    async def on_raw_message_delete(payload):
        if payload.guild_id:
            for prefix in ('badge','draw'):
                key = f'{prefix}:{payload.message_id}'
                if store.get(payload.guild_id,key):
                    store.put(payload.guild_id,key,None)

    @tree.command(name='giveaway',description='Host a free community giveaway. The host delivers the prize.')
    @app.guild_only()
    @app.default_permissions(manage_guild=True)
    @app.checks.has_permissions(manage_guild=True)
    async def giveaway(i: discord.Interaction, prize: app.Range[str,1,120], minutes: app.Range[int,1,10080]):
        await i.response.defer(ephemeral=True)
        ends = int(time.time())+minutes*60
        title = discord.utils.escape_markdown(prize)
        post = await i.channel.send(f"🎉 **{title}**\nReact with 🎉 to enter for free. Ends <t:{ends}:R>.\nHosted by {i.user.mention} · Host delivers the prize.",allowed_mentions=NO_PINGS)
        await post.add_reaction('🎉')
        store.put(i.guild_id,f'draw:{post.id}',[i.channel_id,ends,title,None])
        await i.followup.send("Giveaway opened. Delete the post to cancel.",ephemeral=True)

    @tasks.loop(seconds=15)
    async def finish_draws():
        for gid,key,data in store.entries('draw:'):
            channel_id,ends,title,outcome = data
            if time.time()<ends:
                continue
            g = bot.get_guild(gid)
            if not g:
                continue
            try:
                channel = g.get_channel_or_thread(channel_id) or await bot.fetch_channel(channel_id)
                post = await channel.fetch_message(int(key.split(':')[1]))
                if outcome is None:
                    reaction = next((r for r in post.reactions if str(r.emoji)=='🎉'),None)
                    entrants = [u.id async for u in reaction.users(limit=None) if not u.bot] if reaction else []
                    outcome = f"Winner · <@{random.choice(entrants)}>" if entrants else 'No entries'
                    store.put(gid,key,[channel_id,ends,title,outcome])
                await post.edit(content=f"🎉 **{title}** · Closed\n{outcome}",allowed_mentions=NO_PINGS)
                store.put(gid,key,None)
                await log(g,f"Giveaway closed · {outcome}")
            except discord.NotFound:
                store.put(gid,key,None)
            except discord.HTTPException:
                continue

    @bot.listen()
    async def on_ready():
        if not finish_draws.is_running():
            finish_draws.start()

    return message_handler
