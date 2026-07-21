# DisForge — Development Architecture Plan

Status: In development  
Product name: DisForge  
Architecture style: Organic, cell-based development  

## 1. Product Outcome

Build DisForge as a downloadable, self-hosted Discord bot that lets an individual configure
their own Discord server, local Markdown storage, and AI provider. Supported
provider paths are Claude account, Codex/ChatGPT account, or a local/custom
OpenAI-compatible endpoint. One installation can manage multiple projects.
After initial local setup, normal project management happens inside Discord.

Names and paths from the early example project are not the product name,
defaults, or required configuration.

## 2. Non-Negotiable Constraints

- Python application using `discord.py`.
- No SQL or NoSQL database of any kind.
- Markdown issue files are the permanent source of truth.
- JSON is used only for installation and project configuration.
- Discord is the everyday user interface.
- Initial machine setup may run locally because Discord cannot select a local
  folder, complete a browser-based AI login, or verify a local model server on
  the user's computer.
- No storage path, Discord server, forum, project, or AI provider is hard-coded.
- A copied installation remains usable after Python dependencies are restored;
  Claude or Codex may require the user to authenticate again on the new machine.
- Local and custom model servers are configured by URL and model name; the bot
  does not install or manage model runtimes.
- AI performs triage only. It never changes workflow state or implements code.
- Humans approve state changes through Discord buttons or slash commands.
- Version 1 states are exactly `New`, `Triaged`, `In Progress`, and `Complete`.
- Each issue Markdown file physically moves to the folder matching its state.
- One installation can manage multiple projects and, later, multiple Discord
  servers without changing the storage model.

## 3. The Organic Development Model

The project will be built from the smallest independently useful pieces upward.

| Level | Meaning in this project |
|---|---|
| Cell | One behavior with one clear input, output, and runnable check |
| Tissue | A group of related cells, such as setup or issue intake |
| Organ | A complete user workflow made from several tissues |
| Organism | The installable bot operating end to end |

Rules for every cell:

1. It must produce one observable behavior.
2. It must have one focused automated check or acceptance check.
3. It must not depend on a later speculative feature.
4. It is complete before work begins on the next dependent cell.
5. It uses the existing module structure until a real split is needed.

## 4. Organism Overview

```mermaid
flowchart LR
    Community["Community Forum Post"] --> Lock["Moderator locks post"]
    Lock --> Intake["Discord intake cell"]
    Intake --> AI["Claude or Codex triage cell"]
    AI --> Markdown["New Markdown issue"]
    Markdown --> Dev["Developer Forum issue post"]
    Dev --> Human["Human presses workflow button"]
    Human --> State["Validated state transition"]
    State --> Move["Markdown file moves folder"]
    Move --> Sync["Embed, tags, and backlog update"]
```

There are two entry surfaces:

- **Local setup surface:** installation, storage selection, Discord token, and
  AI authentication.
- **Discord surface:** project creation, issue intake, triage approval, work
  progress, completion, and recovery commands.

## 5. Permanent Data Architecture

The setup wizard starts with no selected storage path. For Version 1 it asks the
user to choose a folder inside the downloaded project directory. This preserves
the requirement that copying the project folder copies all permanent data.
External absolute storage paths are deferred because they would break that
portability guarantee.

Example generated structure after the user chooses `ProjectData`:

```text
DisForge/
├── .env                         # Discord token; generated and gitignored
├── ProjectData/                 # Name and location chosen during setup
│   ├── bot-config.json          # Installation and Discord mappings
│   └── data/
│       └── server-id/
│           └── Projects/
│               ├── website-redesign/
│               │   ├── project.md
│               │   ├── Backlog.md       # Derived from issue Markdown
│               │   └── Issues/
│               │       ├── New/
│               │       ├── Triaged/
│               │       ├── In Progress/
│               │       └── Complete/
│               └── new-game/
│                   └── ...
└── disforge/                    # Application package
```

### Markdown owns

- Issue identity and project identity
- Original community discussion
- Discord source and developer thread IDs
- AI summary and suggestions
- Acceptance criteria
- Current status
- Status history and human actor
- Timestamps and source links

### JSON configuration owns

- Schema version
- Selected relative storage root
- Selected AI provider name
- Discord guild and forum mappings
- Project names, slugs, and issue prefixes
- Non-secret setup preferences

### External authentication owns

- Claude account session
- Codex/ChatGPT account session

Local providers may require no authentication. If a custom endpoint requires a
key, it belongs in `.env`, never in Markdown or committed configuration.

The bot stores neither AI passwords nor copied provider session tokens.

## 6. Minimal Runtime Modules

The existing Python skeleton already contains most of the necessary boundaries.
Version 1 should reuse them and rename them away from the example project rather
than introducing service, repository, factory, or plugin frameworks.

```text
disforge/
├── __main__.py       # run, setup, and health entry points
├── config.py         # generated configuration loading and validation
├── models.py         # Project, Issue, Triage, and state transitions
├── storage.py        # JSON registry plus Markdown discovery
├── markdown.py       # atomic issue writes, moves, and backlog generation
├── ai.py             # Provider dispatch and triage result validation
├── discord_bot.py    # events, slash commands, embeds, and persistent buttons
└── setup_wizard.py   # first-run local setup
```

Keep the AI providers in `ai.py` until their implementations make that file
genuinely difficult to maintain. Three short functions do not need a plugin
ecosystem wearing a trench coat.

## 7. Tissues and Cells

### Tissue A — Identity and Foundation

| Cell | Behavior | Completion gate |
|---|---|---|
| A1 DisForge identity | Rename package, commands, generated metadata, and documentation from the sample name to DisForge | No legacy sample-name runtime references remain; existing tests pass after import updates |
| A2 Domain model | Define Project, Issue, Triage, and the four-state transition map | Valid transitions pass; skipped and backward transitions fail |
| A3 Atomic Markdown | Write valid issue Markdown and move it between status folders without partial files | A forced rewrite leaves one complete file in exactly one status folder |
| A4 Configuration registry | Store only installation and Discord/project mappings in JSON using relative paths | Restart reloads every project without storing issue content in JSON |

### Tissue B — Local First-Run Setup

| Cell | Behavior | Completion gate |
|---|---|---|
| B1 Setup detection | Running the app without configuration launches setup instead of crashing | Clean download enters setup; configured download starts normally |
| B2 Storage selection | User chooses and validates a writable relative storage folder | Setup creates the chosen structure and survives a copied-folder test |
| B3 Discord connection | User enters a bot token and receives the correct invite URL and permission checklist | Bot logs in and `/health` responds in the selected test server |
| B4 AI selection | User selects `Claude`, `Codex`, or `Local/Custom`; no provider is assumed | Configuration stores only the provider name and safe options |
| B5 Authentication check | Setup launches the provider login and sends one harmless validation prompt | Setup reports authenticated, rate-limited, or failed with a useful recovery step |
| B6 Setup summary | Show exactly what will be written before committing configuration | Cancel writes nothing; confirm produces a restartable installation |

### Tissue C — AI Triage

| Cell | Behavior | Completion gate |
|---|---|---|
| C1 Triage contract | Accept title and discussion; return summary, criteria, priority, complexity, and category | Malformed or incomplete provider output is rejected without creating an issue |
| C2 Local/custom provider | Send one structured request to a user-configured OpenAI-compatible endpoint | A reachable local server returns the same validated triage JSON without cloud credentials |
| C3 Claude provider | Call Claude Agent SDK with all tool use denied and one bounded triage request | A signed-in Claude user receives validated triage JSON |
| C4 Codex provider | Call the Python Codex SDK in a read-only, tool-restricted triage session | A signed-in ChatGPT/Codex user receives the same validated triage JSON |
| C5 Provider failure | Preserve the locked community thread and allow `/issue triage` retry | Timeout, login expiry, unavailable local server, and limit exhaustion create no duplicate issue |

Provider facts to verify again during implementation because provider policies
can change:

- Anthropic currently documents `pip install claude-agent-sdk`; its Python wheel
  bundles the Claude Code CLI. Anthropic currently says Agent SDK and third-party
  app usage still draws from individual subscription limits, while recommending
  API billing for shared production automation. See the
  [Claude Agent SDK Python repository](https://github.com/anthropics/claude-agent-sdk-python)
  and [Claude subscription guidance](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan).
- OpenAI currently documents `pip install openai-codex`; published Python SDK
  builds include a pinned Codex runtime. Local Codex supports ChatGPT sign-in,
  but must not be exposed as a shared public execution service. See
  [Codex SDK](https://learn.chatgpt.com/docs/codex-sdk) and
  [Codex authentication](https://learn.chatgpt.com/docs/auth).
- Ollama currently exposes an OpenAI-compatible Chat Completions endpoint and
  supports JSON-schema structured output. The same local/custom path can also
  serve other software that implements the compatible endpoint; the setup test,
  rather than a brand-name allowlist, decides whether it works. See
  [Ollama OpenAI compatibility](https://docs.ollama.com/api/openai-compatibility)
  and [structured outputs](https://docs.ollama.com/capabilities/structured-outputs).

### Tissue D — Multi-Project Management

| Cell | Behavior | Completion gate |
|---|---|---|
| D1 Create project | `/project create` collects a name, prefix, public forum, and developer forum | A second project can be created without changing or restarting the first |
| D2 Project files | Project creation generates its Markdown root and four issue folders | Created paths use the chosen storage root and sanitized project slug |
| D3 Project discovery | `/project list` and `/project open` return project links and mappings | Commands show all projects for the current Discord server |
| D4 Safe edits | `/project edit` changes forum mappings; `/project archive` disables intake without deleting files | Existing Markdown and Discord threads remain untouched |

The bot should support existing forums first. Automatic Discord channel creation
can be added later only if manual forum selection proves burdensome.

There is no server-wide mutable “current project.” The configured parent forum
identifies the project automatically when a command is used inside a project
thread. Commands used elsewhere show a project picker. This lets several people
work in different projects simultaneously without changing one another's context.

### Tissue E — Community Intake

| Cell | Behavior | Completion gate |
|---|---|---|
| E1 Lock event | React only when a thread changes from unlocked to locked in a configured public forum | Unrelated thread updates and duplicate lock events do nothing |
| E2 Discussion capture | Collect title, original post, replies, tags, author, and source link | Captured discussion order matches Discord message order |
| E3 Idempotent issue start | Use the Discord source thread ID as the permanent duplicate key | Replaying the same event never allocates a second issue ID |
| E4 New issue Markdown | Allocate the next project prefix ID and atomically create the issue in `Issues/New` | Restart finds the same issue and allocates the next unused ID |
| E5 Developer issue post | Create one developer forum post with an embed, source link, summary, and controls | Markdown receives the developer thread ID and the new post links back to the source |

Issue creation uses a resumable two-step write:

1. Create Markdown with the source thread ID and an empty developer thread ID.
2. Create the developer post, then atomically add its ID to Markdown.

If Discord fails between those steps, `/issue triage` resumes the incomplete issue
instead of creating a duplicate. No transaction database is needed.

### Tissue F — Human Workflow

| Cell | Behavior | Completion gate |
|---|---|---|
| F1 Persistent controls | Developer embed exposes `Approve Triage`, `Start Work`, and `Complete` buttons after restarts | Buttons remain functional after stopping and restarting the bot |
| F2 Authorization | Only members with Manage Server or Manage Threads permission can change state | Unauthorized presses reveal no secret data and make no changes |
| F3 Transition | Validate current state, record actor/time, and move the Markdown file | One press moves one file to the correct next folder |
| F4 Discord synchronization | Update embed state and forum tags after the Markdown write succeeds | Discord matches the Markdown state or reports a recoverable sync failure |
| F5 Community feedback | Update the public issue tag or add a concise status reply | Community can see progress without accessing the developer forum |

Slash commands remain as recovery alternatives:

- `/issue triage`
- `/issue start`
- `/issue complete`

AI never calls these transitions.

### Tissue G — Recovery and Portability

| Cell | Behavior | Completion gate |
|---|---|---|
| G1 Markdown discovery | Rebuild the in-memory issue index by scanning project Markdown | Deleting generated JSON issue data has no effect because none exists |
| G2 Backlog rebuild | Regenerate `Backlog.md` entirely from issue Markdown | Deleted or corrupted backlog is restored without changing issues |
| G3 Discord repair | Reapply developer embeds and tags from Markdown state | A deliberately stale embed is repaired without changing Markdown |
| G4 Single-process safety | Serialize ID allocation and file transitions with one application lock | Concurrent duplicate events produce one issue and one valid file |
| G5 Copy test | Copy the installation, recreate Python dependencies, reauthenticate AI, and start | Projects and issue IDs continue without migration or path edits |

Version 1 intentionally uses one process-wide mutation lock. A per-project lock
is only needed if measured throughput makes the global lock a bottleneck.

## 8. Organs: User-Complete Workflows

### Organ 1 — Installable Skeleton

Cells: A1–A4, B1–B3  
Outcome: A clean GitHub download can configure storage and connect to Discord.

### Organ 2 — AI-Ready Installation

Cells: B4–B6, C1–C5  
Outcome: The owner can link Claude, Codex, or a compatible local/custom endpoint
and validate triage without Discord issue creation.

### Organ 3 — Multi-Project Manager

Cells: D1–D4  
Outcome: The owner can add and navigate multiple independent projects through
Discord without editing configuration manually.

### Organ 4 — Intake-to-Developer Pipeline

Cells: E1–E5  
Outcome: Locking a community forum post creates one summarized Markdown issue
and one linked developer post.

### Organ 5 — Managed Issue Lifecycle

Cells: F1–F5  
Outcome: Authorized developers move an issue from New through Complete and all
Discord and Markdown views stay synchronized.

### Organ 6 — Portable Organism

Cells: G1–G5  
Outcome: The bot recovers from derived-data damage, restarts cleanly, and moves
to another computer without database work.

## 9. Build Order

Only one cell is active at a time. Each row is a reviewable development slice.

1. **A1:** remove the accidental sample-project identity.
2. **A2–A4:** stabilize models, Markdown ownership, and configuration.
3. **B1–B3:** build the local setup path and Discord health check.
4. **C1–C2:** prove the triage contract with a local/custom endpoint.
5. **C3–C5:** add Claude and Codex using the same contract and failure behavior.
6. **D1–D4:** create and manage multiple projects from Discord.
7. **E1–E4:** process locked community posts into durable New issues.
8. **E5:** add the linked developer forum post.
9. **F1–F4:** add persistent human workflow controls and synchronization.
10. **F5:** add community-facing status feedback.
11. **G1–G5:** finish rebuild, recovery, concurrency, and portability checks.
12. Write the final user setup guide from a clean-machine acceptance run.

## 10. Version 1 Commands

Use grouped slash commands so Discord's command list stays understandable:

```text
/health
/project create
/project list
/project open
/project edit
/project archive
/issue triage
/issue approve
/issue start
/issue complete
/rebuild
```

Buttons are the normal issue workflow. Slash commands provide setup, discovery,
and recovery.

## 11. Definition of Done for the Organism

Version 1 is complete only when a new user can:

1. Download the repository.
2. Install Python dependencies.
3. Run local setup without editing source code.
4. Choose a local storage folder.
5. Connect their own Discord bot.
6. Configure Claude, Codex/ChatGPT, or a compatible local/custom model server.
7. Create two projects through Discord.
8. Lock a community issue and receive exactly one AI-triaged developer issue.
9. Move that issue through all four states using developer controls.
10. See the Markdown file move through all four folders.
11. Restart the bot without losing configuration or issue state.
12. Copy the installation to another computer, reinstall dependencies,
    reauthenticate AI, and continue without a database migration.

## 12. Explicitly Deferred

- Automatic code implementation
- GitHub synchronization
- Attachment downloading or AI analysis
- Duplicate detection
- Voting, roadmaps, statistics, sprints, and release notes
- Public centrally hosted multi-tenant service
- External absolute data roots that break folder-copy portability
- Automatic Discord server/category/forum construction
- Separate adapters for every local-model brand
- A `Testing` workflow state

These become new cells only after Version 1 demonstrates a real need for them.

## 13. Current Progress

**Cells A1–G5: Implemented and locally verified (July 18, 2026).**

The DisForge package, portable setup wizard, Markdown domain and recovery layer,
Claude/Codex/compatible provider paths, multi-project Discord commands, locked
thread intake, persistent human workflow controls, status-folder moves, forum
tag synchronization, and rebuild path are implemented. The automated suite has
32 passing tests, including recoverable Discord-sync reporting,
untrusted-content workflow protection, lock-event idempotency, runtime
authorization, ordered discussion capture, failed atomic-write preservation,
recovery when Discord creates a post before its Markdown link is written, Forum
tag synchronization, multiple projects, restart discovery, and copied-folder
portability. Claude, Codex, and a keyless compatible test endpoint each returned
the validated triage contract.

**Acceptance gate still open:** the clean-server checklist in the README must be
run with the owner's Discord bot token and test server. That real Discord run is
required before Version 1 can be called complete; local mocks cannot prove
Discord permissions, Forum configuration, or live button behavior.
