from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

from .ai import triage_discussion
from .config import Settings
from .markdown import (
    ensure_project_tree,
    rebuild_project,
    safe_component,
    write_backlog,
)
from .models import Issue, Project
from .storage import Storage

LOG = logging.getLogger("disforge")


def is_manager(interaction: discord.Interaction) -> bool:
    user = interaction.user
    return isinstance(user, discord.Member) and (
        user.guild_permissions.administrator
        or user.guild_permissions.manage_guild
        or user.guild_permissions.manage_threads
    )


def validate_prefix(prefix: str) -> str:
    prefix = prefix.strip().upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9]{1,7}", prefix):
        raise ValueError("Prefix must be 2-8 letters or numbers and begin with a letter")
    return prefix


def validate_portable_path(path_text: str, root: Path) -> Path:
    path = Path(path_text)
    if path.is_absolute():
        raise ValueError("Project data folder must be relative to the application folder")
    path = (root / path).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Project data folder must stay inside the application folder")
    return path


def issue_embed(issue: Issue) -> discord.Embed:
    embed = discord.Embed(
        title=f"{issue.issue_key} — {issue.title}"[:256],
        description=issue.summary[:4096],
        colour={
            "New": discord.Colour.light_grey(),
            "Triaged": discord.Colour.gold(),
            "In Progress": discord.Colour.blue(),
            "Complete": discord.Colour.green(),
        }[issue.status],
        url=issue.source_url,
    )
    embed.add_field(name="Status", value=issue.status)
    embed.add_field(name="Category", value=issue.category[:1024])
    embed.add_field(name="Priority", value=issue.priority)
    embed.add_field(name="Complexity", value=issue.complexity)
    criteria = "\n".join(f"• {item}" for item in issue.acceptance_criteria)
    embed.add_field(name="Acceptance criteria", value=criteria[:1024], inline=False)
    embed.add_field(name="Community report", value=f"[Open thread]({issue.source_url})", inline=False)
    return embed


class IssueWorkflowView(discord.ui.View):
    def __init__(self, bot: "ProjectManagerBot", status: str | None = None):
        super().__init__(timeout=None)
        self.bot = bot
        if status:
            self.approve.disabled = status != "New"
            self.start.disabled = status != "Triaged"
            self.complete.disabled = status != "In Progress"

    async def _move(
        self, interaction: discord.Interaction, target: str
    ) -> None:
        if not is_manager(interaction):
            await interaction.response.send_message(
                "Only project managers can move issues.", ephemeral=True
            )
            return
        if not isinstance(interaction.channel, discord.Thread):
            await interaction.response.send_message(
                "This control only works inside a developer thread.", ephemeral=True
            )
            return
        issue = self.bot.storage.get_issue_by_developer_thread(interaction.channel.id)
        if issue is None:
            await interaction.response.send_message(
                "This developer thread is not tracked.", ephemeral=True
            )
            return
        try:
            updated = self.bot.transition_issue(
                issue.id, target, f"{interaction.user} ({interaction.user.id})"
            )
        except (KeyError, OSError, ValueError) as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        await interaction.response.edit_message(
            embed=issue_embed(updated),
            view=IssueWorkflowView(self.bot, updated.status),
        )
        try:
            await self.bot.sync_forum_status(updated)
        except discord.HTTPException:
            await interaction.followup.send(
                f"{updated.issue_key} moved in Markdown, but Forum tags could not sync. "
                "Run /rebuild after fixing Discord permissions.",
                ephemeral=True,
            )

    @discord.ui.button(
        label="Approve Triage",
        style=discord.ButtonStyle.secondary,
        custom_id="dpm:issue:triage",
    )
    async def approve(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self._move(interaction, "Triaged")

    @discord.ui.button(
        label="Start Work",
        style=discord.ButtonStyle.primary,
        custom_id="dpm:issue:start",
    )
    async def start(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self._move(interaction, "In Progress")

    @discord.ui.button(
        label="Complete",
        style=discord.ButtonStyle.success,
        custom_id="dpm:issue:complete",
    )
    async def complete(
        self, interaction: discord.Interaction, _: discord.ui.Button
    ) -> None:
        await self._move(interaction, "Complete")


async def collect_discussion(thread: discord.Thread) -> tuple[str, str]:
    messages: list[str] = []
    author = "Unknown"
    async for message in thread.history(limit=None, oldest_first=True):
        if message.author.bot:
            continue
        if author == "Unknown":
            author = message.author.display_name
        content = message.content.strip() or "*(no text)*"
        attachment_names = ", ".join(attachment.filename for attachment in message.attachments)
        if attachment_names:
            content += f"\nAttachments: {attachment_names}"
        timestamp = discord.utils.format_dt(message.created_at, style="f")
        messages.append(f"### {message.author.display_name} — {timestamp}\n{content}")
    if not messages:
        raise ValueError("The thread has no readable user messages")
    return author, "\n\n".join(messages)


async def find_developer_thread(
    forum: discord.ForumChannel, issue: Issue
) -> discord.Thread | None:
    """Recover a Forum post created just before its Markdown link was written."""
    prefix = f"{issue.issue_key} —"
    expected_content = f"Tracking {issue.issue_key} from {issue.source_url}"

    async def matches(thread: discord.Thread) -> bool:
        if not thread.name.startswith(prefix):
            return False
        starter = await thread.fetch_message(thread.id)
        return starter.content == expected_content

    for thread in forum.threads:
        if await matches(thread):
            return thread
    async for thread in forum.archived_threads(limit=None):
        if await matches(thread):
            return thread
    return None


class ProjectManagerBot(commands.Bot):
    def __init__(self, settings: Settings):
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(command_prefix=commands.when_mentioned, intents=intents)
        self.settings = settings
        self.storage = Storage(settings.config_path)
        self.processing_threads: set[int] = set()

    async def setup_hook(self) -> None:
        self.add_view(IssueWorkflowView(self))
        await self.add_cog(ProjectManagerCommands(self))
        if self.settings.test_guild_id:
            guild = discord.Object(id=self.settings.test_guild_id)
            await self._sync_commands_to_guild(guild)
            LOG.info("Synced commands to test guild %s", self.settings.test_guild_id)
        else:
            await self.tree.sync()
            LOG.info("Synced global commands")

    async def _sync_commands_to_guild(self, guild: discord.abc.Snowflake) -> None:
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)

    async def on_guild_join(self, guild: discord.Guild) -> None:
        try:
            await self._sync_commands_to_guild(guild)
        except discord.HTTPException:
            LOG.exception("Could not sync commands to joined guild %s", guild.id)
            return
        LOG.info("Synced commands to joined guild %s", guild.id)

    async def on_ready(self) -> None:
        LOG.info("DisForge connected as %s", self.user)

    def transition_issue(self, issue_id: int, target: str, actor: str = "System") -> Issue:
        updated = self.storage.transition_issue(issue_id, target, actor)
        project = self.storage.get_project_by_id(updated.project_id)
        if project is None:
            raise KeyError("Project not found")
        write_backlog(project, self.storage.list_issues(project.id))
        return updated

    async def _sync_thread_status(self, thread_id: int | None, status: str) -> None:
        if thread_id is None:
            return
        channel = self.get_channel(thread_id)
        if not isinstance(channel, discord.Thread):
            fetched = await self.fetch_channel(thread_id)
            channel = fetched if isinstance(fetched, discord.Thread) else None
        if channel is None or not isinstance(channel.parent, discord.ForumChannel):
            return
        status_names = {"new", "triaged", "in progress", "complete"}
        kept = [tag for tag in channel.applied_tags if tag.name.casefold() not in status_names]
        status_tag = next(
            (
                tag
                for tag in channel.parent.available_tags
                if tag.name.casefold() == status.casefold()
            ),
            None,
        )
        if status_tag:
            tags = [*kept, status_tag]
            if status == "Complete":
                await channel.edit(applied_tags=tags, archived=True)
            else:
                await channel.edit(applied_tags=tags)

    async def sync_forum_status(self, issue: Issue) -> None:
        await self._sync_thread_status(issue.developer_thread_id, issue.status)
        await self._sync_thread_status(issue.source_thread_id, issue.status)

    async def sync_issue_message(self, issue: Issue) -> None:
        if issue.developer_thread_id is None:
            return
        channel = self.get_channel(issue.developer_thread_id)
        if not isinstance(channel, discord.Thread):
            fetched = await self.fetch_channel(issue.developer_thread_id)
            channel = fetched if isinstance(fetched, discord.Thread) else None
        if channel is None:
            return
        starter = await channel.fetch_message(channel.id)
        await starter.edit(
            embed=issue_embed(issue),
            view=IssueWorkflowView(self, issue.status),
        )
        await self.sync_forum_status(issue)

    async def on_raw_thread_update(self, payload: discord.RawThreadUpdateEvent) -> None:
        metadata = payload.data.get("thread_metadata", {})
        if metadata.get("locked") is not True:
            return
        project = self.storage.get_project_by_public_forum(payload.guild_id, payload.parent_id)
        if project is None:
            return
        guild = self.get_guild(payload.guild_id)
        if guild is None:
            return
        try:
            channel = payload.thread or await guild.fetch_channel(payload.thread_id)
            if isinstance(channel, discord.Thread):
                await self.process_locked_thread(channel, project)
        except Exception:
            LOG.exception("Failed to process locked thread %s", payload.thread_id)

    async def process_locked_thread(self, thread: discord.Thread, project: Project) -> Issue | None:
        if thread.id in self.processing_threads:
            return None
        existing = self.storage.get_issue_by_source_thread(thread.id)
        if existing and existing.developer_thread_id is not None:
            return existing
        self.processing_threads.add(thread.id)
        try:
            if existing is None:
                author, discussion = await collect_discussion(thread)
                source_tags = tuple(tag.name for tag in thread.applied_tags)
                tags = ", ".join(source_tags)
                ai_input = f"Forum tags: {tags or 'None'}\n\n{discussion}"
                triage = await triage_discussion(self.settings, thread.name, ai_input)
                issue_key = self.storage.allocate_issue_key(project.id)
                filename = f"{issue_key} {safe_component(thread.name)}.md"
                issue = self.storage.create_issue(
                    project_id=project.id,
                    issue_key=issue_key,
                    source_thread_id=thread.id,
                    developer_thread_id=None,
                    title=thread.name,
                    author=author,
                    source_url=thread.jump_url,
                    developer_url="",
                    discussion=discussion,
                    triage=triage,
                    markdown_filename=filename,
                    source_tags=source_tags,
                )
                write_backlog(project, self.storage.list_issues(project.id))
            else:
                issue = existing

            developer_forum = thread.guild.get_channel(project.developer_forum_id)
            if not isinstance(developer_forum, discord.ForumChannel):
                fetched = await thread.guild.fetch_channel(project.developer_forum_id)
                developer_forum = fetched if isinstance(fetched, discord.ForumChannel) else None
            if developer_forum is None:
                raise RuntimeError("Configured developer Forum no longer exists")

            developer_thread = (
                await find_developer_thread(developer_forum, issue)
                if existing is not None
                else None
            )
            if developer_thread is None:
                created = await developer_forum.create_thread(
                    name=f"{issue.issue_key} — {issue.title}"[:100],
                    content=f"Tracking {issue.issue_key} from {issue.source_url}",
                    embed=issue_embed(issue),
                    view=IssueWorkflowView(self, issue.status),
                    reason=f"Project issue created from {thread.id}",
                )
                developer_thread = created.thread
            issue = self.storage.link_developer_thread(
                issue.id,
                developer_thread.id,
                developer_thread.jump_url,
            )
            await self.sync_forum_status(issue)
            LOG.info("Created %s from thread %s", issue.issue_key, thread.id)
            return issue
        finally:
            self.processing_threads.discard(thread.id)


class ProjectManagerCommands(commands.Cog):
    project_commands = app_commands.Group(
        name="project", description="Create and manage projects"
    )
    issue_commands = app_commands.Group(
        name="issue", description="Triage and move project issues"
    )

    def __init__(self, bot: ProjectManagerBot):
        self.bot = bot

    async def _manager_only(self, interaction: discord.Interaction) -> bool:
        if not is_manager(interaction):
            await interaction.response.send_message(
                "You need Manage Server or Manage Threads permission.", ephemeral=True
            )
            return False
        return True

    async def _issue_here(self, interaction: discord.Interaction) -> Issue | None:
        if not isinstance(interaction.channel, discord.Thread):
            await interaction.followup.send(
                "Run this command inside a tracked developer thread.", ephemeral=True
            )
            return None
        issue = self.bot.storage.get_issue_by_developer_thread(interaction.channel.id)
        if issue is None:
            await interaction.followup.send("This is not a tracked developer thread.", ephemeral=True)
        return issue

    async def _transition(self, interaction: discord.Interaction, target: str) -> None:
        if not await self._manager_only(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        issue = await self._issue_here(interaction)
        if issue is None:
            return
        try:
            updated = self.bot.transition_issue(
                issue.id, target, f"{interaction.user} ({interaction.user.id})"
            )
        except (KeyError, RuntimeError, ValueError, OSError) as error:
            await interaction.followup.send(str(error), ephemeral=True)
            return
        await interaction.channel.send(
            f"**{updated.issue_key} status:** {issue.status} → **{updated.status}** "
            f"(approved by {interaction.user.mention})"
        )
        try:
            await self.bot.sync_issue_message(updated)
        except discord.HTTPException:
            await interaction.followup.send(
                f"Moved {updated.issue_key} to {updated.status} in Markdown, but Discord "
                "could not sync. Run /rebuild after fixing Discord permissions.",
                ephemeral=True,
            )
            return
        await interaction.followup.send(f"Moved {updated.issue_key} to {updated.status}.", ephemeral=True)

    @app_commands.command(
        name="health", description="Check whether DisForge is online"
    )
    @app_commands.guild_only()
    async def health(self, interaction: discord.Interaction) -> None:
        settings = self.bot.settings
        ai = settings.ai_provider or "missing"
        if settings.ai_provider == "compatible" and (
            not settings.ai_model or not settings.ai_endpoint
        ):
            ai = "incomplete"
        await interaction.response.send_message(
            f"DisForge is online. AI provider: **{ai}**.",
            ephemeral=True,
        )

    @project_commands.command(name="create", description="Configure a project")
    @app_commands.describe(
        name="Project name",
        prefix="Issue prefix, for example APP",
        public_forum="Community intake Forum",
        developer_forum="Private developer Forum",
        project_folder="Optional project folder; defaults to data/<server-id>",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def create_project(
        self,
        interaction: discord.Interaction,
        name: str,
        prefix: str,
        public_forum: discord.ForumChannel,
        developer_forum: discord.ForumChannel,
        project_folder: str | None = None,
    ) -> None:
        if not await self._manager_only(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        project: Project | None = None
        try:
            if interaction.guild_id is None:
                raise ValueError("This command must be used in a server")
            clean_name = name.strip()
            if not clean_name or safe_component(clean_name) != clean_name:
                raise ValueError("Project name contains characters unsafe for a folder name")
            if public_forum.id == developer_forum.id:
                raise ValueError("Public and developer Forums must be different")
            vault = (
                validate_portable_path(project_folder, self.bot.storage.root)
                if project_folder
                else self.bot.storage.root / "data" / str(interaction.guild_id)
            )
            project = self.bot.storage.create_project(
                interaction.guild_id,
                clean_name,
                validate_prefix(prefix),
                public_forum.id,
                developer_forum.id,
                vault,
            )
            ensure_project_tree(project)
        except (ValueError, OSError) as error:
            if project is not None:
                self.bot.storage.delete_project(project.id)
            await interaction.followup.send(f"Could not create project: {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"Created **{project.name}** (`{project.prefix}`) at `{project.vault_path}`.",
            ephemeral=True,
        )

    @project_commands.command(name="list", description="List configured projects")
    @app_commands.guild_only()
    async def project_list(self, interaction: discord.Interaction) -> None:
        if interaction.guild_id is None:
            return
        projects = self.bot.storage.list_projects(interaction.guild_id)
        if not projects:
            content = "No projects are configured."
        else:
            content = "\n".join(
                f"- **{project.name}** (`{project.prefix}`): <#{project.public_forum_id}> → "
                f"<#{project.developer_forum_id}>"
                for project in projects
            )
        await interaction.response.send_message(content, ephemeral=True)

    @project_commands.command(name="open", description="Open a configured project")
    @app_commands.describe(project="Project name")
    @app_commands.guild_only()
    async def project_open(self, interaction: discord.Interaction, project: str) -> None:
        if interaction.guild_id is None:
            return
        current = self.bot.storage.get_project(interaction.guild_id, project)
        if current is None:
            await interaction.response.send_message("Project not found.", ephemeral=True)
            return
        await interaction.response.send_message(
            f"**{current.name}** (`{current.prefix}`)\n"
            f"Community: <#{current.public_forum_id}>\n"
            f"Development: <#{current.developer_forum_id}>\n"
            f"Storage: `{current.vault_path}`",
            ephemeral=True,
        )

    @project_commands.command(name="edit", description="Edit a project")
    @app_commands.describe(
        project="Current project name",
        new_name="Optional new name",
        new_prefix="Optional new issue prefix",
        public_forum="Optional replacement public Forum",
        developer_forum="Optional replacement developer Forum",
        project_folder="Optional replacement project folder inside the app",
    )
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def project_edit(
        self,
        interaction: discord.Interaction,
        project: str,
        new_name: str | None = None,
        new_prefix: str | None = None,
        public_forum: discord.ForumChannel | None = None,
        developer_forum: discord.ForumChannel | None = None,
        project_folder: str | None = None,
    ) -> None:
        if not await self._manager_only(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            if interaction.guild_id is None:
                raise ValueError("This command must be used in a server")
            current = self.bot.storage.get_project(interaction.guild_id, project)
            if current is None:
                raise ValueError("Project not found")
            if (new_name or new_prefix or project_folder) and self.bot.storage.list_issues(
                current.id
            ):
                raise ValueError("Name, prefix, and data folder cannot change after the first issue")
            clean_name = new_name.strip() if new_name else None
            if clean_name and safe_component(clean_name) != clean_name:
                raise ValueError("New project name is unsafe for a folder name")
            vault = (
                validate_portable_path(project_folder, self.bot.storage.root)
                if project_folder
                else None
            )
            public_id = public_forum.id if public_forum else None
            developer_id = developer_forum.id if developer_forum else None
            if (public_id or current.public_forum_id) == (
                developer_id or current.developer_forum_id
            ):
                raise ValueError("Public and developer Forums must be different")
            updated = self.bot.storage.update_project(
                current.id,
                name=clean_name,
                prefix=validate_prefix(new_prefix) if new_prefix else None,
                public_forum_id=public_id,
                developer_forum_id=developer_id,
                vault_path=vault,
            )
            rebuild_project(updated, self.bot.storage.list_issues(updated.id))
        except (ValueError, OSError) as error:
            await interaction.followup.send(f"Could not edit project: {error}", ephemeral=True)
            return
        await interaction.followup.send(f"Updated **{updated.name}**.", ephemeral=True)

    @project_commands.command(name="archive", description="Archive a project configuration")
    @app_commands.describe(project="Project name", confirm="Confirm archival")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def project_archive(
        self, interaction: discord.Interaction, project: str, confirm: bool
    ) -> None:
        if not await self._manager_only(interaction):
            return
        if not confirm:
            await interaction.response.send_message("Nothing was removed.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            if interaction.guild_id is None:
                raise ValueError("This command must be used in a server")
            current = self.bot.storage.get_project(interaction.guild_id, project)
            if current is None:
                raise ValueError("Project not found")
            self.bot.storage.delete_project(current.id)
        except ValueError as error:
            await interaction.followup.send(f"Could not remove project: {error}", ephemeral=True)
            return
        await interaction.followup.send(
            "Project archived. Discord threads and files were not deleted.",
            ephemeral=True,
        )

    @issue_commands.command(name="triage", description="Create or rerun AI triage for this thread")
    @app_commands.default_permissions(manage_threads=True)
    @app_commands.guild_only()
    async def triage(self, interaction: discord.Interaction) -> None:
        if not await self._manager_only(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        if not isinstance(interaction.channel, discord.Thread):
            await interaction.followup.send("Run this command inside a Forum thread.", ephemeral=True)
            return

        issue = self.bot.storage.get_issue_by_developer_thread(interaction.channel.id)
        try:
            if issue:
                result = await triage_discussion(
                    self.bot.settings, issue.title, issue.discussion
                )
                updated = self.bot.storage.update_triage(issue.id, result)
                project = self.bot.storage.get_project_by_id(updated.project_id)
                if project is None:
                    raise RuntimeError("Issue project no longer exists")
                write_backlog(project, self.bot.storage.list_issues(project.id))
                await self.bot.sync_issue_message(updated)
                await interaction.followup.send(
                    f"Refreshed triage for {updated.issue_key}.", ephemeral=True
                )
                return

            if interaction.guild_id is None or interaction.channel.parent_id is None:
                raise ValueError("Could not identify this Forum")
            if not interaction.channel.locked:
                raise ValueError("Lock the public thread before triage")
            existing = self.bot.storage.get_issue_by_source_thread(interaction.channel.id)
            if existing and existing.developer_thread_id is not None:
                raise ValueError(f"This public thread is already tracked as {existing.issue_key}")
            project = self.bot.storage.get_project_by_public_forum(
                interaction.guild_id, interaction.channel.parent_id
            )
            if project is None:
                raise ValueError("This thread is not in a configured public Forum")
            created = await self.bot.process_locked_thread(interaction.channel, project)
            if created is None:
                raise ValueError("This thread is already being processed")
            await interaction.followup.send(f"Created {created.issue_key}.", ephemeral=True)
        except (RuntimeError, ValueError, OSError, discord.HTTPException) as error:
            await interaction.followup.send(f"Triage failed: {error}", ephemeral=True)

    @issue_commands.command(name="approve", description="Approve triage and move New to Triaged")
    @app_commands.default_permissions(manage_threads=True)
    @app_commands.guild_only()
    async def approve_triage(self, interaction: discord.Interaction) -> None:
        await self._transition(interaction, "Triaged")

    @issue_commands.command(name="start", description="Move a Triaged issue to In Progress")
    @app_commands.default_permissions(manage_threads=True)
    @app_commands.guild_only()
    async def implement(self, interaction: discord.Interaction) -> None:
        await self._transition(interaction, "In Progress")

    @issue_commands.command(name="complete", description="Move an In Progress issue to Complete")
    @app_commands.default_permissions(manage_threads=True)
    @app_commands.guild_only()
    async def complete(self, interaction: discord.Interaction) -> None:
        await self._transition(interaction, "Complete")

    @app_commands.command(name="rebuild", description="Regenerate a project's Markdown and backlog")
    @app_commands.describe(project="Project name")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def rebuild(self, interaction: discord.Interaction, project: str) -> None:
        if not await self._manager_only(interaction):
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            if interaction.guild_id is None:
                raise ValueError("This command must be used in a server")
            current = self.bot.storage.get_project(interaction.guild_id, project)
            if current is None:
                raise ValueError("Project not found")
            issues = self.bot.storage.list_issues(current.id)
            await asyncio.to_thread(rebuild_project, current, issues)
            repaired = 0
            for issue in issues:
                if issue.developer_thread_id is None:
                    continue
                try:
                    await self.bot.sync_issue_message(issue)
                    repaired += 1
                except discord.HTTPException:
                    LOG.warning("Could not repair Discord view for %s", issue.issue_key)
        except (ValueError, OSError) as error:
            await interaction.followup.send(f"Rebuild failed: {error}", ephemeral=True)
            return
        await interaction.followup.send(
            f"Rebuilt {len(issues)} issue file(s), Backlog.md, and {repaired} "
            f"Discord view(s) for **{current.name}**.",
            ephemeral=True,
        )

    @project_open.autocomplete("project")
    @project_edit.autocomplete("project")
    @project_archive.autocomplete("project")
    @rebuild.autocomplete("project")
    async def project_autocomplete(
        self, interaction: discord.Interaction, current: str
    ) -> list[app_commands.Choice[str]]:
        if interaction.guild_id is None:
            return []
        query = current.casefold()
        return [
            app_commands.Choice(name=project.name, value=project.name)
            for project in self.bot.storage.list_projects(interaction.guild_id)
            if query in project.name.casefold()
        ][:25]
