# saturday-morning-cartoons-graph
1980s US Saturday morning cartoons: shows, studios, networks, air years and the voice actors who link them. A Relate showcase.

The graph has 248 shows, 1,282 people, 2,059 characters, 228 studios and 8,856 relationships,
built from English Wikipedia and shipped as a single-file [Relate](https://relatedb.ai/) store,
[`data/cartoons.rl`](data/cartoons.rl), that opens with no server.

## Data source

[`scripts/cartoons_graph.py`](scripts/cartoons_graph.py) builds the graph from Wikipedia's
MediaWiki API, reading two sets of pages.

- the ten "United States network television schedule (daytime)" pages from 1980–81 to
  1989–90: every show each season lists under ABC, CBS and NBC, and whether it sat in the
  Saturday morning block;
- every page in "Category:1980s American animated television series" (two levels of
  subcategories) and "Category:First-run syndicated animated television series" whose
  infobox or debut category puts its run in 1980 to 1989.

The builder takes each show's studios, distributors, creators, developers, composers,
source work and its maker, genres, networks, voice actors and their characters from the
infobox and cast section. The build drops non-animated shows, season pages and episode lists.

```bash
python3 scripts/cartoons_graph.py build    # writes data/graph.json; standard library only
```

The build sends about 50 requests (49 on 2026-12-15) at one per second, with backoff when Wikipedia refuses,
and caches every response under the gitignored `tmp/wikipedia/`, so a rebuild reads the
cache. Delete that folder to read the current revisions. It prints progress per batch and
fails with a message, never a partial file, when a schedule page is missing or no show
survives the filters.

```bash
python3 scripts/cartoons_graph.py rebuild  # rewrites data/graph.json from the revisions it records
```

The rebuild reads the schedule and show revision ids that `data/graph.json` records, fetches
those exact revisions and runs the build's steps on them in the build's order, so a parser
change lands with a diff that holds only that change. With an unchanged parser it writes the
committed file byte for byte; an end-to-end test checks this. It keeps each show under its
recorded key, so a page renamed since the build (Vytor: The Starfire Champion was) maps back
by page id. It cannot add a show the recorded build left out, and it reads each page's
current categories and redirects, since the API serves neither for a past revision. It sends
about 20 requests (19 on 2026-12-28) and prints progress per batch.

## Graph model

Every node has a unique `key` (the Wikipedia page title, or a constructed key below) and a
`name` (the title without its disambiguator, so `The Smurfs (1981 TV series)` is named
`The Smurfs`).

| Label | Count | Properties besides `key` and `name` |
|---|---|---|
| `Show` | 248 | `url` and `revid` (the page and revision read), `first_year`, `last_year`, `episodes`, `seasons`, `syndicated` |
| `Person` | 1,282 | voice actors, creators, developers and composers |
| `Character` | 2,059 | keyed by its own page when the cast list links one, else `<name> @ <show key>`, so two unrelated characters with one name never merge; a link to a section of a page, such as a list of characters, counts as no link, and so does a page one show links under unrelated names, such as Bebop and Rocksteady |
| `Studio` | 228 | production companies and distributors |
| `Source` | 90 | the work a show is based on: a toy line, comic or book |
| `Maker` | 104 | who made the source work: Hasbro, Mattel, Charles M. Schulz |
| `Genre` | 57 | infobox genres, with "animated" dropped since every show is |
| `Network` | 22 | broadcasters, with first-run syndication as `Syndication` |
| `Season` | 10 | `1980–81` to `1989–90`, with `start_year` |

| Relationship | Count | Properties |
|---|---|---|
| `(:Person)-[:VOICED_IN]->(:Show)` | 2,121 | `source` |
| `(:Person)-[:VOICES]->(:Character)` | 2,126 | `shows` (show keys), `source` |
| `(:Character)-[:APPEARS_IN]->(:Show)` | 2,098 | `source` |
| `(:Person)-[:CREATED]->(:Show)` | 185 | `source` |
| `(:Person)-[:DEVELOPED]->(:Show)` | 143 | `source` |
| `(:Person)-[:COMPOSED_FOR]->(:Show)` | 359 | `source` |
| `(:Show)-[:PRODUCED_BY]->(:Studio)` | 539 | `source` (the builder also writes `DISTRIBUTED_BY`; this build has none) |
| `(:Show)-[:BASED_ON]->(:Source)` | 102 | `source` |
| `(:Source)-[:MADE_BY]->(:Maker)` | 121 | `source` |
| `(:Show)-[:HAS_GENRE]->(:Genre)` | 385 | `source` |
| `(:Show)-[:AIRED_ON]->(:Network)` | 281 | `source` from the infobox; `seasons` and `saturday_morning` from the schedules |
| `(:Show)-[:AIRED_IN]->(:Season)` | 335 | `network`, `saturday_morning` |
| `(:Show)-[:RELATED_TO]->(:Show)` | 61 | `source` |

**Provenance.** Each `Show` carries the page `url` and the `revid` it was built from, and
every relationship read from a show page carries that page as `source`. Schedule facts
(`AIRED_IN`, and `seasons` on `AIRED_ON`) come from the schedule pages, whose titles and
revision ids are in `graph.json` under `provenance.schedules`.

**Known gaps.** The cast parser reads bulleted cast lists, so a show whose cast is a table
or prose has voice actors from its infobox and no characters. A group page is only seen as one
when a show links two of its members, so a show that links only Bebop, as
`[[Bebop and Rocksteady|Bebop]]`, keys Bebop by that page. A show whose
`based_on` only describes its source, such as `[[List of Scooby-Doo characters|Characters]]`,
has no `Source`, so its makers (Hanna-Barbera, or Kevin Eastman and Peter Laird for Teenage
Mutant Ninja Turtles) go unrecorded.

## The Relate store

[`data/cartoons.rl`](data/cartoons.rl) is `graph.json` written into one Relate file, with a
uniqueness constraint on `key` for each label. The export uses the `relate-db` Python
client, pinned to 1.6.0 for the reasons in [decisions.md](decisions.md).

```bash
uv run --no-project --with relate-db==1.6.0 python3 scripts/cartoons_graph.py export
```

It builds a fresh store beside `data/cartoons.rl`, checks that its node and relationship
counts equal `graph.json`'s, and only then replaces the committed file. It takes under a
second. The store's bytes differ on each export, so compare contents, not hashes.

Open it read-only, so the committed file is left byte for byte as it was:

```python
import relate

conn = relate.connect("data/cartoons.rl", read_only=True)
conn.execute("MATCH (s:Show) RETURN count(s) AS shows").fetchall()   # [{'shows': 248}]
```

The `relate` CLI opens the same file with `--database data/cartoons.rl --read-only`. Every
label has a `key` constraint, and `relate push` merges on a store's constraint keys, so the
store is ready to push to a Neo4j or AuraDB database; this repo's tests do not run the CLI
or a push.

## Sample queries

Each query below runs against `data/cartoons.rl`; the end-to-end tests run every one.

Query 1 lists the busiest voices of the decade.

```cypher
MATCH (p:Person)-[:VOICED_IN]->(s:Show)
RETURN p.name AS actor, count(s) AS shows
ORDER BY shows DESC, actor
LIMIT 10
```

Frank Welker leads with 81 shows, then Peter Cullen (36), Don Messick (35) and Michael
Bell (30).

Query 2 ranks pairs of shows by their shared voice actors.

```cypher
MATCH (a:Show)<-[:VOICED_IN]-(p:Person)-[:VOICED_IN]->(b:Show)
WHERE a.name < b.name
RETURN a.name AS show, b.name AS other, count(p) AS shared_voices
ORDER BY shared_voices DESC, show, other
LIMIT 10
```

*The Flintstone Kids* and *The Smurfs* share 17; *G.I. Joe* and *The Transformers* share 9.

Query 3 gives each network's Saturday morning lineup for the 1985–86 season.

```cypher
MATCH (s:Show)-[a:AIRED_IN]->(:Season {start_year: 1985})
WHERE a.saturday_morning
RETURN a.network AS network, count(s) AS shows, collect(s.name) AS saturday_lineup
ORDER BY network
```

Query 4 ranks the studios by show count.

```cypher
MATCH (s:Show)-[:PRODUCED_BY]->(st:Studio)
RETURN st.name AS studio, count(s) AS shows
ORDER BY shows DESC, studio
LIMIT 10
```

Hanna-Barbera leads with 55, then DIC Entertainment (33) and Marvel Productions (25).

Query 5 lists the shows based on Hasbro, Mattel and Tonka toy lines.

```cypher
MATCH (s:Show)-[:BASED_ON]->(:Source)-[:MADE_BY]->(m:Maker)
WHERE m.name IN ['Hasbro', 'Mattel', 'Tonka']
RETURN m.name AS toy_maker, collect(DISTINCT s.name) AS shows
ORDER BY toy_maker
```

Query 6 finds characters in three or more shows, with their voice actors.

```cypher
MATCH (c:Character)-[:APPEARS_IN]->(s:Show)
WITH c, count(s) AS shows
WHERE shows > 2
MATCH (p:Person)-[:VOICES]->(c)
RETURN c.name AS character, shows, collect(DISTINCT p.name) AS voiced_by
ORDER BY shows DESC, character
LIMIT 10
```

Query 7 traces one fact to its Wikipedia page and revision.

```cypher
MATCH (:Person {name: 'Peter Cullen'})-[r:VOICED_IN]->(s:Show {name: 'The Transformers'})
RETURN s.url AS page, s.revid AS revision, r.source AS fact_from
```

## Tests

- `python3 -B -m unittest discover -s tests`: the builder's parsing and graph derivation on
  trimmed real wikitext, the export statements, the committed `graph.json`'s shape and these
  README tables. Standard library only, no network.
- `uv run --no-project --with relate-db==1.6.0 python3 -B -m unittest discover -s e2e`: a real
  export into a scratch store, the committed store against `graph.json`, every query above,
  and one live Wikipedia schedule page through the parser. Needs the network and fails when
  `relate-db` or Wikipedia is missing.

## License

The code is Apache 2.0 ([LICENSE](LICENSE)). The facts in `data/graph.json` and
`data/cartoons.rl` derive from English Wikipedia under the
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) license; each show's `url` and
`revid` name its source article and revision. The builder's origin is
peopleforrester/neo4j-learning at commit `d7309d5`.
