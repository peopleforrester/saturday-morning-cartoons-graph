# ABOUTME: Checks the committed data/graph.json holds together and the README's model tables match its counts.
# ABOUTME: Reads files from the checkout only; standard library, no network or Relate store.
import collections
import json
import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import cartoons_graph as cg  # noqa: E402

GRAPH = json.loads((ROOT / "data" / "graph.json").read_text(encoding="utf-8"))
README = (ROOT / "README.md").read_text(encoding="utf-8")


class GraphJsonTest(unittest.TestCase):
    def test_labels_are_the_exported_ones_and_keys_are_unique(self):
        self.assertLessEqual({n["label"] for n in GRAPH["nodes"]}, set(cg.LABELS))
        keys = [(n["label"], n["key"]) for n in GRAPH["nodes"]]
        self.assertEqual(len(keys), len(set(keys)))

    def test_no_key_is_empty_or_carries_wiki_markup(self):
        for n in GRAPH["nodes"]:
            with self.subTest(label=n["label"], key=n["key"]):
                self.assertTrue(n["key"].strip())
                self.assertNotRegex(n["key"], r"\[\[|\]\]|\{\{|\}\}")

    def test_no_character_is_keyed_by_a_list_page_or_a_section_of_one(self):
        # A character linked to a list or a section of a page is keyed `<name> @ <show>`,
        # so two characters linked into one list never share a node.
        for n in GRAPH["nodes"]:
            if n["label"] == "Character" and " @ " not in n["key"]:
                with self.subTest(key=n["key"]):
                    self.assertNotRegex(n["key"], r"#|^List of | characters( and species)?$")

    def test_no_character_key_or_name_holds_an_unclosed_parenthesis(self):
        for n in GRAPH["nodes"]:
            if n["label"] == "Character":
                for text in (n["key"], n["props"]["name"]):
                    with self.subTest(text=text):
                        depth = 0
                        for ch in text:
                            depth += {"(": 1, ")": -1}.get(ch, 0)
                            self.assertGreaterEqual(depth, 0)
                        self.assertEqual(depth, 0)

    def test_no_character_is_keyed_by_a_group_page_its_members_were_linked_to(self):
        characters = {n["key"] for n in GRAPH["nodes"] if n["label"] == "Character"}
        for group in ("Bebop and Rocksteady", "Chip 'n' Dale", "Ghosts (Pac-Man)",
                      "The Frankenstones"):
            self.assertNotIn(group, characters)
        self.assertIn("Bebop @ Teenage Mutant Ninja Turtles (1987 TV series)", characters)
        self.assertIn("Inky @ Pac-Man (TV series)", characters)
        # Baby Kermit and Adult Kermit are one character, so the page still keys it.
        rels = {(r["type"], r["from"], r["to"]) for r in GRAPH["rels"]}
        self.assertIn(("APPEARS_IN", "Kermit the Frog", "Muppet Babies (1984 TV series)"), rels)

    def test_every_relationship_joins_two_nodes_in_the_file(self):
        keys = {(n["label"], n["key"]) for n in GRAPH["nodes"]}
        for r in GRAPH["rels"]:
            self.assertIn((r["from_label"], r["from"]), keys)
            self.assertIn((r["to_label"], r["to"]), keys)

    def test_every_show_names_its_page_and_revision(self):
        shows = [n["props"] for n in GRAPH["nodes"] if n["label"] == "Show"]
        self.assertTrue(shows)
        for props in shows:
            with self.subTest(show=props["name"]):
                self.assertTrue(props["url"].startswith("https://en.wikipedia.org/wiki/"))
                self.assertIsInstance(props["revid"], int)

    def test_no_source_is_a_maker_of_a_source(self):
        labels = collections.defaultdict(set)
        for n in GRAPH["nodes"]:
            labels[n["label"]].add(n["key"])
        self.assertEqual(labels["Source"] & labels["Maker"], set())
        for creator in ("Jim Davis", "Jim Henson", "Doug Wildey", "Chuck Jones", "Tex Avery",
                        "Alex Raymond"):
            self.assertNotIn(creator, labels["Source"])

    def test_no_source_is_a_list_page_or_a_studio(self):
        for n in GRAPH["nodes"]:
            if n["label"] == "Source":
                with self.subTest(key=n["key"]):
                    self.assertNotRegex(n["key"], r"^List of |[Ss]tudio")

    def test_voltron_credits_beast_king_golion_to_toei_animation_and_tokyo_doga(self):
        rels = {(r["type"], r["from"], r["to"]) for r in GRAPH["rels"]}
        self.assertIn(("BASED_ON", "Voltron (TV series)", "Beast King GoLion"), rels)
        self.assertIn(("MADE_BY", "Beast King GoLion", "Toei Animation"), rels)
        self.assertIn(("MADE_BY", "Beast King GoLion", "Tokyo Dōga"), rels)

    def test_land_of_the_lost_credits_allan_foshko_as_a_developer(self):
        rels = {(r["type"], r["from"], r["to"]) for r in GRAPH["rels"]}
        self.assertIn(("DEVELOPED", "Allan Foshko", "Land of the Lost (1974 TV series)"), rels)

    def test_curious_george_credits_lafferty_harwood_and_partners_as_one_studio(self):
        made = {
            r["to"]
            for r in GRAPH["rels"]
            if r["type"] == "PRODUCED_BY" and r["from"] == "Curious George (1982 TV series)"
        }
        self.assertIn("Lafferty, Harwood, and Partners", made)
        studios = {n["key"] for n in GRAPH["nodes"] if n["label"] == "Studio"}
        self.assertFalse(studios & {"Lafferty", "Harwood"})

    def test_no_film_series_is_a_maker(self):
        for n in GRAPH["nodes"]:
            if n["label"] == "Maker":
                with self.subTest(key=n["key"]):
                    self.assertNotRegex(n["key"], r"\(film series\)$")

    def test_defenders_of_the_earth_pairs_flash_gordon_with_alex_raymond(self):
        rels = {(r["type"], r["from"], r["to"]) for r in GRAPH["rels"]}
        self.assertIn(("BASED_ON", "Defenders of the Earth", "Flash Gordon"), rels)
        self.assertIn(("MADE_BY", "Flash Gordon", "Alex Raymond"), rels)
        self.assertNotIn(("MADE_BY", "Flash Gordon", "Lee Falk"), rels)

    def test_provenance_names_each_schedule_revision_and_the_license(self):
        schedules = GRAPH["provenance"]["schedules"]
        self.assertEqual(list(schedules), cg.SEASONS)
        for season, page in schedules.items():
            self.assertEqual(
                page["title"], f"{season} United States network television schedule (daytime)"
            )
            self.assertIsInstance(page["revid"], int)
        self.assertIn("CC BY-SA 4.0", GRAPH["provenance"]["license"])


class ReadmeModelTest(unittest.TestCase):
    def test_label_table_matches_graph_json(self):
        counts = collections.Counter(n["label"] for n in GRAPH["nodes"])
        table = {
            m.group(1): int(m.group(2).replace(",", ""))
            for m in re.finditer(r"^\| `(\w+)` \| ([\d,]+) \|", README, re.MULTILINE)
        }
        self.assertEqual(table, dict(counts))

    def test_relationship_table_matches_graph_json(self):
        counts = collections.Counter(
            (r["from_label"], r["type"], r["to_label"]) for r in GRAPH["rels"]
        )
        table = {
            (m.group(1), m.group(2), m.group(3)): int(m.group(4).replace(",", ""))
            for m in re.finditer(
                r"^\| `\(:(\w+)\)-\[:(\w+)\]->\(:(\w+)\)` \| ([\d,]+) \|", README, re.MULTILINE
            )
        }
        self.assertEqual(table, dict(counts))

    def test_headline_counts_match_graph_json(self):
        counts = collections.Counter(n["label"] for n in GRAPH["nodes"])
        line = (
            f"{counts['Show']:,} shows, {counts['Person']:,} people, "
            f"{counts['Character']:,} characters, {counts['Studio']:,} studios and "
            f"{len(GRAPH['rels']):,} relationships"
        )
        self.assertIn(line, " ".join(README.split()))

    def test_readme_has_sample_queries(self):
        self.assertGreaterEqual(len(re.findall(r"^```cypher$", README, re.MULTILINE)), 5)


if __name__ == "__main__":
    unittest.main()
