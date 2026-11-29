# Lumadesk

Lumadesk is a small, self-hosted remote-support tool. Start it on the machine that needs help,
open the link on any other device on your network (or through a tunnel), and after the host
approves, you see the screen, control the mouse and keyboard, talk over audio, chat, open a
terminal, share the clipboard and send files. One Python process, one browser tab, no accounts on
anybody else's server.

![The host console](memory/evidence/host-console.png)

## What it does

| Feature | Notes |
| --- | --- |
| Live screen view | JPEG frames over WebSocket, cursor overlay, fps/quality readout |
| Mouse + keyboard control | Server-side input validation, view-only mode, coordinate mapping |
| Consent | A new session waits until the host approves it; revoke at any time |
| Chat | Text both ways, stored only in the page |
| Audio | Full-duplex WebRTC audio, one peer connection per viewer |
| Terminal | Whitelisted shells (PowerShell/CMD/bash/sh) on the host, gated per user |
| Clipboard | Text relay with optional auto-sync (needs https or localhost) |
| Files | Upload/download up to 50 MB with SHA256 integrity, per direction |
| Admin console | Settings, users, sessions, audit log + CSV export, runtime stats |
| Security | Argon2id, JWT sessions, idle + absolute expiry, CSRF/Host/Origin checks, rate limits |

## Quick start

```bash
git clone <your-repo-url> lumadesk
cd lumadesk
python -m venv .venv
# Windows:
.venv\Scripts\python.exe -m pip install -r requirements.txt
# macOS / Linux:
.venv/bin/python -m pip install -r requirements.txt

python main.py
```

`main.py` prints a numbered menu. Choose `1` to start. If you started it with a Python that lacks
the dependencies, it re-executes itself with the project venv automatically.

The first run asks for an admin username and password (hidden input). Passwords are 12–128
characters and must differ from the username. If there is no console, set
`LUMADESK_ADMIN_USER` and `LUMADESK_ADMIN_PASSWORD` for one-time creation.

### The three URLs

After a successful start the banner shows three different addresses:

```
Local    : http://localhost:8765
Network  : http://192.168.1.20:8765   (primary)
Tunnel   : not available (choose option 4 in the menu)

Admin (local only): http://127.0.0.1:8766
```

- **Local** and **Network** are the same viewer app on the public listener. Share the Network URL.
- **Admin** is a *separate* listener bound to `127.0.0.1`. It is never reachable from the LAN, so
  approve sessions and change settings from the host machine.
- If the network line is missing, the machine has no LAN interface or the firewall blocked it.

### Tunnels

To reach a machine that is not on your LAN, install [ngrok](https://ngrok.com/) or
[cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/)
and pick option `4` in the menu before starting. Lumadesk detects the tunnel URL; ngrok is also
started automatically when installed.

> A tunnel exposes the listener to the internet. Prefer HTTPS tunnel URLs: the session cookie is
> marked `Secure` automatically when the request arrives over HTTPS, and the host console stays
> loopback-only either way.

## Platform support (honest limits)

| Platform | Screen view | Input control | Terminal | Audio |
| --- | --- | --- | --- | --- |
| Windows 10/11 | Yes (mss, DPI aware) | Yes (pynput) | ConPTY (`powershell`, `cmd`) | Yes |
| macOS | Yes, after granting *Screen Recording* | Yes, after granting *Accessibility* | pty (`bash`, `sh`) | Yes |
| Linux X11 | Yes | Yes | pty (`bash`, `sh`) | Yes |
| Linux Wayland | **No** — capture is blocked by the compositor; the app still starts and prints why | Limited | pty | Yes |
| Headless Linux | **No** capture | No | pty | Yes |

- Capture is single-monitor; pick the monitor with the `monitor_index` setting.
- The terminal is one pane (no tabs). Full-screen TUI apps depend on xterm.js emulation.
- Audio needs microphone permission in the browser on both sides.

## Settings

All settings live in the admin console and are validated server-side (`lumadesk/config.py` is the
single source of truth for defaults and bounds).

| Setting | Default | Range | Meaning |
| --- | --- | --- | --- |
| `session_timeout_min` | 15 | 1–1440 | idle minutes before logout |
| `session_max_hours` | 12 | 1–168 | absolute session lifetime |
| `max_viewers` | 1 | 1–8 | simultaneous viewers |
| `fps` | 12 | 1–30 | capture frame rate |
| `jpeg_quality` | 60 | 10–95 | JPEG quality (auto-reduced under load) |
| `max_width` | 1600 | 320–3840 | downscale width |
| `monitor_index` | 0 | 0–8 | which display to capture |
| `view_only` | off | on/off | disable remote input |
| `require_approval` | on | on/off | new sessions wait for the host |
| `unattended` | off | on/off | skip the approval wait (still requires login) |
| `shell_enabled` | **off** | on/off | allow the terminal tab at all |
| `log_retention_days` | 7 | 1–365 | audit log retention |

Terminal access also needs the per-user `can_shell` permission; the default admin does **not** get
it unless you tick "can use terminal" when creating the user.

## Security model

- Passwords are hashed with Argon2id (OWASP baseline). No plaintext password is ever stored or
  logged; the attack pass in `memory/evidence/attack-pass.txt` verifies this.
- Sessions are JWT (HS256) in an HttpOnly, SameSite=Lax cookie, plus a server-side row so a token
  can be revoked. Both an idle timeout and an absolute lifetime apply; "Still there?" warns before
  an idle logout.
- Unknown usernames are checked against a dummy hash so login timing does not reveal accounts;
  failed logins get progressive delays and a global per-minute cap.
- The admin listener accepts only loopback Host headers, and every mutating request needs
  `X-RL-Admin: 1` plus a matching Origin.
- Responses carry a strict CSP (scripts only from self), `X-Frame-Options: DENY`, nosniff, COOP,
  Permissions-Policy, and HSTS on HTTPS.
- WebSockets require a valid session, the right Origin, a per-IP connection cap and a message rate
  limit.
- File uploads are capped at 50 MB and stored one directory per transfer; downloads are restricted
  by direction, so a viewer cannot read another viewer's upload.
- Terminal shells are a fixed whitelist; the client sends a shell *name*, never a command line.
  Closing the socket kills the whole process tree.

See [SECURITY.md](SECURITY.md) for reporting and the full findings list.

## Development

```bash
pip install -r requirements-dev.txt
ruff check .
bandit -r lumadesk main.py
pytest tests -q
```

CI runs ruff + bandit + pytest on Ubuntu, Windows and macOS for Python 3.11 and 3.12 (with xvfb on
Linux), plus a `pip-audit` job. See `.github/workflows/ci.yml`.

## FAQ

**Is the screenshot sent to a cloud service?** No. Frames go from the host process to the viewer's
browser. Only a tunnel (if you enable one) carries traffic off the machine.

**Can two people watch at once?** Yes, up to `max_viewers` (1–8). Each viewer gets its own audio
peer connection; the host hears one at a time.

**Why is clipboard not working?** `navigator.clipboard` requires a secure context: `localhost` or
HTTPS. On a plain-HTTP LAN address the buttons disable themselves; files still work.

**Where is my data?** `~/.lumadesk` by default (override with menu option 5): `config.db`,
`secret.key`, `logs/`, `transfers/`.

**How do I stop everything?** `Ctrl+C` closes the listeners and kills the shell process trees.

## Roadmap

Done for v0.1: approval flow, audio, terminal, clipboard, files, audit log, attack pass, CI.
Next: multi-monitor picker, mobile-friendly viewer, bundled TURN server, tray app/installer,
per-session file retention controls.

## Authorized use only

Lumadesk is for helping people who asked for help. Only connect to machines you own or have
explicit permission to access. You are responsible for the laws where you and the host live.

## License

MIT. Vendored third-party assets and their checksums are listed in [VENDOR.md](VENDOR.md).