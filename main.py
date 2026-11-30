"""Lumadesk entry point: run `python main.py` and pick a numbered option.

No command-line flags: every setting is chosen from the menu. If the script is started
with an interpreter that lacks the runtime dependencies (for example the system Python
instead of the project venv), it re-executes itself with the project venv automatically.
On a brand-new checkout with no venv it offers the complete setup first, so this file is
the only thing you need to run.
"""

from __future__ import annotations

import asyncio
import getpass
import importlib.util

# Re-executes this script under the project venv.
import subprocess  # nosec B404
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path

REQUIRED_MODULES = ("uvicorn", "starlette", "mss", "pynput", "jwt", "psutil", "argon2", "PIL")
DEFAULT_REPO = "https://github.com/RishuBurnwal/lumadesk"


def _missing_modules() -> list[str]:
    return [name for name in REQUIRED_MODULES if importlib.util.find_spec(name) is None]


def _project_venv_python() -> Path | None:
    root = Path(__file__).resolve().parent
    for relative in (Path(".venv/Scripts/python.exe"), Path(".venv/bin/python")):
        candidate = root / relative
        if candidate.exists():
            return candidate
    return None


def _reexec_in_venv(venv: Path) -> int:
    # Fixed interpreter + this script, no shell.
    completed = subprocess.run(  # nosec B603
        [str(venv), str(Path(__file__).resolve()), *sys.argv[1:]], check=False
    )
    return completed.returncode


def _ensure_runtime() -> None:
    """Re-run under the project venv when the current interpreter cannot import deps."""
    missing = _missing_modules()
    if not missing:
        return
    venv = _project_venv_python()
    if venv is not None and Path(sys.executable).resolve() != venv.resolve():
        try:
            raise SystemExit(_reexec_in_venv(venv))
        except KeyboardInterrupt:  # pragma: no cover - console control event
            raise SystemExit(130) from None
    print("[lumadesk] cannot start: missing Python modules: " + ", ".join(missing),
          file=sys.stderr)
    print(f"[lumadesk] current interpreter: {sys.executable}", file=sys.stderr)
    print("[lumadesk] fix: .venv\\Scripts\\python.exe -m pip install -r requirements.txt",
          file=sys.stderr)
    raise SystemExit(1)


def _ask(prompt: str) -> str:
    return input(prompt)


def _ask_secret(prompt: str) -> str:
    """Hidden input on a real console; plain input when stdin is redirected (tests, pipes)."""
    if not sys.stdin.isatty():
        return _ask(prompt)
    try:
        return getpass.getpass(prompt)
    except Exception:  # noqa: BLE001 - no console keyboard available
        return _ask(prompt)


def _bootstrap() -> int:
    """Fresh checkout: run the complete setup with the standard library only, then relaunch."""
    from lumadesk import __version__

    print(f"Lumadesk {__version__} - first run")
    print(f"  python modules missing: {', '.join(_missing_modules())}")
    print("  There is no project venv yet.")
    print()
    print("  1) Complete setup (create .venv, install dependencies, choose a tunnel)")
    print("  0) Exit")
    try:
        choice = _ask("option> ").strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return 0
    if choice != "1":
        return 0
    return _complete_setup_and_relaunch()


def _complete_setup_and_relaunch() -> int:
    from lumadesk import setup
    from lumadesk.config import default_data_dir

    complete_setup(default_data_dir())
    venv = setup.venv_python(setup.project_root())
    if venv is None:
        return 1
    print()
    print("  Setup finished. Relaunching Lumadesk with the project venv...")
    sys.stdout.flush()
    try:
        return _reexec_in_venv(venv)
    except KeyboardInterrupt:  # pragma: no cover - console control event
        return 130


_BOOTSTRAP = bool(_missing_modules()) and _project_venv_python() is None

if not _BOOTSTRAP:
    _ensure_runtime()
    import uvicorn  # noqa: E402
    from lumadesk import (  # noqa: E402
        __version__,
        banner,
        capture,
        input_ctl,
        netinfo,
        server,
        setup,
        tunnel_settings,
        tunnels,
        updater,
    )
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


def render_menu(config: RunConfig) -> str:
    active = tunnel_settings.active_provider(config.resolved_data_dir) or "none"
    lines = [
        f"Lumadesk {__version__} - lightweight remote support",
        "",
        "  1) Start remote support server",
        "  2) Complete setup (install everything)",
        "  3) Fetch and update from the repo",
        f"  4) Tunnel settings        ({active})",
        "  5) Network and data settings",
        "  6) Show version and paths",
        "  0) Exit",
    ]
    return "\n".join(lines)


def render_network_menu(config: RunConfig) -> str:
    lines = [
        "Network and data settings",
        "",
        f"  1) Set public port      ({config.port})",
        f"  2) Set bind address     ({config.host})",
        f"  3) Set data directory   ({config.resolved_data_dir})",
        "  0) Back",
    ]
    return "\n".join(lines)


def render_tunnel_menu(data_dir: Path) -> str:
    lines = ["Tunnel settings", ""]
    for index, name in enumerate(tunnel_settings.PROVIDERS, start=1):
        ok, detail = tunnel_settings.verify(data_dir, name)
        mark = "ready" if ok else "not ready"
        lines.append(f"  {index}) {name:<11} {mark} - {detail}")
    lines += [
        "  3) Select default tunnel (auto/ngrok/cloudflared/none)",
        "  4) Verify every tunnel",
        "  0) Back",
    ]
    return "\n".join(lines)


def render_provider_menu(data_dir: Path, provider: str) -> str:
    entry = tunnel_settings.load(data_dir)["providers"][provider]
    ok, detail = tunnel_settings.verify(data_dir, provider)
    lines = [
        f"{provider} settings",
        "",
        f"  installed : {'yes' if tunnel_settings.installed(provider, data_dir) else 'no'}",
        f"  token     : {tunnel_settings.mask(entry['token'])}",
        f"  enabled   : {'on' if entry['enabled'] else 'off'}",
        f"  status    : {'ready' if ok else 'not ready'} - {detail}",
        "",
        "  1) Set or update token",
        "  2) Install now",
        "  3) Turn on/off",
        "  4) Verify",
        "  0) Back",
    ]
    return "\n".join(lines)


def complete_setup(data_dir: Path) -> bool:
    """Install dependencies, pick a tunnel, install it and save its token."""
    from lumadesk import setup  # bootstrap mode has no module-level import

    root = setup.project_root()
    print()
    print("== Complete setup ==")
    ok, detail = setup.ensure_venv(root)
    print(f"  [{'ok' if ok else '!!'}] venv: {detail}")
    if ok:
        ok, detail = setup.install_requirements(root)
        print(f"  [{'ok' if ok else '!!'}] packages: {detail}")

    print()
    print("  Tunnel to install/use:")
    print("    1) skip (local network only)")
    print("    2) ngrok")
    print("    3) cloudflared")
    choice = _ask("  tunnel> ").strip()
    provider = {"2": "ngrok", "3": "cloudflared"}.get(choice, "")
    if provider:
        if not tunnel_settings.installed(provider, data_dir):
            answer = _ask(f"  install {provider} now? [y/N]> ").strip().lower()
            if answer == "y":
                ok, detail = setup.install_tunnel(provider, data_dir)
                print(f"  [{'ok' if ok else '!!'}] {detail}")
        if provider == "ngrok":
            token = _ask_secret("  ngrok authtoken (empty keeps the current one)> ").strip()
            if token:
                tunnel_settings.set_token(data_dir, provider, token)
                saved, detail = setup.configure_ngrok_token(
                    tunnel_settings.token(data_dir, provider), data_dir
                )
                print(f"  [{'ok' if saved else '!!'}] {detail}")
        elif provider == "cloudflared":
            token = _ask_secret("  cloudflared token (optional, empty keeps current)> ").strip()
            if token:
                tunnel_settings.set_token(data_dir, provider, token)
                print("  [ok] cloudflared token saved")
        tunnel_settings.set_active(data_dir, provider)

    print()
    print("== Verify ==")
    all_ok = True
    for item, ready, detail in setup.verify_setup(data_dir):
        all_ok = all_ok and ready
        print(f"  [{'ok' if ready else '!!'}] {item}: {detail}")
    return all_ok


def tunnel_settings_menu(config: RunConfig) -> None:
    data_dir = config.resolved_data_dir
    while True:
        print()
        print(render_tunnel_menu(data_dir))
        try:
            choice = _ask("option> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if choice == "0":
            return
        if choice in ("1", "2"):
            provider = tunnel_settings.PROVIDERS[int(choice) - 1]
            tunnel_provider_menu(data_dir, provider)
        elif choice == "3":
            print("  1) auto   2) ngrok   3) cloudflared   4) none")
            pick = _ask("default tunnel> ").strip()
            table = {"1": "", "2": "ngrok", "3": "cloudflared", "4": ""}
            if pick in table:
                if pick == "4":
                    tunnel_settings.set_active(data_dir, "")
                    print("  default tunnel cleared")
                else:
                    chosen = table[pick]
                    if chosen:
                        tunnel_settings.set_active(data_dir, chosen)
                        print(f"  default tunnel: {chosen}")
                    else:
                        print("  auto: the only installed tunnel is used, otherwise ask")
            else:
                print("  ! choose 1, 2, 3 or 4")
        elif choice == "4":
            for item, ok, detail in setup.verify_setup(data_dir):
                print(f"  [{'ok' if ok else '!!'}] {item}: {detail}")
        else:
            print("  ! enter a number from the menu")


def tunnel_provider_menu(data_dir: Path, provider: str) -> None:
    while True:
        print()
        print(render_provider_menu(data_dir, provider))
        try:
            choice = _ask("option> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if choice == "0":
            return
        if choice == "1":
            token = _ask_secret(f"  {provider} token (empty keeps current)> ").strip()
            if not token:
                print("  nothing changed")
                continue
            tunnel_settings.set_token(data_dir, provider, token)
            print("  token saved")
            if provider == "ngrok":
                ok, detail = setup.configure_ngrok_token(
                    tunnel_settings.token(data_dir, provider), data_dir
                )
                print(f"  [{'ok' if ok else '!!'}] {detail}")
        elif choice == "2":
            ok, detail = setup.install_tunnel(provider, data_dir)
            print(f"  [{'ok' if ok else '!!'}] {detail}")
        elif choice == "3":
            entry = tunnel_settings.load(data_dir)["providers"][provider]
            tunnel_settings.set_enabled(data_dir, provider, not entry["enabled"])
            print(f"  {provider} is now {'on' if not entry['enabled'] else 'off'}")
        elif choice == "4":
            ok, detail = tunnel_settings.verify(data_dir, provider)
            print(f"  [{'ok' if ok else '!!'}] {detail}")
        else:
            print("  ! enter a number from the menu")


def resolve_start_tunnel(data_dir: Path) -> str:
    """Pick the tunnel for this start: explicit, the only installed one, or ask."""
    candidates = tunnel_settings.enabled_installed(data_dir)
    active = tunnel_settings.active_provider(data_dir)
    if active:
        tunnel_settings.set_active(data_dir, active)
        return _verified_tunnel(data_dir, active)
    if not candidates:
        print("  tunnel: none installed; starting on the LAN only")
        return "none"
    if len(candidates) == 1:
        chosen = candidates[0]
        tunnel_settings.set_active(data_dir, chosen)
        print(f"  tunnel: using the only installed tunnel ({chosen})")
        return _verified_tunnel(data_dir, chosen)
    print(f"  multiple tunnels installed: {', '.join(candidates)}")
    for index, name in enumerate(candidates, start=1):
        print(f"    {index}) {name}")
    print(f"    {len(candidates) + 1}) none (LAN only)")
    pick = _ask("  tunnel> ").strip()
    try:
        index = int(pick)
    except ValueError:
        index = 0
    if 1 <= index <= len(candidates):
        chosen = candidates[index - 1]
        tunnel_settings.set_active(data_dir, chosen)
        return _verified_tunnel(data_dir, chosen)
    return "none"


def _verified_tunnel(data_dir: Path, provider: str) -> str:
    """Use the tunnel only if its binary/token checks pass; otherwise start on the LAN."""
    ok, detail = tunnel_settings.verify(data_dir, provider)
    print(f"  tunnel: {detail}")
    if not ok:
        print("  tunnel: starting without a public URL (fix it in menu option 4)")
        return "none"
    return provider


def update_menu(config: RunConfig) -> None:
    print()
    url = _ask(f"  repo URL [{DEFAULT_REPO}]> ").strip() or DEFAULT_REPO

    def confirm(result) -> bool:
        print("  Live GitHub vs local:")
        for line in result.lines():
            print(line)
        return _ask("  apply these changes? [y/N]> ").strip().lower() == "y"

    ok, detail = updater.check_and_update(setup.project_root(), url, confirm=confirm)
    print(f"  [{'ok' if ok else '!!'}] {detail}")
    if ok and "updated" in detail:
        print("  restart Lumadesk to run the new code")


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
            tunnel = tunnels.detect(public_port, config.tunnel, config.resolved_data_dir)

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
                tunnel_hint="open menu option 4 (tunnel settings)",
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


def network_menu(config: RunConfig) -> RunConfig:
    while True:
        print()
        print(render_network_menu(config))
        try:
            choice = _ask("option> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return config
        if choice == "0":
            return config
        if choice == "1":
            config = replace(config, port=_ask_validated("public port> ", parse_port,
                                                         config.port))
        elif choice == "2":
            config = replace(config, host=_ask_validated("bind address> ", parse_host,
                                                         config.host))
        elif choice == "3":
            answer = _ask(f"data directory [{config.resolved_data_dir}]> ")
            config = replace(config, data_dir=parse_data_dir(answer))
        else:
            print("  ! enter a number from the menu")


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
            config = replace(config, tunnel=resolve_start_tunnel(config.resolved_data_dir))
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
            complete_setup(config.resolved_data_dir)
        elif choice == "3":
            update_menu(config)
        elif choice == "4":
            tunnel_settings_menu(config)
        elif choice == "5":
            config = network_menu(config)
        elif choice == "6":
            print(f"  version      : {__version__}")
            print(f"  data dir     : {config.resolved_data_dir}")
            print(f"  database     : {config.resolved_data_dir / 'config.db'}")
            print(f"  python       : {sys.executable}")
            print(f"  project venv : {_project_venv_python() or 'not found'}")
        else:
            print("  ! enter a number from the menu")


def main() -> int:
    if _BOOTSTRAP:
        return _bootstrap()
    return menu()


if __name__ == "__main__":
    sys.exit(main())