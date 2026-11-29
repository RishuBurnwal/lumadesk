"""Lumadesk entry point: run `python main.py` and pick a numbered option.

No command-line flags: every setting is chosen from the menu. If the script is started
with an interpreter that lacks the runtime dependencies (for example the system Python
instead of the project venv), it re-executes itself with the project venv automatically.
"""

from __future__ import annotations

import asyncio
import importlib.util

# Re-executes this script under the project venv.
import subprocess  # nosec B404
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path

REQUIRED_MODULES = ("uvicorn", "starlette", "mss", "pynput", "jwt", "psutil", "argon2", "PIL")


def _missing_modules() -> list[str]:
    return [name for name in REQUIRED_MODULES if importlib.util.find_spec(name) is None]


def _project_venv_python() -> Path | None:
    root = Path(__file__).resolve().parent
    for relative in (Path(".venv/Scripts/python.exe"), Path(".venv/bin/python")):
        candidate = root / relative
        if candidate.exists():
            return candidate
    return None


def _ensure_runtime() -> None:
    """Re-run under the project venv when the current interpreter cannot import deps."""
    missing = _missing_modules()
    if not missing:
        return
    venv = _project_venv_python()
    if venv is not None and Path(sys.executable).resolve() != venv.resolve():
        try:
            # Fixed interpreter + this script, no shell.
            completed = subprocess.run(  # nosec B603
                [str(venv), str(Path(__file__).resolve()), *sys.argv[1:]], check=False
            )
        except OSError as exc:  # pragma: no cover - platform dependent
            print(f"[lumadesk] could not switch to the project venv: {exc}", file=sys.stderr)
        except KeyboardInterrupt:  # pragma: no cover - console control event
            raise SystemExit(130) from None
        else:
            raise SystemExit(completed.returncode)
    print("[lumadesk] cannot start: missing Python modules: " + ", ".join(missing),
          file=sys.stderr)
    print(f"[lumadesk] current interpreter: {sys.executable}", file=sys.stderr)
    print("[lumadesk] fix: .venv\\Scripts\\python.exe -m pip install -r requirements.txt",
          file=sys.stderr)
    raise SystemExit(1)


_ensure_runtime()

import uvicorn  # noqa: E402
from lumadesk import __version__, banner, capture, input_ctl, netinfo, server, tunnels  # noqa: E402
from lumadesk.auth import LoginThrottle, ensure_first_admin  # noqa: E402
from lumadesk.config import default_data_dir  # noqa: E402
from lumadesk.db import open_db  # noqa: E402
from lumadesk.logging_setup import get_logger, setup_logging  # noqa: E402
from lumadesk.sessions import SessionManager, load_or_create_secret  # noqa: E402


@dataclass
class RunConfig:
    port: int = 8765
    # The public listener must be reachable on the LAN.
    host: str = "0.0.0.0"  # nosec B104
    tunnel: str = "none"
    data_dir: str | None = None

    @property
    def resolved_data_dir(self) -> Path:
        return Path(self.data_dir) if self.data_dir else default_data_dir()


def parse_port(text: str) -> int:
    try:
        port = int(text.strip())
    except ValueError as exc:
        raise ValueError("enter a whole number") from exc
    if not 0 <= port <= 65535:
        raise ValueError("port must be 0..65535 (0 picks the next free port)")
    return port


def parse_host(text: str) -> str:
    host = text.strip()
    if not host or any(ch.isspace() for ch in host):
        raise ValueError("enter an address such as 0.0.0.0 or 127.0.0.1")
    return host


def parse_data_dir(text: str) -> str | None:
    value = text.strip().strip('"')
    return value or None


def render_menu(config: RunConfig) -> str:
    lines = [
        f"Lumadesk {__version__} - lightweight remote support",
        "",
        "  1) Start remote support server",
        f"  2) Set public port      ({config.port})",
        f"  3) Set bind address     ({config.host})",
        f"  4) Set tunnel           ({config.tunnel})",
        f"  5) Set data directory   ({config.resolved_data_dir})",
        "  6) Show version and paths",
        "  0) Exit",
    ]
    return "\n".join(lines)


def _ask(prompt: str) -> str:
    return input(prompt)


def _ask_validated(prompt: str, parser, current):
    while True:
        try:
            value = parser(_ask(prompt))
        except ValueError as exc:
            print(f"  ! {exc}")
            continue
        if value is None and current is not None:
            return current
        return value


async def _wait_started(servers: list[uvicorn.Server], timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if all(s.started for s in servers):
            return True
        await asyncio.sleep(0.05)
    return False


async def run(config: RunConfig) -> int:
    db = open_db(config.resolved_data_dir)
    tunnel = None
    pub = adm = None
    engine: capture.CaptureEngine | None = None
    try:
        ensure_first_admin(db)
        setup_logging(config.resolved_data_dir)
        get_logger().info("lumadesk starting (data dir %s)", config.resolved_data_dir)
        platform = capture.detect_platform()
        for line in capture.platform_notice(platform):
            print(line, flush=True)
        if platform.capture:
            engine = capture.CaptureEngine(db.settings)
            engine.start()
        else:
            get_logger().warning("capture disabled: %s", platform.message)
        sessions = SessionManager(db, load_or_create_secret(config.resolved_data_dir))
        public_port = config.port or server.find_free_port(8765, host=config.host)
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
            uvicorn.Config(pub_app, host=config.host, port=public_port, log_level="warning",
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

        if config.tunnel != "none":
            tunnel = tunnels.detect(public_port, config.tunnel)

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
                tunnel_hint="choose option 4 in the menu",
                health_ok=health_lan,
                local_ok=health_local,
            ),
            flush=True,
        )
        print("\n  Press Ctrl+C to stop and return to the menu.", flush=True)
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


def menu() -> int:
    config = RunConfig()
    print(f"Lumadesk {__version__}")
    while True:
        print()
        print(render_menu(config))
        try:
            choice = _ask("option> ").strip()
        except EOFError:
            print()
            return 0
        except KeyboardInterrupt:
            print("\nbye")
            return 0

        if choice == "0":
            print("bye")
            return 0
        if choice == "1":
            print()
            try:
                asyncio.run(run(config))
            except KeyboardInterrupt:
                print("\n[lumadesk] stopped")
            except SystemExit as exc:
                print(f"[lumadesk] {exc}", file=sys.stderr)
            except Exception as exc:  # noqa: BLE001 - keep the menu alive on errors
                print(f"[lumadesk] failed to start: {exc}", file=sys.stderr)
                get_logger().exception("startup failed")
            continue
        if choice == "2":
            config = replace(config, port=_ask_validated("public port> ", parse_port,
                                                         config.port))
        elif choice == "3":
            config = replace(config, host=_ask_validated("bind address> ", parse_host,
                                                         config.host))
        elif choice == "4":
            print("  1) none   2) ngrok   3) cloudflared")
            table = {"1": "none", "2": "ngrok", "3": "cloudflared"}
            answer = _ask("tunnel> ").strip()
            if answer in table:
                config = replace(config, tunnel=table[answer])
            else:
                print("  ! choose 1, 2 or 3")
        elif choice == "5":
            answer = _ask(f"data directory [{config.resolved_data_dir}]> ")
            config = replace(config, data_dir=parse_data_dir(answer))
        elif choice == "6":
            print(f"  version      : {__version__}")
            print(f"  data dir     : {config.resolved_data_dir}")
            print(f"  database     : {config.resolved_data_dir / 'config.db'}")
            print(f"  python       : {sys.executable}")
            print(f"  project venv : {_project_venv_python() or 'not found'}")
        else:
            print("  ! enter a number from the menu")


def main() -> int:
    return menu()


if __name__ == "__main__":
    sys.exit(main())
