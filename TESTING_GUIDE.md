# DisForge — Live Testing Guide

Use this checklist while testing. Keep the bot's PowerShell window visible so
you can capture any errors. Never paste Discord tokens, AI keys, or account
credentials into chat.

## 1. Prepare the Discord test server

- [ ] Create or choose a private Discord test server.
- [ ] Open **Server Settings → Enable Community → Get Started** and finish the
  Community setup. Discord Forum channels require a Community-enabled server.
- [ ] Create one public Forum channel named `app-forum`.
- [ ] Create one private Forum channel named `dev-forum`.
- [ ] Add these status tags to both Forums:

  ```text
  New
  Triaged
  In Progress
  Complete
  ```

- [ ] Add submission tags to `app-forum`, such as:

  ```text
  Bug
  Suggestion
  Missing Information
  Incorrect Information
  ```

- [ ] Allow community members to view, post, and reply in `app-forum`.
- [ ] Restrict `dev-forum` to developers/moderators.
- [ ] Confirm your own Discord account can view both Forums.

## 2. Create the Discord application

- [ ] Open <https://discord.com/developers/applications>.
- [ ] Select **New Application**.
- [ ] Name it `DisForge`.
- [ ] Open the application's **Bot** page.
- [ ] Create or reset the bot token and keep it somewhere temporarily secure.
- [ ] Under **Privileged Gateway Intents**, enable **Message Content Intent**.
- [ ] Do not enable Presence Intent or Server Members Intent.
- [ ] In Discord, open **User Settings → Advanced** and enable **Developer
  Mode**.
- [ ] Right-click the test server, choose **Copy Server ID**, and keep the ID
  available.

## 3. Automated code check — already completed

This checks the bot's code before it connects to Discord. It does not configure
anything, contact Discord, or change your files. Codex has already run this check
successfully and confirmed that all 32 tests pass, so you may check this section
off and continue to Step 4.

If you want to repeat the check yourself, open PowerShell and run the two
commands below. The first command moves PowerShell into the project folder. The
second uses the project's private Python installation to run its tests.

```powershell
Set-Location 'C:\Users\NerdOne\Documents\DisForge'
.\.venv\Scripts\python.exe -m pytest -q
```

- [x] Codex confirmed the result says `32 passed`.
- [ ] The displayed `discord.py` Python 3.14 deprecation warnings are known and
  do not fail the tests.

## 4. Run first-time setup

Run:

```powershell
.\.venv\Scripts\python.exe -m disforge setup
```

Answer the prompts as follows:

1. **Storage folder inside this application:** enter `Project Data`.
2. **Discord bot token:** paste the token from the Developer Portal. The secure
   prompt will not display the pasted text.
3. **Development server ID:** paste the test server ID.
4. Choose one AI provider below.

### Option A — Codex/ChatGPT (recommended for the first test)

- [ ] Enter `2` at the AI-provider prompt.
- [ ] Complete the ChatGPT/Codex browser sign-in if requested.
- [ ] Wait for `AI triage test passed.`

Do not enter a localhost address when using Codex/ChatGPT.

### Option B — Claude

- [ ] Enter `1` at the AI-provider prompt.
- [ ] Complete the Claude account sign-in if requested.
- [ ] Wait for `AI triage test passed.`

### Option C — Local AI with Ollama

Ollama is not currently installed on this computer. Install it first:

```powershell
winget install --id Ollama.Ollama -e
```

Close and reopen PowerShell, then run:

```powershell
ollama --version
ollama pull qwen3:4b-instruct
ollama serve
```

Leave `ollama serve` running. In a second PowerShell window, verify it:

```powershell
Invoke-RestMethod http://localhost:11434/api/tags
```

The response should list `qwen3:4b-instruct`. Then choose `3` in the setup
wizard and enter:

```text
Endpoint: http://localhost:11434/v1
Model: qwen3:4b-instruct
API key: leave blank
```

`http://localhost:11434/v1` is an API base address, not a normal webpage. Use
`http://localhost:11434/api/tags` when checking Ollama in a browser.

### Finish setup

- [ ] Review the displayed bot, storage, server, and AI-provider summary.
- [ ] Enter `y` when asked to write the configuration.
- [ ] Confirm the wizard reports that setup is complete.
- [ ] Confirm it prints a Discord invitation URL.

Expected local files:

```text
.env
Project Data/
└── bot-config.json
```

## 5. Invite the bot

- [ ] Open the invitation URL printed by the setup wizard.
- [ ] Select the test server and authorize the bot.
- [ ] Do not grant Administrator.
- [ ] In both `app-forum` and `dev-forum`, confirm the bot can:

  ```text
  View Channel
  Send Messages
  Send Messages in Threads
  Read Message History
  Manage Threads
  ```

- [ ] If `dev-forum` denies access to `@everyone`, explicitly allow the bot
  role or bot member to view it.

## 6. Start the bot

Run:

```powershell
Set-Location 'C:\Users\NerdOne\Documents\DisForge'
.\.venv\Scripts\python.exe -m disforgeSet-Location 'C:\Users\NerdOne\Documents\DisForge'
.\.venv\Scripts\python.exe -m disforge
```

Leave this PowerShell window running.

- [ ] Confirm the log says commands were synced to the test server.
- [ ] Confirm the log says DisForge connected.
- [ ] In Discord, run `/health`.
- [ ] Confirm the response says the bot is online and shows the selected AI
  provider.

## 7. Create the project

Run `/project create` with:

```text
name: Example App
prefix: APP
public_forum: #app-forum
developer_forum: #dev-forum
project_folder: leave blank
```

- [ ] Confirm Discord reports that `Example App` was created.
- [ ] Run `/project list` and confirm `Example App` appears.
- [ ] Run `/project open`, select `Example App`, and confirm the Forum mappings
  and storage location.

Expected folder structure:

```text
Project Data/
└── data/
    └── <server-id>/
        └── Projects/
            └── Example App/
                ├── project.md
                ├── Backlog.md
                └── Issues/
                    ├── New/
                    ├── Triaged/
                    ├── In Progress/
                    └── Complete/
```

## 8. Test community intake

- [ ] In `app-forum`, create a post titled:

  ```text
  Search crashes after filtering
  ```

- [ ] Use this body:

  ```text
  When I search for an item and then select a filter, the application closes.
  I expected the filtered results to appear.
  ```

- [ ] Apply the `Bug` tag.
- [ ] Add a reply:

  ```text
  This happens consistently when the search contains more than ten results.
  ```

- [ ] Open the post menu and choose **Lock Post** or **Lock Thread**. Locking,
  not archiving, triggers intake.
- [ ] Watch the bot's PowerShell window while AI triage runs.
- [ ] Allow up to two minutes for the configured AI provider.

Expected Discord result in `dev-forum`:

```text
APP-001 — Search crashes after filtering
```

- [ ] Confirm exactly one developer post was created.
- [ ] Confirm its embed includes status, summary, category, priority,
  complexity, acceptance criteria, and a community-thread link.
- [ ] Confirm the developer post has the `New` tag.
- [ ] Confirm the public post retains `Bug` and receives the `New` tag.

Expected Markdown file:

```text
Project Data\data\<server-id>\Projects\Example App\Issues\New\
APP-001 Search crashes after filtering.md
```

- [ ] Confirm the file contains the public and developer Discord links,
  summary, acceptance criteria, discussion, status, and history.
- [ ] Confirm `Backlog.md` lists `APP-001` under `New`.

If automatic triage fails after you correct the reported problem, run
`/issue triage` from inside the locked public post.

## 9. Test the workflow folders

### Approve triage

- [ ] Press **Approve Triage** in the `APP-001` developer post.
- [ ] Confirm the embed and both Forum tags become `Triaged`.
- [ ] Confirm the Markdown file moves from `Issues\New` to `Issues\Triaged`.
- [ ] Confirm the history records your Discord identity and a UTC timestamp.

### Start work

- [ ] Press **Start Work**.
- [ ] Confirm the embed and tags become `In Progress`.
- [ ] Confirm the Markdown file moves to `Issues\In Progress`.
- [ ] Confirm `Backlog.md` updates.

### Complete

- [ ] Press **Complete**.
- [ ] Confirm the embed and tags become `Complete`.
- [ ] Confirm the Markdown file moves to `Issues\Complete`.
- [ ] Confirm the history contains all three human-approved transitions.

## 10. Test restart-safe buttons

- [ ] Create and lock a second post in `app-forum` titled:

  ```text
  Save button does not respond
  ```

- [ ] Confirm the bot creates `APP-002` and leaves it in `New`.
- [ ] Stop the bot with `Ctrl+C` in PowerShell.
- [ ] Restart it:

  ```powershell
  .\.venv\Scripts\python.exe -m disforge
  ```

- [ ] Return to the existing `APP-002` developer post.
- [ ] Press **Approve Triage**.
- [ ] Confirm the old button still works after restart.
- [ ] Run `/project list` and confirm the project still exists.

## 11. Test rebuilding

Delete only this generated file:

```text
Project Data\data\<server-id>\Projects\Example App\Backlog.md
```

Do not delete an issue Markdown file; issue files are permanent records.

- [ ] In Discord, run `/rebuild` and select `Example App`.
- [ ] Confirm `Backlog.md` is recreated.
- [ ] Confirm `APP-001` appears under `Complete`.
- [ ] Confirm `APP-002` appears under `Triaged`.
- [ ] Confirm the developer embeds and Forum tags still match Markdown.

## 12. Optional portable-copy test

Stop the original bot before starting the copy. Two copies must not connect with
the same Discord token simultaneously.

Copy the application without generated development folders:

```powershell
robocopy `
  'C:\Users\NerdOne\Documents\DisForge' `
  'C:\Users\NerdOne\Documents\DisForge-TestCopy' `
  /E `
  /XD .venv .git .pytest_cache __pycache__ graphify-out build `
  /XF *.pyc
```

Create a fresh virtual environment in the copy:

```powershell
Set-Location 'C:\Users\NerdOne\Documents\DisForge-TestCopy'
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m disforge
```

- [ ] Run `/project list` and confirm `Example App` remains.
- [ ] Confirm the copied bot uses its copied `Project Data` folder.
- [ ] Create and lock another report.
- [ ] Confirm the next issue becomes `APP-003` without migration or path edits.

Claude or Codex may require local account authentication again when moving to a
different computer. Rerunning setup with the same `Project Data` folder does not
delete the existing projects or Markdown.

## 13. Optional multi-project test

The core acceptance test needs only `app-forum` and `dev-forum`. Do this section
only if you want to verify multiple simultaneous projects.

The current design uses each project's parent Forum to identify that project,
so a second project requires a second public/developer Forum pair.

- [ ] Create `website-forum` and `website-dev-forum`.
- [ ] Add the four status tags to both.
- [ ] Run `/project create` with name `Website`, prefix `WEB`, and the new Forum
  pair.
- [ ] Run `/project list` and confirm both projects appear.
- [ ] Create and lock a post in `website-forum`.
- [ ] Confirm it creates `WEB-001` independently of the `APP` issue sequence.

## Results to send back

Do not include credentials. Copy this block into chat and replace each result:

```text
Automated tests: PASS / FAIL
Setup wizard: PASS / FAIL
AI provider used:
Bot invited: PASS / FAIL
/health: PASS / FAIL
Project created: PASS / FAIL
APP-001 created exactly once: PASS / FAIL
New folder: PASS / FAIL
Triaged folder: PASS / FAIL
In Progress folder: PASS / FAIL
Complete folder: PASS / FAIL
Public and developer tags synchronized: PASS / FAIL
Buttons survived restart: PASS / FAIL
/rebuild restored Backlog.md: PASS / FAIL
Portable copy test: PASS / FAIL / SKIPPED
Optional multi-project test: PASS / FAIL / SKIPPED

Errors or observations:
```
