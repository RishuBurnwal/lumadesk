# Soul — current state

Project: **Lumadesk** (data dir `~/.lumadesk`, python package `lumadesk`, entry `python main.py`).
Reason for name: short, original, no similarity to UltraViewer/AnyDesk/TeamViewer.

## Last finished task
T01 — Orient (2026-11-29).

## Next task
T02 — venv + pinned deps.

## Open problems
- None yet.

## Assumptions (decided, logged here)
- A1: venv uses **Python 3.12** (C:\Users\rishu\AppData\Local\Programs\Python\Python312\python.exe).
  Default `python` on PATH is 3.15.0, too new for reliable wheels (mss/pynput/pywinpty). Code stays
  Python 3.10+ compatible.
- A2: cloudflared is NOT installed on this machine. T08/T03-P9 cloudflared = MANUAL-PENDING/SKIP.
- A3: ngrok 3.39.13 is installed via the python `ngrok`/`pyngrok` wrapper.
- A4: bash.exe on PATH is the WSL launcher, NOT Git Bash. Bash tool not usable; use cmd.exe/Python.
- A5: `gh` is logged in as RishuBurnwal with repo+workflow scopes (public repo creation possible).
- A6: `.ohmyagent/` is agent tooling config in the project root; it will be gitignored (not part of
  the product).
- A7: Display = Windows 11 desktop, interactive session 1 (SESSIONNAME=Console). Full tier (D18).
- A8: Cmd tool escapes double quotes to `\"`. Workaround: write .py/.ps1 scripts and run them; avoid
  quoting in inline cmd.
