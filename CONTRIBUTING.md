# Contributing to Lumadesk

Thanks for helping. Keep changes small and focused, and include the smallest test that proves the
change.

## Setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\python.exe -m pip install -r requirements-dev.txt
# POSIX:   .venv/bin/python -m pip install -r requirements-dev.txt
python main.py        # start from the menu
```

## Before you open a pull request

The published branch ships the product only; tests and CI live on the
`feat/initial-release` development branch. Work there, then run:

```bash
ruff check .
bandit -r lumadesk main.py
pytest tests -q
```

All three must pass. If a bandit finding is a false positive, add a pointed `# nosec <id>` with a
short reason on the exact line; do not disable a whole file.

## Style

- Python 3.11+, `from __future__ import annotations`, type hints on public functions.
- Standard library first; a new dependency needs a reason in the PR.
- Comments explain *why*, not *what*. Keep the existing D-number references in the code when you
  touch that logic.
- Frontend is plain ES modules-free JavaScript; no build step and no CDN at runtime. Vendored
  assets go in `web/vendor/` with a SHA256 entry in `VENDOR.md`.
- Security-relevant code (auth, sessions, input, terminal, files) must keep the existing gates and
  tests; add a test for every new path.

## Tests

`tests/` runs without a display except for the real-capture test, which is skipped off Windows.
Use the existing fixtures; prefer a fake (clock, engine, terminal) over a real GUI when possible.
Live proof scripts live in `memory/scratch/` while you work and their output is saved under
`memory/evidence/`.

## Commits

One logical change per commit. Write the subject in the imperative mood (`fix: ...`, `feat: ...`,
`docs: ...`). Explain the reasoning in the body when it is not obvious.

## Reporting bugs

Include the OS, Python version, the three URLs from the banner (redact addresses), and the steps
to reproduce. Security issues go to [SECURITY.md](SECURITY.md), not the public tracker.

By contributing you agree your work is licensed under the MIT license and that you will only test
against systems you are authorized to use.