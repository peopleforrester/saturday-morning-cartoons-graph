# ABOUTME: Convention tests for the saturday-morning-cartoons-graph repo: README, LICENSE, AGENTS.md commands and file headers.
# ABOUTME: Run with `python3 -B -m unittest discover -s tests`; standard library only, no network or data needed.

import pathlib
import re
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
CODE_SUFFIXES = {".py", ".js", ".ts", ".sh", ".cypher"}
SKIP_DIRS = {".git", "tmp", "node_modules", ".venv", "__pycache__"}


def code_files():
    for path in sorted(ROOT.rglob("*")):
        rel = path.relative_to(ROOT)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if path.is_file() and path.suffix in CODE_SUFFIXES:
            yield path


class ReadmeTest(unittest.TestCase):
    def setUp(self):
        self.lines = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()

    def test_title_is_repo_name(self):
        self.assertEqual(self.lines[0], "# saturday-morning-cartoons-graph")

    def test_has_description(self):
        body = " ".join(line for line in self.lines[1:] if line.strip())
        self.assertIn("Saturday morning cartoons", body)
        self.assertIn("voice actors", body)


class LicenseTest(unittest.TestCase):
    def test_is_apache_2(self):
        text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("Apache License", text)
        self.assertIn("Version 2.0, January 2004", text)


class AgentsTest(unittest.TestCase):
    def test_declares_one_test_command(self):
        text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        commands = re.findall(r"^Test command: `([^`]+)`$", text, re.MULTILINE)
        self.assertEqual(commands, ["python3 -B -m unittest discover -s tests"])

    def test_e2e_command_runs_the_e2e_suite_on_the_export_pin(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import cartoons_graph

        text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        commands = re.findall(r"^E2E command: `([^`]+)`$", text, re.MULTILINE)
        self.assertEqual(
            commands,
            [
                f"uv run --no-project --with {cartoons_graph.RELATE_PIN} "
                "python3 -B -m unittest discover -s e2e"
            ],
        )


class HeaderTest(unittest.TestCase):
    def test_code_files_open_with_two_aboutme_lines(self):
        files = list(code_files())
        self.assertIn(ROOT / "tests" / "test_repo.py", files)
        for path in files:
            with self.subTest(path=str(path.relative_to(ROOT))):
                head = path.read_text(encoding="utf-8").splitlines()[:2]
                self.assertEqual(len(head), 2)
                for line in head:
                    self.assertRegex(line, r"^\s*(#|//|--)\s*ABOUTME: \S")


if __name__ == "__main__":
    unittest.main()
