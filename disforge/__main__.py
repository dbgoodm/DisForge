from __future__ import annotations

import logging
import sys
from pathlib import Path

from .config import Settings
from .discord_bot import ProjectManagerBot
from .setup_wizard import requires_setup, run_setup


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    args = sys.argv[1:] if argv is None else argv
    if args not in ([], ["setup"]):
        raise SystemExit("Usage: python -m disforge [setup]")

    root = Path.cwd().resolve()
    if args == ["setup"] or requires_setup(root):
        run_setup(root)
        return

    settings = Settings.from_env(root)
    ProjectManagerBot(settings).run(settings.discord_token, log_handler=None)


if __name__ == "__main__":
    main()
