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

## T03 (raw: memory/evidence/T03-proofs.txt)
| Proof | Result | Real numbers |
|-------|--------|--------------|
| P1 mss grab | PASS | 1920x1080, raw 8,294,400 bytes; monitor bbox {0,0,1920,1080} |
| P2 DPI+input | PASS | SetProcessDpiAwareness(2)=0(S_OK), GetDpiForSystem=120 (125%); pynput position set exact 20/20 (immediate readback). Delayed reads drift because an external actor moves the desktop cursor (documented). |
| P3 JPEG bench | PASS | Pillow median 3.30 ms / 89,607 B vs simplejpeg median 6.41 ms / 110,456 B at 1600x900 q60. Pillow faster here + simplejpeg needs numpy (banned) => **Pillow chosen**. |
| P4 PTY | PASS | pywinpty Pty(120,30).spawn("cmd.exe","/c echo hello") -> output contains `hello\r\n` |
| P5 argon2 | PASS | m=19456 KiB t=2 p=1: hash 54.5 ms, verify 64.1 ms <= 500 ms => keep OWASP baseline, hash prefix `$argon2id$` |
| P6 JWT | PASS | HS256 sign/verify ok; alg=none -> InvalidAlgorithmError; tampered sig -> DecodeError |
| P7 psutil | PASS | interfaces listed: Wi-Fi 10.119.88.73 (up), loopback, OpenVPN TAP/Data Channel down (link-local 169.254) |
| P8 two uvicorn | PASS | two servers in one asyncio loop: both started, /healthz tag a/b ok, binary WS echo `b'echo:\x00\x01\x02hello'` |
| P9 tunnels | SKIP | cloudflared NOT INSTALLED; ngrok binary 3.39.13 installed but no agent running (api 4040-4045 refused) => MANUAL-PENDING |
