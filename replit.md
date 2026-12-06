# Running the Discord bot on Replit

This project keeps the imported Python Discord Bot Template structure and uses Python 3.12 with discord.py 2.7.1.

## Start and stop

- Use the **Run Discord bot** workflow (the Run button).
- Its command is `python -u bot.py`, run from the project root.
- This is a background Discord bot with console output, not a web app. No HTTP port or web preview is needed.
- Stop the workflow to disconnect the bot.

Dependencies are listed in `requirements.txt` and installed in the Replit Python environment.

## Configuration

- `TOKEN`: the Discord application bot token, stored only in Replit Secrets.
- `PREFIX`: the command prefix, configured as a shared environment variable.
- `INVITE_LINK`: the bot invite URL, configured as a shared environment variable.

Never put the bot token in source code, documentation, or chat. Restart the workflow after changing configuration.

Generate invite links in the Discord Developer Portal with the `bot` and `applications.commands` scopes and only the permissions needed. The currently supplied invite requests Administrator and additional RPC scopes; these are not required simply to connect the bot.

## Discord commands

The imported template loads commands but does not automatically synchronize slash commands.

1. Invite the bot to the intended server.
2. As the Discord application owner, send your configured prefix followed by `sync global` directly to the bot in a DM (for example, `*sync global` if the prefix is `*`). Discord provides message content in DMs even when message-content intent is disabled.
3. Allow time for global command registration, then use `/ping` to check responsiveness.

Alternatively, the owner can mention the bot in a server and send `@Bot sync guild` to register commands for that server.

Normal prefix commands in servers are disabled in the imported template. To enable them, enable **Message Content Intent** in the Discord Developer Portal and uncomment `intents.message_content = True` in `bot.py`, then restart. The message-content warning is expected while that intent is disabled.

## Storage and verification

- SQLite data is created at `database/database.db` from `database/schema.sql`.
- Logs appear in the workflow console and `discord.log`.
- Startup was verified with a successful Discord Gateway connection and all five cogs loaded.
- `python -m compileall -q bot.py cogs database` and `python -m pip check` passed.
- Actual command responses inside a Discord server have not been exercised.
