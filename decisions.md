# Decisions

## 2026-12-10 · No E2E command yet (#1)

The repo holds a README and a LICENSE and no graph code, so its tests are
convention tests in `tests/test_repo.py`, run with the standard library's
unittest and no dependencies: `python3 -B -m unittest discover -s tests`.
Nothing here talks to Relate, a browser or any network service, so
AGENTS.md declares no `E2E command:`. Declare one when the graph build or
its queries gain tests that need a running Relate database.
