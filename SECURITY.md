# Security policy

## Reporting a vulnerability

Please do **not** open a public issue for security problems. Use GitHub's private vulnerability
reporting ("Security" tab -> "Report a vulnerability") or email the maintainer listed in the
repository profile. Include a description, steps to reproduce, the affected version, and any proof
of concept. You will get an acknowledgement within a few days; coordinated disclosure is preferred.

Only the latest release is supported with security fixes.

## What Lumadesk protects and how

| Area | Measure |
| --- | --- |
| Passwords | Argon2id (`time_cost=2, memory_cost=19456`), constant-time verify, dummy hash for unknown users |
| Sessions | JWT HS256 in an HttpOnly/SameSite=Lax cookie **and** a server-side row; revoke works immediately |
| Expiry | Idle timeout (default 15 min) + absolute lifetime (default 12 h); a "Still there?" warning precedes idle logout |
| Login abuse | Progressive per-(user, IP) delay, global per-minute cap, no lockout (so an admin cannot be locked out) |
| Transport | Security headers on every response: strict CSP, `X-Frame-Options: DENY`, nosniff, COOP, Permissions-Policy, HSTS on HTTPS |
| Admin listener | Bound to `127.0.0.1`, Host allow-list, `X-RL-Admin` header + Origin check on every mutation |
| WebSockets | Valid session cookie, Origin+Host check, per-IP connection cap, message rate limit |
| Input | Schema-validated messages, view-only enforcement, only an approved controller can inject |
| Terminal | Fixed shell whitelist (a name, never a command line), per-user permission, off by default, process-tree kill on close |
| Files | 50 MB cap, one directory per transfer, SHA256 recorded, direction-isolated downloads, sanitised names |
| Secrets | JWT secret in `secret.key` (data dir, `0700` where supported); passwords and tokens never logged |

## What was tested (v0.2.0)

A real, scripted attack pass was run against a live server; every attempt was blocked. The full
transcript is kept on the development branch. It covered:

- unauthenticated HTTP and WebSocket access, `/admin` on the public port
- JWT tampering, `alg=none`, expired tokens, revoked tokens
- admin CSRF (missing `X-RL-Admin`), foreign `Origin`, foreign `Host`
- stored XSS via the audit actor field, path traversal on static files, open redirect in `next`
- username enumeration timing, repeated wrong passwords, plaintext secrets on disk

`bandit` (0 issues) and `pip-audit` (no known vulnerable dependencies) run in CI.

## Known limitations

- Plain HTTP on a LAN is unencrypted. Use a tunnel with TLS, or run behind a reverse proxy, when
  you need confidentiality on the wire.
- A malicious **viewer** with terminal permission and control can do whatever the host's user can
  do in that shell. Only grant `can_shell` to people you trust.
- The tool does not defend against a compromised host machine, a malicious browser extension, or a
  user who approves the wrong session.
- File transfers are stored on the host's disk under the data dir until the operator removes them.
- Wayland blocks screen capture by design; Lumadesk does not try to bypass the compositor.