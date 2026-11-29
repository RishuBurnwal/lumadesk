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
