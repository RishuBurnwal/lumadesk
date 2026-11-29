# Lumadesk architecture mind map

Every node below exists in the code; paths are relative to the repository root.

> Tests, evidence and CI live on the `feat/initial-release` development branch; the published
> branch ships the product only.

```mermaid
mindmap
  root((Lumadesk))
    Entry
      main.py
        numbered menu
        self-bootstrap into .venv
        RunConfig port/host/tunnel/data-dir
      lumadesk/config.py
        data dir ~/.lumadesk
        config.db secret.key logs/ transfers/
        SETTINGS_SPEC bounds
      lumadesk/banner.py
        Local / Network / Tunnel / Admin
        firewall self-check
    Public listener
      create_public_app
      Pages
        login.html + login.js
        viewer.html + viewer.js
        transfer.js + link.js
      Auth
        POST /api/login
        POST /api/logout
        GET /api/session
        lumadesk/auth.py
          Argon2id hash/verify
          LoginThrottle
        lumadesk/sessions.py
          JWT HS256 cookie
          revoke list
          idle + absolute expiry
      Routes
        GET / healthz
        POST/GET /api/files
        GET /api/files/{id}
        GET /api/rtc-config
      WebSocket /ws
        frames <- lumadesk/capture.py
          mss grab
          latest-frame-wins buffer
          JPEG encode, adaptive quality
        input -> lumadesk/input_ctl.py
          schema validation
          pynput mouse/keyboard
          view_only gate
        chat / rtc / clipboard -> LinkHub
        shell_* -> lumadesk/terminal.py
          ConPTY or pty
          whitelisted shells
    Admin listener loopback only
      create_admin_app
      Host console
        admin.html + admin.js
        settings users sessions audit
        clipboard + files
        WebSocket /ws/host
          chat relay
          WebRTC signalling
          clipboard relay
      Routes
        /api/settings
        /api/users
        /api/users/{name}/password
        /api/sessions
        /api/sessions/{jti}/approve
        /api/sessions/{jti}/revoke
        /api/sessions/disconnect_all
        /api/stats
        /api/audit
        /api/audit/export.csv
        /api/audit/prune
    Supporting modules
      lumadesk/db.py
        SQLite WAL
        users sessions settings audit_log
      lumadesk/netinfo.py
        LAN / VPN / loopback candidates
      lumadesk/tunnels.py
        ngrok API detection
        cloudflared URL wait
      lumadesk/rtc.py
        STUN default
        LUMADESK_TURN_* override
      lumadesk/transfers.py
        safe_name, 32-hex ids
        meta.json + data + sha256
        50 MB cap
    Security layers
      Transport headers
        CSP
        X-Frame-Options DENY
        nosniff, COOP
        HSTS on https
      Host + Origin checks
        public app
        admin app
        WebSockets
      Admin CSRF
        X-RL-Admin header
        same-origin Origin
      Rate limits
        login delay + global cap
        WS per-IP cap
        WS messages/second
      Permission gates
        approved session
        controller
        can_shell
        shell_enabled
      Audit log
        every auth/admin/file event
        retention prune
    Tests
      tests/test_*.py
      memory/evidence/*.txt
      .github/workflows/ci.yml
```