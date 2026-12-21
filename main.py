import math
import community
import os, asyncio, discord
from discord.ext import commands
from game import run

async def member_events(token):
    # Check Discord's application flags before requesting a privileged intent.
    async with discord.Client(intents=discord.Intents.none()) as probe:
        await probe.login(token)
        flags = probe.application.flags
        return flags.gateway_guild_members or flags.gateway_guild_members_limited


intents=discord.Intents.default()
if __name__ == '__main__' and os.getenv('DISCORD_TOKEN'):
    intents.members = asyncio.run(member_events(os.environ['DISCORD_TOKEN']))
    print('Member events enabled', intents.members, flush=True)
intents.message_content = os.getenv('ENABLE_PREFIX','1')=='1'

class Trail(commands.Bot):
    async def setup_hook(self):
        synced = await self.tree.sync()
        print("Synced commands", sorted(cmd.name for cmd in synced), flush=True)

# Keep the owner's Discord ID out of the public repository.
OWNER_ID = int(os.getenv("BOT_OWNER_ID") or "0")
bot=Trail(owner_id=OWNER_ID, command_prefix='owo ', intents=intents, help_command=None,
          allowed_mentions=discord.AllowedMentions.none())

DATABASE = os.path.join(os.getenv("RAILWAY_VOLUME_MOUNT_PATH") or ".", "trail.db")

BLUE = 0x82BDEA
GROUPS = {
    "🏅 Rankings": "top my leaderboard",
    "💰 Economy": "cash cowoncy give daily work shop buy",
    "🌱 Animals": "zoo hunt sell battle inv team inventory",
    "🎭 Social": "pray profile",
    "🔧 Utility": "help ping",
}
ALIASES = {"cowoncy":"cash", "inv":"inventory", "top":"leaderboard", "my":"profile"}
GUIDE = {
    "leaderboard": ("", "See the top 10 players by Cowoncy balance in this server."),
    "cash": ("", "Check your balance or use `owo cash @player` to check another player."),
    "give": ("@player 20", "Send Cowoncy to a player in this server."),
    "daily": ("", "Collect 100 Cowoncy every 24 hours."),
    "work": ("", "Earn 20 Cowoncy every five minutes."),
    "shop": ("", "Browse gear and prices."),
    "buy": ("compass", "Buy and equip a compass, shield or crown."),
    "zoo": ("", "See your animals and their base power."),
    "hunt": ("", "Find a companion and earn XP every 15 seconds."),
    "sell": ("fox", "Sell one duplicate animal. Your last one stays with you."),
    "battle": ("@player", "Compare companions and gain 5 XP. Both players need a pet."),
    "inventory": ("", "Check your equipped gear."),
    "team": ("fox", "Choose a pet from your zoo. Omit the name to see your current pet."),
    "pray": ("@player", "Use `owo pray` for yourself or mention a player. Give +1 reputation once every 12 hours."),
    "profile": ("", "Check level, XP, wins, reputation and species collected."),
    "help": ("hunt", "Look up a command or use `owo help` for the full list."),
    "ping": ("", "Check the bot’s Discord connection latency."),
}


def card(user, title, body):
    embed = discord.Embed(description=body, color=BLUE)
    embed.set_author(name=title, icon_url=str(user.display_avatar.url))
    return {"embed": embed}


def is_owner(user):
    return OWNER_ID > 0 and user.id == OWNER_ID


def help_card(user, topic):
    key = ALIASES.get(topic, topic)
    if key in GUIDE:
        args, detail = GUIDE[key]
        if not is_owner(user):
            if key == "cash":
                detail = "Check your own Cowoncy balance."
            elif key == "give":
                return card(user, "🔑 Owner only", "Only the bot owner can transfer Cowoncy.")
        example = f"owo {topic} {args}".strip()
        return card(user, f"📖  {topic}", f"{detail}\n\n**Example**  `{example}`")
    intro = "Choose a command below." if not topic else "I don’t recognize that command."
    result = card(user, "Command List", intro + "\nTry `owo help hunt` for details or use `/owo`.")
    for title, commands in GROUPS.items():
        chips = " ".join(f"`{cmd}`" for cmd in commands.split() if cmd != "give" or is_owner(user))
        result["embed"].add_field(name=title, value=chips, inline=False)
    if is_owner(user):
        result["embed"].add_field(name="🔑 Owner", value="`/owner add` `/owner give` `/owner cash` `/give` `/cash`", inline=False)
    result["embed"].set_footer(text="Server tools · /features    •    Level card · /rank")
    return result


async def answer(guild,user,line):
    parts = line.casefold().split()
    head = parts[0] if parts else "help"
    key = ALIASES.get(head, head)
    command = " ".join(parts)
    name = discord.utils.escape_markdown(discord.utils.escape_mentions(user.display_name))
    # Prefix and slash commands share this check after alias resolution.
    if not is_owner(user) and (key == "give" or (key == "cash" and len(parts) > 1)):
        return {"content": "🔒 Only the bot owner can do that. Use `owo cash` for your own balance."}
    if key == "owner":
        if not is_owner(user):
            text = "Only the configured bot owner can use this command."
        elif command == "owner status":
            text = f"Connected to {len(bot.guilds)} servers · Prefix commands {'on' if intents.message_content else 'off'}"
        elif len(parts)==3 and parts[1]=="add":
            text = await asyncio.to_thread(run, guild.id, user.id,
                f"grant <@{user.id}> {parts[2]}", DATABASE, owner_id=OWNER_ID)
        elif len(parts)==4 and parts[1] in ("give", "add"):
            text = await asyncio.to_thread(run, guild.id, user.id,
                f"grant {parts[2]} {parts[3]}", DATABASE, owner_id=OWNER_ID)
        elif parts[1:2]==["cash"] and len(parts)<=3:
            return await answer(guild, user, " ".join(parts[1:]))
        else:
            text = ("Owner verified. Grants create Cowoncy in this server.\n"
                    "`owo owner add 10000` · Credit yourself\n"
                    "`owo owner give @player 10000` · Credit a player\n"
                    "`owo owner cash @player` · Check balance\n"
                    "`owo owner status` · Check bot")
        return card(user, "🔑  Owner", text)
    if key == "help":
        return help_card(user, " ".join(parts[1:]))
    if key not in GUIDE:
        return help_card(user, head)
    if key == "ping":
        latency = bot.latency
        return {"content": f"🏓 | **Pong!** {latency*1000:.0f} ms" if math.isfinite(latency) else "🏓 | Connecting…"}
    text = await asyncio.to_thread(run, guild.id, user.id, " ".join([key, *parts[1:]]), DATABASE)
    if key == "cash" and len(parts)==1:
        amount = int(text.split("·")[-1].split()[0])
        return {"content": f"💶 | **{name}**, you currently have **__{amount:,}__ cowoncy!**"}
    if key == "cash":
        return {"content": f"💶 | {text}"}
    titles = {"zoo":"🌱 Zoo", "shop":"🛍️ Shop", "inventory":"🎒 Inventory",
              "profile":"🎭 Profile", "leaderboard":"🏅 Cowoncy · Server top 10", "team":"🐾 Team"}
    if key in titles:
        return card(user, titles[key], text)
    icon = {"hunt":"🐾", "battle":"⚔️", "pray":"✨"}.get(key,"💶")
    if text.startswith("Try again"):
        icon = "⏳"
    return {"content": f"{icon} | **{name}** · {text}"}


@bot.tree.command(name='owo',description='Enter a command such as hunt, daily, team fox or help')
async def trail(interaction:discord.Interaction, command:str='help'):
    if not interaction.guild:
        return await interaction.response.send_message('Play in a server.')
    await interaction.response.defer()
    await interaction.followup.send(**await answer(interaction.guild,interaction.user,command))

owner_group = discord.app_commands.Group(
    name="owner", description="Manage Cowoncy as the bot owner", guild_only=True)
bot.tree.add_command(owner_group)
Amount = discord.app_commands.Range[int, 1, 999999999]


async def wallet_reply(interaction, action, player=None, amount=None):
    if not interaction.guild:
        return await interaction.response.send_message("Use this in a server.", ephemeral=True)
    if (action != "cash" or player is not None) and not is_owner(interaction.user):
        return await interaction.response.send_message(
            "🔒 Owner only. Use `/cash` without a player for your balance.", ephemeral=True)
    if player is not None:
        if player.bot or player.guild.id != interaction.guild.id:
            return await interaction.response.send_message("Choose a player in this server.", ephemeral=True)
        action += f" <@{player.id}>"
    if amount is not None:
        action += f" {amount}"
    await interaction.response.defer(ephemeral=True)
    result = await answer(interaction.guild, interaction.user, action)
    await interaction.followup.send(ephemeral=True, **result)


@owner_group.command(name="add", description="Owner only · Create Cowoncy for yourself")
async def owner_add(interaction: discord.Interaction, amount: Amount):
    await wallet_reply(interaction, "owner add", amount=amount)


@owner_group.command(name="give", description="Owner only · Credit a player without spending your balance")
async def owner_give(interaction: discord.Interaction, player: discord.Member, amount: Amount):
    await wallet_reply(interaction, "owner give", player, amount)


@owner_group.command(name="cash", description="Owner only · Check a player’s Cowoncy balance")
async def owner_cash(interaction: discord.Interaction, player: discord.Member):
    await wallet_reply(interaction, "owner cash", player)


@bot.tree.command(name="give", description="Owner only · Transfer Cowoncy from your own balance")
@discord.app_commands.guild_only()
async def transfer(interaction: discord.Interaction, player: discord.Member, amount: Amount):
    await wallet_reply(interaction, "give", player, amount)


@bot.tree.command(name="cash", description="Check your balance. Only the owner can select another player.")
@discord.app_commands.guild_only()
async def balance(interaction: discord.Interaction, player: discord.Member = None):
    await wallet_reply(interaction, "cash", player)


@bot.tree.command(name="pray", description="Give yourself or another player +1 reputation every 12 hours")
@discord.app_commands.guild_only()
@discord.app_commands.describe(player="Leave blank to pray for yourself")
async def pray(interaction: discord.Interaction, player: discord.Member = None):
    command = f"pray <@{player.id}>" if player else "pray"
    await trail.callback(interaction, command)


community_handler = None


@bot.event
async def on_message(message):
    if community_handler and await community_handler(message):
        return
    if message.guild and not message.author.bot and message.content.lower().startswith('owo '):
        await message.channel.send(**await answer(message.guild,message.author,message.content[4:]))

@bot.event
async def on_ready():
    print('OwO connected as',bot.user)

if __name__=='__main__':
    if not os.getenv('DISCORD_TOKEN'): raise SystemExit('Add DISCORD_TOKEN in Secrets first.')
    community_handler = community.install(
        bot, community.Store(os.path.join(os.path.dirname(DATABASE), 'community.db')),
        DATABASE, run, set(GUIDE) | set(ALIASES) | {'owner','grant','rank-xp','chat-xp'})
    bot.run(os.environ['DISCORD_TOKEN'])
