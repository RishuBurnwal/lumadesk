# Fix-plan / doubt-check notes (per task)

## T01
- (a) Approach: probe env with a Python script (avoids cmd quote escaping), capture to tools-status.md.
- (b) Alternative: inline cmd/powershell with quotes — rejected because the Cmd tool escapes `"` to `\"`.
- (c) New files: SPEC.md, TASKS.md, memory/*.md — all mandated by the prompt. No code files yet.
- (d) Could be wrong: python 3.15 default may hide wheel problems; mitigated by choosing 3.12 venv in T02.

## T02
- (a) Approach: venv from Python 3.12, install all deps, freeze exact, split runtime/dev requirement files.
- (b) Alternative: use system python 3.15 — rejected: mss/pynput/pywinpty wheel availability risk.
- (c) New files: requirements.txt, requirements-dev.txt (needed at repo root per T04 too).
- (d) Could be wrong: transitive numpy sneaks in via simplejpeg. Verified with `pip show`; final runtime
      requirement excludes simplejpeg -> numpy stays out of the shipped set.

## T03
- (a) Approach: one throwaway script per proof P1..P9, delete after recording results.
- (b) Alternative: pytest-style proofs — rejected, prompt wants throwaway scripts + PASS/FAIL table.
- (c) New files: none permanent (scripts under memory/scratch, deleted). Evidence in memory/evidence/.
- (d) Risks found and resolved:
  - simplejpeg requires numpy (banned) and was *slower* than Pillow (6.41 vs 3.30 ms) => Pillow final.
  - P2 cursor readback drifted: root cause is an EXTERNAL process/human moving the desktop cursor,
    not pynput. With immediate readback SetCursorPos is exact 20/20. Documented in P2 script note.
  - pywinpty spawn(appname, cmdline:str) — cmdline is a single string, not a list (learned from docstring).
  - uvicorn 0.55 blocks SIGINT if two servers install handlers; P8 subclasses Server with a nullcontext
    capture_signals(). We will reuse that pattern for the real two-listener server (T12).
  - mss 10.x: use `mss.MSS()` (the `mss.mss()` alias is deprecated).

## T04
- (a) Approach: single `main.py` with argparse + tiny `lumadesk/__init__.py`; pyproject for metadata/ruff.
- (b) Alternative: click/typer — rejected, stdlib argparse is enough (D23, ponytail).
- (c) New files: main.py, lumadesk/__init__.py, pyproject.toml, LICENSE — required by T04.
- (d) Could be wrong: pyproject references packages that don't exist yet; fine, only metadata.

## T05
- (a) Approach: settings spec (default+lo+hi+kind) in config.py; Database in db.py with WAL + one
      connection + threading.Lock; settings cached and refreshed on every write.
- (b) Alternative: SQLAlchemy — rejected, stdlib sqlite3 is enough for this schema.
- (c) New files: lumadesk/config.py, lumadesk/db.py, tests/test_config_db.py.
- (d) Could be wrong: cache drift if another process writes the DB. Single-process design (D22) makes
      that impossible; documented.

## T06
- (a) Approach: auth.py holds Argon2 params + password/username policy + user CRUD + first-run.
- (b) Alternative: separate users.py — rejected, it would be a tiny file (D "merge modules if tiny").
- (c) New files: lumadesk/auth.py, tests/test_auth_users.py. main.py extended to open the DB.
- (d) Could be wrong: writing plaintext password somewhere (logs/DB). Proved with a byte scan of the
      whole data dir: password absent, `$argon2id$` present (memory/evidence/T06.txt).
- Note: dummy hash is lazy (function) so --help does not pay 55 ms.

## T07
- (a) Approach: netinfo.py pure functions (classify/candidates/mark_primary) + psutil collector.
- (b) Alternative: shell out to `ipconfig` — rejected, non-portable and untestable.
- (c) New files: lumadesk/netinfo.py, tests/test_netinfo.py. Banner (T09) will consume it.
- (d) Could be wrong: missing real adapter naming variants. Test caught "VirtualBox Host-Only" ->
      added `virtualbox` to the virtual-adapter regex.

## T08
- (a) Approach: tunnels.py with injectable `fetch` (ngrok API) and injectable Popen/sleep, so unit
      tests need no network; cloudflared hostname parsed from log lines (only viable source without
      installing it, per D20).
- (b) Alternative: pyngrok library — rejected, it is an extra dependency; plain urllib is enough.
- (c) New files: lumadesk/tunnels.py, tests/test_tunnels.py.
- (d) Could be wrong: ngrok API shape. Verified against the real ngrok 3.39.13 failure log; the API
      returned nothing because no credential, so port-match logic is covered only by mocks
      (MANUAL-PENDING M1).

## T09
- (a) Approach: banner.py pure renderer + check_health(); main wiring comes when the server exists (T12).
- (b) Alternative: print inside main.py — rejected, keeps main.py tiny and the banner testable.
- (c) New files: lumadesk/banner.py, tests/test_banner.py.
- (d) Could be wrong: self-check against own LAN IP can fail due to firewall even if the server works.
      Proved the real PASS and FAIL paths with a live uvicorn /healthz on port 8790
      (memory/evidence/T09.txt) — FAIL correctly prints the netsh hint.

## T10
- (a) Approach: extend auth.py (not a new module) with a 2-worker ThreadPoolExecutor + asyncio
      semaphore(2), a pure LoginThrottle dataclass, and async authenticate().
- (b) Alternative: run hashing directly in the handler — rejected: blocks /healthz (D4, T10 accept).
- (c) Existing file extended (auth.py) — no new module.
- (d) Could be wrong: semaphore shared across event loops (tests use asyncio.run repeatedly).
      It is created lazily and asyncio.Semaphore binds the loop at await time in 3.12; proven by
      the 7 passing tests. Measured: max loop gap 24 ms during 50 parallel logins.

## T11
- (a) Approach: sessions.py SessionManager owns JWT + sessions table; clock injectable.
- (b) Alternative: store sessions only in memory — rejected, survives restart and is auditable (D5).
- (c) New files: lumadesk/sessions.py, tests/test_sessions.py.
- (d) Bug found: PyJWT validated `exp` against the real wall clock, so a fake-clock token looked
      expired. Fix: decode with verify_exp=False and enforce exp against the manager clock.
      Re-test: 16/16 pass.

## T12
- (a) Approach: server.py holds AppContext + both apps + QuietServer + find_free_port; main.py wires
      the real runtime (two listeners, banner, tunnel, Ctrl+C).
- (b) Alternative: separate public.py/admin.py — rejected, shared middleware/cookie helpers.
- (c) New files: lumadesk/server.py, web/{login,viewer,admin}.html, web/static/*, tests/test_server.py.
- (d) Bugs found by the live smoke (not by unit tests):
  - WebSocket Origin compared with rsplit(":",1) turned "http://localhost:8765" into
    "http://localhost". Fixed with urlsplit().hostname.
  - WS handler raised WebSocketDisconnect on close; now caught.
  - health self-check blocked the event loop because urllib is sync inside an async function;
    fixed with asyncio.to_thread (banner now correctly shows PASS).
  - Derived from P8: QuietServer.capture_signals() override is mandatory for two listeners.
- (e) Test caveat: starlette TestClient dials ws://testserver, so WS tests use origin
      http://testserver (documented in the test file).

## T13
- (a) Approach: login response returns `redirect` computed by a pure `safe_next()` allowlist;
      login.js forwards `?next=`; /login redirects to / when already signed in.
- (b) Alternative: server-side form POST + 303 — rejected, JSON keeps the page CSP-clean and
      the client shows inline errors.
- (c) Existing files extended (server.py, login.js, tests). No new module.
- (d) Could be wrong: open redirect. safe_next rejects scheme, "//", backslash, CR/LF; covered by
      11 bad-input parametrized cases + a live 200/redirect "/" proof.

## T14
- (a) Approach: SessionHub (jti -> sockets) + per-socket expiry watcher (1 s) + app-lifespan sweeper
      (5 s). ping => pong only; still_here/activity => touch().
- (b) Alternative: browser-only countdown timer — rejected, server must enforce (client clock lies).
- (c) New: tests/test_timeouts.py; WS dialog added to viewer.html/viewer.js.
- (d) Doubts found and fixed:
  - TestClient only runs the lifespan when entered as a context manager; without it the sweeper
    never started (test fell through to the 30 s watcher). Fixture now enters the client.
  - The watcher called verify() first, which deletes the expired row, so the idle branch never ran
    and no audit event was written. Now the stored row is checked before verify().
- (e) Proved live: pings leave last_activity untouched; expiring 2,1,0 then close 4000 at +3.5 s;
    0 sessions left; audit has session_expired.

## T15
- (a) Approach: admin REST API on the localhost listener (settings/users/sessions); the UI builds
      its form from a /api/settings spec payload, so bounds live in one place (config.SETTINGS_SPEC).
- (b) Alternative: HTML form posts — rejected, no inline JS under the CSP and JSON errors are clearer.
- (c) New: tests/test_admin.py; rewritten web/admin.html + web/static/admin.js; SessionHub shared via
      AppContext so a revoke closes the live socket immediately.
- (d) Doubts: mutation CSRF (needs X-RL-Admin + exact Origin on POST/PUT/DELETE), last-user deletion
      (blocked), duplicate user (409), password reset also revokes that user's sessions.
- (e) Live proof: out-of-bounds 400s, unknown key, missing header / foreign origin 403, user CRUD,
      login, session list/revoke, disconnect_all, audit events. Screenshot MANUAL-PENDING (M4).

## T16
- (a) Approach: audit stays in SQLite; admin gets /api/audit (paged by id), /api/audit/export.csv and
      /api/audit/prune; pruning runs at startup and hourly in the sweeper using log_retention_days.
      Operational log is a rotating file (1 MB x 3) via lumadesk/logging_setup.py.
- (b) Alternative: log-only audit (no DB) — rejected, DB query/filter/export is trivial and WAL keeps
      it cheap.
- (c) New: lumadesk/logging_setup.py, tests/test_audit.py; DB.prune_audit; audit panel in the admin UI.
- (d) Doubts: secret leakage. The login/audit paths never receive a hash or token, and the test scans
      the raw SQLite bytes + log bytes for all passwords and the live JWT — none present.
- (e) Live proof + memory/evidence/T16-audit.csv; prune removed a planted 5-day-old row at a 1-day
      retention window.

## T17
- (a) Approach: one daemon thread owns mss (created inside the thread, D12) -> sampled-hash change
      detection -> Pillow BGRX decode -> bilinear downscale to max_width -> JPEG -> one-slot buffer.
      Viewers==0 makes the thread sleep (50 ms poll) so idle CPU is ~0. Adaptive scale lowers the
      effective fps when a frame takes longer than the budget.
- (b) Alternative: capture in the asyncio loop — rejected, mss grab blocks 40-60 ms here.
- (c) New: lumadesk/capture.py, tests/test_capture.py; main starts/stops the engine and prints the
      platform notice.
- (d) Doubts found:
  - "frames" counted skipped iterations too (identical-frame test showed 14 instead of 1). Now only
    successful encodes increment frames; skips have their own counter.
  - Hashing the full 8 MB raw took ~10 ms; now every 32nd byte (0.9 ms) with blake2b.
  - Measured on this session: grab 40-55 ms, frombuffer 8 ms, resize 32 ms, JPEG 5 ms, so 12 fps is
    not reachable here; adaptive scale settles at ~0.44 (5.7 fps). Documented, not a code bug.
- (e) Evidence T17.txt + T17-frame.jpg: 30 s active (169 frames, 5.69 fps, encode 49.5 ms, CPU ~40%),
  5 s idle (0 frames, CPU 0-1.6%), Wayland/headless/macOS notice text.

## T18
- (a) Approach: per-socket pump polls engine.latest() every 20 ms and sends header JSON + binary JPEG
      only when seq advances (latest-wins, no queue build-up). Viewer draws to canvas and overlays the
      cursor from the header; fps/q/KB shown in the toolbar.
- (b) Alternative: pushing from the capture thread via call_soon_threadsafe — rejected, the 20 ms
      poll is simpler and naturally coalesces frames for slow clients.
- (c) New: tests/test_streaming.py; rewrote web/static/viewer.js + viewer.html; Frame header now
      carries q and kb; engine exposes viewers.
- (d) Doubts: viewer limit enforced before accept (close 1013); viewer count decremented in finally and
      pushed to engine.set_viewers, so capture stops when the last viewer leaves.
  - Existing timeout tests had to skip the new no_capture notice (helper _next_of).
  - CSP blocks Playwright wait_for_function (eval); polls text instead. State label "streaming" is set
    on the first drawn frame.
- (e) Real Chromium proof: memory/evidence/T18-viewer.png (1280x720, q60, 6-8 fps, cursor overlay).

## T19
- (a) Approach: input_ctl.py owns a strict schema (normalised 0..1 coords, button names, wheel
      bounds, printable single chars, KeyboardEvent.code whitelist, combos of <=4 keys) and a thin
      pynput injector; server rejects with {"type":"rejected","reason":...} before any injection;
      viewer.js maps pointer/key events and throttles moves to 30 Hz.
- (b) Alternative: send raw pixel coords — rejected: the viewer may show a scaled frame, so the
      server maps normalised coords onto the frame's monitor rect (D14).
- (c) New: lumadesk/input_ctl.py, tests/test_input.py; viewer toolbar + key handling.
- (d) Bugs found by the live proof (unit tests were green):
  - `Controller.Button` does not exist on real pynput; clicks were rejected with inject_failed.
    Fixed by falling back to the module-level `pynput.mouse.Button`; regression test added.
  - Move followed by a separate down/up raced: the click fired at the previous cursor position.
    Down/up messages now carry x,y and the injector warps + presses in one action.
  - Probe window coords are logical (Tk) while injection is physical (DPI-aware process):
    compare targets with the 1.25 scale on this 125% display.
- (e) Live proof memory/evidence/T19.txt + T19-input.png: four probe corners hit within 2 px and
      "hello lumadesk 123" arrived exactly; view_only and non-controller sessions are covered by
      tests; Ctrl+Alt+Del is impossible (not synthesizable, not whitelisted).

## main.py menu / venv bootstrap (follow-up after T19)
- (a) Approach: main.py no longer uses argparse. It prints a numbered menu (start, port, host,
      tunnel, data dir, info, exit) and keeps the settings in a RunConfig dataclass. Before any
      third-party import it checks `importlib.util.find_spec` for the runtime modules and, when the
      current interpreter lacks them, re-runs itself with `.venv\Scripts\python.exe`.
- (b) Alternative: keep flags and tell the user to call the venv python — rejected: the user ran
      `python main.py` and got ModuleNotFoundError; a menu is also what was requested.
- (c) New: tests/test_main.py; main.py rewritten; banner warning and SPEC/needs-user wording no
      longer mention --tunnel.
- (d) Bug found: `os.execv` on Windows mangled the re-exec (the venv python received a bad path and
      the menu never started). Replaced with `subprocess.run([venv, main.py])` + exit with its code.
- (e) Live proof memory/evidence/main-menu-run.txt + main-menu-login.png: driven through the menu
      (data dir + port), server ready, healthz/viewer/admin/login all 200, from both the venv and
      the plain `python` command (auto re-exec).

## T19b chat + full-duplex audio
- (a) Approach: a LinkHub on the server relays only. Host sockets arrive on the admin listener
      (/ws/host, localhost-only, host+origin checked); viewer sockets are the existing public /ws.
      Chat is broadcast to both roles; WebRTC offer/answer/candidate is relayed to the opposite
      role. Audio is one RTCPeerConnection with both microphones, so it is full duplex and never
      touches the server.
- (b) Alternative: a separate audio WebSocket carrying PCM — rejected: WebRTC already handles
      echo, jitter and codecs, and the server stays a thin relay.
- (c) New: web/static/link.js (shared chat+audio client), tests/test_link.py; admin.html/viewer.html
      panels, admin.js host socket, viewer.js routing, style.css chat layout.
- (d) Bugs found by the live two-browser proof:
  - The admin app never mounted /static, so the host page loaded unstyled with dead JS (404 JSON).
    Mounted StaticFiles before the routes; added a test for the three assets.
  - link.js presence was sent before "hello", breaking every existing viewer test's first frame.
    Hello/no_capture now go first, then presence.
  - viewer.js's global keydown injected chat typing into the remote machine and swallowed Enter,
    so chat never submitted. It now ignores INPUT/TEXTAREA/contenteditable targets.
  - The viewer must not auto-open the mic when the host offers; the offer is stored and shown as
    "click Enable audio", and processed after that click.
- (e) Live proof memory/evidence/sites-chat-audio.txt + host-console.png + viewer-chat.png: both
      pages 200 with no console errors, video streaming, host sees "viewer connected", chat in both
      directions, WebRTC state connected with audio bytesReceived > 0 on both sides.
- (f) Status-display fix: presence updates only touch the audio status once audio has been enabled,
      otherwise a connected viewer made an idle page read "audio: viewer online". Verified in the
      user's Chrome: both tabs read "audio: off" after reload, then "audio: connected" after both
      mic permissions were allowed. Full live-extension log: memory/evidence/live-browser-extension.txt.

## T20 approval flow + toggle UI (real-user audit)
- (a) Approach: an unapproved session is a first-class state. The server exposes GET /api/session
      and POST /api/sessions/{jti}/approve; the viewer shows a waiting card and polls; the host
      console lists pending rows with an Approve button. Toggles become real switches with On/Off.
- (b) Alternative: auto-approve at login when unattended is off — rejected: it silently drops the
      consent step that D10 requires.
- (c) New: none; changed server.py, viewer.html/js, admin.html/js, link.js, style.css; tests in
      test_admin.py and test_server.py.
- (d) Bugs found:
  - Fresh-install dead end: pending session looped / <-> /login forever. There was no approve
    endpoint and no UI. Browser reported 1006 (handshake refused before accept), while viewer.js
    only handled 1008, so even a waiting state was impossible.
  - Toggle state was invisible (native checkboxes on a dark theme) and labels were raw keys.
  - Audio button never reflected that audio was on.
- (e) Proof: memory/evidence/flow-audit.txt + flow-waiting-approval.png +
      flow-host-toggle-approve.png + flow-host-live-audio.png. 16/16 checks pass with fresh
      defaults, plus a live extension pass (pending badge, Approve, viewer auto-reload to streaming).
