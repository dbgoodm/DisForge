# Troubleshooting DisForge

Use this guide when setup, Discord, AI triage, workflow controls, or local
project files do not behave as expected.

## Before changing anything

- Never paste a Discord token, AI key, `.env` contents, or account credential
  into a chat, screenshot, issue, or log report.
- Stop the bot with `Ctrl+C` before changing its setup or copying the
  installation.
- Never run two copies with the same Discord token at the same time.
- Back up `.env` and your selected storage folder before manual recovery.
- Treat issue Markdown as permanent project data. `Backlog.md` is derived and
  can be rebuilt.

## Quick health check

Run these commands from the cloned `DisForge` folder:

```powershell
python --version
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m disforge
```

Python must be version 3.11 or newer. Leave the final command running, then use
`/health` in Discord. Closing the terminal or pressing `Ctrl+C` stops the bot.

## Setup problems

### Python shows `>>>` instead of DisForge setup

Only the Python executable was launched. Exit the Python console:

```python
exit()
```

Then run the complete command from the DisForge folder:

```powershell
.\.venv\Scripts\python.exe -m disforge setup
```

### The Discord token appears not to paste

The secure token prompt intentionally displays no letters, dots, or cursor
movement. Paste the token once and press Enter.

If DisForge says `Discord bot token cannot be empty`, no text was received. Try
`Ctrl+Shift+V`, right-click, or **Paste** from the terminal menu.

If DisForge says `Discord rejected that bot token`, text was received but it
was not a valid current bot token.

### `Discord rejected that bot token`

1. Open your application in the Discord Developer Portal.
2. Open **Bot**, reset the token, and copy the new value.
3. Do not use the Application ID, Public Key, or Client Secret.
4. Paste the token without quotes or a `Bot ` prefix.

Resetting the token invalidates the old value. Rerun setup anywhere the old
token was configured.

### The storage folder is rejected

DisForge requires a relative subfolder inside its installation. Use:

```text
Project Data
```

Do not enter an absolute path, the DisForge folder itself, or a path containing
`..`. External data roots are intentionally unsupported so the installation
remains portable.

### Setup says an existing configuration was found

Enter `n` to leave the current setup unchanged. Enter `y` only when you intend
to replace the bot token, server ID, storage selection, or AI configuration.
Using the same storage folder does not delete its existing issue Markdown.

### Setup completes and the program exits

That is expected. Setup writes the configuration and invitation URL, then
stops. Start the bot separately:

```powershell
.\.venv\Scripts\python.exe -m disforge
```

### `DISCORD_TOKEN is required` or `DISFORGE_CONFIG_FILE is required`

Run DisForge from the installation folder containing `.env`:

```powershell
Set-Location 'C:\path\to\DisForge'
.\.venv\Scripts\python.exe -m disforge
```

If `.env` does not exist, run setup. Do not copy secrets into `.env.example`.

## Startup warnings

### Guild or voice-support warnings during setup

Warnings about the Guilds intent during the token-only setup check, or missing
PyNaCl/voice support, do not block DisForge. The bot does not use Discord voice.

**Message Content Intent is required.** Enable it on the application's **Bot**
page in the Discord Developer Portal.

### Python or `discord.py` deprecation warnings

Known deprecation warnings may appear on newer Python versions. They do not
represent a failed check when the test summary still says all tests passed.

## Discord connection and command problems

### The bot appears offline

- Confirm the DisForge terminal is still open and running.
- Look for the `DisForge connected` log message.
- Confirm the bot was invited to the same server used during setup.
- If its token was reset, rerun setup with the new token.

### Slash commands do not appear

For immediate development-server synchronization, rerun setup and enter the
server ID copied with Discord Developer Mode. Restart the bot afterward.

If the server ID is blank, Discord uses global command synchronization, which
may not appear immediately. Also confirm the bot was invited with both the
`bot` and `applications.commands` scopes by using the setup wizard's invitation
URL.

### A command says permission is required

Management actions require your account to have **Manage Server** or **Manage
Threads**. Discord Administrator also satisfies the check, but the bot itself
should not be granted Administrator.

### The bot cannot read or write a Forum

Grant the bot role or member these permissions in both configured Forums:

- View Channel
- Send Messages
- Send Messages in Threads
- Read Message History
- Manage Threads

For a private developer Forum, explicitly allow the bot to view the channel.

### `/project create` is rejected

Check the reported error:

- The prefix must be 2–8 letters or numbers and begin with a letter.
- The public and developer Forums must be different Discord Forum channels.
- Project names and custom folders must be safe folder names.
- Project names, prefixes, Forums, and data folders cannot conflict with an
  existing project.

Use `/project list` and `/project open` to inspect existing mappings before
creating another project.

## Intake and triage problems

### Locking a public thread creates nothing

Confirm all of the following:

1. The bot was running when the thread was locked.
2. The thread belongs to the public Forum mapped by `/project create`.
3. Message Content Intent is enabled.
4. The bot can read the starter post and replies.
5. The thread has not already been tracked.

If the bot was offline when the thread was locked, start it and run
`/issue triage` inside the locked public thread.

### `The thread has no readable user messages`

Enable Message Content Intent and confirm **View Channel** and **Read Message
History** in the public Forum. Restart the bot after changing the intent.

### `This public thread is already tracked`

This is duplicate protection, not data loss. Open the existing developer issue
or use `/project open` to confirm the project mapping. Do not delete files to
force a second issue.

### `Configured developer Forum no longer exists`

The configured Forum was deleted or is no longer visible to the bot. Restore
its permissions or use `/project edit` to select the replacement Forum, then
retry triage.

## AI provider problems

### `Codex is not signed in; run setup again`

Stop the bot, rerun setup, choose **Codex/ChatGPT**, and complete the browser
sign-in when prompted. Start the bot again after setup finishes.

### Claude sign-in does not complete

Rerun setup, choose **Claude**, and finish the account sign-in. If setup reports
that the bundled Claude login tool is missing, reinstall DisForge's Python
dependencies in the virtual environment.

### Local/custom AI setup fails

Both a base URL and model name are required. Confirm:

- The model server is running and reachable from this computer.
- The URL is the OpenAI-compatible API base URL, not a dashboard webpage.
- The configured model name exactly matches a model served by the endpoint.
- The API key is present when the server requires one.

Rerun setup after correcting the endpoint or model.

### AI returns invalid JSON or missing acceptance criteria

DisForge rejects incomplete AI output instead of writing a malformed issue.
Retry `/issue triage`. If it repeats, verify the provider and model support
structured JSON output, then rerun setup with a compatible model.

## Workflow and synchronization problems

### A workflow button does nothing

- Use the button inside the tracked developer thread.
- Confirm your account has **Manage Threads** or **Manage Server**.
- Follow the required order: `New → Triaged → In Progress → Complete`.
- If the bot restarted, wait until it reports that it connected before using
  the persistent controls.

An error such as `Cannot move New to Complete; next state is Triaged` means the
requested transition skipped a required state.

### Markdown moved but Discord did not update

DisForge saves the permanent Markdown state before attempting the Discord view
update. Fix the bot's Forum permissions, then run `/rebuild` for that project.
The rebuild regenerates issue files and `Backlog.md` and repairs reachable
developer posts and Forum tags.

### Forum status tags do not synchronize

Create tags named exactly `New`, `Triaged`, `In Progress`, and `Complete` in
both Forums. Confirm the bot has **Manage Threads**, then run `/rebuild`.
Submission tags such as `Bug` or `Suggestion` should remain intact.

## Files, rebuild, and recovery

### `Backlog.md` is missing or stale

Run `/rebuild` and select the project. `Backlog.md` is derived from the issue
Markdown and is safe to regenerate.

### An issue Markdown file is rejected

Errors such as `Missing Summary section`, `No acceptance criteria`, or
`Unsupported DisForge issue schema` mean a permanent issue file is incomplete
or was edited into an unsupported format. Restore that file from version
control or a backup before rebuilding. Do not replace it with `Backlog.md` or
edit `bot-config.json` to imitate issue data.

### `Could not read DisForge configuration`

`bot-config.json` is missing, unreadable, or invalid JSON. Stop the bot and
restore the file from a known-good backup. Keep the existing issue Markdown;
do not delete the storage folder. If no backup exists, preserve the entire
folder before attempting manual repair.

### Moving the installation to another computer

1. Stop the original bot.
2. Copy the complete DisForge folder, including `.env` and the storage folder.
3. Do not copy `.venv`; create a new virtual environment and reinstall.
4. Reauthenticate Claude or Codex if requested.
5. Start only the copied instance and run `/project list` and `/health`.

Never start the original and copied bot with the same token simultaneously.

## Reporting a problem

Include:

- The exact command or Discord action that failed
- The complete error message with secrets removed
- Python version
- Operating system
- AI provider name, but no account details or key
- Whether `/health` works
- Whether the failure repeats after one clean restart

Do not include `.env`, tokens, API keys, private issue contents, or screenshots
that expose credentials. Open a GitHub issue at
<https://github.com/dbgoodm/DisForge/issues> after removing sensitive data.
