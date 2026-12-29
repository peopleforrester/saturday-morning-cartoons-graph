# ABOUTME: End-to-end tests for the cartoons graph: a real Relate export, the committed .rl store and live Wikipedia.
# ABOUTME: Needs the pinned relate-db package and network access; run with the E2E command in AGENTS.md.
import collections
import contextlib
import hashlib
import io
import json
import os
import pathlib
import re
import sys
import tempfile
import unittest
from unittest import mock

os.environ["DO_NOT_TRACK"] = "1"

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import cartoons_graph as cg  # noqa: E402
import relate  # noqa: E402  (fails the run when relate-db is missing, by design)

GRAPH = json.loads(cg.OUT.read_text(encoding="utf-8"))


def label_counts(conn) -> dict[str, int]:
    rows = conn.execute("MATCH (n) RETURN labels(n) AS labels, count(n) AS n").fetchall()
    out: dict[str, int] = collections.Counter()
    for row in rows:
        for label in row["labels"]:
            out[label] += row["n"]
    return dict(out)


def type_counts(conn) -> dict[str, int]:
    rows = conn.execute("MATCH ()-[r]->() RETURN type(r) AS type, count(r) AS n").fetchall()
    return {row["type"]: row["n"] for row in rows}


def expected_label_counts() -> dict[str, int]:
    return dict(collections.Counter(n["label"] for n in GRAPH["nodes"]))


def expected_type_counts() -> dict[str, int]:
    return dict(collections.Counter(r["type"] for r in GRAPH["rels"]))


def readme_queries() -> list[str]:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    return re.findall(r"```cypher\n(.*?)```", text, re.DOTALL)


class ExportTest(unittest.TestCase):
    def test_export_writes_every_node_and_relationship_from_graph_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = pathlib.Path(tmp) / "cartoons.rl"
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                nodes, rels = cg.export(GRAPH, store)
            self.assertEqual((nodes, rels), (len(GRAPH["nodes"]), len(GRAPH["rels"])))
            self.assertRegex(err.getvalue().splitlines()[-1], r"^\[export\] (\d+)/\1 \(100%\)")
            self.assertEqual(sorted(p.name for p in pathlib.Path(tmp).iterdir()), ["cartoons.rl"])
            conn = relate.connect(str(store), read_only=True)
            try:
                self.assertEqual(label_counts(conn), expected_label_counts())
                self.assertEqual(type_counts(conn), expected_type_counts())
                show = conn.execute(
                    "MATCH (s:Show {key: $key}) RETURN s.url AS url, s.revid AS revid",
                    {"key": "The Transformers (TV series)"},
                ).fetchall()
            finally:
                conn.close()
        self.assertEqual(
            show,
            [{"url": "https://en.wikipedia.org/wiki/The_Transformers_%28TV_series%29",
              "revid": next(n["props"]["revid"] for n in GRAPH["nodes"]
                            if n["key"] == "The Transformers (TV series)")}],
        )


class CommittedStoreTest(unittest.TestCase):
    def setUp(self):
        self.before = hashlib.sha256(cg.STORE.read_bytes()).hexdigest()
        self.conn = relate.connect(str(cg.STORE), read_only=True)

    def tearDown(self):
        self.conn.close()
        self.assertEqual(hashlib.sha256(cg.STORE.read_bytes()).hexdigest(), self.before)

    def test_committed_store_matches_graph_json(self):
        self.assertEqual(label_counts(self.conn), expected_label_counts())
        self.assertEqual(type_counts(self.conn), expected_type_counts())

    def test_every_readme_query_returns_rows(self):
        queries = readme_queries()
        self.assertGreaterEqual(len(queries), 5)
        for query in queries:
            with self.subTest(query=query.splitlines()[0]):
                self.assertTrue(self.conn.execute(query).fetchall())


class LiveWikipediaTest(unittest.TestCase):
    def test_a_live_schedule_page_still_parses(self):
        title = "1985–86 United States network television schedule (daytime)"
        with tempfile.TemporaryDirectory() as tmp:
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                pages = cg.Wiki(cache=pathlib.Path(tmp)).pages([title], "schedules")
        self.assertEqual(err.getvalue(), "[schedules] 1/1 (100%), about 0s left\n")
        text = pages[title]["wikitext"]
        nets = cg.by_network(text)
        for net in ("ABC", "CBS", "NBC"):
            self.assertTrue(nets.get(net), f"no shows listed under {net}")
        self.assertTrue(cg.section_links(text, "Saturday"))

    def test_rebuild_from_recorded_revisions_reproduces_graph_json(self):
        # The committed graph.json is always the current parser's output for the revisions it
        # records, so rebuilding it from them must give the same bytes.
        committed = cg.OUT.read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp) / "graph.json"
            out.write_bytes(committed)
            err, stdout = io.StringIO(), io.StringIO()
            with mock.patch.object(cg, "OUT", out), mock.patch.object(
                cg, "REPO", pathlib.Path(tmp)
            ), mock.patch.object(cg, "CACHE", pathlib.Path(tmp) / "wikipedia"), \
                    contextlib.redirect_stderr(err), contextlib.redirect_stdout(stdout):
                code = cg.main(["rebuild"])
            rebuilt = out.read_bytes()
        self.assertEqual(code, 0, err.getvalue())
        pages = len(GRAPH["provenance"]["schedules"]) + sum(n["label"] == "Show" for n in GRAPH["nodes"])
        self.assertIn(f"[revisions] {pages}/{pages} (100%)", err.getvalue())
        self.assertRegex(stdout.getvalue(), r"^\[rebuild\] wrote graph\.json: .*, \d+ relationships\n$")
        self.assertEqual(rebuilt, committed)


if __name__ == "__main__":
    unittest.main()
