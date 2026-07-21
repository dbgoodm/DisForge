# Installing DisForge

This guide installs DisForge from source, connects it to your Discord server,
and verifies that the bot is online.

## 1. Prerequisites

You need:

- Python 3.11 or newer
- Git
- A Discord server where you can manage channels and roles
- A Claude, Codex/ChatGPT, or OpenAI-compatible AI provider

Check Python and Git in PowerShell:

```powershell
python --version
git --version
```

## 2. Download DisForge

```powershell
git clone https://github.com/dbgoodm/DisForge.git
Set-Location DisForge
```

## 3. Create the Python environment

Create a private virtual environment and install DisForge:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install .
```

On macOS or Linux, use `.venv/bin/python` instead of
`.\.venv\Scripts\python.exe`.

## 4. Prepare the Discord server

Discord Forum channels require a Community-enabled server.

1. Open **Server Settings → Enable Community** and complete the setup.
2. Create one public Forum channel for community reports, such as `app-forum`.
3. Create one private Forum channel for developers, such as `dev-forum`.
4. Add these status tags to both Forums:

   ```text
   New
   Triaged
   In Progress
   Complete
   ```

5. Allow community members to post and reply in the public Forum.
6. Restrict the developer Forum to your developer or moderator role.

You may add submission tags such as `Bug`, `Suggestion`, or
`Missing Information` to the public Forum. DisForge preserves these tags while
it synchronizes the workflow status.

## 5. Create the Discord bot

1. Open the [Discord Developer Portal](https://discord.com/developers/applications).
2. Select **New Application** and name it `DisForge`.
3. Open the application's **Bot** page and create or reset its token.
4. Save the token temporarily. Never commit or share it.
5. Under **Privileged Gateway Intents**, enable **Message Content Intent**.
6. In Discord, enable **Developer Mode** under **User Settings → Advanced**.
7. Right-click your server and select **Copy Server ID**.

Presence Intent and Server Members Intent are not required.

## 6. Run first-time setup

From the cloned `DisForge` folder, run:

```powershell
.\.venv\Scripts\python.exe -m disforge setup
```

The wizard asks for:

1. **Storage folder:** enter a relative folder such as `Project Data`.
2. **Discord bot token:** paste the token from the Developer Portal. The secure
   prompt intentionally displays no characters while you paste or type.
3. **Development server ID:** paste the server ID for immediate slash-command
   synchronization, or leave it blank for global synchronization.
4. **AI provider:** choose Claude, Codex/ChatGPT, or Local/Custom.

For Claude or Codex/ChatGPT, complete the browser sign-in if requested. For a
local/custom provider, enter its OpenAI-compatible base URL, model name, and
optional API key.

Wait for `AI triage test passed.`, review the summary, and enter `y` to write
the configuration. DisForge creates a private `.env` file and
`bot-config.json` inside the storage folder. The recommended `Project Data`
path and `.env` are excluded from Git.

## 7. Invite the bot

The setup wizard prints a Discord invitation URL. Open it, select your server,
and authorize the bot.

Do not grant Administrator. DisForge requests only:

- View Channels
- Send Messages
- Send Messages in Threads
- Read Message History
- Manage Threads

If the developer Forum denies access to `@everyone`, explicitly allow the bot
role or bot member to view it.

## 8. Start and verify DisForge

Run:

```powershell
.\.venv\Scripts\python.exe -m disforge
```

Leave this terminal open. Closing it or pressing `Ctrl+C` stops the bot.

Confirm the terminal reports that commands were synchronized and DisForge
connected. In Discord, run:

```text
/health
```

The response should say the bot is online and show the configured AI provider.

## 9. Create the first project

In Discord, run `/project create` and provide:

- A project name
- A short ticket prefix, such as `APP`
- The public Forum
- The developer Forum
- An optional relative project folder

Run `/project list` to confirm the project was saved. DisForge is now ready to
turn locked public Forum threads into AI-triaged Markdown issues.

## Troubleshooting

- **The token appears not to paste:** secure input is invisible. Paste once and
  press Enter.
- **Discord rejects the token:** copy the Bot token, not the Application ID,
  Public Key, or Client Secret. Reset the token if necessary.
- **Slash commands do not appear:** use the development server ID during setup
  for immediate server-specific synchronization, then restart the bot.
- **The bot cannot use the developer Forum:** grant its role View Channel,
  Send Messages, Send Messages in Threads, Read Message History, and Manage
  Threads in that Forum.
- **AI authentication fails:** rerun setup and complete the selected provider's
  sign-in or correct the compatible endpoint and model.
