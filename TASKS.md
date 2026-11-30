# TASKS — one task at a time, in order

PHASE A — SETUP AND PROOFS
[x] T01 Orient. Record OS, Python version, git status/branch (never discard my uncommitted work),
        available tools (git, gh, pip, ngrok, cloudflared, node), display type (Windows desktop /
        X11 / Wayland / headless). Create branch feat/initial-release. Create SPEC.md, TASKS.md,
        memory/ files. ACCEPT: memory/tools-status.md contains real command outputs.
[x] T02 Create venv, install pinned deps with platform markers. ACCEPT: pip freeze saved; an import
        smoke test of every dependency prints OK (pywinpty only on Windows).
[x] T03 Feasibility proofs, each a throwaway script in memory/scratch/ printing PASS/FAIL, results
        in memory/verified-commands.md, then delete the scripts: P1 mss grab one frame and print
        size; P2 DPI awareness + pynput move cursor +10px and read it back (headless: SKIP and
        say why); P3 JPEG encode benchmark Pillow vs simplejpeg on a real frame (ms per frame);
        P4 PTY round-trip (`echo hello` through ConPTY/pty); P5 argon2 hash+verify time;
        P6 PyJWT sign/verify and an alg=none token is rejected; P7 psutil interface list;
        P8 two uvicorn servers in one asyncio loop + binary WebSocket echo; P9 ngrok API / cloudflared
        presence (SKIP if not installed). ACCEPT: table of PASS/FAIL/SKIP with real numbers.

PHASE B — CORE
[x] T04 Scaffold: minimal tree, pyproject.toml, requirements.txt, .gitignore (data dir, db, logs,
        venv, evidence screenshots are allowed), LICENSE (MIT). ACCEPT: `python main.py --help`
        prints usage; ruff passes.
[x] T05 Config + DB (D21): data dir, SQLite WAL, tables users, sessions, settings, audit_log,
        default settings with server-side bounds. ACCEPT: unit tests for defaults, bounds, persistence.
[x] T06 First-run admin creation: console prompt (hidden input) when no users exist; if no TTY use
        env var for one-time creation. Length rule D4. ACCEPT: test creates user, DB holds an
        Argon2id hash (starts with $argon2id$), no plaintext anywhere (grep proof).
[x] T07 netinfo (D19) as pure functions + tests with a fake interface dict (docker/vbox/wsl
        filtered, primary chosen). ACCEPT: tests pass.
[x] T08 tunnels (D20): ngrok detection with mocked HTTP (port match, 4041 case, no tunnel case),
        optional child start. ACCEPT: tests pass; real ngrok check if installed else MANUAL-PENDING.
[x] T09 Startup banner: Local / Network / Tunnel lines, "not available" hints, HTTP/HTTPS warning,
        admin line shown separately, firewall self-check result. ACCEPT: screenshot or raw console
        capture in memory/evidence/.
[x] T10 Auth core (D3,D4): hasher in threadpool + semaphore, dummy-hash for unknown user,
        progressive delay, global cap. ACCEPT: tests incl. 50 parallel logins do not freeze a
        concurrent /healthz (measured latency recorded).
[x] T11 Sessions + JWT (D5,D6): create/verify/revoke, idle + absolute expiry, sweeper, "Still
        there?" event. ACCEPT: tests with a fake clock for idle expiry, absolute expiry, revoke,
        tampered token, expired token, alg=none, valid JWT with deleted row.
[x] T12 Server skeleton (D1,D2,D7,D8,D9): public app + admin app on two listeners, security
        headers, Host/Origin checks, dynamic cookie flag. ACCEPT: tests: (a) route-enumeration test:
        every route except login/static/healthz rejects unauthenticated requests; (b) /admin on the
        public port = 404; (c) admin with wrong Host = 403; (d) WebSocket without cookie and with
        wrong Origin are refused; (e) Secure flag absent on http, present on forwarded https.
[x] T13 Login/logout end-to-end with the public login page. ACCEPT: manual proof from a second
        browser/device on the LAN URL (MANUAL-PENDING if not possible).
[x] T14 Idle timeout end-to-end: set timeout=1 min in settings, stay idle, see warning at T-60s,
        see forced logout; change timeout live and see it apply. ACCEPT: evidence with timestamps.
[x] T15 Admin UI (settings, users, sessions list/revoke, "disconnect all"). ACCEPT: manual
        screenshots; bounds tests reject invalid values server-side.
[x] T16 Audit log + viewer + export + retention (D21). ACCEPT: test greps logs/DB for passwords and
        tokens and finds none.

PHASE C — REMOTE CONTROL
[x] T17 Platform guards (D18) + capture thread + encoder (D12,D13,D14). ACCEPT: 30-second run
        records fps, avg encode ms, CPU%; idle (no viewer) CPU near zero; Wayland/headless path
        prints the clear message and the app still starts.
[x] T18 Viewer page: canvas rendering, cursor overlay, fps/quality display, "Still there?" modal.
        ACCEPT: screenshot of a real remote view.
[x] T19 Input (D15,D16): schema-validated messages, coordinate mapping, mouse, keys, scroll,
        toolbar, view_only enforced server-side. ACCEPT: automated schema/view-only tests; manual
        proof: click 4 screen corners accurately and type text into Notepad/editor remotely.
[x] T19b Chat + full-duplex audio between the local host console and the viewer, plus the admin
        static-file fix that had left the host page unstyled/broken. ACCEPT: live two-browser proof
        (chat both ways, audio bytes both ways) in memory/evidence/sites-chat-audio.txt.
[x] T20 Consent + approval (D10): pending sessions, host Approve/Revoke, viewer waiting card with
        polling, and readable on/off toggles. ACCEPT: fresh-default two-browser run — login waits,
        host approves, viewer auto-reconnects, revoke returns to login
        (memory/evidence/flow-audit.txt).
[x] T20b Robustness: STUN/TURN ice config, per-viewer peer connections (two viewers at once),
        adaptive fps+quality from the send-time signal, latest-frame-wins backpressure, hidden-tab
        pump pause, exponential-backoff reconnect. ACCEPT: memory/evidence/robustness-audit.txt
        (9/9 live checks).
[x] T23 Security attack pass: JWT tamper/none/expired/revoked, brute force + timing, admin CSRF,
        Host/Origin, stored XSS, path traversal, open redirect, plaintext secrets. ACCEPT:
        memory/evidence/attack-pass.txt (20/20 blocked). Extra: WS message rate limit + per-IP cap,
        Permissions-Policy/COOP/HSTS headers.
[x] T24 Static analysis + dependency audit: bandit clean (justified `# nosec` where needed),
        pip-audit reports no known vulnerabilities.
[x] T25 CI matrix: .github/workflows/ci.yml runs ruff + bandit + pytest on Ubuntu/Windows/macOS x
        py3.11/3.12 (xvfb on Linux) and a pip-audit job.
[x] T20c Clipboard + file transfer (secure-context gated): clipboard relay over the live link with
        optional auto-sync; HTTP file upload/download (50 MB cap, SHA256, direction-isolated).
        ACCEPT: memory/evidence/clipboard-files-audit.txt (7/7 live checks) + tests/test_transfers.py.
[x] T21 Terminal (D17): whitelisted shells (powershell/cmd/bash/sh), ConPTY/pty, base64 output,
        resize, vendored xterm.js 5.3.0 (VENDOR.md SHA256), permission gate (approved+control+
        can_shell+shell_enabled), default OFF, one shell per socket. ACCEPT:
        memory/evidence/terminal-audit.txt — live `echo` round-trip plus a psutil process-tree kill
        test proving no child survives close().
[x] T22 Backpressure and limits: slow-client test (client stops reading) shows bounded memory;
        max_viewers enforced. ACCEPT: memory/evidence/limits-audit.txt — 32 frames encoded, 6 sent,
        26 dropped, buffer depth 1; tests/test_streaming.py covers both the slow client and the cap.

PHASE D — HARDENING AND SHIP
[x] T23 Attack pass with REAL attempts (scripts, not assumptions): unauthenticated route/WS
        access, JWT tamper/none/expired/revoked, brute force + delay, user-enumeration timing
        comparison, CSRF on admin, wrong Host, XSS payload in username/log viewer, path traversal on
        static files, shell injection through shell-choice parameter, secrets in logs/repo.
        ACCEPT: table of attempt -> result; fix every confirmed issue with a re-test.
        ACCEPT: memory/evidence/attack-pass.txt (every attempt blocked; details in SECURITY.md).
[x] T24 ruff, bandit, pip-audit. ACCEPT: memory/evidence/static-analysis.txt (ruff clean,
        bandit 0 issues after justified # nosec, pip-audit no known vulnerabilities).
[x] T25 Full test run + GitHub Actions CI (lint + tests on Windows/Linux/macOS; headless Linux uses
        xvfb for capture/input smoke tests; GUI behaviour is covered by manual proofs). ACCEPT: local
        full run output; workflow file valid. ACCEPT: memory/evidence/test-run.txt (201 tests pass)
        and .github/workflows/ci.yml.
[x] T26 Docs: README (what/why, screenshots, quick start, 3-URL explanation, tunnel guide, platform
        support table with honest limits, security model, FAQ, roadmap D26, "authorized use only"
        notice), SECURITY.md (reporting + real findings from T23), CONTRIBUTING.md, CHANGELOG.md,
        CODE_OF_CONDUCT.md, VENDOR.md. ACCEPT: every command in the README was actually run
        (menu option 6, ruff, bandit, pytest, vendor sha256 check).
[x] T27 Independent re-check: re-derive every manual proof from scratch without reading your earlier
        conclusion (fresh run or fresh read). Any mismatch reopens that task.
        ACCEPT: memory/evidence/t27-recheck.txt (9/9 fresh live checks) plus clipboard-files-audit.txt.
[x] T28 Mind tree (ONLY now, after everything passes): docs/mindmap.md as a Mermaid mindmap:
        modules, data flow (browser -> public listener -> auth -> session -> stream/input/terminal),
        admin listener, settings map, security layers. Verify each node against real code with grep.
        graphify is optional; if it is not installed, skip it, do not install anything for this.
        ACCEPT: every node checked against the real modules/routes with grep.
[x] T29 Publish: scan the working tree and git history for secrets (grep for key/token/password
        patterns, check .gitignore covers data dir/db/logs); if I gave a repo URL use it, else
        `gh repo create <name> --public --source=. --remote=origin` (if gh is missing or not logged
        in, print the exact command and put it in memory/needs-user.md); push, tag v0.1.0, create a
        release. ACCEPT: real `git log --oneline` and the repo URL.
        ACCEPT: memory/evidence/publish.txt — 105 tracked files / 30 commits scanned, no secrets;
        https://github.com/RishuBurnwal/lumadesk (public, default main), tag + release v0.1.0.
[x] T30 Final report in Hinglish: what was built (with evidence paths), what was verified and what
        was rejected, MANUAL-PENDING checklist for me, BLOCKED items, known limitations, remaining
        risks, and a simple real-life-example explanation of how login, session and idle expiry work.
        ACCEPT: memory/evidence/final-report.md.

PHASE E — v0.2.0 (TREE MENU, NAMES, CLEAN PUBLISH)
[x] T31 Tree menu + complete setup + repo update + tunnel settings: main menu groups actions into
        sub-menus; complete setup creates the venv, installs requirements, asks which tunnel to
        install, runs winget on consent and stores the token; updater SHA256-compares product files
        with the GitHub archive and writes only after y/N; tunnel settings does token/install/on-off/
        verify per provider and the start path verifies before use. ACCEPT: tests (262 total) plus
        memory/evidence/fresh-install.txt (fresh dir, system Python) and
        memory/evidence/update-e2e.txt (real GitHub run: 1 changed file, 44 unchanged, edit restored)
        and memory/evidence/tunnel-settings.txt (token save/mask, on/off, verify, default choice).
[x] T32 Client display name + multi-viewer labels: login name (default `client`, printable, capped),
        stored in the session, shown in the admin table and live presence, carried in chat with the
        account. ACCEPT: tests/test_display_name.py + live run with two named viewers.
[x] T33 Special keys: Tab, Enter, arrows, Delete, Ctrl+C/V/Z/A, F11 added to Alt+Tab/Ctrl+Shift+Esc/
        Win/Esc; combos accept single characters. ACCEPT: tests/test_input.py and live clicks with
        no rejected messages (memory/evidence/e2e-v020.txt).
[x] T34 Live v0.2.0 proof: two viewers (Ravi/Sita), chat both ways, host names, special keys,
        PowerShell and CMD commands. ACCEPT: memory/evidence/e2e-v020.txt — 13/13 PASS.
[x] T35 Clean publish: default main = product files only (47 files, no tests/memory/CI/data),
        v0.2.0 tag, development tree on feat/initial-release. ACCEPT: origin/main tree check and
        memory/evidence/publish-v020.txt.
[x] T36 v0.2.1 phone input: viewer auto-detects pointer/keyboard. Real pointer = exact mouse;
        touch = trackpad (drag moves relatively, tap clicks, long-press/two-finger tap right-click,
        two-finger drag scrolls); phone keyboard opens on tap and sends chars/Backspace/Enter/arrows;
        desktop keeps the physical keyboard. Overrides (auto/mouse/trackpad, auto/phone/physical)
        are remembered. Server validates `move_rel` and clamps it; wheel direction fixed.
        ACCEPT: tests/test_input.py additions, 264 tests pass, and
        memory/evidence/mobile-input.txt — 13/13 PASS with a Pixel-class touch profile plus a
        desktop mouse/keyboard run. Published as v0.2.1 (product-only main, tag + release).
[x] T37 v0.2.2: revert the automatic keyboard/trackpad switching (the keyboard opened on every
        tap). The canvas is always an exact mouse. New hot keys open floating pads: Trackpad
        (bordered surface; relative drag, tap = left click, two-finger tap = right click,
        two-finger drag = scroll, hold then drag keeps the left button down; Left/Right buttons)
        and Keyboard (focused field; chars/Backspace/Enter/Tab/Esc/Delete/arrows reach the host).
        Terminal gets friendly shell names plus a Launch as administrator dropdown (>_ icon),
        Windows built-in sudo / POSIX sudo→pkexec, with a clear error when unavailable.
        Fixed: toolbar buttons sending an empty key; flex overriding [hidden].
        ACCEPT: tests/test_terminal.py admin tests, 275 tests + ruff, and
        memory/evidence/pads-input.txt — 18/18 PASS (phone gestures, keyboard pad, shell labels,
        admin request answered, desktop absolute mouse). Published as v0.2.2.
[x] T38 v0.2.3: make the tunnel install work end to end from main.py. Try winget, then download
        the official ngrok/cloudflared Windows binary into <data dir>/bin and use it directly.
        Setup asks for the ngrok authtoken and applies it with `ngrok config add-authtoken`
        (also stored in tunnels.json, never printed). Verify/start resolve the managed binary.
        Live run: no winget needed, authtoken accepted, tunnel https://…ngrok-free.dev served
        /healthz and /login with 200, ngrok child stopped with the app.
        ACCEPT: tests/test_setup.py fallback tests, tests/test_tunnels.py managed-binary test,
        286 tests + ruff, memory/evidence/ngrok-setup.txt (7/7 PASS), publish-v023.
