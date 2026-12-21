# OwO
Independent Discord game. Unaffiliated with the original OwO bot. The in-game currency is Cowoncy. No purchases or wagering.
An original companion game for small Discord servers. Each server has its own SQLite save in trail.db. Keep one running instance and back up the database while stopped. Use durable storage for deployments. The bot only responds while running.

1. Import the ZIP at https://replit.com/import/zip if your account permits project creation, or extract locally with Python 3.11+. 
2. Create a dedicated bot application at https://discord.com/developers/applications. Use a new application because startup sync replaces its global slash commands. Enable Message Content Intent under Bot for prefix commands, or set ENABLE_PREFIX to 0 for slash only.
3. Install your application in your server with bot and applications.commands scopes and View Channels, Send Messages and Embed Links permissions.
4. Put your own bot token in Replit Secrets as DISCORD_TOKEN or a private local environment variable. Never paste it in chat or source files.
5. Press Run or use python -m pip install -r requirements.txt then python main.py. Run python -m unittest for offline tests.

Try /owo with command set to hunt, or owo hunt. Use owo help for the list. Try owo daily, owo buy compass, owo zoo, owo team fox, owo battle @friend, owo give @friend 10. Mention a player who has already played. Battles compare active companion power plus gear and level. Each 50 XP grants one level. Only duplicate companions can be sold. Cowoncy is for gameplay only.
