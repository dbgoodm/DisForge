from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .markdown import read_project_issues, safe_component, write_issue
from .models import Issue, Project, STATUSES, Triage, TRANSITIONS


class Storage:
    """Portable project configuration plus Markdown-backed issue access."""

    def __init__(self, path: Path):
        self.path = path.resolve()
        self.root = self.path.parent
        self.root.mkdir(parents=True, exist_ok=True)
        # ponytail: one process-local lock; add file locking only for multi-process hosting.
        self._lock = threading.RLock()
        if not self.path.exists():
            self._write({"version": 1, "next_project_id": 1, "projects": []})
        else:
            self._load()

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as error:
            raise ValueError(
                f"Could not read DisForge configuration: {error}"
            ) from error
        if (
            not isinstance(data, dict)
            or data.get("version") != 1
            or not isinstance(data.get("projects"), list)
            or not isinstance(data.get("next_project_id"), int)
        ):
            raise ValueError(
                "DisForge configuration has an invalid structure or version"
            )
        return data

    def _write(self, data: dict[str, Any]) -> None:
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", newline="\n", dir=self.root, delete=False
            ) as temporary:
                json.dump(data, temporary, indent=2, ensure_ascii=False)
                temporary.write("\n")
                temporary.flush()
                os.fsync(temporary.fileno())
                temporary_path = Path(temporary.name)
            os.replace(temporary_path, self.path)
        finally:
            if temporary_path and temporary_path.exists():
                temporary_path.unlink()

    def _relative_path(self, path: Path) -> str:
        try:
            return path.resolve().relative_to(self.root).as_posix()
        except ValueError as error:
            raise ValueError(
                "Project files must stay inside the portable application folder"
            ) from error

    def _project(self, record: dict[str, Any] | None) -> Project | None:
        if record is None:
            return None
        vault_path = (self.root / record["vault_path"]).resolve()
        if not vault_path.is_relative_to(self.root):
            raise ValueError("Project configuration points outside the application folder")
        return Project(
            id=record["id"],
            guild_id=record["guild_id"],
            name=record["name"],
            prefix=record["prefix"],
            public_forum_id=record["public_forum_id"],
            developer_forum_id=record["developer_forum_id"],
            vault_path=vault_path,
        )

    @staticmethod
    def _conflict(
        projects: list[dict[str, Any]],
        guild_id: int,
        name: str,
        prefix: str,
        public_forum_id: int,
        developer_forum_id: int,
        vault_path: str,
        exclude_id: int | None = None,
    ) -> str | None:
        proposed_root = (
            Path(vault_path) / "Projects" / safe_component(name)
        ).as_posix().casefold()
        for project in projects:
            existing_root = (
                Path(project["vault_path"])
                / "Projects"
                / safe_component(project["name"])
            ).as_posix().casefold()
            if project["id"] != exclude_id and existing_root == proposed_root:
                return "That project data folder is already in use"
            if (
                not project["active"]
                or project["guild_id"] != guild_id
                or project["id"] == exclude_id
            ):
                continue
            if project["name"].casefold() == name.casefold():
                return "A project with that name already exists"
            if project["prefix"] == prefix:
                return "That issue prefix is already in use"
            if project["public_forum_id"] == public_forum_id:
                return "That public Forum is already assigned to a project"
            if project["developer_forum_id"] == developer_forum_id:
                return "That developer Forum is already assigned to a project"
        return None

    def create_project(
        self,
        guild_id: int,
        name: str,
        prefix: str,
        public_forum_id: int,
        developer_forum_id: int,
        vault_path: Path,
    ) -> Project:
        portable_path = self._relative_path(vault_path)
        with self._lock:
            data = self._load()
            inactive = next(
                (
                    project
                    for project in reversed(data["projects"])
                    if project["guild_id"] == guild_id
                    and not project["active"]
                    and project["name"].casefold() == name.casefold()
                ),
                None,
            )
            conflict = self._conflict(
                data["projects"],
                guild_id,
                name,
                prefix,
                public_forum_id,
                developer_forum_id,
                portable_path,
                exclude_id=inactive["id"] if inactive else None,
            )
            if conflict:
                raise ValueError(conflict)
            if inactive:
                project = self._project(inactive)
                assert project is not None
                existing_issues = read_project_issues(project)
                if existing_issues and inactive["prefix"] != prefix:
                    raise ValueError("A removed project with issues must keep its original prefix")
                if existing_issues and inactive["vault_path"] != portable_path:
                    raise ValueError("A removed project with issues must keep its data folder")
                inactive.update(
                    active=True,
                    prefix=prefix,
                    public_forum_id=public_forum_id,
                    developer_forum_id=developer_forum_id,
                    vault_path=portable_path,
                )
                record = inactive
            else:
                record = {
                    "id": data["next_project_id"],
                    "guild_id": guild_id,
                    "name": name,
                    "prefix": prefix,
                    "public_forum_id": public_forum_id,
                    "developer_forum_id": developer_forum_id,
                    "vault_path": portable_path,
                    "next_issue_number": 1,
                    "active": True,
                }
                data["next_project_id"] += 1
                data["projects"].append(record)
            self._write(data)
            project = self._project(record)
            assert project is not None
            return project

    def _projects(self, *, active_only: bool = True) -> list[Project]:
        records = self._load()["projects"]
        return [
            project
            for record in records
            if (not active_only or record["active"]) and (project := self._project(record))
        ]

    def list_projects(self, guild_id: int) -> list[Project]:
        with self._lock:
            projects = [project for project in self._projects() if project.guild_id == guild_id]
        return sorted(projects, key=lambda project: project.name.casefold())

    def get_project(self, guild_id: int, name: str) -> Project | None:
        with self._lock:
            return next(
                (
                    project
                    for project in self._projects()
                    if project.guild_id == guild_id and project.name.casefold() == name.casefold()
                ),
                None,
            )

    def get_project_by_id(self, project_id: int) -> Project | None:
        with self._lock:
            return next(
                (project for project in self._projects() if project.id == project_id), None
            )

    def get_project_by_public_forum(self, guild_id: int, forum_id: int) -> Project | None:
        with self._lock:
            return next(
                (
                    project
                    for project in self._projects()
                    if project.guild_id == guild_id and project.public_forum_id == forum_id
                ),
                None,
            )

    def update_project(
        self,
        project_id: int,
        *,
        name: str | None = None,
        prefix: str | None = None,
        public_forum_id: int | None = None,
        developer_forum_id: int | None = None,
        vault_path: Path | None = None,
    ) -> Project:
        with self._lock:
            data = self._load()
            record = next(
                (
                    project
                    for project in data["projects"]
                    if project["id"] == project_id and project["active"]
                ),
                None,
            )
            if record is None:
                raise KeyError("Project not found")
            proposed_name = name or record["name"]
            proposed_prefix = prefix or record["prefix"]
            proposed_forum = public_forum_id or record["public_forum_id"]
            proposed_developer_forum = developer_forum_id or record["developer_forum_id"]
            proposed_vault = (
                self._relative_path(vault_path) if vault_path else record["vault_path"]
            )
            conflict = self._conflict(
                data["projects"],
                record["guild_id"],
                proposed_name,
                proposed_prefix,
                proposed_forum,
                proposed_developer_forum,
                proposed_vault,
                exclude_id=project_id,
            )
            if conflict:
                raise ValueError(conflict)
            record.update(
                name=proposed_name,
                prefix=proposed_prefix,
                public_forum_id=proposed_forum,
                developer_forum_id=proposed_developer_forum,
                vault_path=proposed_vault,
            )
            self._write(data)
            project = self._project(record)
            assert project is not None
            return project

    def delete_project(self, project_id: int) -> None:
        with self._lock:
            data = self._load()
            record = next(
                (project for project in data["projects"] if project["id"] == project_id), None
            )
            if record:
                record["active"] = False
                self._write(data)

    def list_issues(self, project_id: int) -> list[Issue]:
        with self._lock:
            project = next(
                (project for project in self._projects(active_only=False) if project.id == project_id),
                None,
            )
            if project is None:
                raise KeyError("Project not found")
            return read_project_issues(project)

    def allocate_issue_key(self, project_id: int) -> str:
        with self._lock:
            data = self._load()
            record = next(
                (
                    project
                    for project in data["projects"]
                    if project["id"] == project_id and project["active"]
                ),
                None,
            )
            project = self._project(record)
            if project is None or record is None:
                raise KeyError("Project not found")
            pattern = re.compile(rf"^{re.escape(project.prefix)}-(\d+)$")
            numbers = [
                int(match.group(1))
                for issue in read_project_issues(project)
                if (match := pattern.match(issue.issue_key))
            ]
            number = max(record.get("next_issue_number", 1), max(numbers, default=0) + 1)
            record["next_issue_number"] = number + 1
            self._write(data)
            return f"{project.prefix}-{number:03d}"

    def create_issue(
        self,
        *,
        project_id: int,
        issue_key: str,
        source_thread_id: int,
        developer_thread_id: int | None,
        title: str,
        author: str,
        source_url: str,
        developer_url: str,
        discussion: str,
        triage: Triage,
        markdown_filename: str,
        source_tags: tuple[str, ...] = (),
    ) -> Issue:
        with self._lock:
            project = self.get_project_by_id(project_id)
            if project is None:
                raise KeyError("Project not found")
            issues = read_project_issues(project)
            if any(issue.source_thread_id == source_thread_id for issue in issues):
                raise ValueError("That public thread is already tracked")
            if developer_thread_id is not None and any(
                issue.developer_thread_id == developer_thread_id for issue in issues
            ):
                raise ValueError("That developer thread is already tracked")
            if any(issue.issue_key == issue_key for issue in issues):
                raise ValueError(f"Issue key already exists: {issue_key}")
            issue = Issue(
                id=source_thread_id,
                project_id=project_id,
                issue_key=issue_key,
                source_thread_id=source_thread_id,
                developer_thread_id=developer_thread_id,
                title=title,
                author=author,
                source_url=source_url,
                developer_url=developer_url,
                discussion=discussion,
                summary=triage.summary,
                acceptance_criteria=triage.acceptance_criteria,
                priority=triage.priority,
                complexity=triage.complexity,
                category=triage.category,
                status="New",
                markdown_filename=markdown_filename,
                history=(
                    f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} — Created as New",
                ),
                source_tags=source_tags,
            )
            write_issue(project, issue)
            return issue

    def _find_issue(self, *, source_id: int | None = None, developer_id: int | None = None) -> Issue | None:
        for project in self._projects(active_only=False):
            for issue in read_project_issues(project):
                if source_id is not None and issue.source_thread_id == source_id:
                    return issue
                if developer_id is not None and issue.developer_thread_id == developer_id:
                    return issue
        return None

    def get_issue_by_source_thread(self, thread_id: int) -> Issue | None:
        with self._lock:
            return self._find_issue(source_id=thread_id)

    def get_issue_by_developer_thread(self, thread_id: int) -> Issue | None:
        with self._lock:
            return self._find_issue(developer_id=thread_id)

    def _active_issue(self, issue_id: int) -> tuple[Project, Issue]:
        for project in self._projects():
            for issue in read_project_issues(project):
                if issue.id == issue_id:
                    return project, issue
        raise KeyError("Issue not found in an active project")

    def update_triage(self, issue_id: int, triage: Triage) -> Issue:
        with self._lock:
            project, issue = self._active_issue(issue_id)
            updated = replace(
                issue,
                summary=triage.summary,
                acceptance_criteria=triage.acceptance_criteria,
                priority=triage.priority,
                complexity=triage.complexity,
                category=triage.category,
            )
            write_issue(project, updated)
            return updated

    def link_developer_thread(
        self, issue_id: int, developer_thread_id: int, developer_url: str
    ) -> Issue:
        with self._lock:
            project, issue = self._active_issue(issue_id)
            if issue.developer_thread_id is not None:
                if issue.developer_thread_id == developer_thread_id:
                    return issue
                raise ValueError("Issue already has a different developer thread")
            if self.get_issue_by_developer_thread(developer_thread_id):
                raise ValueError("That developer thread is already tracked")
            updated = replace(
                issue,
                developer_thread_id=developer_thread_id,
                developer_url=developer_url,
            )
            write_issue(project, updated)
            return updated

    def transition_issue(self, issue_id: int, target: str, actor: str = "System") -> Issue:
        if target not in STATUSES:
            raise ValueError(f"Unknown status: {target}")
        with self._lock:
            project, issue = self._active_issue(issue_id)
            if issue.status == target:
                raise ValueError(f"Issue is already {target}")
            expected = TRANSITIONS.get(issue.status)
            if target != expected:
                raise ValueError(f"Cannot move {issue.status} to {target}; next state is {expected}")
            timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
            updated = replace(
                issue,
                status=target,
                history=(*issue.history, f"{timestamp} — {issue.status} → {target} by {actor}"),
            )
            write_issue(project, updated)
            return updated
