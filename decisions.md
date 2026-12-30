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

## 2026-12-28 · graph.json rebuilt from the revisions it already records (#5)

The parser fix for #5 changes which keys a build writes, so `data/graph.json`
had to be rebuilt. A plain `build` with an empty cache reads each page's
current revision, and two weeks of Wikipedia edits would have mixed with the
fix in the diff. The rebuild instead fetched every show page and schedule
page at the `revid` the 2026-12-15 graph.json records, kept its 248 shows,
and ran the same `show_record`, `by_network` and `build_graph` steps in the
order `build` meets the shows. With the old parser that rebuild wrote a file
byte for byte equal to the committed graph.json, so every change in the
committed diff comes from the fix. The one-off script that did it is not
committed; the rebuild sent 54 API requests at one per second.

The fix holds links and footnote templates aside before a cast line is split
on commas, slashes and "and", skips links to a section of the same page
(`[[#Voice cast|See below]]`, which made the empty `Person` and `Source`
keys), and drops based_on words that describe a source instead of naming
one (`Characters`, `A concept`, `Part 1`). Counts moved to 2,044 characters,
107 sources, 92 makers and 8,827 relationships.

Reading the `{{based_on|...}}` and `{{basedon|...}}` spellings as templates
was tried and left out: it moves creators such as Jim Davis from `Source` to
`Maker`, but a value holding two templates (Defenders of the Earth, The Bugs
Bunny Show) then loses its second source, and the flat works and makers lists
would pair each maker with every work. The README's Known gaps lists it.

## 2026-12-28 · based_on pairs each template's works with its own makers (#18)

`based_on` now reads the `{{based on|...}}`, `{{based_on|...}}` and
`{{basedon|...}}` spellings, reads every template in a value, and returns
(work, makers) pairs, so each template credits its own makers only.
Defenders of the Earth gives Mandrake the Magician and The Phantom to Lee Falk
and Flash Gordon to Alex Raymond. A "by" inside a template's first argument
(Popeye and Son's `''Popeye'', <small>by E. C. Segar</small>`) splits the
same way as the untemplated "''Work'' by Maker" form, since it made E. C.
Segar a Source as well.

The rebuild followed the #5 method: every show and schedule page at the
`revid` the committed graph.json records, the shows met in the order `build`
meets them (sorted by the earliest title it requests: a schedule link or a
category member). With the old parser that rebuild wrote a file byte for byte
equal to the committed graph.json, so the committed diff comes from the fix
alone. It changes only `Source` and `Maker` nodes and `BASED_ON` and
`MADE_BY` relationships: 18 creators and studios move from `Source` to
`Maker`, and the second and third templates of Fred and Barney Meet the
Thing, Fred and Barney Meet the Shmoo, The Tom and Jerry Comedy Show and
Voltron add Thing, Droopy, MGM's cartoon characters and Armored Fleet
Dairugger XV. Counts moved to 93 sources, 107 makers and 8,837
relationships. The one-off rebuild script is not committed; it sent 59 API
requests at one per second.

## 2026-12-28 · A rebuild command replays the recorded revisions (#20)

`rebuild` does in the builder what the one-off scripts for #5 and #18 did: it
fetches every schedule and show page at the `revid` graph.json records and
runs `build`'s own steps on them. `build` now ends in `assemble`, which both
commands call, so the two cannot drift apart. A show is requested under its
recorded key and under every schedule link that reaches its page id, and the
requested titles are met in sorted order, as `Wiki.pages` returns them to
`build`. Page ids survive renames, so Vytor: The Starfire Champion keeps its
recorded key and its airings.

The API serves a past revision's text but not its categories or the redirects
of its day, so the rebuild reads those as they are now. Categories only set
`syndicated` and the filters, and both matched: the rebuild on 2026-12-28 wrote
a graph.json byte for byte equal to the committed one in 19 requests. An E2E
test repeats that check, so a category or redirect edit that changes a
rebuild shows up there. A rebuild keeps at most the recorded shows; a parser
change that would admit a show the recorded build left out needs a `build`.

## 2026-12-28 · A cast link to a section of a page keys the character by name within its show (#19)

`[[List of Archie Comics characters#Miss Geraldine Grundy|Miss Grundy]]` used to key the
Character by the page with the anchor dropped, so Miss Grundy and Mr. Weatherbee shared one
node, as did Rick Marshall and Enik in Land of the Lost and Lothar with Mandrake the Magician
in Defenders of the Earth. The issue offered two keys: the page with its anchor, or the
name within the show. The anchor was ruled out because many anchors name a whole section that
can hold several characters: Land of the Lost links both Sa and Ta to `#Ta and Sa`, the Ewoks page links Teebo
to the letter section `#T`, and Defenders of the Earth links Lothar to `#Supporting`. A
section link now counts as no link, and the character takes the `<name> @ <show key>` key
that unlinked characters already use.

graph.json was rebuilt the way the #5 entry describes: every show page and schedule page
fetched at the `revid` the committed file records, then `show_record`, `by_network` and
`build_graph` in the order `build` meets the shows. Run with the parser before this fix (the
#18 parser), that replay wrote a file byte for byte equal to the committed graph.json, so the
diff holds only the fix: it changes Character nodes and their `VOICES` and `APPEARS_IN`
relationships and nothing else. One page had moved since: `Vytor: The Starfire Champion` is
now titled without the colon at the same revision, so the replay matched pages by revision id
and kept the recorded title as the key. Characters moved from 2,044 to 2,048 and
relationships from 8,837 to 8,841, all four of them `APPEARS_IN`.

A link to a whole page that holds a group (`Bebop and Rocksteady`, `Chip 'n' Dale`,
`Ghosts (Pac-Man)`, `The Frankenstones`) still merges its members. No rule from the link
alone separates those from one character under two names (`Baby Kermit` and `Kermit the
Frog` both link `Kermit the Frog`), so the README's Known gaps lists it.

## 2026-12-30 · based_on reads list-page labels, footnoted makers and possessives (#21)

Three `based_on` shapes still put a page in the wrong label. A link to a `List of` page, or
one whose label says it is characters, now reads as its label: `[[List of Pac-Man video
games|Pac-Man]]` gives the Source `Pac-Man`, while `[[List of Scooby-Doo characters|Characters]]`
and `[[Metro-Goldwyn-Mayer cartoon studio|MGM Cartoon Studio characters]]` only describe a
source and are dropped, as `''Characters'' by [[Nintendo]]` already was. The rule keys off
`List of` and the label because the studio and list pages share no other mark in the link.
Deriving `Scooby-Doo` or `Teenage Mutant Ninja Turtles` from the list title was left out: it
guesses a page the infobox never names. So those shows have no Source, and Hanna-Barbera
Productions, Kevin Eastman and Peter Laird leave `Maker`; the README's Known gaps says so.

A Based on argument is skipped as a named one only when its `=` sits outside nested
templates, so Voltron's `Toei Animation<br>and Tokyo Dōga{{efn|name=Un|Uncredited}}` credits
Beast King GoLion to Toei Animation. Tokyo Dōga still drops out, since `names` reads an
item starting with a lowercase "and" as prose. In the "by" form, a link after a possessive
apostrophe names that maker's work, so `[[Blake Edwards]]'<br>[[The Pink Panther (film
series)|films]]` keeps Blake Edwards and drops the film series.

The rebuild ran the `rebuild` command. With the #19 parser it wrote a graph.json byte for
byte equal to the committed one, so the diff comes from this fix alone. It changes only
`Source` and `Maker` nodes and `BASED_ON` and `MADE_BY` relationships: sources moved from 93
to 90, makers from 107 to 103 and relationships from 8,841 to 8,834.

## 2026-12-30 · A page one show links under unrelated names keys each of them within the show (#22)

Bebop and Rocksteady, Chip and Dale, the five Pac-Man ghosts and five Frankenstones each
linked one page that holds the whole group, so each group shared one Character node. A show's
link to a page alone cannot tell a group from one character under two names, so the rule
reads the names as well. When one show links a page under two or more names, the page keys
them only if one name is the page's own name (an alter ego, such as He-Man and Prince Adam),
or every name shares a word that the page's name also holds. Otherwise each name takes the
`<name> @ <show key>` key, as a section link does since #19.

Muppet Babies links `Baby Kermit` and `Adult Kermit` to `Kermit the Frog` in one cast line,
so a rule that split every page two names of one show link to would have split Kermit too.
Both names share "Kermit" with the page, so Kermit keeps one node across Muppet Babies and
Little Muppet Monsters. The Frankenstones' members share the surname `Frankenstone`, which
the page holds only in the plural, so they separate. Judging the page title (a plural, or two
names joined by "and" or "'n'") was left out: no test reliably finds a plural, and a single
character page ending in "s" would then split.

A group page linked by one member only in a show still keys that member, since one name
gives the rule nothing to compare; the README's Known gaps says so.

The rebuild ran the `rebuild` command. With the #21 parser it wrote a graph.json byte for
byte equal to the committed one, so the diff comes from this fix alone. It changes only the
four group Character nodes, which become 14 characters keyed within their shows, and their
`VOICES` and `APPEARS_IN` relationships: characters moved from 2,048 to 2,058 and
relationships from 8,834 to 8,845 (10 `APPEARS_IN` and one `VOICES`, since Chuck McCann now
voices Blinky and Pinky as two characters).

## 2026-12-30 · The cast parser drops a parenthetical before it splits characters (#23)

The cast parser split a character fragment on commas, slashes, semicolons and "and", and cut
it at a colon or a spaced dash, before it removed parentheses. A note such as
`Rick Marshall (seasons 1 and 2)` or `Cavemouse ("Dino and Cavemouse" segments)` was cut in
half, so a name kept an open parenthesis (`Rick Marshall (seasons 1`) and the rest became a
character of its own (`Cavemouse" segments")`). Since #19 such a name became a key, as in
`Rick Marshall (seasons 1 @ Land of the Lost (1974 TV series)`.

The parser now removes every parenthetical outside a link, innermost first, before the cut
and the split. It also drops a parenthesis left open at the end of the fragment, which the
voiced-by form leaves when the credit sits inside the parentheses, as in
`Tye (in "Harvest of Doom", voiced by [[Bob Ridgely]])`. Parentheses inside a link's label
are still removed from each name after the split.

The rebuild ran the `rebuild` command. With the #22 parser it wrote a graph.json byte for byte
equal to the committed one, so the diff comes from this fix alone. Every Character key and
name now holds balanced parentheses. Names such as `Adult Fozzie (looped dialogue` and
`Mario (both live-action` lose their leftover, fragments such as `Dino")` go, and credits
the old cut left with more than five words, such as Kevin Keene in Captain N: The Game Master,
now parse. Characters moved from 2,058 to 2,059, people from 1,280 to 1,281 (Richard Erdman)
and relationships from 8,845 to 8,855.

## 2026-12-30 · A list line that starts with "and" keeps its name (#24)

`names` drops a plain item that starts with a lowercase word, so the last line of a list that
carries its joining word, as in Voltron's `Toei Animation<br>and Tokyo Dōga`, lost its name.
`names` now removes a leading `and` or `&` from an item that starts a line, follows a `<br>`
or follows a bullet. It leaves the word after a comma: Curious George's company field reads
`Lafferty, Harwood, and Partners`, one company's name, and stripping there made `Partners` a
Studio. An "and" alone on a line, as in `[[Friz Freleng]]<br />and<br />[[Blake Edwards]]`,
was already skipped and still is, and `and others` still names no one.

`names` reads every infobox field, so the rebuild was checked across all of them. The
rebuild ran the `rebuild` command. With the #23 parser it wrote a graph.json byte for byte
equal to the committed one, so the diff comes from this fix alone. It moved two fields and
nothing else:

- Beast King GoLion's makers (Voltron's `based_on`) gain Tokyo Dōga, a `Maker` node and a
  `MADE_BY` relationship.
- Land of the Lost (1974)'s developers, `Sid & Marty Krofft <br> and Allan Foshko`, gain
  Allan Foshko, a `Person` node and a `DEVELOPED` relationship.

Studios, distributors, voices, creators, composers, genres, networks and related shows are
unchanged. Makers moved from 103 to 104, people from 1,281 to 1,282 and relationships from
8,855 to 8,857.

## 2026-12-30 · A comma run ending in ", and" on a list line names one company (#26)

`names` split every infobox value on commas, so Curious George (1982 TV series)'s company
field, `Lafferty, Harwood, and Partners<br>Milktrain Productions<br>...`, made the Studios
`Lafferty` and `Harwood` and dropped `and Partners`. A comma split alone cannot tell a list of
names from one name that holds commas. The rule: when a value lists its items on separate
lines (`<br>`, bullets or line breaks), a line of unlinked text whose last comma part starts
with `and` or `&` is one name, kept as the page writes it. A value on one line,
such as `Ann Lee, Bo Ray, and Cy Moe`, still splits on its commas, and so does a run of links,
since each link names its own page.

`names` reads every infobox field, so the check covered all of them. The base code's
`rebuild` wrote a graph.json byte for byte equal to the committed one, so the diff comes from
this fix alone. Old and new `names` were then compared on all 5,432 infobox values of the 248
recorded revisions, with and without link labels, and `based_on` on every source field. Two
values moved:

- Curious George (1982 TV series)'s `company`: the Studios `Lafferty` and `Harwood` and their
  two `PRODUCED_BY` relationships are replaced by one Studio, `Lafferty, Harwood, and
  Partners`, and one `PRODUCED_BY`.
- Thundarr the Barbarian's `caption` now reads as one item. The graph never reads `caption`,
  so no node or relationship moves.

Voices, creators, developers, composers, distributors, genres, networks, sources and makers are
unchanged. Studios moved from 229 to 228, `PRODUCED_BY` from 540 to 539 and relationships
from 8,857 to 8,856.
