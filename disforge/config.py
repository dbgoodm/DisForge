from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def read_env(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def load_env(path: Path = Path(".env")) -> None:
    """Load a tiny KEY=value file without overriding real environment variables."""
    for key, value in read_env(path).items():
        os.environ.setdefault(key, value)


@dataclass(frozen=True)
class Settings:
    discord_token: str
    config_path: Path
    ai_api_key: str
    ai_model: str
    ai_endpoint: str
    ai_provider: str = ""
    test_guild_id: int | None = None

    @classmethod
    def from_env(cls, root: Path | None = None) -> "Settings":
        root = (root or Path.cwd()).resolve()
        load_env(root / ".env")
        token = os.getenv("DISCORD_TOKEN", "").strip()
        if not token:
            raise ValueError("DISCORD_TOKEN is required")

        guild = os.getenv("DISCORD_TEST_GUILD_ID", "").strip()
        configured_value = os.getenv("DISFORGE_CONFIG_FILE", "").strip()
        if not configured_value:
            raise ValueError("DISFORGE_CONFIG_FILE is required; run setup first")
        configured_path = Path(configured_value)
        if configured_path.is_absolute():
            raise ValueError(
                "DISFORGE_CONFIG_FILE must be relative to the application folder"
            )
        config_path = (root / configured_path).resolve()
        if not config_path.is_relative_to(root):
            raise ValueError(
                "DISFORGE_CONFIG_FILE must stay inside the application folder"
            )
        provider = os.getenv("AI_PROVIDER", "").strip().casefold()
        if provider in {"local", "custom", "openai-compatible"}:
            provider = "compatible"
        if provider not in {"", "claude", "codex", "compatible"}:
            raise ValueError(f"Unknown AI_PROVIDER: {provider}")
        return cls(
            discord_token=token,
            config_path=config_path,
            ai_api_key=os.getenv("AI_API_KEY", "").strip(),
            ai_model=os.getenv("AI_MODEL", "").strip(),
            ai_endpoint=os.getenv(
                "AI_ENDPOINT", "https://api.openai.com/v1/chat/completions"
            ).strip(),
            ai_provider=provider,
            test_guild_id=int(guild) if guild else None,
        )
