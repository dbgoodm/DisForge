from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


STATUSES = ("New", "Triaged", "In Progress", "Complete")
TRANSITIONS = {
    "New": "Triaged",
    "Triaged": "In Progress",
    "In Progress": "Complete",
}


@dataclass(frozen=True)
class Project:
    id: int
    guild_id: int
    name: str
    prefix: str
    public_forum_id: int
    developer_forum_id: int
    vault_path: Path


@dataclass(frozen=True)
class Triage:
    summary: str
    acceptance_criteria: tuple[str, ...]
    priority: str
    complexity: str
    category: str


@dataclass(frozen=True)
class Issue:
    id: int
    project_id: int
    issue_key: str
    source_thread_id: int
    developer_thread_id: int | None
    title: str
    author: str
    source_url: str
    developer_url: str
    discussion: str
    summary: str
    acceptance_criteria: tuple[str, ...]
    priority: str
    complexity: str
    category: str
    status: str
    markdown_filename: str
    history: tuple[str, ...] = ()
    source_tags: tuple[str, ...] = ()
