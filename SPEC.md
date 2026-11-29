# SPEC — Design Decisions (verbatim from master prompt, section 3)

D1  Two listeners, fail-closed. Public listener (login, viewer, WebSocket) on the public port
    (default 8765; if busy pick the next free; print the real one), chosen from the numbered menu
    in main.py (there are no command-line flags). Admin listener is hard-bound to
    127.0.0.1 on a different port (public+1, next free). The admin app is NEVER mounted on the
    public listener (requesting /admin on the public port returns 404). Never decide "is this
    request local" from headers: a tunnel agent runs on this machine, so tunnel traffic arrives from
    127.0.0.1.
D2  Client IP = the socket peer. ONLY when the peer is loopback (tunnel agent), trust the first
    value of X-Forwarded-For / CF-Connecting-IP; otherwise ignore those headers.
D3  Login throttling: progressive delay per (username, ip) 1s,2s,4s... capped at 60s, plus a global
    attempts-per-minute cap. No permanent lockouts. Generic error text. Unknown user is verified
    against a dummy hash so timing does not reveal valid usernames.
D4  Passwords: Argon2id via argon2-cffi. Measure on this machine in T03; if one verify takes more
    than 500 ms lower memory_cost, but never below OWASP minimum (m=19 MiB, t=2, p=1). Hash/verify
    runs in a threadpool (never on the event loop), limited by a semaphore of 2. Password length
    12..128, must differ from the username.
D5  JWT: HS256 only; decode with algorithms=["HS256"]; require claims exp, iat, jti, sub. Secret =
    32 random bytes generated on first run, stored in the data dir (chmod 0600 where supported),
    never in the repo. exp = absolute max session lifetime (default 12 h). The sessions table row
    (keyed by jti) is the truth: a valid JWT without an active row is rejected. Logout, revoke and
    "disconnect all" delete rows; "disconnect all" also rotates the secret.
D6  Idle timeout: last_activity is updated ONLY by real user activity (mouse/keyboard/terminal
    input messages, or the user clicking "I'm still here"). WebSocket pings and frames do NOT
    count. A sweeper checks every 5 s. 60 s before expiry the viewer shows "Still there?" with a
    button. Timeout is read live from settings at each sweep, so changing it applies immediately
    to running sessions. Default 15 min, allowed 1..1440. Expiry closes the WebSocket and kills any
    shell of that session.
D7  Cookie: name rl_session, HttpOnly, SameSite=Strict, Path=/. Set `Secure` ONLY when the
    effective scheme is https (request scheme, or X-Forwarded-Proto=https from a loopback peer).
    Never Secure on plain http (it causes a login loop on LAN).
D8  WebSocket: before accept, validate the session cookie AND that the Origin host equals the
    Host header. Limit message size. Validate every incoming message against a strict schema; drop
    and log invalid ones.
D9  Admin protection: SameSite=Strict cookie + required custom header X-RL-Admin: 1 on every
    state-changing request + Origin check + Host header allowlist (localhost:port,
    127.0.0.1:port) against DNS rebinding. Security headers (CSP without inline scripts,
    X-Content-Type-Options, X-Frame-Options DENY, Referrer-Policy no-referrer). Server-side bounds
    validation of every setting.
D10 Consent: "require host approval" is ON by default. A new viewer login creates a pending
    session until the host approves (console prompt y/N or admin UI button); 60 s without answer =
    deny. Setting `unattended` (default OFF) skips approval; enabling it is done only in the admin
    UI and is written to the audit log. While any viewer is connected, show a host indicator
    ("Remote session active" + Disconnect button): a small always-on-top tkinter window if tkinter
    exists, otherwise a console line + log line. A host-side kill switch (Ctrl+C in console and
    the Disconnect button) ends all sessions at once.
D11 Defaults: view+control allowed after approval; shell OFF. Per-user flags can_control and
    can_shell, plus global view_only toggle enforced SERVER-SIDE (input messages are dropped).
D12 Streaming v1: ONE capture thread (create the mss instance INSIDE that thread). Loop: grab ->
    downscale to max_width (default 1600) -> JPEG (Pillow or simplejpeg, choose after the T03
    benchmark and record it) -> skip if the raw-bytes hash equals the previous frame -> put into a
    single-slot "latest frame wins" buffer -> async sender sends binary frames. Capture runs only
    while at least one viewer is attached (idle CPU ~0 otherwise). FPS cap default 12, JPEG quality
    default 60; if send time exceeds the frame budget, reduce fps/quality stepwise. No tile diff in
    v1. Monitor index is a setting.
D13 Cursor: capture does not include the mouse cursor, so every frame header carries cursor x,y
    and the client draws the overlay.
D14 Windows DPI: before ANY capture/input call, make the process DPI-aware
    (SetProcessDpiAwareness(2), fallback SetProcessDPIAware). Map client canvas -> frame -> physical
    pixels using the exact monitor rect reported by mss. Prove with a test click at 4 corners.
D15 Concurrency: max_viewers default 1 (setting). Only one controller at a time; extra approved
    viewers are view-only.
D16 Input: pynput. Messages carry normalised 0..1 coordinates. Printable characters use event.key,
    special keys use event.code through a server-side whitelist map. A toolbar provides keys the
    browser cannot send (Alt+Tab, Win, Esc, Ctrl+Alt combos that are possible). Ctrl+Alt+Del and
    Secure-Attention-Sequence are impossible: document it.
D17 Terminal: Windows = ConPTY via pywinpty (only if proof P4 passes, else shell is disabled on that
    OS with a clear message); POSIX = pty/openpty. Shell choice is a WHITELIST (powershell, pwsh,
    cmd, bash, sh), never a free path. xterm.js in the browser, resize supported. On disconnect,
    expiry, revoke, kill: terminate the WHOLE process tree (psutil) and prove no orphan remains.
    Audit log records shell open/close only, never typed content. Output rate and chunk size are
    bounded.
D18 Platform tiers: Windows 10/11 = full. Linux X11 = full. Linux Wayland or headless (check
    XDG_SESSION_TYPE and DISPLAY) = screen+input disabled with a clear banner message, terminal
    still works. macOS = best-effort; detect missing Screen Recording/Accessibility permission and
    print how to grant it. NOT supported (document in README): lock screen, UAC secure desktop,
    pre-login/unattended boot access, controlling elevated windows unless the host app is itself
    elevated, Ctrl+Alt+Del, mobile hosts, host laptop sleeping.
D19 Network info: LAN candidates = private IPv4 on interfaces that are up, excluding loopback,
    link-local and adapters named like docker|veth|br-|virbr|vbox|vmnet|vEthernet|wsl. Label VPN
    ranges (e.g. 100.64/10) as "VPN". Primary = address chosen by the UDP-connect trick (no packet
    sent); show others as alternatives. Self-check: the host requests http://<primary>:<port>/healthz
    and prints PASS/FAIL; on FAIL print a firewall hint (Windows: netsh advfirewall rule for the
    port). README must say plainly: reachability from other devices cannot be proven by the host;
    guest Wi-Fi/AP isolation and ISP CGNAT block inbound access, which is why tunnels exist.
D20 Tunnels: ngrok = query http://127.0.0.1:4040..4045/api/tunnels, pick the tunnel whose
    config.addr port equals OUR public port, prefer https. Start ngrok only when the menu tunnel
    option is ngrok (`ngrok http <port>` as child, poll its API up to 15 s). cloudflared (menu
    tunnel option cloudflared) =
    run `cloudflared tunnel --url http://localhost:<port>` with --metrics on a free local port;
    T03 must verify whether the hostname can be read from the metrics endpoint or must be parsed
    from the log (https://*.trycloudflare.com) and implement only the one that really works. Child
    tunnel processes are killed on exit. README notes: free ngrok shows a browser warning page and
    changes the URL each run.
D21 Storage: data dir ~/.<project>/ (config.db, secret.key, logs). SQLite WAL mode with a single
    writer lock; settings cached in memory and invalidated on change. Log files rotate; retention
    days is a setting. Never log passwords, tokens or typed keystrokes.
D22 Single uvicorn process and single worker (state is in memory). No Docker needed.
D23 Dependencies (pin exact versions in T02): fastapi, uvicorn, websockets, mss, Pillow (or
    simplejpeg), pynput, argon2-cffi, PyJWT, psutil, pywinpty (marker sys_platform == "win32").
    Dev: pytest, httpx, ruff, bandit, pip-audit. No numpy. Any other package needs a stated reason.
D24 Frontend: vanilla JS, one canvas, no build step, no CDN at runtime. xterm.js + fit addon are
    vendored into web/vendor with exact versions, licence files and SHA256 listed in VENDOR.md.
D25 Distribution v0.1: source/pip from GitHub only. Do not promise an .exe (antivirus false
    positives are expected for this kind of tool without code signing).
D26 Out of v1 (listed as roadmap in README): clipboard sync (needs HTTPS secure context), file
    transfer, TOTP 2FA, WebRTC, tile-diff encoding, audio, mobile touch input.
