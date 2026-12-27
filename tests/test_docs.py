#!/usr/bin/env python3
"""What the documents say about the repository: links, file names, options and
the version number.

    python3 tests/test_docs.py
"""
import json
import re
import subprocess
import unittest

from support import EIGS, ROOT

DOCUMENTS = sorted(path for pattern in ("*.md", ".github/**/*.md", "benchmarks/*.md", "docs/**/*.md", "tests/**/*.md")
                   for path in ROOT.glob(pattern))
# these describe what no longer exists
RECORDS = {path for path in DOCUMENTS if path.parent.name == "history"} | {
    ROOT / "CHANGELOG.md", ROOT / "benchmarks/TSEITIN_LADDER.md"}
CURRENT = [path for path in DOCUMENTS if path not in RECORDS]


def anchors(text):
    """The names GitHub gives to the headings of a document."""
    headings = re.findall(r"(?m)^#+ +(.*?) *$", re.sub(r"(?ms)^```.*?^```", "", text))
    return {re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-") for heading in headings}


class Documents(unittest.TestCase):
    def test_links(self):
        found = 0
        for path in [*CURRENT, ROOT / "CHANGELOG.md", ROOT / "docs/history/README.md"]:
            for target in re.findall(r"\]\(([^)\s]+)\)", path.read_text()):
                if re.match(r"https?:", target):
                    continue
                name, _, anchor = target.partition("#")
                file = (path.parent / name).resolve() if name else path
                with self.subTest(document=str(path.relative_to(ROOT)), link=target):
                    self.assertTrue(file.exists(), "no such file")
                    if anchor:
                        self.assertIn(anchor, anchors(file.read_text()))
                found += 1
        self.assertGreater(found, 20)

    def test_file_names(self):
        found = 0
        for path in CURRENT:
            text = re.sub(r"https?://\S+", "", path.read_text())
            for name in re.findall(r"(?<![\w/.-])((?:\.github|benchmarks|docs|lib|tests)/[\w./*-]*[\w*/])", text):
                with self.subTest(document=str(path.relative_to(ROOT)), file=name):
                    self.assertTrue(list(ROOT.glob(name)), "no such file")
                found += 1
        self.assertGreater(found, 40)

    def test_options(self):
        """Every option that a document uses is one the program knows, and the
        benchmarks are all described."""
        usage = subprocess.run([EIGS, "minisat.eigs", "--help"], cwd=ROOT, capture_output=True, text=True, timeout=60)
        known = set(re.findall(r"--[a-z][a-z0-9-]*", usage.stdout))
        for path in CURRENT:
            for line in re.findall(r"minisat\.eigs((?: [^\s`|]+)*)", path.read_text()):
                with self.subTest(document=str(path.relative_to(ROOT)), command=line):
                    self.assertLessEqual(set(re.findall(r"--[a-z][a-z0-9-]*", line)), known)
        described = (ROOT / "benchmarks/README.md").read_text()
        for name in known:
            if name.endswith("bench"):
                self.assertIn(f"`{name}`", described)

    def test_version(self):
        version = json.loads((ROOT / "eigs.json").read_text())["version"]
        newest = re.search(r"(?m)^## \[(.+?)\] - (.+)$", (ROOT / "CHANGELOG.md").read_text())
        self.assertEqual(newest[1], version)
        self.assertRegex(newest[2], r"^(unreleased|\d{4}-\d\d-\d\d)$")
        series = version.rpartition(".")[0]
        self.assertIn(f"| {series}.x | yes |", (ROOT / "SECURITY.md").read_text())

    def test_nothing_is_left_to_fill_in(self):
        for path in CURRENT:
            gap = re.search(r"\{\{|\bTODO\b|\bTBD\b|_SECTION\b", path.read_text())
            self.assertIsNone(gap, path.name)


if __name__ == "__main__":
    unittest.main()
