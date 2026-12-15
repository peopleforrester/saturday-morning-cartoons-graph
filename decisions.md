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

## 2026-12-15 · The cartoons graph builder moves here from neo4j-learning (#4)

`scripts/cartoons_graph.py` came from peopleforrester/neo4j-learning at
`d7309d5`, with its tests rewritten for unittest so the Test command runs
them without pytest. The build logic is unchanged; the paths are this
repo's (`data/graph.json`, the response cache in the gitignored
`tmp/wikipedia/`) and the User-Agent names this repo. A build from this
checkout on 2026-12-15 wrote the issue's counts exactly: 248 shows, 1,280
people, 2,047 characters, 229 studios and 8,840 relationships.

`data/graph.json` is committed (2.9 MB), so the Relate store, the README's
tables and the tests rest on one fixed dataset and a fresh checkout needs no
network. Its facts are CC BY-SA 4.0 from Wikipedia, which the README says
beside the Apache 2.0 code license.

The Neo4j `load` command was not carried over. It needed the `neo4j` driver,
which this repo does not use; the showcase is Relate, and a Relate store
reaches Neo4j or AuraDB with `relate push`. The `export` command took its
place.

## 2026-12-15 · relate-db pinned to 1.6.0, and the .rl store is committed (#4)

The export writes `data/cartoons.rl` with the `relate-db` Python client,
run through `uv run --no-project --with relate-db==1.6.0`, so the repo still
has no project file or installed dependency. PyPI listed 1.7.0 as newest on
2026-12-15, uploaded that day at 19:21 UTC; 1.6.0 (2026-12-08) is the
newest release at least a week old, which is the cooldown for new packages.
1.6.0 ran here on Python 3.15.2: `UNWIND $rows … MERGE … SET n += row.props`
loads, uniqueness constraints are created, and `read_only=True` opens leave
the file byte for byte unchanged. Raise the pin by editing `RELATE_PIN` in
the builder; a convention test holds the E2E command to it.

The store is committed (3.6 MB) because it is the showcase: a clone opens it
with no build step. Its bytes differ on every export even from the same
graph.json, so the tests compare its labels and relationship types with
graph.json, never a hash.

This adds the repo's `E2E command:`, the trigger the #1 and #2 entries
named: tests that need a real Relate store, plus one live Wikipedia read.
