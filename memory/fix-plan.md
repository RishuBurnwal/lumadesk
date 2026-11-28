# Fix-plan / doubt-check notes (per task)

## T01
- (a) Approach: probe env with a Python script (avoids cmd quote escaping), capture to tools-status.md.
- (b) Alternative: inline cmd/powershell with quotes — rejected because the Cmd tool escapes `"` to `\"`.
- (c) New files: SPEC.md, TASKS.md, memory/*.md — all mandated by the prompt. No code files yet.
- (d) Could be wrong: python 3.15 default may hide wheel problems; mitigated by choosing 3.12 venv in T02.
