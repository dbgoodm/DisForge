from __future__ import annotations

import asyncio
import getpass
import os
import platform
import subprocess
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import discord
import claude_agent_sdk
from openai_codex import Codex

from .ai import triage_discussion
from .config import Settings, read_env
from .markdown import atomic_write
from .storage import Storage


@dataclass(frozen=True)
class BotIdentity:
    application_id: int
    username: str


@dataclass(frozen=True)
class AISetup:
    provider: str
    model: str = ""
    endpoint: str = ""
    api_key: str = ""


def requires_setup(root: Path) -> bool:
    root = root.resolve()
    values = read_env(root / ".env")

    def configured(name: str, default: str = "") -> str:
        return os.getenv(name, values.get(name, default)).strip()

    provider = configured("AI_PROVIDER").casefold()
    if not configured("DISCORD_TOKEN") or provider not in {
        "claude",
        "codex",
        "compatible",
        "local",
        "custom",
        "openai-compatible",
    }:
        return True
    if provider in {"compatible", "local", "custom", "openai-compatible"} and (
        not configured("AI_MODEL") or not configured("AI_ENDPOINT")
    ):
        return True
    config_value = configured("DISFORGE_CONFIG_FILE")
    if not config_value:
        return True
    config_path = Path(config_value)
    if config_path.is_absolute():
        return True
    resolved = (root / config_path).resolve()
    return not resolved.is_relative_to(root) or not resolved.is_file()


def validate_storage_folder(value: str, root: Path) -> Path:
    if not value.strip():
        raise ValueError("Choose a storage folder")
    selected = Path(value.strip())
    if selected.is_absolute():
        raise ValueError("Storage must be inside the portable application folder")
    destination = (root / selected).resolve()
    if not destination.is_relative_to(root.resolve()) or destination == root.resolve():
        raise ValueError("Choose a storage subfolder inside the application folder")
    return destination


async def _fetch_bot_identity(token: str) -> BotIdentity:
    client = discord.Client(intents=discord.Intents.none())
    try:
        await client.login(token)
        if client.user is None:
            raise ValueError("Discord did not return a bot identity")
        return BotIdentity(client.user.id, str(client.user))
    except discord.LoginFailure as error:
        raise ValueError("Discord rejected that bot token") from error
    finally:
        await client.close()


def validate_discord_token(token: str) -> BotIdentity:
    return asyncio.run(_fetch_bot_identity(token))


def invite_url(application_id: int, guild_id: int | None = None) -> str:
    permissions = discord.Permissions(
        view_channel=True,
        send_messages=True,
        send_messages_in_threads=True,
        read_message_history=True,
        manage_threads=True,
    )
    guild = discord.Object(id=guild_id) if guild_id else discord.utils.MISSING
    return discord.utils.oauth_url(
        application_id,
        permissions=permissions,
        guild=guild,
        scopes=("bot", "applications.commands"),
    )


def _claude_cli_path() -> Path:
    name = "claude.exe" if platform.system() == "Windows" else "claude"
    path = Path(claude_agent_sdk.__file__).parent / "_bundled" / name
    if not path.exists():
        raise RuntimeError("The bundled Claude login tool is missing")
    return path


def _ensure_claude_login(output_fn: Callable[[str], None]) -> None:
    cli = _claude_cli_path()
    status = subprocess.run(
        (cli, "auth", "status", "--json"),
        capture_output=True,
        text=True,
        check=False,
    )
    if status.returncode == 0:
        return
    output_fn("Opening Claude account sign-in...")
    login = subprocess.run((cli, "auth", "login", "--claudeai"), check=False)
    if login.returncode != 0:
        raise RuntimeError("Claude sign-in did not complete")


def _ensure_codex_login(output_fn: Callable[[str], None]) -> None:
    with Codex() as codex:
        if codex.account().account is not None:
            return
        login = codex.login_chatgpt()
        output_fn("Open this URL to sign into ChatGPT/Codex:")
        output_fn(login.auth_url)
        webbrowser.open(login.auth_url)
        login.wait()


def _validate_ai_setup(setup: AISetup, root: Path) -> None:
    settings = Settings(
        discord_token="setup-validation",
        config_path=root / "setup-validation.json",
        ai_api_key=setup.api_key,
        ai_model=setup.model,
        ai_endpoint=setup.endpoint,
        ai_provider=setup.provider,
    )
    asyncio.run(
        triage_discussion(
            settings,
            "Setup test",
            "A user reports that the save button does not respond.",
        )
    )


def configure_ai_provider(
    root: Path,
    input_fn: Callable[[str], str],
    secret_fn: Callable[[str], str],
    output_fn: Callable[[str], None],
) -> AISetup:
    while True:
        output_fn("Choose an AI provider: [1] Claude  [2] Codex/ChatGPT  [3] Local/Custom")
        choice = input_fn("AI provider: ").strip().casefold()
        try:
            if choice in {"1", "claude"}:
                _ensure_claude_login(output_fn)
                setup = AISetup("claude")
            elif choice in {"2", "codex", "chatgpt"}:
                _ensure_codex_login(output_fn)
                setup = AISetup("codex")
            elif choice in {"3", "local", "custom", "compatible"}:
                endpoint = input_fn(
                    "OpenAI-compatible base URL (for example http://localhost:11434/v1): "
                ).strip()
                model = input_fn("Model name: ").strip()
                if not endpoint or not model:
                    raise ValueError("Local/custom provider requires a URL and model name")
                setup = AISetup(
                    "compatible",
                    model=model,
                    endpoint=endpoint,
                    api_key=secret_fn("API key (optional): ").strip(),
                )
            else:
                output_fn("Choose 1, 2, or 3.")
                continue
            output_fn("Testing AI triage...")
            _validate_ai_setup(setup, root)
            output_fn("AI triage test passed.")
            return setup
        except (OSError, RuntimeError, ValueError) as error:
            output_fn(f"AI setup failed: {error}")


def run_setup(
    root: Path,
    *,
    input_fn: Callable[[str], str] = input,
    secret_fn: Callable[[str], str] = getpass.getpass,
    output_fn: Callable[[str], None] = print,
    token_validator: Callable[[str], BotIdentity] = validate_discord_token,
    ai_configurator: Callable[..., AISetup] = configure_ai_provider,
) -> bool:
    root = root.resolve()
    env_path = root / ".env"
    if env_path.exists():
        replace = input_fn("Existing setup found. Replace it? [y/N]: ").strip().casefold()
        if replace not in {"y", "yes"}:
            output_fn("Setup cancelled; existing files were unchanged.")
            return False

    output_fn("DisForge setup")
    output_fn("Storage and credentials stay inside this portable installation.")

    while True:
        try:
            storage = validate_storage_folder(
                input_fn("Storage folder inside this application: "), root
            )
            break
        except (OSError, ValueError) as error:
            output_fn(f"Storage error: {error}")

    while True:
        token = secret_fn("Discord bot token: ").strip()
        if not token:
            output_fn("Discord bot token cannot be empty.")
            continue
        try:
            identity = token_validator(token)
            break
        except (OSError, ValueError, discord.HTTPException) as error:
            output_fn(f"Discord connection failed: {error}")

    while True:
        guild_text = input_fn("Development server ID (optional): ").strip()
        if not guild_text:
            guild_id = None
            break
        if guild_text.isdecimal() and int(guild_text) > 0:
            guild_id = int(guild_text)
            break
        output_fn("Server ID must contain digits only.")

    ai_setup = ai_configurator(root, input_fn, secret_fn, output_fn)

    output_fn("")
    output_fn("Setup summary")
    output_fn(f"Discord bot: {identity.username}")
    output_fn(f"Storage: {storage}")
    output_fn(f"Development server: {guild_id or 'not selected'}")
    output_fn(f"AI provider: {ai_setup.provider}")
    confirm = input_fn("Write this configuration? [y/N]: ").strip().casefold()
    if confirm not in {"y", "yes"}:
        output_fn("Setup cancelled; no configuration files were written.")
        return False

    storage.mkdir(parents=True, exist_ok=True)
    config_path = storage / "bot-config.json"
    Storage(config_path)
    relative_config = config_path.relative_to(root).as_posix()
    env_text = "\n".join(
        (
            f"DISCORD_TOKEN={token}",
            f"DISCORD_TEST_GUILD_ID={guild_id or ''}",
            f"DISFORGE_CONFIG_FILE={relative_config}",
            "",
            f"AI_PROVIDER={ai_setup.provider}",
            f"AI_API_KEY={ai_setup.api_key}",
            f"AI_MODEL={ai_setup.model}",
            f"AI_ENDPOINT={ai_setup.endpoint}",
            "",
        )
    )
    atomic_write(env_path, env_text)

    output_fn(f"Connected to Discord as {identity.username}.")
    output_fn(f"Project storage: {storage}")
    output_fn("Invite the bot with this URL:")
    output_fn(invite_url(identity.application_id, guild_id))
    output_fn(
        "Permissions: View Channels, Send Messages, Send Messages in Threads, "
        "Read Message History, and Manage Threads."
    )
    output_fn("Setup complete. Run the application again to start the bot.")
    return True
