# Lumadesk

Lumadesk is a small, self-hosted remote-support tool. Start it on the machine that needs help,
open the link on any other device on your network (or through a tunnel), and after the host
approves, you see the screen, control the mouse and keyboard, talk over audio, chat, open a
terminal, share the clipboard and send files. One Python process, one browser tab, no accounts on
anybody else's server.

![The host console](docs/images/host-console.png)

<p>
  <img src="docs/images/viewer.png" alt="The viewer page" width="49%">
  <img src="docs/images/input.png" alt="Remote input in action" width="49%">
</p>

## What it does

| Feature | Notes |
| --- | --- |
| Live screen view | JPEG frames over WebSocket, cursor overlay, fps/quality readout |
| Mouse + keyboard control | Server-side input validation, view-only mode, coordinate mapping |
| Consent | A new session waits until the host approves it; revoke at any time |
| Chat | Text both ways; each viewer has a host-visible display name (default `client`) |
| Audio | Full-duplex WebRTC audio, one peer connection per viewer |
| Multi-viewer | Up to `max_viewers` named clients at once, each with its own peer |
| Phone / trackpad | Trackpad pad: relative drag, tap, hold-to-drag, two-finger scroll and right-click |
| Special keys | Alt+Tab, Ctrl+Shift+Esc, Win, Esc, Tab, Enter, arrows, Delete, Ctrl+C/V/Z/A, F11 |
| Terminal | Whitelisted shells with a normal / administrator launch dropdown, gated per user |
| Clipboard | Text relay with optional auto-sync (needs https or localhost) |
| Files | Upload/download up to 50 MB with SHA256 integrity, per direction |
| Admin console | Settings, users, sessions, audit log + CSV export, runtime stats |
| Setup + update | Complete setup installs everything; update compares SHA256 with GitHub |
| Security | Argon2id, JWT sessions, idle + absolute expiry, CSRF/Host/Origin checks, rate limits |

## Quick start

```bash
git clone https://github.com/RishuBurnwal/lumadesk
cd lumadesk
python main.py
```

On a fresh checkout `main.py` notices that the dependencies and the project venv are missing and
offers **Complete setup**: it creates `.venv`, installs `requirements.txt`, asks whether to install
a tunnel (skip / ngrok / cloudflared), stores the token, verifies everything, and relaunches the
menu. You can also run the complete setup later from option `2`.

The first start asks for an admin username and password (hidden input). Passwords are 12–128
characters and must differ from the username. If there is no console, set
`LUMADESK_ADMIN_USER` and `LUMADESK_ADMIN_PASSWORD` for one-time creation.

### The menu

```
1) Start remote support server
2) Complete setup (install everything)
3) Fetch and update from the repo
4) Tunnel settings        (ngrok / cloudflared / none)
5) Network and data settings
6) Show version and paths
0) Exit
```

Options `4` and `5` open sub-menus; `4 → 1`/`4 → 2` opens one tunnel's own screen (token, install,
on/off, verify). Nothing is marked "done" until its own verify step passes.

### The three URLs

After a successful start the banner shows three different addresses:

```
Local    : http://localhost:8765
Network  : http://192.168.1.20:8765   (primary)
Tunnel   : not available (menu option 4 → tunnel settings)

Admin (local only): http://127.0.0.1:8766
```

- **Local** and **Network** are the same viewer app on the public listener. Share the Network URL.
- **Admin** is a *separate* listener bound to `127.0.0.1`. It is never reachable from the LAN, so
  approve sessions and change settings from the host machine.
- If the network line is missing, the machine has no LAN interface or the firewall blocked it.

### Trackpad and keyboard pads

The screen itself always behaves like a mouse. The two hot keys at the start of the toolbar open
floating pads, so nothing appears unless you ask for it:

- **Trackpad** — a bordered pad that behaves like a real one: drag with one finger to move the
  cursor, tap to left-click, two-finger tap to right-click, two-finger drag to scroll, and
  hold-then-drag to drag (the left button stays down while you move, so windows and selections
  follow). `Left click` / `Right click` buttons are there too.
- **Keyboard** — a focused text field: whatever you type, plus Backspace, Enter, Tab, Escape,
  Delete and the arrow keys, is sent to the host. On a phone this opens its software keyboard.

### Administrator shells

The terminal panel has a shell dropdown with friendly names plus a second dropdown
(`Launch normally` / `Launch as administrator`) next to the `>_` icon. Elevation runs inside the
pane, so the password/consent prompt appears there:

- **Windows** — uses the built-in `sudo` (enable it in *Settings → System → For developers*, inline
  mode). If it is disabled and Lumadesk is not already elevated, the panel says so instead of
  failing silently. Running Lumadesk as administrator also makes the option a no-op elevation.
- **macOS / Linux** — uses `sudo` (falling back to `pkexec`); the prompt appears in the terminal.

### Tunnels

To reach a machine that is not on your LAN, pick [ngrok](https://ngrok.com/) or
[cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/)
in **Complete setup** (menu option `2`). Lumadesk installs it for you: `winget` first, and if
`winget` is missing or fails it downloads the official binary into `<data dir>\bin` and uses that
directly. Setup then asks for the ngrok authtoken, saves it in `<data dir>\tunnels.json` and
applies it globally with `ngrok config add-authtoken`. The per-tunnel screen (option `4`) updates
the token, installs, turns a provider on/off and verifies it.

Before every start Lumadesk verifies the tunnel: if exactly one is installed it becomes the
default, if several are installed you are asked which one to use, and if the token/binary check
fails it starts on the LAN only and tells you why.

> A tunnel exposes the listener to the internet. Prefer HTTPS tunnel URLs: the session cookie is
> marked `Secure` automatically when the request arrives over HTTPS, and the host console stays
> loopback-only either way.

### Updating from the repo

Menu option `3` asks for a repository URL (default: this project's GitHub URL), downloads the
archive, and compares the **SHA256 of every product file** with your local copy. It lists new and
changed files, asks `y/N`, and writes only the files you approved. Tests, `memory/`, the data
directory and `.venv` are never touched; restart Lumadesk afterwards.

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
  logged; the development branch keeps the full attack transcript.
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