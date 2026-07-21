# DisForge

<p align="center">
  <img src="./assets/banner.png" alt="DisForge Banner">
</p>

<p align="center">

![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python\&logoColor=white)
![discord.py](https://img.shields.io/badge/discord.py-2.x-5865F2?logo=discord\&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-success)
![Status](https://img.shields.io/badge/Status-Active%20Development-orange)

</p>

<p align="center">
  <strong>Turn your Discord Forums into a lightweight project management and issue tracking system.</strong>
</p>

---

## What is DisForge?

DisForge helps developers manage bug reports, feature requests, and project discussions without leaving Discord.

Instead of asking your community to create GitHub issues or learn another platform, let them keep using Discord like they always have. Once a discussion is finished, DisForge transforms it into a structured development task that's ready to review, prioritize, and build.

Whether you're building a game, an application, an open-source project, or an internal tool, it helps bridge the gap between community feedback and development.

Once a thread is locked, DisForge can automatically:

* Collect the entire discussion
* Analyze the conversation
* Extract the actual issue or feature request
* Generate a developer summary
* Generate acceptance criteria
* Assign a unique ticket ID
* Create Markdown documentation
* Create a dedicated developer thread
* Keep your backlog organized

Instead of reading through dozens of Discord messages to understand a bug, you get a clean, actionable issue that's ready to work on.

---

## Why?

Let's be honest...

Most people aren't going to create a GitHub account just to report a bug.

They're already in your Discord server.

That's where they ask questions.

That's where they suggest features.

That's where they report problems.

So instead of asking your community to adapt to your workflow...

**Bring your workflow to your community.**

Users continue using Discord naturally while DisForge quietly turns discussions into organized development tasks behind the scenes.

---

## Features

* Discord Forum integration
* Bug report tracking
* Feature request management
* Automatic ticket IDs
* AI-powered discussion analysis
* Developer summaries
* Acceptance criteria generation
* Markdown issue generation
* Dedicated developer discussion threads
* Automatic backlog management
* Multi-project support
* Event-driven architecture
* Provider-agnostic AI support
* Human-readable project files
* Portable project structure

---

## Commands

| Command           | Description                                      |
| ----------------- | ------------------------------------------------ |
| `/create-project` | Create a new managed project                     |
| `/project-list`   | View configured projects                         |
| `/project-edit`   | Edit an existing project                         |
| `/project-remove` | Remove a project                                 |
| `/triage`         | Re-analyze a discussion and regenerate its issue |
| `/implement`      | Mark an issue ready for development              |
| `/complete`       | Mark an issue as completed                       |
| `/rebuild`        | Regenerate project documentation                 |

---

## Example Workflow

```mermaid
flowchart LR

    subgraph Community
        A["📝 Report Bug / Request Feature"]
        B["💬 Community Discussion"]
        C["🔒 Lock Thread"]
    end

    subgraph DisForge
        D["📥 Collect Discussion"]
        E["🧠 Analyze Discussion"]
        F["📋 Generate Summary & Acceptance Criteria"]
        G["🎫 Create Tracked Issue"]
        H["💬 Create Developer Thread"]
    end

    subgraph Developer
        I["👀 Review Issue"]
        J{"Build it yourself?"}
        K["⌨️ Code It"]
        L["🤖 Send to Claude Code, Codex, etc."]
        M["✅ Test & Complete"]
    end

    A --> B --> C
    C --> D
    D --> E
    E --> F
    F --> G
    G --> H
    H --> I
    I --> J
    J -->|Yes| K
    J -->|No| L
    K --> M
    L --> M
```

---

## Portability

Everything is stored using human-readable files, making projects easy to inspect, version with Git, back up, or migrate to another machine.

No proprietary formats.

No vendor lock-in.

Just a predictable project structure that grows with your projects.

---

## Planned Features

* Community voting
* GitHub synchronization
* Automatic release notes
* Changelog generation
* Duplicate issue detection
* Roadmap generation
* Project analytics
* Plugin support
* Custom workflow stages
* Additional AI providers

---

## Contributing

Ideas, bug reports, feature requests, and pull requests are always welcome.

If you've got an idea that would make DisForge better, we'd love to hear it.

---

## License

Licensed under the MIT License.
