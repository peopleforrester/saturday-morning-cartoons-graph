# Decisions

## 2026-12-10 · No E2E command yet (#1)

The repo holds a README and a LICENSE and no graph code, so its tests are
convention tests in `tests/test_repo.py`, run with the standard library's
unittest and no dependencies: `python3 -B -m unittest discover -s tests`.
Nothing here talks to Relate, a browser or any network service, so
AGENTS.md declares no `E2E command:`. Declare one when the graph build or
its queries gain tests that need a running Relate database.

## 2026-12-10 · E2E command not applicable (#2)

Checked again for #2: the only tests are the standard-library convention
tests in `tests/test_repo.py`, which read README.md, LICENSE, AGENTS.md and
file headers from the checkout. No test drives a browser, a Relate database
or any other real service, so there is nothing for a heavy gate to run and
AGENTS.md still declares no `E2E command:` line; `main` stays gated on the
`Test command:` alone. The trigger for declaring one is unchanged from #1:
the first test that needs a running Relate database.
