from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path

from .models import Issue, Project, STATUSES


def safe_component(value: str, fallback: str = "Untitled") -> str:
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", value).strip().rstrip(".")
    return value[:100] or fallback


def project_root(project: Project) -> Path:
    return project.vault_path / "Projects" / safe_component(project.name)


def ensure_project_tree(project: Project) -> None:
    root = project_root(project)
    issues = project_root(project) / "Issues"
    for status in STATUSES:
        (issues / status).mkdir(parents=True, exist_ok=True)
    backlog = project_root(project) / "Backlog.md"
    atomic_write(
        root / "project.md",
        f"""# {project.name}

- Issue Prefix: {project.prefix}
- Discord Guild: {project.guild_id}
- Community Forum: {project.public_forum_id}
- Developer Forum: {project.developer_forum_id}
""",
    )
    if not backlog.exists():
        write_backlog(project, [])


def issue_markdown(issue: Issue) -> str:
    criteria = "\n".join(f"- [ ] {item}" for item in issue.acceptance_criteria) or "- [ ] Review issue"
    history = "\n".join(f"- {entry}" for entry in issue.history) or "- Created as New"
    metadata = json.dumps(
        {
            "schema": 1,
            "project_id": issue.project_id,
            "source_thread_id": issue.source_thread_id,
            "developer_thread_id": issue.developer_thread_id,
            "source_tags": list(issue.source_tags),
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return f"""<!-- disforge: {metadata} -->
# {issue.issue_key} — {issue.title}

- Status: {issue.status}
- Category: {issue.category}
- Priority: {issue.priority}
- Complexity: {issue.complexity}
- Author: {issue.author}
- Public Thread: {issue.source_url}
- Developer Thread: {issue.developer_url}

## Summary

{issue.summary}

## Acceptance Criteria

{criteria}

## History

{history}

## Discussion

{issue.discussion}
"""


def read_issue(path: Path) -> Issue:
    text = path.read_text(encoding="utf-8")
    metadata_match = re.match(r"<!-- disforge: (\{.*\}) -->", text)
    heading_match = re.search(r"^# ([A-Z][A-Z0-9]{1,7}-\d+) — (.+)$", text, re.MULTILINE)
    if not metadata_match or not heading_match:
        raise ValueError(f"Invalid DisForge issue file: {path}")
    try:
        metadata = json.loads(metadata_match.group(1))
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid DisForge metadata in {path}") from error
    if metadata.get("schema") != 1:
        raise ValueError(f"Unsupported DisForge issue schema in {path}")

    summary_heading = re.search(r"^## Summary\s*$", text, re.MULTILINE)
    if not summary_heading:
        raise ValueError(f"Missing Summary section in {path}")
    fields = dict(
        re.findall(
            r"^- (Status|Category|Priority|Complexity|Author|Public Thread|Developer Thread): (.*)$",
            text[: summary_heading.start()],
            re.MULTILINE,
        )
    )
    required_fields = {
        "Status",
        "Category",
        "Priority",
        "Complexity",
        "Author",
        "Public Thread",
        "Developer Thread",
    }
    if not required_fields.issubset(fields) or fields["Status"] not in STATUSES:
        raise ValueError(f"Invalid DisForge fields in {path}")

    def section(name: str) -> str:
        match = re.search(
            rf"^## {re.escape(name)}\s*\n(.*?)(?=^## |\Z)",
            text,
            re.MULTILINE | re.DOTALL,
        )
        if not match:
            raise ValueError(f"Missing {name} section in {path}")
        return match.group(1).strip()

    criteria_text = section("Acceptance Criteria")
    criteria = tuple(
        match.group(1).strip()
        for line in criteria_text.splitlines()
        if (match := re.match(r"^- \[[ xX]\] (.+)$", line.strip()))
    )
    if not criteria:
        raise ValueError(f"No acceptance criteria in {path}")

    source_thread_id = metadata.get("source_thread_id")
    developer_thread_id = metadata.get("developer_thread_id")
    project_id = metadata.get("project_id")
    source_tags = metadata.get("source_tags", [])
    if (
        not isinstance(source_thread_id, int)
        or not isinstance(project_id, int)
        or (developer_thread_id is not None and not isinstance(developer_thread_id, int))
    ):
        raise ValueError(f"Invalid Discord mapping in {path}")
    if not isinstance(source_tags, list) or not all(
        isinstance(tag, str) for tag in source_tags
    ):
        raise ValueError(f"Invalid source tags in {path}")

    return Issue(
        id=source_thread_id,
        project_id=project_id,
        issue_key=heading_match.group(1),
        source_thread_id=source_thread_id,
        developer_thread_id=developer_thread_id,
        title=heading_match.group(2).strip(),
        author=fields["Author"],
        source_url=fields["Public Thread"],
        developer_url=fields["Developer Thread"],
        discussion=section("Discussion"),
        summary=section("Summary"),
        acceptance_criteria=criteria,
        priority=fields["Priority"],
        complexity=fields["Complexity"],
        category=fields["Category"],
        status=fields["Status"],
        markdown_filename=path.name,
        history=tuple(
            line[2:].strip()
            for line in section("History").splitlines()
            if line.startswith("- ") and line[2:].strip()
        )
        if re.search(r"^## History\s*$", text, re.MULTILINE)
        else (),
        source_tags=tuple(source_tags),
    )


def read_project_issues(project: Project) -> list[Issue]:
    issues_root = project_root(project) / "Issues"
    if not issues_root.exists():
        return []
    issues: list[Issue] = []
    seen_keys: set[str] = set()
    for path in sorted(issues_root.glob("*/*.md")):
        issue = read_issue(path)
        if issue.project_id != project.id:
            raise ValueError(f"Issue belongs to another project: {path}")
        if issue.issue_key in seen_keys:
            raise ValueError(f"Duplicate issue key {issue.issue_key} in {issues_root}")
        seen_keys.add(issue.issue_key)
        issues.append(issue)
    return sorted(issues, key=lambda issue: issue.issue_key)


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", newline="\n", dir=path.parent, delete=False
        ) as temporary:
            temporary.write(content)
            temporary_path = Path(temporary.name)
        os.replace(temporary_path, path)
    finally:
        if temporary_path and temporary_path.exists():
            temporary_path.unlink()


def write_issue(project: Project, issue: Issue) -> Path:
    issues_root = project_root(project) / "Issues"
    destination = issues_root / issue.status / issue.markdown_filename
    atomic_write(destination, issue_markdown(issue))
    for status in STATUSES:
        old_path = issues_root / status / issue.markdown_filename
        if old_path != destination and old_path.exists():
            old_path.unlink()
    return destination


def backlog_markdown(project: Project, issues: list[Issue]) -> str:
    lines = [f"# {project.name} Backlog", ""]
    for status in STATUSES:
        lines.extend((f"## {status}", ""))
        matching = [issue for issue in issues if issue.status == status]
        if matching:
            lines.extend(
                f"- [[Issues/{status}/{issue.markdown_filename}|{issue.issue_key} — {issue.title}]]"
                for issue in matching
            )
        else:
            lines.append("_No issues._")
        lines.append("")
    return "\n".join(lines)


def write_backlog(project: Project, issues: list[Issue]) -> Path:
    path = project_root(project) / "Backlog.md"
    atomic_write(path, backlog_markdown(project, issues))
    return path


def rebuild_project(project: Project, issues: list[Issue]) -> None:
    ensure_project_tree(project)
    for issue in issues:
        write_issue(project, issue)
    write_backlog(project, issues)
