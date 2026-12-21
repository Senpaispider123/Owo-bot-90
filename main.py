import os, asyncio, discord
from discord.ext import commands
from game import run

intents=discord.Intents.default()
intents.message_content = os.getenv('ENABLE_PREFIX','1')=='1'

class Trail(commands.Bot):
    async def setup_hook(self):
        await self.tree.sync()

# Keep the owner's Discord ID out of the public repository.
OWNER_ID = int(os.getenv("BOT_OWNER_ID") or "0")
bot=Trail(owner_id=OWNER_ID, command_prefix='owo ', intents=intents, help_command=None,
          allowed_mentions=discord.AllowedMentions.none())

DATABASE = os.path.join(os.getenv("RAILWAY_VOLUME_MOUNT_PATH") or ".", "trail.db")

async def answer(guild,user,line):
    command = line.strip().casefold()
    if command in ("owner", "owner status"):
        if not OWNER_ID or not await bot.is_owner(user):
            text = "Only the configured bot owner can use this command."
        elif command == "owner":
            text = "Owner verified. Use `owo owner status` to check the bot."
        else:
            text = f"Connected to {len(bot.guilds)} servers · Prefix commands {'on' if intents.message_content else 'off'}"
    else:
        text=await asyncio.to_thread(run,guild.id,user.id,line,DATABASE)
    return discord.Embed(title='🌿 OwO', description=text, color=0x207F66).set_footer(text=user.display_name)

@bot.tree.command(name='owo',description='Enter a command such as hunt, daily, team fox or help')
async def trail(interaction:discord.Interaction, command:str='help'):
    if not interaction.guild:
        return await interaction.response.send_message('Play in a server.')
    await interaction.response.defer()
    await interaction.followup.send(embed=await answer(interaction.guild,interaction.user,command))

@bot.event
async def on_message(message):
    if message.guild and not message.author.bot and message.content.lower().startswith('owo '):
        await message.channel.send(embed=await answer(message.guild,message.author,message.content[4:]))

@bot.event
async def on_ready():
    print('OwO connected as',bot.user)

if __name__=='__main__':
    if not os.getenv('DISCORD_TOKEN'): raise SystemExit('Add DISCORD_TOKEN in Secrets first.')
    bot.run(os.environ['DISCORD_TOKEN'])
