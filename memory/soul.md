# Soul — current state

Project: **Lumadesk** (data dir `~/.lumadesk`, python package `lumadesk`, entry `python main.py`).
Reason for name: short, original, no similarity to UltraViewer/AnyDesk/TeamViewer.

## Last finished task
T18 — live viewer (2026-11-29). 4 streaming tests + real Chromium screenshot at 6-8 fps, q60.

## Next task
T19 — input (mouse/keyboard/scroll), server-side schema validation, view_only enforcement.

## Proven commands / tools
- Playwright 1.65 + bundled Chromium work in this venv: real browser screenshots for T18/T20/T23.
  Run headless with CSP-safe waits (no wait_for_function; CSP blocks eval).

## Locked technical decisions (from proofs)
- Encoder: **Pillow** (3.30 ms/frame at 1600x900 q60; simplejpeg slower + pulls numpy).
- argon2id params: **m=19456 KiB, t=2, p=1** (verify 64 ms).
- mss: use `mss.MSS()`; one instance created inside the capture thread.
- pywinpty: `PTY(cols, rows)` then `spawn(appname, cmdline_str)`; `read(blocking=False)` returns str.
- uvicorn: two servers in one loop need `capture_signals()` overridden (nullcontext) — reuse for T12.
- Windows DPI: 125% (GetDpiForSystem=120); SetProcessDpiAwareness(2) works; cursor coords are physical.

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
