# OwO
Independent Discord game. Unaffiliated with the original OwO bot. The in-game currency is Cowoncy. No purchases or wagering.
An original companion game for small Discord servers. Each server has its own SQLite save in trail.db. Keep one running instance and back up the database while stopped. Use durable storage for deployments. The bot only responds while running.

1. Import the ZIP at https://replit.com/import/zip if your account permits project creation, or extract locally with Python 3.11+. 
2. Create a dedicated bot application at https://discord.com/developers/applications. Use a new application because startup sync replaces its global slash commands. Enable Message Content Intent under Bot for prefix commands, or set ENABLE_PREFIX to 0 for slash only.
3. Install your application in your server with bot and applications.commands scopes and View Channels, Send Messages and Embed Links permissions.
4. Put your own bot token in Replit Secrets as DISCORD_TOKEN or a private local environment variable. Never paste it in chat or source files.
5. Press Run or use python -m pip install -r requirements.txt then python main.py. Run python -m unittest for offline tests.

Try /owo with command set to hunt, or owo hunt. Use owo help for the list. Try owo daily, owo buy compass, owo zoo, owo team fox, owo battle @friend, owo give @friend 10. Mention a player who has already played. Battles compare active companion power plus gear and level. Each 50 XP grants one level. Only duplicate companions can be sold. Cowoncy is for gameplay only.

## Discord server tools

Run `/features` for the menu and `/setup status` for the current server. Settings start disabled. Managers with Manage Server can configure them. Pick the options by name in Discord. Keep one running instance and persist both community.db and trail.db together.

| Command | Use |
| --- | --- |
| `/setup welcome` and `/setup goodbye` | Choose a channel and optional text containing {user} or {server}. Enable Server Members Intent in the Developer Portal and restart the service for join and leave events. |
| `/setup logs` | Choose a staff-only channel for bot moderation, tickets, giveaways, channel creation/deletion and available member events. Message content is not logged. |
| `/setup tickets` | Supply a dedicated staff role. Members use `/ticket`. The requester or staff can use `/close-ticket` to retain history for staff. Administrators can see tickets. |
| `/setup chat-xp` | Set enabled to true for 5 XP per minute of eligible chat (three or more characters outside OwO commands). Use `/rank` for level progress. The money leaderboard stays separate. |
| `/reply` | Choose command or auto, enter a trigger and response. Use {user} and {server}. Omit response to delete. Custom commands run as `owo name` or `/run name`. List them with `/custom`. Automatic replies match a whole message ignoring case, with a five-second channel cooldown. |
| `/reaction-role` | Select a cosmetic role with no grants or channel access, positioned below the manager and bot. React with ⭐ to add it, remove the reaction to remove it. Delete the post to retire the panel. |
| `/giveaway` | Choose a prize and duration in minutes. Free entry by 🎉 reaction. The bot draws from non-bot reactions present when it closes the post, normally within 15 seconds of the deadline. The host distributes the prize. Delete the post to cancel. |
| `/ban`, `/kick`, `/timeout`, `/purge` | Require the corresponding moderator permission. Purge skips pinned messages. Moderation respects role hierarchy. |

To disable a channel feature, run its setup without a channel. Omit staff to disable new tickets. Chat XP uses enabled=false. Prefix and auto replies require Message Content Intent. Grant View Channel, Send Messages, Embed Links and Read Message History where needed. Add Manage Channels and Manage Roles for tickets, Add Reactions for giveaways and badge panels, Manage Roles for badges, and the relevant moderation permissions only if used. Keep admin permissions off. Only run one bot client for this Discord application. Setup syncs the global commands defined here.

## Voice and music

Join a standard voice channel and try `owo sound chime` or `owo sound win`. Allow View Channel, Connect and Speak for the bot. It connects self-deafened. Give it Send Messages in the text channel for prefix replies. Hosting must support outbound Discord voice UDP. Install FFmpeg, libopus and espeak-ng in the runtime. On Railway with Railpack set RAILPACK_DEPLOY_APT_PACKAGES to `ffmpeg libopus0 espeak-ng`.

- Type `owo play Song Name` in a voice session. Local file attachments are optional. MP3, WAV, OGG, Opus and FLAC are supported up to 12 MiB and 10 minutes each. Use audio you have permission to share.
- Use `owo join`, `owo leave`, `owo queue`, `owo skip`, `owo pause`, `owo resume`, `owo volume` (0–100) and `owo stop`. Stop clears all pending tracks. The queue holds up to ten waiting items. Queue and volume reset on restart.
- `owo sound` includes chime, laser, win, sad, pop and drum. `owo tts` reads up to 180 characters aloud with local speech synthesis. Everyone listening can hear it.
- `owo voicewelcome on` requires Manage Server. When the bot is already in a channel and idle it greets a new arrival, at most once every 12 seconds. Default off. The bot leaves when alone or idle for five minutes.
- Voice commands use only the `owo` prefix. See `owo voice` for help.

### Playing songs by title

Join a regular voice channel and type `owo play lofi` or `owo play Song Name Artist`. After checking previously saved titles, the Docker deployment searches SoundCloud and YouTube through Lavalink, plus Audius, Jamendo via Openverse, Wikimedia Commons and Internet Archive in parallel. It tries another matching recording if opening a stream fails. Playback is capped at ten minutes. Tracks are buffered in memory. No upload, download step or API key is needed. Availability depends on the catalogs. Jamendo results require CC BY, BY-SA or CC0 and include attribution. Use `owo play jamendo: piano`, `owo play audius: lofi`, `owo play wiki: Moonlight Sonata` or `owo play archive: Moonlight Sonata` to search one source. Wikimedia and Archive results show a source and license link or label. The queue is shared by the voice channel.

Optional local favorites: attach a permitted audio file to `owo save Song Name` and use `owo play Song Name` in the same text channel. Titles ignore case and repeated spaces. The bot remembers the Discord message reference. Keep the original attachment available. Both the listener and bot need Read Message History.

`owo youtube Song Name` (also `owo yt` or `owo search youtube`) and unsuccessful voice searches offer a YouTube search button. Dollar by G Khan has a built-in official video link. Optionally configure YOUTUBE_API_KEY in the host's secret settings with YouTube Data API v3 enabled for a direct video result. The search phrase is sent to YouTube when this integration is enabled. YouTube playback uses the video player, outside the voice queue.

Use `owo play <YouTube video URL>` for a specific video, or `owo play soundcloud: Song by Artist` for SoundCloud alone. A search result can still require login or be unavailable for playback. The local Lavalink process listens on loopback and uses a generated password. Python checks audio before playing and keeps control of the Discord connection. Without the Docker image the Python-only fallback searches by video title across four catalogs.
