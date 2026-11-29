# Soul — current state

Project: **Lumadesk** (data dir `~/.lumadesk`, python package `lumadesk`, entry `python main.py`).
Reason for name: short, original, no similarity to UltraViewer/AnyDesk/TeamViewer.

## Last finished task
T19b — chat + full-duplex audio (2026-11-29). Host console and viewer talk through the server
(/ws/host on the admin listener, /ws on the public one); text chat and WebRTC audio verified in two
live Chromium pages (audio bytes flowed both ways). Also fixed the admin app not mounting /static,
which had left the host page unstyled and its JS dead. Live browser-extension pass done by the user:
both sites, chat, admin settings/users/audit/sessions and audio "connected" confirmed, sign-out
audited (memory/evidence/live-browser-extension.txt).

## Next task
T20 — consent + indicator + kill switch (D10): approve/deny/60 s timeout, Disconnect, Ctrl+C.

## Proven commands / tools
- Playwright 1.65 + bundled Chromium work in this venv: real browser screenshots for T18/T20/T23.
  Run headless with CSP-safe waits (no wait_for_function; CSP blocks eval).

## Locked technical decisions (from proofs)
- Encoder: **Pillow** (3.30 ms/frame at 1600x900 q60; simplejpeg slower + pulls numpy).
- argon2id params: **m=19456 KiB, t=2, p=1** (verify 64 ms).
- mss: use `mss.MSS()`; one instance created inside the capture thread.
- pywinpty: `PTY(cols, rows)` then `spawn(appname, cmdline_str)`; `read(blocking=False)` returns str.
- uvicorn: two servers in one loop need `capture_signals()` overridden (nullcontext) — reuse for T12.
- Windows DPI: 125% (GetDpiForSystem=96 reported by an unaware process, physical screen 1920x1080,
  Tk screen 1536x864). SetProcessDpiAwareness(2) makes pynput coords physical; Tk probes report
  logical, so compare with a 1.25 factor.
- pynput: Button is a module attribute (`pynput.mouse.Button`), NOT `Controller.Button`.
- Input injection: warp and press must happen in one call (down/up messages carry x,y) because a
  separate move then click races and lands on the old cursor position.
- Entry point is menu-only: `python main.py` -> numbered options (start/port/host/tunnel/data dir).
  Every option is chosen in the menu; there are no CLI flags to document or remember.
- `python` on PATH is 3.15 without deps; main.py detects missing modules and re-runs itself via
  `.venv\Scripts\python.exe` (subprocess.run), so the plain command works from any shell.
- Link relay: LinkHub holds host sockets (admin /ws/host) and viewer sockets (public /ws); chat is
  broadcast to both roles, WebRTC offer/answer/candidate goes to the opposite role. Host always
  offers; the viewer only opens its mic after its own Enable-audio click.
- The viewer keyboard handler must ignore INPUT/TEXTAREA/contenteditable targets, else typing in
  the chat box is injected into the remote machine and Enter never submits the form.

## Open problems
- P9: cloudflared not installed (SKIP); ngrok agent not running (binary present). T08 real check = MANUAL-PENDING.

## Assumptions (decided, logged here)
- A1: venv uses **Python 3.12** (C:\Users\rishu\AppData\Local\Programs\Python\Python312\python.exe).
  Default `python` on PATH is 3.15.0, too new for reliable wheels. Code stays Python 3.10+ compatible.
- A2: cloudflared is NOT installed. T08/T03-P9 cloudflared = MANUAL-PENDING/SKIP.
- A3: ngrok 3.39.13 installed via the python `ngrok`/`pyngrok` wrapper.
- A4: bash.exe on PATH is the WSL launcher, NOT Git Bash. Bash tool not usable; use cmd.exe/Python.
- A5: `gh` logged in as RishuBurnwal with repo+workflow scopes.
- A6: `.ohmyagent/` gitignored (agent tooling, not product).
- A7: Display = Windows 11 desktop, interactive session 1. Full tier (D18).
- A8: Cmd tool escapes double quotes to `\"`. Workaround: write .py/.ps1 scripts; avoid quoting inline.
- A9: Desktop cursor is moved by an external actor (human/other app). Cursor proofs use immediate readback.
