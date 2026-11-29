"""Lumadesk entry point: `python main.py`."""

from __future__ import annotations

import argparse
import sys

from lumadesk import __version__
from lumadesk.auth import ensure_first_admin
from lumadesk.db import open_db

DESCRIPTION = (
    "Lumadesk - lightweight open-source remote support. "
    "Starts a public viewer listener and a local-only admin listener."
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lumadesk", description=DESCRIPTION)
    parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="public listener port (default: 8765; 0 = pick the next free port)",
    )
    parser.add_argument(
        "--host",
        default="0.0.0.0",
        help="public listener bind address (default: 0.0.0.0)",
    )
    parser.add_argument(
        "--tunnel",
        choices=("none", "ngrok", "cloudflared"),
        default="none",
        help="public tunnel provider to use (default: none)",
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        help="state directory (default: ~/.lumadesk)",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"lumadesk {__version__}",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    db = open_db(args.data_dir)
    try:
        ensure_first_admin(db)
        # Server wiring (banner, two listeners, capture) is added in later tasks.
        print(f"lumadesk {__version__}: port={args.port} host={args.host} tunnel={args.tunnel}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
