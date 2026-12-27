#!/usr/bin/env python3
"""The checks in support.py must refuse what is wrong. Programs that print a
given text stand in for the solver and for drat-trim."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import support


class Checks(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="eigenminisat-support-")
        self.addCleanup(directory.cleanup)
        self.dir = Path(directory.name)

    def stand_in(self, name, output, status):
        program = self.dir / "program"
        program.write_text(f"#!/bin/sh\ncat <<'END'\n{output}\nEND\nexit {status}\n")
        program.chmod(0o755)
        return mock.patch.object(support, name, str(program))

    def test_solve(self):
        for output, code, status in (
            ("s SATISFIABLE\nv 1 -2\nv 3 0", 10, "SAT"),
            ("c cdcl: conflicts=7 seconds=0.1\ns UNSATISFIABLE", 20, "UNSAT"),
            ("s UNKNOWN", 0, "UNKNOWN"),
            ("s SATISFIABLE", 0, "exit 0 with status lines ['SATISFIABLE']: "),
            ("s SATISFIABLE", 20, "exit 20 with status lines ['SATISFIABLE']: "),
            ("s UNSATISFIABLE", 1, "exit 1 with status lines ['UNSATISFIABLE']: "),
            ("s SATISFIABLE\ns SATISFIABLE", 10, "exit 10 with status lines ['SATISFIABLE', 'SATISFIABLE']: "),
            ("c nothing", 0, "exit 0 with status lines []: "),
        ):
            with self.subTest(output=output, code=code), self.stand_in("EIGS", output, code):
                answer = support.solve([], "formula.cnf")
                self.assertEqual(answer.status, status)
                self.assertEqual(answer.model, [1, -2, 3, 0] if "\nv" in output else None)
                self.assertEqual(answer.counters.get("conflicts"), "7" if "conflicts" in output else None)

    def test_without_times(self):
        output = "c vars=1 read_seconds=0.1\nc after 1 s: conflicts=7\nc cdcl: conflicts=9 seconds=12.5\ns UNKNOWN\n"
        self.assertEqual(support.without_times(output),
                         "c vars=1 read_seconds=*\nc cdcl: conflicts=9 seconds=*\ns UNKNOWN\n")

    def test_model_problem(self):
        for model, problem in (
            ([1, 2, -3, 0], None),
            ([-1, 2, -3, 0], "the model does not satisfy [1, -2]"),
            ([-1, -2, -3, 0], "the model does not satisfy [2, 3]"),
            (None, "no model"),
            ([1, 2, -3], "the model does not list variables 1 to 3 and a final 0"),
            ([1, 2, 0], "the model does not list variables 1 to 3 and a final 0"),
            ([2, 1, -3, 0], "the model does not list variables 1 to 3 and a final 0"),
        ):
            with self.subTest(model=model):
                self.assertEqual(support.model_problem(3, [[1, -2], [2, 3]], model), problem)

    def test_proof_problem(self):
        for output, code, problem in (
            ("s VERIFIED", 0, None),
            ("s VERIFIED", 1, "VERIFIED with nonzero exit status 1"),
            ("s NOT VERIFIED", 1, "NOT VERIFIED"),
            ("c WARNING: ignoring a deletion\ns VERIFIED", 0, "WARNING: ignoring a deletion"),
        ):
            with self.subTest(output=output, code=code), self.stand_in("DRAT_TRIM", output, code):
                found = support.proof_problem("formula.cnf", "proof.drat")
                self.assertEqual(found is None, problem is None, found)
                self.assertIn(problem or "", found or "")

    def test_fuzz(self):
        def run(bad, needed, *args, error=None):
            def check(seed, directory, seen):
                seen["cases"] += 1
                if seed == error:
                    raise KeyError(seed)
                return ["wrong answer"] if seed == bad else []
            with (mock.patch("sys.argv", ["fuzz.py", *args]), mock.patch.object(tempfile, "tempdir", str(self.dir)),
                  contextlib.redirect_stdout(io.StringIO()) as out):
                return support.fuzz(check, 5, needed, []), out.getvalue()
        self.assertEqual(run(None, ["cases"]), (0, "5 cases from seed 0, 0 failed: cases=5\n"))
        self.assertEqual(list(self.dir.iterdir()), [])
        for bad in "4", "104":
            status, out = run(int(bad), ["cases"], str(int(bad) - 4))
            self.assertEqual(status, 1)
            self.assertIn(f"FAIL seed {bad}: wrong answer\n", out)
            self.assertIn(f"repeat: python3 fuzz.py {bad} 1\n", out)
        # an exception is a problem of its seed, and the other cases still run
        status, out = run(None, ["cases"], error=2)
        self.assertEqual(status, 1)
        self.assertRegex(out, r"FAIL seed 2: Traceback (?s:.*)KeyError: 2\n(?s:.*)repeat: python3 fuzz.py 2 1\n5 cases ")
        status, out = run(None, ["cases", "proofs"])
        self.assertEqual((status, out.splitlines()[-1]), (1, "FAIL: no case reached proofs"))
        # too few cases to say that
        self.assertEqual(run(None, ["proofs"], "0", "4")[0], 0)

    def test_selftest(self):
        """It says whether a fuzzer finds the faults that it should find."""
        fuzzer = self.dir / "fuzz.py"
        first = "# EigenMiniSat on the command line"
        self.assertTrue((support.ROOT / "minisat.eigs").read_text().startswith(first))

        def run(problem, *plants):
            fuzzer.write_text(f"""import sys
sys.path.insert(0, {str(support.HERE)!r})
from support import ROOT, fuzz
sys.exit(fuzz(lambda *_: [{problem!r}] if {problem!r} in (ROOT / "minisat.eigs").read_text() else [], 1, [], []))
""")
            with (mock.patch("sys.argv", [str(fuzzer), "--selftest"]),
                  contextlib.redirect_stdout(io.StringIO()) as out):
                return support.fuzz(None, 1, [], [("a fault", "minisat.eigs", *plant) for plant in plants]), out.getvalue()
        status, out = run("# broken", (first, "# broken"), (first + ":", "# broken"))
        self.assertEqual((status, out), (0, "ok   found: a fault\n       FAIL seed 0: # broken\n" * 2))
        for problem, plants, reason in (
            ("# broken", [(first, "# broken"), (first, "# changed")], "FAIL not found: a fault (exit 0)"),
            ("# broken", [(first + "?", "# broken")], "FAIL: the text to break is not in minisat.eigs exactly once"),
            ("# broken", [("the", "# broken")], "FAIL: the text to break is not in minisat.eigs exactly once"),
            ("# broken", [], "FAIL: no use looking for 0 faults: exit 0 without one"),
            (first, [(first, "# broken")], "FAIL: no use looking for 1 faults: exit 1 without one"),
            ("# broken", [(first, "( # broken")], "FAIL not found: a fault (exit 1) Parse error"),
        ):
            status, out = run(problem, *plants)
            self.assertEqual(status, 1, out)
            self.assertIn(reason, out)


class Plants(unittest.TestCase):
    def test_every_plant_breaks_what_is_there(self):
        """A plant whose text has gone shows only in the weekly fuzzing. A change
        to the solver made one vanish that way; this runs with every test."""
        import fuzz_differential
        import fuzz_dimacs
        import fuzz_policy
        for fuzzer in fuzz_differential, fuzz_dimacs, fuzz_policy:
            names = [plant[0] for plant in fuzzer.PLANTS]
            self.assertEqual(len(names), len(set(names)), fuzzer.__name__)
            for what, name, old, new in fuzzer.PLANTS:
                with self.subTest(fuzzer=fuzzer.__name__, plant=what):
                    self.assertNotEqual(old, new)
                    self.assertEqual((support.ROOT / name).read_text().count(old), 1)


if __name__ == "__main__":
    unittest.main()
