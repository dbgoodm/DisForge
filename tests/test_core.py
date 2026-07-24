from __future__ import annotations

from pathlib import Path
import asyncio
import io
import json
import shutil
from types import SimpleNamespace
import urllib.error

import discord
import pytest
from claude_agent_sdk import ResultMessage
from openai_codex import ApprovalMode, Sandbox

import disforge.ai as ai_module
import disforge.discord_bot as bot_module
import disforge.markdown as markdown_module
from disforge.ai import parse_triage, triage_discussion
from disforge.discord_bot import (
    ProjectManagerBot,
    ProjectManagerCommands,
    IssueWorkflowView,
    collect_discussion,
    is_manager,
    issue_embed,
    validate_portable_path,
    validate_prefix,
)
from disforge.config import Settings
from disforge.markdown import (
    rebuild_project,
    safe_component,
    write_backlog,
    write_issue,
)
from disforge.models import Triage
from disforge.setup_wizard import (
    AISetup,
    BotIdentity,
    invite_url,
    requires_setup,
    run_setup,
    validate_storage_folder,
)
from disforge.storage import Storage


def make_project(storage: Storage, vault: Path, *, guild_id: int = 1):
    return storage.create_project(guild_id, "Example Project", "EX", 10, 20, vault)


def make_issue(
    storage: Storage,
    project_id: int,
    *,
    source_thread_id: int = 100,
    developer_thread_id: int = 200,
    title: str = "Search crashes",
):
    return storage.create_issue(
        project_id=project_id,
        issue_key="EX-001",
        source_thread_id=source_thread_id,
        developer_thread_id=developer_thread_id,
        title=title,
        author="Tester",
        source_url="https://discord.test/public",
        developer_url="https://discord.test/dev",
        discussion="Tester: Search crashes after filtering.",
        triage=Triage(
            "Search crashes after filtering.",
            ("Filtering no longer crashes", "Existing search still works"),
            "High",
            "Medium",
            "Bug Report",
        ),
        markdown_filename=f"EX-001 {title}.md",
    )


def test_issue_ids_and_state_machine(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "bot-config.json")
    project = make_project(storage, tmp_path / "vault")

    assert storage.allocate_issue_key(project.id) == "EX-001"
    issue = make_issue(storage, project.id)
    assert storage.allocate_issue_key(project.id) == "EX-002"
    assert storage.transition_issue(issue.id, "Triaged").status == "Triaged"
    assert storage.transition_issue(issue.id, "In Progress").status == "In Progress"
    assert storage.transition_issue(issue.id, "Complete").status == "Complete"
    with pytest.raises(ValueError, match="already Complete"):
        storage.transition_issue(issue.id, "Complete")
    completed = storage.get_issue_by_source_thread(issue.source_thread_id)
    assert completed is not None
    assert any("New → Triaged by System" in entry for entry in completed.history)


def test_invalid_transition_is_rejected(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "bot-config.json")
    issue = make_issue(storage, make_project(storage, tmp_path / "vault").id)

    with pytest.raises(ValueError, match="Cannot move New to Complete"):
        storage.transition_issue(issue.id, "Complete")


def test_markdown_moves_between_status_folders(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "bot-config.json")
    project = make_project(storage, tmp_path / "vault")
    assert storage.allocate_issue_key(project.id) == "EX-001"
    issue = make_issue(storage, project.id)

    new_path = write_issue(project, issue)
    assert new_path.exists()
    assert "- Status: New" in new_path.read_text(encoding="utf-8")

    triaged = storage.transition_issue(issue.id, "Triaged")
    triaged_path = write_issue(project, triaged)
    assert triaged_path.exists()
    assert not new_path.exists()

    backlog = write_backlog(project, [triaged]).read_text(encoding="utf-8")
    assert "[[Issues/Triaged/EX-001 Search crashes.md|EX-001 — Search crashes]]" in backlog


def test_failed_atomic_rewrite_preserves_original_issue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = Storage(tmp_path / "bot-config.json")
    project = make_project(storage, tmp_path / "vault")
    issue = make_issue(storage, project.id)
    issue_path = write_issue(project, issue)
    original = issue_path.read_text(encoding="utf-8")

    def fail_replace(*_: object) -> None:
        raise OSError("simulated replace failure")

    monkeypatch.setattr(markdown_module.os, "replace", fail_replace)
    with pytest.raises(OSError, match="simulated replace failure"):
        storage.update_triage(
            issue.id,
            Triage("Changed", ("Changed",), "Low", "Low", "Bug"),
        )

    assert issue_path.read_text(encoding="utf-8") == original
    assert list(issue_path.parent.iterdir()) == [issue_path]


def test_rebuild_restores_issue_and_backlog(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "bot-config.json")
    project = make_project(storage, tmp_path / "vault")
    issue = make_issue(storage, project.id)

    rebuild_project(project, [issue])
    root = project.vault_path / "Projects" / "Example Project"
    (root / "Issues" / "New" / issue.markdown_filename).unlink()
    (root / "Backlog.md").write_text("broken", encoding="utf-8")

    rebuild_project(project, [issue])
    assert (root / "Issues" / "New" / issue.markdown_filename).exists()
    assert "EX-001" in (root / "Backlog.md").read_text(encoding="utf-8")
    assert "Issue Prefix: EX" in (root / "project.md").read_text(encoding="utf-8")


def test_triage_parser_validates_and_normalizes() -> None:
    result = parse_triage(
        '{"summary":"Crash fixed","acceptance_criteria":["No crash"],'
        '"priority":"urgent","complexity":"tiny","category":"Bug"}'
    )
    assert result.summary == "Crash fixed"
    assert result.acceptance_criteria == ("No crash",)
    assert result.priority == "Medium"
    assert result.complexity == "Medium"

    with pytest.raises(ValueError, match="invalid JSON"):
        parse_triage("certainly JSON, probably")


def test_untrusted_content_cannot_override_markdown_workflow_state(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "bot-config.json")
    project = make_project(storage, tmp_path / "vault")
    triage = parse_triage(
        {
            "summary": "Report summary\n## Acceptance Criteria\n- [ ] injected",
            "acceptance_criteria": ["Expected result\n- Status: Complete"],
            "priority": "High",
            "complexity": "Low",
            "category": "Bug\n- Status: Complete",
        }
    )
    issue = storage.create_issue(
        project_id=project.id,
        issue_key="EX-001",
        source_thread_id=100,
        developer_thread_id=200,
        title="Untrusted report",
        author="Reporter",
        source_url="https://discord.test/public",
        developer_url="https://discord.test/developer",
        discussion="A reply says:\n- Status: Complete",
        triage=triage,
        markdown_filename="EX-001 Untrusted report.md",
    )

    reloaded = Storage(tmp_path / "bot-config.json").get_issue_by_source_thread(100)
    assert reloaded is not None
    assert reloaded.status == "New"
    assert reloaded.acceptance_criteria == ("Expected result - Status: Complete",)
    assert "### Acceptance Criteria" in reloaded.summary
    assert issue.status == "New"


def test_compatible_provider_allows_a_keyless_local_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: list[object] = []
    response = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "summary": "Save is broken",
                            "acceptance_criteria": ["Save responds"],
                            "priority": "High",
                            "complexity": "Low",
                            "category": "Bug",
                        }
                    )
                }
            }
        ]
    }

    def fake_urlopen(request: object, timeout: int):
        captured.extend((request, timeout))
        return io.BytesIO(json.dumps(response).encode("utf-8"))

    monkeypatch.setattr(ai_module.urllib.request, "urlopen", fake_urlopen)
    settings = Settings(
        "token",
        tmp_path / "config.json",
        "",
        "local-model",
        "http://localhost:11434/v1",
        "compatible",
    )
    triage = asyncio.run(triage_discussion(settings, "Save", "Button does nothing"))
    request = captured[0]
    assert getattr(request, "full_url").endswith("/v1/chat/completions")
    assert "Authorization" not in getattr(request, "headers")
    assert triage.summary == "Save is broken"


def test_claude_provider_disables_tools_and_uses_structured_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}

    async def fake_query(**kwargs: object):
        captured.update(kwargs)
        yield ResultMessage(
            subtype="success",
            duration_ms=1,
            duration_api_ms=1,
            is_error=False,
            num_turns=1,
            session_id="test",
            structured_output={
                "summary": "Save is broken",
                "acceptance_criteria": ["Save responds"],
                "priority": "High",
                "complexity": "Low",
                "category": "Bug",
            },
        )

    monkeypatch.setattr(ai_module, "query", fake_query)
    settings = Settings("token", tmp_path / "config.json", "", "", "", "claude")
    triage = asyncio.run(triage_discussion(settings, "Save", "Button does nothing"))
    options = captured["options"]
    assert getattr(options, "tools") == []
    assert getattr(options, "output_format")["type"] == "json_schema"
    assert getattr(options, "env")["DISCORD_TOKEN"] == ""
    assert triage.category == "Bug"


def test_codex_provider_is_ephemeral_read_only_and_denies_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}

    class FakeThread:
        async def run(self, _: str, **kwargs: object):
            captured["run"] = kwargs
            return SimpleNamespace(
                error=None,
                final_response=json.dumps(
                    {
                        "summary": "Save is broken",
                        "acceptance_criteria": ["Save responds"],
                        "priority": "High",
                        "complexity": "Low",
                        "category": "Bug",
                    }
                ),
            )

    class FakeCodex:
        def __init__(self, config: object):
            captured["config"] = config

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_: object):
            return None

        async def account(self):
            return SimpleNamespace(account=object())

        async def thread_start(self, **kwargs: object):
            captured["start"] = kwargs
            return FakeThread()

    monkeypatch.setattr(ai_module, "AsyncCodex", FakeCodex)
    settings = Settings("token", tmp_path / "config.json", "", "", "", "codex")
    triage = asyncio.run(triage_discussion(settings, "Save", "Button does nothing"))
    assert captured["start"]["ephemeral"] is True  # type: ignore[index]
    assert captured["start"]["sandbox"] is Sandbox.read_only  # type: ignore[index]
    assert captured["run"]["approval_mode"] is ApprovalMode.deny_all  # type: ignore[index]
    assert getattr(captured["config"], "env")["DISCORD_TOKEN"] == ""
    assert triage.priority == "High"


def test_provider_failure_is_reported_for_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object, **__: object):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(ai_module.urllib.request, "urlopen", fail)
    settings = Settings(
        "token",
        tmp_path / "config.json",
        "",
        "local-model",
        "http://localhost:11434/v1",
        "compatible",
    )
    with pytest.raises(RuntimeError, match="offline"):
        asyncio.run(triage_discussion(settings, "Save", "Button does nothing"))


def test_discord_posts_stay_within_message_limit(tmp_path: Path) -> None:
    triage = Triage("x" * 3000, ("y" * 1000,), "High", "Medium", "Bug")
    storage = Storage(tmp_path / "bot-config.json")
    issue = make_issue(storage, make_project(storage, tmp_path / "vault").id)
    long_issue = storage.update_triage(issue.id, triage)
    embed = issue_embed(long_issue)
    assert len(embed.title or "") <= 256
    assert len(embed.description or "") <= 4096
    assert all(len(field.value) <= 1024 for field in embed.fields)


def test_discussion_capture_preserves_order_author_and_attachment_names() -> None:
    async def run() -> None:
        from datetime import datetime, timezone

        calls: list[tuple[object, object]] = []
        messages = (
            SimpleNamespace(
                author=SimpleNamespace(bot=False, display_name="Reporter"),
                content="Original report",
                attachments=(SimpleNamespace(filename="error.log"),),
                created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
            ),
            SimpleNamespace(
                author=SimpleNamespace(bot=False, display_name="Developer"),
                content="Confirmed",
                attachments=(),
                created_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
            ),
        )

        class FakeThread:
            async def history(self, *, limit: object, oldest_first: object):
                calls.append((limit, oldest_first))
                for message in messages:
                    yield message

        author, discussion = await collect_discussion(FakeThread())  # type: ignore[arg-type]
        assert author == "Reporter"
        assert discussion.index("Original report") < discussion.index("Confirmed")
        assert "Attachments: error.log" in discussion
        assert calls == [(None, True)]

    asyncio.run(run())


def test_lock_event_ignores_unlocked_and_already_tracked_threads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run() -> None:
        bot = ProjectManagerBot(Settings("token", tmp_path / "events.json", "", "", ""))
        project = make_project(bot.storage, tmp_path / "vault")
        make_issue(bot.storage, project.id)

        class FakeThread:
            id = 100

        monkeypatch.setattr(bot_module.discord, "Thread", FakeThread)
        monkeypatch.setattr(bot, "get_guild", lambda _: object())

        unlocked = SimpleNamespace(
            data={"thread_metadata": {"locked": False}},
            guild_id=1,
            parent_id=10,
            thread_id=100,
            thread=FakeThread(),
        )
        locked = SimpleNamespace(
            data={"thread_metadata": {"locked": True}},
            guild_id=1,
            parent_id=10,
            thread_id=100,
            thread=FakeThread(),
        )
        await bot.on_raw_thread_update(unlocked)  # type: ignore[arg-type]
        await bot.on_raw_thread_update(locked)  # type: ignore[arg-type]
        assert len(bot.storage.list_issues(project.id)) == 1
        await bot.close()

    asyncio.run(run())


def test_manager_permission_is_checked_at_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeMember:
        def __init__(self, *, manage_threads: bool) -> None:
            self.guild_permissions = SimpleNamespace(
                administrator=False,
                manage_guild=False,
                manage_threads=manage_threads,
            )

    monkeypatch.setattr(bot_module.discord, "Member", FakeMember)
    assert is_manager(SimpleNamespace(user=FakeMember(manage_threads=True)))  # type: ignore[arg-type]
    assert not is_manager(SimpleNamespace(user=FakeMember(manage_threads=False)))  # type: ignore[arg-type]


def test_transition_reports_discord_sync_failure_after_markdown_is_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run() -> None:
        bot = ProjectManagerBot(Settings("token", tmp_path / "sync.json", "", "", ""))
        project = make_project(bot.storage, tmp_path / "vault")
        make_issue(bot.storage, project.id)
        messages: list[str] = []

        class FakeSyncError(Exception):
            pass

        class FakeThread:
            id = 200

            async def send(self, message: str) -> None:
                messages.append(message)

        class FakeResponse:
            async def defer(self, **_: object) -> None:
                return None

        class FakeFollowup:
            async def send(self, message: str, **_: object) -> None:
                messages.append(message)

        async def fail_sync(_: object) -> None:
            raise FakeSyncError("Discord unavailable")

        monkeypatch.setattr(bot_module.discord, "Thread", FakeThread)
        monkeypatch.setattr(bot_module.discord, "HTTPException", FakeSyncError)
        monkeypatch.setattr(bot_module, "is_manager", lambda _: True)
        monkeypatch.setattr(bot, "sync_issue_message", fail_sync)
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=7, mention="<@7>"),
            channel=FakeThread(),
            response=FakeResponse(),
            followup=FakeFollowup(),
        )

        await ProjectManagerCommands(bot)._transition(interaction, "Triaged")  # type: ignore[arg-type]
        assert bot.storage.get_issue_by_developer_thread(200).status == "Triaged"
        assert any("in Markdown" in message and "/rebuild" in message for message in messages)
        await bot.close()

    asyncio.run(run())


def test_complete_sync_closes_both_forums_and_preserves_type_tags(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run() -> None:
        bot = ProjectManagerBot(Settings("token", tmp_path / "tags.json", "", "", ""))
        bug = SimpleNamespace(name="Bug")
        new = SimpleNamespace(name="New")
        complete = SimpleNamespace(name="Complete")

        class FakeForum:
            available_tags = (new, complete)

        class FakeThread:
            def __init__(self) -> None:
                self.parent = FakeForum()
                self.applied_tags = (bug, new)
                self.edited_tags: list[object] = []
                self.archived = False

            async def edit(self, *, applied_tags: list[object], archived: bool) -> None:
                self.edited_tags = applied_tags
                self.archived = archived

        public = FakeThread()
        developer = FakeThread()
        channels = {100: public, 200: developer}
        monkeypatch.setattr(bot_module.discord, "ForumChannel", FakeForum)
        monkeypatch.setattr(bot_module.discord, "Thread", FakeThread)
        monkeypatch.setattr(bot, "get_channel", channels.get)

        await bot.sync_forum_status(
            SimpleNamespace(source_thread_id=100, developer_thread_id=200, status="Complete")
        )
        assert [tag.name for tag in public.edited_tags] == ["Bug", "Complete"]
        assert [tag.name for tag in developer.edited_tags] == ["Bug", "Complete"]
        assert public.archived
        assert developer.archived
        await bot.close()

    asyncio.run(run())


def test_input_validation(tmp_path: Path) -> None:
    assert validate_prefix("ex") == "EX"
    assert safe_component('Bad<>:"/\\|?*Title') == "BadTitle"
    with pytest.raises(ValueError):
        validate_prefix("1")
    root = tmp_path.resolve()
    assert validate_portable_path("data/vault", root) == root / "data" / "vault"
    with pytest.raises(ValueError, match="relative"):
        validate_portable_path(str(root / "absolute"), root)
    with pytest.raises(ValueError, match="inside"):
        validate_portable_path("../elsewhere", root)


def test_same_issue_key_can_exist_in_different_guilds(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "bot-config.json")
    first = make_project(storage, tmp_path / "one")
    second = make_project(storage, tmp_path / "two", guild_id=2)
    with pytest.raises(ValueError, match="data folder"):
        make_project(storage, tmp_path / "one", guild_id=3)
    make_issue(storage, first.id)
    issue = make_issue(
        storage,
        second.id,
        source_thread_id=101,
        developer_thread_id=201,
        title="Another issue",
    )
    assert issue.issue_key == "EX-001"


def test_multiple_projects_are_independent_in_one_guild(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "bot-config.json")
    first = make_project(storage, tmp_path / "one")
    second = storage.create_project(1, "Second Project", "SP", 30, 40, tmp_path / "two")

    assert [project.name for project in storage.list_projects(1)] == [
        "Example Project",
        "Second Project",
    ]
    assert storage.allocate_issue_key(first.id) == "EX-001"
    assert storage.allocate_issue_key(second.id) == "SP-001"
    with pytest.raises(ValueError, match="developer Forum"):
        storage.create_project(1, "Third Project", "TP", 50, 40, tmp_path / "three")


def test_project_removal_preserves_issue_records_and_allows_recreation(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "bot-config.json")
    project = make_project(storage, tmp_path / "vault")
    assert storage.allocate_issue_key(project.id) == "EX-001"
    issue = make_issue(storage, project.id)

    storage.delete_project(project.id)
    assert storage.get_project(1, "Example Project") is None
    assert storage.get_issue_by_developer_thread(issue.developer_thread_id) == issue
    restored = make_project(storage, tmp_path / "vault")
    assert restored.id == project.id
    assert storage.allocate_issue_key(restored.id) == "EX-002"


def test_incomplete_issue_can_resume_developer_thread_creation(tmp_path: Path) -> None:
    storage = Storage(tmp_path / "bot-config.json")
    project = make_project(storage, tmp_path / "vault")
    issue = storage.create_issue(
        project_id=project.id,
        issue_key="EX-001",
        source_thread_id=100,
        developer_thread_id=None,
        title="Search crashes",
        author="Tester",
        source_url="https://discord.test/public",
        developer_url="",
        discussion="Search crashes after filtering.",
        triage=Triage("Search crashes", ("Search works",), "High", "Low", "Bug"),
        markdown_filename="EX-001 Search crashes.md",
        source_tags=("Bug", "High impact"),
    )

    restarted = Storage(tmp_path / "bot-config.json")
    pending = restarted.get_issue_by_source_thread(100)
    assert pending is not None and pending.developer_thread_id is None
    assert pending.source_tags == ("Bug", "High impact")
    linked = restarted.link_developer_thread(issue.id, 200, "https://discord.test/dev")
    assert linked.developer_thread_id == 200
    assert restarted.get_issue_by_developer_thread(200) == linked


def test_locked_thread_pipeline_recovers_post_created_before_markdown_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run() -> None:
        settings = Settings("token", tmp_path / "bot-config.json", "", "", "")
        bot = ProjectManagerBot(settings)
        project = bot.storage.create_project(1, "Example Project", "EX", 10, 20, tmp_path / "vault")
        attempts = 0
        link_attempts = 0

        class FakeDeveloperThread:
            id = 200
            name = "EX-001 — Search crashes"
            jump_url = "https://discord.test/developer"

            async def fetch_message(self, _: int):
                return SimpleNamespace(
                    content="Tracking EX-001 from https://discord.test/public"
                )

        class FakeForum:
            def __init__(self) -> None:
                self.threads: list[FakeDeveloperThread] = []

            async def archived_threads(self, *, limit: int | None = 100):
                if False:
                    yield limit

            async def create_thread(self, **_: object):
                nonlocal attempts
                attempts += 1
                thread = FakeDeveloperThread()
                self.threads.append(thread)
                return SimpleNamespace(thread=thread)

        forum = FakeForum()

        class FakeGuild:
            def get_channel(self, _: int):
                return forum

        class FakeThread:
            id = 100
            name = "Search crashes"
            jump_url = "https://discord.test/public"
            guild = FakeGuild()
            applied_tags = (SimpleNamespace(name="Bug"),)

        async def fake_collect(_: object):
            return "Tester", "Tester reports a crash."

        async def fake_triage(*_: object):
            return Triage("Search crashes", ("Search works",), "High", "Low", "Bug")

        async def skip_status_sync(_: object):
            return None

        real_link = bot.storage.link_developer_thread

        def fail_first_link(*args: object):
            nonlocal link_attempts
            link_attempts += 1
            if link_attempts == 1:
                raise OSError("process stopped before Markdown link")
            return real_link(*args)  # type: ignore[arg-type]

        monkeypatch.setattr(bot_module.discord, "ForumChannel", FakeForum)
        monkeypatch.setattr(bot_module, "collect_discussion", fake_collect)
        monkeypatch.setattr(bot_module, "triage_discussion", fake_triage)
        monkeypatch.setattr(bot, "sync_forum_status", skip_status_sync)
        monkeypatch.setattr(bot.storage, "link_developer_thread", fail_first_link)

        with pytest.raises(OSError, match="process stopped before Markdown link"):
            await bot.process_locked_thread(FakeThread(), project)  # type: ignore[arg-type]
        pending = bot.storage.get_issue_by_source_thread(100)
        assert pending is not None and pending.developer_thread_id is None

        completed = await bot.process_locked_thread(FakeThread(), project)  # type: ignore[arg-type]
        assert completed is not None and completed.developer_thread_id == 200
        assert completed.issue_key == "EX-001"
        assert completed.source_tags == ("Bug",)
        assert len(bot.storage.list_issues(project.id)) == 1
        assert attempts == 1
        assert link_attempts == 2
        await bot.close()

    asyncio.run(run())


def test_config_and_markdown_survive_restart(tmp_path: Path) -> None:
    config_path = tmp_path / "bot-config.json"
    storage = Storage(config_path)
    project = make_project(storage, tmp_path / "vault")
    assert storage.allocate_issue_key(project.id) == "EX-001"
    issue = make_issue(storage, project.id)
    storage.transition_issue(issue.id, "Triaged")

    raw = json.loads(config_path.read_text(encoding="utf-8"))
    assert raw["version"] == 1
    assert raw["projects"][0]["name"] == "Example Project"
    assert raw["projects"][0]["vault_path"] == "vault"
    assert "issues" not in raw

    restarted = Storage(config_path)
    assert restarted.get_project(1, "Example Project") == storage.get_project(
        1, "Example Project"
    )
    assert restarted.get_issue_by_source_thread(100).status == "Triaged"


def test_markdown_is_the_issue_source_of_truth(tmp_path: Path) -> None:
    config_path = tmp_path / "bot-config.json"
    storage = Storage(config_path)
    project = make_project(storage, tmp_path / "vault")
    issue = make_issue(storage, project.id)
    issue_path = (
        project.vault_path
        / "Projects"
        / "Example Project"
        / "Issues"
        / "New"
        / issue.markdown_filename
    )
    edited = issue_path.read_text(encoding="utf-8").replace(
        "Search crashes after filtering.", "Edited directly in Markdown."
    )
    issue_path.write_text(edited, encoding="utf-8")

    reloaded = Storage(config_path).get_issue_by_source_thread(100)
    assert reloaded is not None
    assert reloaded.summary == "Edited directly in Markdown."
    assert "issues" not in json.loads(config_path.read_text(encoding="utf-8"))


def test_copied_folder_continues_without_migration(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    storage = Storage(source / "bot-config.json")
    project = make_project(storage, source / "data")
    assert storage.allocate_issue_key(project.id) == "EX-001"
    issue = make_issue(storage, project.id)
    storage.transition_issue(issue.id, "Triaged")

    destination = tmp_path / "copied"
    shutil.copytree(source, destination)
    copied = Storage(destination / "bot-config.json")
    copied_project = copied.get_project(1, "Example Project")

    assert copied_project is not None
    assert copied_project.vault_path == destination / "data"
    assert copied.get_issue_by_source_thread(100).status == "Triaged"
    assert copied.allocate_issue_key(copied_project.id) == "EX-002"


def test_setup_selected_storage_survives_folder_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in (
        "DISCORD_TOKEN",
        "DISCORD_TEST_GUILD_ID",
        "DISFORGE_CONFIG_FILE",
        "AI_PROVIDER",
        "AI_MODEL",
        "AI_ENDPOINT",
    ):
        monkeypatch.delenv(key, raising=False)
    source = tmp_path / "source"
    source.mkdir()
    answers = iter(("Project Data", "", "y"))
    assert run_setup(
        source,
        input_fn=lambda _: next(answers),
        secret_fn=lambda _: "secret-token",
        output_fn=lambda _: None,
        token_validator=lambda _: BotIdentity(456, "Test Bot"),
        ai_configurator=lambda *_: AISetup(
            "compatible", model="local-model", endpoint="http://localhost:11434/v1"
        ),
    )

    destination = tmp_path / "copied"
    shutil.copytree(source, destination)
    copied = Settings.from_env(destination)
    assert copied.config_path == destination / "Project Data" / "bot-config.json"
    assert copied.ai_provider == "compatible"


def test_first_run_setup_writes_portable_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in (
        "DISCORD_TOKEN",
        "DISCORD_TEST_GUILD_ID",
        "DISFORGE_CONFIG_FILE",
    ):
        monkeypatch.delenv(key, raising=False)

    answers = iter(("Project Data", "123", "y"))
    output: list[str] = []
    assert run_setup(
        tmp_path,
        input_fn=lambda _: next(answers),
        secret_fn=lambda _: "secret-token",
        output_fn=output.append,
        token_validator=lambda _: BotIdentity(456, "Test Bot"),
        ai_configurator=lambda *_: AISetup(
            "compatible", model="local-model", endpoint="http://localhost:11434/v1"
        ),
    )

    settings = Settings.from_env(tmp_path)
    assert settings.discord_token == "secret-token"
    assert settings.test_guild_id == 123
    assert settings.config_path == tmp_path / "Project Data" / "bot-config.json"
    assert settings.ai_provider == "compatible"
    assert settings.ai_model == "local-model"
    assert json.loads(settings.config_path.read_text(encoding="utf-8"))["projects"] == []
    assert any("client_id=456" in line and "guild_id=123" in line for line in output)


def test_setup_confirmation_cancels_without_writing(tmp_path: Path) -> None:
    answers = iter(("Project Data", "", "n"))
    assert not run_setup(
        tmp_path,
        input_fn=lambda _: next(answers),
        secret_fn=lambda _: "secret-token",
        output_fn=lambda _: None,
        token_validator=lambda _: BotIdentity(456, "Test Bot"),
        ai_configurator=lambda *_: AISetup("claude"),
    )
    assert not (tmp_path / ".env").exists()
    assert not (tmp_path / "Project Data").exists()


def test_setup_detection_and_storage_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DISCORD_TOKEN", raising=False)
    monkeypatch.delenv("AI_PROVIDER", raising=False)
    monkeypatch.delenv("DISFORGE_CONFIG_FILE", raising=False)
    assert requires_setup(tmp_path)
    (tmp_path / ".env").write_text("DISCORD_TOKEN=configured\n", encoding="utf-8")
    assert requires_setup(tmp_path)
    (tmp_path / "bot-config.json").write_text(
        '{"version": 1, "next_project_id": 1, "projects": []}\n', encoding="utf-8"
    )
    (tmp_path / ".env").write_text(
        "DISCORD_TOKEN=configured\nAI_PROVIDER=codex\n"
        "DISFORGE_CONFIG_FILE=bot-config.json\n",
        encoding="utf-8",
    )
    assert not requires_setup(tmp_path)

    assert validate_storage_folder("Project Data", tmp_path) == tmp_path / "Project Data"
    with pytest.raises(ValueError, match="Choose"):
        validate_storage_folder("", tmp_path)
    with pytest.raises(ValueError, match="inside"):
        validate_storage_folder("../outside", tmp_path)
    with pytest.raises(ValueError, match="inside"):
        validate_storage_folder(str(tmp_path / "absolute"), tmp_path)


def test_invite_url_requests_only_required_bot_access() -> None:
    url = invite_url(456, 123)
    assert "client_id=456" in url
    assert "guild_id=123" in url
    assert "applications.commands" in url
    assert "permissions=" in url


def test_all_slash_commands_register(tmp_path: Path) -> None:
    async def register() -> set[str]:
        settings = Settings(
            "token",
            tmp_path / "commands.json",
            "key",
            "model",
            "https://example.invalid",
        )
        bot = ProjectManagerBot(settings)
        await bot.add_cog(ProjectManagerCommands(bot))
        commands = {command.name: command for command in bot.tree.get_commands()}
        assert {child.name for child in commands["project"].commands} == {
            "archive",
            "create",
            "edit",
            "list",
            "open",
        }
        assert {child.name for child in commands["issue"].commands} == {
            "approve",
            "complete",
            "start",
            "triage",
        }
        view = IssueWorkflowView(bot, "Triaged")
        buttons = {item.custom_id: item for item in view.children}
        assert view.timeout is None
        assert buttons["dpm:issue:triage"].disabled
        assert not buttons["dpm:issue:start"].disabled
        assert buttons["dpm:issue:complete"].disabled
        await bot.close()
        return set(commands)

    assert asyncio.run(register()) == {
        "health",
        "issue",
        "project",
        "rebuild",
    }


def test_joining_guild_syncs_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def join() -> tuple[list[int], list[int]]:
        settings = Settings(
            "token",
            tmp_path / "commands.json",
            "key",
            "model",
            "https://example.invalid",
        )
        bot = ProjectManagerBot(settings)
        copied: list[int] = []
        synced: list[int] = []

        def copy_global_to(*, guild: discord.abc.Snowflake) -> None:
            copied.append(guild.id)

        async def sync(*, guild: discord.abc.Snowflake) -> None:
            synced.append(guild.id)

        monkeypatch.setattr(bot.tree, "copy_global_to", copy_global_to)
        monkeypatch.setattr(bot.tree, "sync", sync)
        await bot.on_guild_join(discord.Object(id=123))
        await bot.close()
        return copied, synced

    assert asyncio.run(join()) == ([123], [123])
