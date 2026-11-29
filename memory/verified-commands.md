# Verified commands (command -> real observed output)

## T01
- `git init -b main` -> `Initialized empty Git repository in .../Remote control/.git/`
- `git --version` -> `git version 2.55.0.windows.3`
- `python --version` -> `Python 3.15.0` (C:\Python315\python.exe)
- `py -0p` -> 3.15 (default), 3.14, 3.12, uv 3.11.15
- `gh auth status` -> logged in RishuBurnwal (repo, workflow) and rishukmr
- `node --version` -> v24.22.0
- `ngrok version` -> ngrok version 3.39.13 / pyngrok 7.2.0
- `shutil.which("cloudflared")` -> NOT FOUND
- PowerShell `(Get-CimInstance Win32_OperatingSystem).Caption` -> Windows 11 Home Single Language
- SystemType -> x64-based PC ; platform -> Windows-11-10.0.26300-SP0
- SESSIONNAME -> Console (interactive desktop)
- Full raw capture: memory/tools-status.md

## T02
- `py -3.12 -m venv .venv` -> `.venv\Scripts\python.exe --version` -> `Python 3.12.10`
- `pip install ...` -> no errors; `pip freeze` saved to memory/evidence/T02-pip-freeze.txt
- `pip show simplejpeg` -> `Requires: numpy` ; `pip show numpy` -> `Required-by: simplejpeg`
  => simplejpeg pulls numpy, so final runtime uses Pillow only (D23 "no numpy").
- import smoke test -> `RESULT  : PASS` (memory/evidence/T02-import-smoke.txt)
