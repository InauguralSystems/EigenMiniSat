#!/usr/bin/env python3
"""The checked-in formulas (tests/corpus/manifest.txt): every solver must give
the known answer, with and without --gf2, and every model must satisfy its
formula. Needs no drat-trim; test_proofs.py checks the proofs."""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations, product
from pathlib import Path

from support import EIGS, ROOT, model_problem, read_cnf, solve, without_times

Formula = namedtuple("Formula", "name path answer nvars nclauses family")
MANIFEST = [Formula(*line.split("|")) for line in (ROOT / "tests/corpus/manifest.txt").read_text().splitlines()
            if line and not line.startswith("#")]

# The three older solvers would need minutes for this one.
ONLY_CDCL = {"tseitin-torus-4x4-odd"}


def coloring(vertices, colors, edges):
    """One color for every vertex, and never the same at both ends of an edge."""
    def var(vertex, color):
        return vertex * colors + color + 1
    clauses = [[var(v, c) for c in range(colors)] for v in range(vertices)]
    clauses += [[-var(v, a), -var(v, b)] for v in range(vertices) for a, b in combinations(range(colors), 2)]
    clauses += [[-var(a, c), -var(b, c)] for a, b in edges for c in range(colors)]
    return vertices * colors, clauses


def pigeonhole(pigeons):
    """One hole too few: the same as coloring a complete graph."""
    return coloring(pigeons, pigeons - 1, combinations(range(pigeons), 2))


def odd_wheel(rim):
    """A cycle of odd length needs three colors, and its hub a fourth."""
    return coloring(rim + 1, 3, [(v, (v + 1) % rim) for v in range(rim)] + [(rim, v) for v in range(rim)])


def torus(rows, columns):
    """The odd Tseitin formula: every vertex of a torus wants an even number of its four
    edges chosen, and the first one an odd number."""
    def right(row, column):
        return row * columns + column + 1

    def down(row, column):
        return rows * columns + right(row, column)
    clauses = []
    for row, column in product(range(rows), range(columns)):
        edges = [right(row, column), right(row, (column - 1) % columns),
                 down(row, column), down((row - 1) % rows, column)]
        odd = row == column == 0
        # a clause against every choice of the wrong parity
        clauses += [[-edge if chosen else edge for edge, chosen in zip(edges, choice)]
                    for choice in product((False, True), repeat=4) if sum(choice) % 2 != odd]
    return 2 * rows * columns, clauses


# What the formulas should be that follow a pattern.
KNOWN = {
    "pigeonhole-3-2-unsat": pigeonhole(3),
    "pigeonhole-4-3-unsat": pigeonhole(4),
    "satlib-style-pigeonhole-5-4": pigeonhole(5),
    "pigeonhole-6-5-unsat": pigeonhole(6),
    "triangle-3color-sat": coloring(3, 3, [(0, 1), (1, 2), (0, 2)]),
    "odd-wheel-6-3color-unsat": odd_wheel(5),
    "satlib-style-odd-wheel-8-3color": odd_wheel(7),
    "tseitin-torus-3x3-odd": torus(3, 3),
    "tseitin-torus-4x4-odd": torus(4, 4),
}

# What --gf2 reports, where it finds a XOR at all: XORs, clauses they cover,
# rank, units, equivalences, inconsistent, complete, added clauses.
XORS = {
    "unit-unsat": "2 2 1 0 0 true true 0",
    "satlib-trailer-unsat": "2 2 1 0 0 true true 0",
    "multiline-sat": "1 1 1 1 0 false true 0",
    "multi-clause-line-unsat": "2 2 2 2 0 false true 0",
    "long-clause-sat": "1 1 1 1 0 false true 0",
    "pigeonhole-3-2-unsat": "3 6 3 0 3 false true 0",
    "xor-contradiction-unsat": "2 4 1 0 0 true true 0",
    "xor-ladder-sat": "5 10 5 0 5 false true 8",
    "xor-chain-unsat": "7 28 7 0 6 false true 12",
    "tseitin-torus-3x3-odd": "9 72 8 0 0 true true 0",
    "tseitin-torus-4x4-odd": "16 128 15 0 0 true true 0",
}


def normalized(clauses):
    return sorted(sorted(clause) for clause in clauses)


class Files(unittest.TestCase):
    def test_every_formula_is_in_the_manifest(self):
        files = {str(p.relative_to(ROOT)) for p in (ROOT / "tests").rglob("*.cnf")}
        self.assertEqual({f.path for f in MANIFEST}, files)
        self.assertEqual(len(MANIFEST), len(files))
        self.assertEqual(len({f.name for f in MANIFEST}), len(files))

    def test_sizes(self):
        for f in MANIFEST:
            nvars, clauses = read_cnf(ROOT / f.path)
            self.assertEqual((str(nvars), str(len(clauses))), (f.nvars, f.nclauses), f.name)

    def test_families_differ(self):
        seen = {}
        for f in MANIFEST:
            other = seen.setdefault(str(normalized(read_cnf(ROOT / f.path)[1])), f)
            self.assertEqual(f.family, other.family, f"{f.name} and {other.name} are the same formula")

    def test_formulas_are_what_their_names_say(self):
        paths = {f.name: ROOT / f.path for f in MANIFEST}
        for name, (nvars, clauses) in KNOWN.items():
            got = read_cnf(paths[name])
            self.assertEqual((got[0], normalized(got[1])), (nvars, normalized(clauses)), name)

    def test_what_dump_cnf_prints(self):
        # The two Tseitin files came from it, and the competition harness's ladder does.
        with tempfile.TemporaryDirectory() as directory:
            def printed(*formula):
                path = Path(directory) / "_".join(formula)
                with path.open("w") as out:
                    subprocess.run([EIGS, str(ROOT / "benchmarks/dump_cnf.eigs"), *formula], stdout=out, check=True)
                return path

            for size in "3x3", "4x4":
                self.assertEqual(printed("tseitin", *size.split("x"), "1").read_text(),
                                 (ROOT / f"tests/fixtures/tseitin_torus_{size}_odd.cnf").read_text())
            for formula, (nvars, clauses) in (("tseitin 4 5 1", torus(4, 5)), ("pigeonhole 5 4", pigeonhole(5)),
                                              ("chain-clause 3", (3, [[-1, 2], [-2, 3], [-1, -2, -3], [1]]))):
                got = read_cnf(printed(*formula.split()))
                self.assertEqual((got[0], normalized(got[1])), (nvars, normalized(clauses)), formula)
            nvars, clauses = read_cnf(printed("random-3sat", "20", "85", "1"))
            self.assertEqual((nvars, len(clauses)), (20, 85))
        with open("/dev/full", "w") as full:
            done = subprocess.run([EIGS, str(ROOT / "benchmarks/dump_cnf.eigs"), "pigeonhole", "3", "2"],
                                  stdout=full, stderr=subprocess.PIPE, text=True)
        self.assertEqual(done.returncode, 1)
        self.assertIn("No space left on device", done.stderr)

    def test_what_dump_cnf_refuses(self):
        for formula, reason in (
            ("", "usage: "), ("tseitin", "usage: "), ("tseitin 3 3 1 1", "usage: "), ("torus 3 3 1", "usage: "),
            ("tseitin 2 5 1", "ROWS must be a whole number from 3"), ("tseitin 5 2 1", "COLUMNS must be"),
            ("tseitin 3 3 2", "CHARGE must be"), ("pigeonhole 0 3", "PIGEONS must be"),
            ("pigeonhole five 4", "not 'five'"), ("random-3sat 2 5 1", "VARIABLES must be"),
            ("random-3sat 20 8.5 1", "CLAUSES must be"), ("random-3sat 20 85 99999999999999999999", "SEED must be"),
            ("chain-clause 1", "VARIABLES must be"),
        ):
            with self.subTest(formula=formula):
                done = subprocess.run([EIGS, str(ROOT / "benchmarks/dump_cnf.eigs"), *formula.split()],
                                      capture_output=True, text=True, timeout=60)
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertRegex(done.stderr, r"\Adump_cnf\.eigs: .*\n\Z")
                self.assertIn(reason, done.stderr)


class Answers(unittest.TestCase):
    def test_every_solver(self):
        runs = [(f, [solver, *gf2, "--model"]) for f in MANIFEST
                for solver in ("--cdcl", "--scan", "--watched", "--persistent")
                if solver == "--cdcl" or f.name not in ONLY_CDCL
                for gf2 in ([], ["--gf2"])]
        with ThreadPoolExecutor(os.cpu_count()) as pool:
            answers = list(pool.map(lambda run: solve(run[1], ROOT / run[0].path), runs))
        for (f, options), answer in zip(runs, answers):
            with self.subTest(formula=f.name, options=options):
                self.assertEqual(answer.status, f.answer)
                if f.answer == "SAT":
                    self.assertIsNone(model_problem(*read_cnf(ROOT / f.path), answer.model))

    def test_what_gf2_finds(self):
        found = {}
        for f in MANIFEST:
            line = re.search(r"(?m)^c gf2: (xors=.*) seconds=", solve(["--gf2"], ROOT / f.path).out)[1]
            values = [word.split("=")[1] for word in line.split()]
            if int(values[0]):
                found[f.name] = " ".join(values)
        self.assertEqual(found, XORS)


class Recorded(unittest.TestCase):
    """The complete output for two formulas that need many conflicts, byte for
    byte except the times. It holds on every machine and every runtime: a
    difference is a change of the search, or a runtime that computes something
    else (EigenScript#1995). After a change that was meant to alter the search,
    run `python3 tests/test_corpus.py --record` and put the new counters in
    benchmarks/TSEITIN_LADDER.md."""
    maxDiff = None
    FORMULAS = [ROOT / f"tests/fixtures/tseitin_torus_{size}_odd.cnf" for size in ("3x3", "4x4")]

    def test_output(self):
        for path in self.FORMULAS:
            self.assertEqual(without_times(solve([], path).out), path.with_suffix(".stdout").read_text())


if __name__ == "__main__":
    if sys.argv[1:] == ["--record"]:
        for formula in Recorded.FORMULAS:
            formula.with_suffix(".stdout").write_text(without_times(solve([], formula).out))
    else:
        unittest.main()
