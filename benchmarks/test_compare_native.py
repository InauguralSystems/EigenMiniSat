"""compare_native.py with stub solvers: what it prints, and that it prints no
time for an answer it cannot trust."""
import itertools
import os
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import compare_native
from certificates import Formula, read_formula
from compare_native import Run

ROOT = Path(__file__).resolve().parents[1]

# Each solver also notes which formula it was given.
NOTE = 'for last; do :; done; cksum < "$last" >> "$0.log"\n'
EMS = f"""#!/bin/sh
[ "$1" = --version ] && echo 9.9.9 && exit 0
{NOTE}echo "c vars=1 clauses=1 read_seconds=0.0"
echo "c cdcl: decisions=1 propagations=1200 conflicts=34 seconds=0.0"
echo "s UNSATISFIABLE"
exit 20
"""
MINISAT = f"""#!/bin/sh
{NOTE}echo "conflicts             : 5678           (10 /sec)"
echo "propagations          : 90123          (10 /sec)"
echo "CPU time              : 0.1 s"
echo
echo "UNSATISFIABLE"
exit 20
"""
FORMULA = "p cnf 4 4\n1 2 3 0\n-1 0\n-2 4 0\n-3 0\n"


def models(formula):
    """How many assignments satisfy it."""
    clauses, clause = [], []
    for literal in formula.literals:
        if literal:
            clause.append(literal)
        else:
            clauses.append(clause)
            clause = []
    return sum(all(any(values[abs(x) - 1] == (x > 0) for x in clause) for clause in clauses)
               for values in itertools.product((False, True), repeat=formula.variables))


class CompareNative(unittest.TestCase):
    def compare(self, *args, ems=EMS, minisat=MINISAT, formula=FORMULA, runtime="ems"):
        """Run it on stub solvers, which are on the PATH. None: there is no such file."""
        with tempfile.TemporaryDirectory(prefix="eigenminisat-compare-") as directory:
            for name, text in (("ems", ems), ("minisat", minisat), ("f.cnf", formula)):
                if text is not None:
                    Path(directory, name).write_text(text)
                    Path(directory, name).chmod(0o755)
            env = {**os.environ, "EIGENSCRIPT_BIN": runtime, "PATH": f"{directory}:/usr/bin:/bin"}
            done = subprocess.run(
                [sys.executable, str(ROOT / "benchmarks/compare_native.py"), "--minisat", f"{directory}/minisat",
                 "--copies", "3", f"{directory}/f.cnf", *args],
                env=env, capture_output=True, text=True, timeout=60)
            logs = [Path(directory, f"{name}.log") for name in ("ems", "minisat")]
            done.given = [log.read_text().splitlines() if log.exists() else [] for log in logs]
            return done

    def test_the_table(self):
        done = self.compare()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("EigenScript 9.9.9; ", done.stdout)
        rows = [line.split(" | ") for line in done.stdout.splitlines() if line.startswith("| f |")]
        self.assertEqual([(row[1], row[2], row[4], row[5]) for row in rows],
                         [("EigenMiniSat", "UNSAT", "34", "1,200"), ("MiniSat", "UNSAT", "5,678", "90,123")])

    def test_both_solvers_get_the_same_copies(self):
        ems, minisat = self.compare().given
        self.assertEqual(ems, minisat)
        self.assertEqual(len(set(ems)), 3)
        self.assertEqual(self.compare().given, [ems, minisat], "and in the next run again")

    def test_what_it_refuses(self):
        for what, changes, reason in (
            ("the solvers disagree", {"ems": EMS.replace("UNSAT", "SAT").replace("exit 20", "exit 10")}, "disagree"),
            ("the exit status does not fit", {"ems": EMS.replace("exit 20", "exit 0")}, "EMS: exit 0"),
            ("a crash", {"ems": EMS.replace("exit 20", "exit 1")}, "EMS: exit 1"),
            ("no answer", {"ems": EMS.replace('echo "s', 'echo "c')}, "EMS: exit 20 with status lines []"),
            ("MiniSat's status does not fit", {"minisat": MINISAT.replace("exit 20", "exit 10")}, "MiniSat: exit 10"),
            ("MiniSat reports nothing", {"minisat": MINISAT.replace("propagations", "x")}, "no conflicts or propagations"),
            ("a sanitizer build", {"ems": EMS + "# __asan_init\n"}, "is a sanitizer build"),
            ("a damaged formula", {"formula": "p cnf 1 1\n1\n"}, "the last clause does not end in 0"),
            ("no formula", {"formula": None}, "f.cnf: No such file or directory"),
            ("no MiniSat", {"minisat": None}, "minisat not found; "),
            ("no EigenScript", {"runtime": "nothing"}, "nothing not found; set EIGENSCRIPT_BIN"),
            ("no compiled solver", {"args": ["--aot", "nothing"]}, "nothing not found; tests/check_aot.py"),
            ("no copies", {"args": ["--copies", "0"]}, "--copies must be 1 or more"),
            ("no time", {"args": ["--time-limit", "0"]}, "--time-limit must be 1 or more"),
        ):
            with self.subTest(what):
                done = self.compare(*changes.pop("args", ()), **changes)
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertRegex(done.stderr, r"\Acompare_native\.py: .*\n\Z")
                self.assertIn(reason, done.stderr)
                self.assertNotIn("| f |", done.stdout)

    def test_a_solver_that_does_not_stop(self):
        with mock.patch.object(compare_native, "GRACE", 0.2):
            with self.assertRaisesRegex(compare_native.Failure, "^sleep 60: still running 0.2 s after its limit$"):
                compare_native.measure(["sleep", "60"], None, 0)

    def test_a_run_without_an_answer_is_shown(self):
        """One solver may run out of time; that is no disagreement."""
        done = self.compare(ems=EMS.replace("s UNSATISFIABLE", "s UNKNOWN").replace("exit 20", "exit 0"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("| f | EigenMiniSat | 0 of 3 solved |", done.stdout)
        done = self.compare(minisat=MINISAT.replace("UNSATISFIABLE", "INDETERMINATE").replace("exit 20", "exit 0"))
        self.assertIn("| f | MiniSat | 0 of 3 solved |", done.stdout)

    def test_every_column_has_its_own_median(self):
        runs = [Run("SAT", 1.0, 500, 9000), Run("SAT", 4.0, 100, 4000), Run("SAT", 2.0, 3000, 1000)]
        self.assertEqual(compare_native.table_row("f", "s", runs), "| f | s | SAT | 2.00 | 500 | 4,000 | 1,000 |")
        self.assertIn("| 2 of 3 solved |", compare_native.table_row("f", "s", runs[:2] + [Run("UNKNOWN", 300.0, 9, 9)]))

    def test_a_copy_is_the_same_formula(self):
        rng = random.Random(1)
        for seed in range(60):
            variables = rng.randint(1, 7)
            literals = []
            for _ in range(rng.randint(0, 14)):  # with repeated literals, both signs of one and empty clauses
                literals += [rng.choice((1, -1)) * rng.randint(1, variables) for _ in range(rng.randint(0, 4))] + [0]
            formula = Formula(variables, literals)
            text = compare_native.renamed(formula, seed)
            with tempfile.NamedTemporaryFile("w", suffix=".cnf") as copy:
                copy.write(text)
                copy.flush()
                again = read_formula(copy.name)
            self.assertEqual((again.variables, again.literals.count(0), len(again.literals), models(again)),
                             (variables, literals.count(0), len(literals), models(formula)), (seed, literals))
        signs = {compare_native.renamed(Formula(1, [1, 0]), seed) for seed in range(20)}
        self.assertEqual(signs, {"p cnf 1 1\n1 0\n", "p cnf 1 1\n-1 0\n"})


if __name__ == "__main__":
    unittest.main()
