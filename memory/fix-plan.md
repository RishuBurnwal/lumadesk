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
