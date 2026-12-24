#!/usr/bin/env python3
"""Refutations of the checked-in formulas, verified by drat-trim: the one
judge of an UNSAT answer that shares no code with the solver. A solver that
prunes too much still answers UNSATISFIABLE, and most tests would not notice.
Run it as tests/run_proof_check.sh."""
import tempfile
import unittest
from pathlib import Path

from support import ROOT, proof_problem, solve
from test_corpus import MANIFEST

# drat-trim calls a formula with an empty clause trivial, and exits with 1.
UNSAT = [f for f in MANIFEST if f.answer == "UNSAT" and f.name != "empty-clause-unsat"]

# Policies that make the solver restart, forget and shorten clauses all the
# time. Its defaults delete nothing before the 2000th conflict.
BUSY = (
    ["--reduce-first", "1", "--reduce-step", "1"],
    ["--reduce-first", "5", "--reduce-step", "1", "--restart-policy", "luby", "--restart-first", "2"],
    ["--reduce-first", "30", "--reduce-step", "5", "--phase-policy", "positive", "--var-decay", "0.6"],
)


class Proofs(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="eigenminisat-proofs-")
        self.addCleanup(directory.cleanup)
        self.proof = Path(directory.name) / "proof.drat"

    def refute(self, options, path):
        answer = solve([*options, "--proof", str(self.proof)], ROOT / path)
        self.assertEqual(answer.status, "UNSAT")
        return answer

    def test_every_refutation(self):
        for f in UNSAT:
            with self.subTest(formula=f.name):
                self.assertTrue(self.refute([], f.path).has_proof)
                self.assertIsNone(proof_problem(ROOT / f.path, self.proof))

    def test_with_gf2(self):
        """A proof that is complete without the derived clauses, or none."""
        without = []
        for f in UNSAT:
            with self.subTest(formula=f.name):
                if self.refute(["--gf2"], f.path).has_proof:
                    self.assertIsNone(proof_problem(ROOT / f.path, self.proof))
                else:
                    without.append(f.name)
                    self.assertEqual(self.proof.read_bytes(), b"")
        self.assertEqual(without, [
            "unit-unsat", "satlib-trailer-unsat", "xor-contradiction-unsat", "xor-chain-unsat",
            "tseitin-torus-3x3-odd", "tseitin-torus-4x4-odd"])

    def test_clauses_deleted_all_the_time(self):
        """Earlier versions lost clauses here. They called the two guarded
        formulas satisfiable (#168) and wrote a wrong proof for the third."""
        for name in "guarded-torus-3x3", "guarded-random-3sat", "pigeonhole-6-5-unsat", "tseitin-torus-3x3-odd":
            path = next(f.path for f in MANIFEST if f.name == name)
            for options in BUSY:
                with self.subTest(formula=name, options=options):
                    answer = self.refute(options, path)
                    self.assertGreater(int(answer.counters["learnts_deleted"]), 20)
                    self.assertIn("\nd ", self.proof.read_text())
                    self.assertIsNone(proof_problem(ROOT / path, self.proof))

    def test_the_checker_rejects_bad_proofs(self):
        """Without this, a checker that accepts everything would pass."""
        path = "tests/fixtures/pigeonhole_6_5.cnf"
        self.refute([], path)
        lines = self.proof.read_text().splitlines(keepends=True)
        lemma = next(line for line in lines if not line.startswith("d "))
        for what, damaged in (
            ("most lemmas are missing", [lines[0], lines[-1]]),
            ("no lemma is left", []),
            ("a lemma that does not follow", ["1 0\n", "-1 0\n", "0\n"]),
            ("a clause deleted twice", [lemma, "d " + lemma, "d " + lemma, *lines]),
        ):
            with self.subTest(what):
                self.proof.write_text("".join(damaged))
                self.assertIsNotNone(proof_problem(ROOT / path, self.proof))


if __name__ == "__main__":
    unittest.main()
