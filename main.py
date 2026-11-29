"""Lumadesk entry point: `python main.py`."""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path

import uvicorn
from lumadesk import __version__, banner, capture, input_ctl, netinfo, server, tunnels
from lumadesk.auth import LoginThrottle, ensure_first_admin
from lumadesk.config import default_data_dir
from lumadesk.db import open_db
from lumadesk.logging_setup import get_logger, setup_logging
from lumadesk.sessions import SessionManager, load_or_create_secret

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


async def _wait_started(servers: list[uvicorn.Server], timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if all(s.started for s in servers):
            return True
        await asyncio.sleep(0.05)
    return False


async def run(args: argparse.Namespace) -> int:
    db = open_db(args.data_dir)
    tunnel = None
    pub = adm = None
    engine: capture.CaptureEngine | None = None
    try:
        ensure_first_admin(db)
        setup_logging(Path(args.data_dir) if args.data_dir else default_data_dir())
        get_logger().info("lumadesk starting (data dir %s)", db.path.parent)
        platform = capture.detect_platform()
        for line in capture.platform_notice(platform):
            print(line, flush=True)
        if platform.capture:
            engine = capture.CaptureEngine(db.settings)
            engine.start()
        else:
            get_logger().warning("capture disabled: %s", platform.message)
        sessions = SessionManager(db, load_or_create_secret(db.path.parent))
        public_port = args.port or server.find_free_port(8765, host=args.host)
        admin_port = server.find_free_port(public_port + 1)
        ctx = server.AppContext(
            db=db,
            sessions=sessions,
            throttle=LoginThrottle(),
            public_port=public_port,
            admin_port=admin_port,
            hub=server.SessionHub(),
            engine=engine,
            input_ctl=input_ctl.InputController() if platform.capture else None,
        )
        pub_app = server.create_public_app(ctx)
        adm_app = server.create_admin_app(ctx)
        pub = server.QuietServer(
            uvicorn.Config(pub_app, host=args.host, port=public_port, log_level="warning",
                           access_log=False)
        )
        adm = server.QuietServer(
            uvicorn.Config(adm_app, host="127.0.0.1", port=admin_port, log_level="warning",
                           access_log=False)
        )
        tasks = [asyncio.create_task(pub.serve()), asyncio.create_task(adm.serve())]
        if not await _wait_started([pub, adm]):
            print("[lumadesk] listeners failed to start", file=sys.stderr)
            return 1

        if args.tunnel != "none":
            tunnel = tunnels.detect(public_port, args.tunnel)

        candidates = netinfo.collect()
        primary = next((c.address for c in candidates if c.primary), "127.0.0.1")
        # blocking urllib must run off the loop, otherwise uvicorn cannot answer the probe
        health_lan, health_local = await asyncio.gather(
            asyncio.to_thread(banner.check_health, primary, public_port),
            asyncio.to_thread(banner.check_health, "127.0.0.1", public_port),
        )
        print(
            banner.render(
                version=__version__,
                public_port=public_port,
                admin_port=admin_port,
                candidates=candidates,
                tunnel_url=tunnel.url if tunnel else None,
                tunnel_hint="start with --tunnel ngrok or --tunnel cloudflared",
                health_ok=health_lan,
                local_ok=health_local,
            ),
            flush=True,
        )
        print("\n  Press Ctrl+C to stop.", flush=True)
        get_logger().info("listening public=%s admin=%s", public_port, admin_port)
        await asyncio.gather(*tasks)
        return 0
    finally:
        get_logger().info("lumadesk stopped")
        if engine is not None:
            engine.stop()
        if tunnel is not None:
            tunnel.stop()
        if pub is not None:
            pub.should_exit = True
        if adm is not None:
            adm.should_exit = True
        db.close()


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return asyncio.run(run(args))
    except KeyboardInterrupt:
        print("\n[lumadesk] stopped")
        return 0


if __name__ == "__main__":
    sys.exit(main())
