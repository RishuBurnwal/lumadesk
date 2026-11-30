# Changelog

All notable changes to Lumadesk are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/) and the project uses semantic versioning.

## [0.2.3] - 2026-11-30

### Added

- **Tunnel install works without winget.** If `winget` is missing or the package install fails,
  Complete setup and the per-tunnel screen download the official ngrok/cloudflared Windows binary
  into `<data dir>\bin` and use it directly. Version detection and tunnel start resolve that
  managed binary too, so nothing else needs to be on PATH.
- Setup asks for the ngrok authtoken right after installing and applies it with
  `ngrok config add-authtoken` (the token is also kept in `tunnels.json`, never printed).
- Tests for the download fallback, managed-binary lookup and dual-failure reporting.

### Changed

- The install prompt no longer says "with winget" and passes the data dir so a download fallback
  is possible.

## [0.2.2] - 2026-11-29

### Changed

- **Reverted the automatic keyboard/trackpad detection.** Tapping the screen no longer opens a
  keyboard and no longer switches input modes; the canvas is always the exact mouse.
- New **Trackpad** hot key opens a floating, bordered trackpad pad that behaves like real
  hardware: one-finger relative drag, tap to left-click, two-finger tap to right-click,
  two-finger drag to scroll, and hold-then-drag keeps the left button down (drag and drop).
  `Left click` and `Right click` buttons are included.
- New **Keyboard** hot key opens a focused remote keyboard pad; characters, Backspace, Enter, Tab,
  Escape, Delete and arrows go to the host (the phone keyboard opens from this pad only).

### Added

- **Launch as administrator** dropdown next to the shell dropdown (with a `>_` icon and friendly
  shell names). Windows uses built-in sudo (inline); macOS/Linux use sudo, falling back to pkexec.
  When elevation is unavailable the terminal explains why instead of failing silently.

### Fixed

- Trackpad/Keyboard toolbar buttons were caught by the special-key handler and sent an empty key.
- `[hidden]` was overridden by flex panels, so hidden terminal/trackpad panels could intercept
  clicks.

## [0.2.1] - 2026-11-29

### Added

- **Trackpad mode for phones**: auto-detects a real pointer. With a mouse the screen behaves
  exactly like a mouse; without one, a one-finger drag moves the cursor relatively, a tap clicks,
  a long press right-clicks, a two-finger drag scrolls and a two-finger tap right-clicks.
  The mode can be forced to `mouse` or `trackpad`.
- **Phone keyboard**: tapping the screen focuses a hidden input so the phone's software keyboard
  opens and its keys, Backspace, Enter and arrows are sent to the host. A physical keyboard is
  detected on desktop and used directly. `Keys` can be forced to `phone` or `physical`; a
  `Keyboard` button opens/closes the software keyboard.
- Both choices are remembered per browser.

### Fixed

- Mouse-wheel scrolling was inverted; the wheel now follows the browser's scroll direction.
- Relative cursor movement is validated (`move_rel`, at most one screen per event) and clamped to
  the captured monitor.

## [0.2.0] - 2026-11-29

### Added

- **Tree menu**: 1 start, 2 complete setup, 3 fetch/update from the repo, 4 tunnel settings,
  5 network/data settings, 6 version. Similar actions are grouped one level deeper.
- **Complete setup** creates the venv, installs `requirements.txt`, asks which tunnel to install
  (skip / ngrok / cloudflared), runs `winget` when allowed, and stores the token. A brand-new
  checkout with no venv offers this setup before importing any third-party module.
- **Repo update**: SHA256-compares every product file with the live GitHub archive, lists new and
  changed files, asks `y/N`, and writes only after confirmation. Tests, memory and data directories
  are never touched.
- **Tunnel settings**: per-provider screen for set/update token, install, on/off and verify, a
  default tunnel choice, and a start-time resolver that uses the single installed tunnel or asks
  when several are available. Verification runs before every start.
- **Client display name**: optional name on the login page (default `client`), shown in the host
  session table and live presence; chat carries both the name and the account.
- **Special keys**: Tab, Enter, arrows, Delete, Ctrl+C/V/Z/A and F11 buttons next to the existing
  Alt+Tab, Ctrl+Shift+Esc, Win and Esc; key combos may include single characters.
- Multiple named viewers are supported up to `max_viewers`, each with its own WebRTC peer.

## [0.1.0] - 2026-11-29

First release: lightweight, self-hosted, browser-based remote support.

### Added

- Numbered startup menu with a self-bootstrapping venv and a three-URL banner
  (Local / Network / Tunnel / Admin) with a firewall self-check.
- Password auth with Argon2id, first-run admin creation (console or env vars), progressive login
  delay, and timing-safe unknown-user handling.
- JWT sessions with a server-side revoke list, idle and absolute expiry, a "Still there?" warning,
  and a sweeper that kicks expired sockets.
- Two listeners: a public viewer app and a loopback-only admin console with settings, users,
  sessions (approve/revoke/disconnect all), and an audit log with CSV export and retention.
- Live screen view (JPEG over WebSocket), cursor overlay, adaptive fps/quality, latest-frame-wins
  backpressure, and a hidden-tab pause.
- Remote mouse, keyboard and scroll with schema validation, coordinate mapping and view-only mode.
- Consent flow: pending sessions wait for host approval; revoke ends the viewer immediately.
- Full-duplex WebRTC audio with STUN/TURN configuration, one peer connection per viewer.
- Chat between the host console and viewers.
- Terminal tab: whitelisted ConPTY/pty shells, per-user `can_shell`, host `shell_enabled` switch,
  vendored xterm.js, and process-tree kill on close.
- Clipboard relay with optional auto-sync (secure-context gated).
- HTTP file transfers up to 50 MB with SHA256 integrity and direction-isolated downloads.
- Security hardening: strict CSP and header set, Host/Origin checks, admin CSRF header, WebSocket
  per-IP cap and rate limit.
- Docs: README, SECURITY, CONTRIBUTING, CODE_OF_CONDUCT, VENDOR, this changelog.
- CI: ruff + bandit + pytest on Ubuntu/Windows/macOS x Python 3.11/3.12 (xvfb on Linux), plus
  pip-audit.

### Known limitations

- Single-monitor capture; no capture on Wayland or headless Linux.
- Terminal is a single pane; TUI apps depend on xterm.js emulation.
- Clipboard requires a secure context (localhost or HTTPS).
- No bundled TURN relay; audio across strict NATs may need `LUMADESK_TURN_*` variables.

[0.1.0]: https://github.com/OWNER/lumadesk/releases/tag/v0.1.0