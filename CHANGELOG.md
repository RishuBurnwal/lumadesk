# Changelog

All notable changes to Lumadesk are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/) and the project uses semantic versioning.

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