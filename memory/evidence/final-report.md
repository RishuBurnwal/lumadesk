# Lumadesk — final report (Hinglish)

## Kya bana

Ek single-process, self-hosted remote-support tool: host machine par `python main.py` chalao, menu se
start karo, aur doosre device ke browser mein Network URL kholo. Host approve karta hai, phir screen
view, mouse/keyboard, audio, chat, terminal, clipboard aur file transfer sab browser mein.

Repo (public): https://github.com/RishuBurnwal/lumadesk
Release: https://github.com/RishuBurnwal/lumadesk/releases/tag/v0.1.0

Modules: `lumadesk/` (auth, sessions, db, config, capture, input_ctl, server, terminal, transfers,
rtc, tunnels, netinfo, banner), frontend `web/` (login/viewer/admin pages + static JS), tests
`tests/` (201 tests), CI `.github/workflows/ci.yml`.

## Evidence kahan hai

| Cheez | Evidence |
| --- | --- |
| Startup menu, venv bootstrap, banner | memory/evidence/T04.txt, main-menu-run.txt, main-menu-login.png |
| Login / sessions / timeouts | T10–T14, t27-recheck.txt |
| Admin console (settings/users/sessions/audit) | T15.txt, T16.txt, host-console.png |
| Live screen view + cursor | T17.txt, T18.txt, T18-viewer.png |
| Remote input | T19.txt, T19-input.png |
| Consent + approval flow | flow-audit.txt, flow-waiting-approval.png, flow-host-toggle-approve.png |
| Chat + WebRTC audio | sites-chat-audio.txt, flow-host-live-audio.png |
| Terminal (ConPTY, process-tree kill) | terminal-audit.txt |
| Clipboard + files (both ways, live browser) | clipboard-files-audit.txt |
| Backpressure + max_viewers | limits-audit.txt |
| Attack pass | attack-pass.txt |
| Static analysis + dependency audit | static-analysis.txt |
| Full test run | test-run.txt |
| Independent re-check | t27-recheck.txt |
| Publish + secret scan | publish.txt |
| Architecture mind map | docs/mindmap.md |

## Kya verify hua

- 201 tests pass is machine par (Windows 11, Python 3.12.10); ruff clean; bandit 0 issues
  (justified `# nosec`); pip-audit: no known vulnerabilities.
- Real browser runs (Chromium/Playwright): login reject/accept, live JPEG frames, chat dono taraf,
  clipboard dono taraf, file upload/download dono taraf with SHA256, admin session list.
- Slow-client test: 32 frames encode hue, 6 send hue, 26 drop hue, buffer depth 1 — memory bounded.
- max_viewers cap: extra viewer ko `full` + close 1013 milta hai.
- Attack pass: unauthenticated access, JWT tamper/none/expired/revoked, CSRF, foreign Host/Origin,
  XSS, path traversal, shell-name injection, brute force — sab blocked.

## Kya reject hua (deliberately)

- Multi-monitor picker, mobile-first layout, bundled TURN server, installer/tray app — v0.1 scope se
  bahar; README roadmap mein listed.
- Wayland/headless capture bypass — design se refuse karte hain (compositor block karta hai).
- Clipboard images/files — sirf text; files alag channel se jaate hain.

## MANUAL-PENDING (aapke liye) — memory/needs-user.md

- M1: ngrok real tunnel — account/authtoken chahiye (`ngrok config add-authtoken`).
- M2: cloudflared real tunnel — install karke menu option 4 se test karein.
- M3: doosre physical device (phone/LAN PC) se Network URL login/logout.
- M5: browser console se terminal ek baar khol kar dekh lein (shell_enabled + can_shell ke baad).

## BLOCKED

- Koi hard blocker nahi. Tunnel live checks ke liye external account/install chahiye (M1/M2).

## Known limitations

- Single monitor; Wayland/headless par capture nahi.
- Terminal single pane; TUI apps xterm.js emulation par depend karte hain.
- Clipboard ke liye secure context (localhost/HTTPS) chahiye.
- Bundled TURN relay nahi; strict NAT par `LUMADESK_TURN_*` set karna padega.
- LAN par plain HTTP unencrypted hai — tunnel/reverse proxy use karein.
- File transfers host disk par data dir mein rehte hain jab tak operator delete na kare.

## Remaining risks

- Compromised host machine ya malicious browser extension se ye tool nahi bachata.
- Galat session approve karna host ki galti hai; revoke turant kaam karta hai.
- `can_shell` + control wala viewer host user ke jitna access rakh sakta hai — sirf trusted logon ko dein.
- Public repo par future contributions ke liye review zaroori hai (CI lint/tests chalata hai).

## Login, session aur idle expiry — simple real-life example

Socho aap ghar par ho aur doston ko apna laptop screen dikhana chahte ho:

1. **Login** — Lumadesk ek security guard jaisa hai. Aap username + password dete ho. Guard password
   ko Argon2id se hash karke stored hash se milata hai; plaintext password kahin save nahi hota.
   Galat password par guard thoda-thoda kar ke wait badhata hai (brute force slow).
2. **Session** — Login ke baad guard aapko ek "entry pass" (JWT cookie) deta hai, aur apni register
   (server-side sessions table) mein bhi entry karta hai. Pass HttpOnly hota hai, isliye page ka
   JavaScript use padh nahi sakta. Host approve karta hai tabhi screen/input milta hai.
3. **Idle expiry** — Pass par ek timer hai: agar 15 minute tak koi activity nahi (default), guard
   pass cancel kar deta hai. Expiry se 60 second pehle "Still there?" warning aati hai; aap
   "I'm here" dabate ho to timer reset. Iske alawa ek absolute limit (default 12 ghante) hai —
   kitni bhi activity ho, uske baad dobara login karna padega.
4. **Revoke** — Host chahe to turant pass cancel kar sakta hai; register se row hatne se wahi second
   se viewer disconnect ho jata hai, chahe token ki expiry baaki ho.