#!/usr/bin/env python3
"""check_speed.py must notice a slower solver, a faster one and another search."""
import re
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from check_speed import RUNS, Run, command, problem
from support import EIGS, ROOT


class Problem(unittest.TestCase):
    run_ = Run("a run", "tseitin 3 3 1", "--conflict-limit 2000", 2000, 1000)

    def test_within_the_tolerance(self):
        for instructions in (950, 1000, 1050):
            self.assertIsNone(problem(self.run_, 2000, instructions))

    def test_outside(self):
        for conflicts, instructions, message in (
            (2000, 1060, "1,060 million instructions instead of 1,000 (+6%)"),
            (2000, 940, "940 million instructions instead of 1,000 (-6%)"),
            (1999, 1000, "1999 conflicts instead of 2000"),
        ):
            self.assertEqual(problem(self.run_, conflicts, instructions), message)

    def test_every_run_has_its_number(self):
        for run in RUNS:
            self.assertGreater(run.million_instructions, 0, run.what)

    def test_every_run_has_its_conflicts(self):
        """Without valgrind, which CI runs only in the weekly workflow: the solver
        takes the options of every run and needs the conflicts written there."""
        def conflicts(run):
            with tempfile.TemporaryDirectory(prefix="eigenminisat-speed-") as directory:
                cnf = Path(directory, "formula.cnf")
                with cnf.open("w") as out:
                    subprocess.run([EIGS, str(ROOT / "benchmarks/dump_cnf.eigs"), *run.formula.split()],
                                   stdout=out, check=True, timeout=120)
                done = subprocess.run(command(run, cnf), capture_output=True, text=True, timeout=120)
            found = re.search(r"(?m)^c cdcl: .* conflicts=(\d+)", done.stdout)
            return done.returncode in (0, 10, 20), done.stderr, found and int(found[1])
        with ThreadPoolExecutor() as pool:
            for run, got in zip(RUNS, pool.map(conflicts, RUNS)):
                self.assertEqual(got, (True, "", run.conflicts), run.what)


if __name__ == "__main__":
    unittest.main()
