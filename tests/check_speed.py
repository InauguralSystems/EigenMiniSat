#!/usr/bin/env python3
"""Count the instructions that a few fixed runs of the solver take, and fail
when a number is not the one written here, give or take 5 %.

    python3 tests/check_speed.py [--show]

No other test notices a solver that got twice as slow. Times differ from
machine to machine and from run to run; the instructions that valgrind counts
hardly do. They depend on the solver and on the EigenScript version. Whoever
changes one of them on purpose runs this with --show and writes the new numbers
here, so the history of this file is the history of the solver's speed.
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from support import EIGS, ROOT

TOLERANCE = 0.05
# EigenScript draws a new key for its hash tables in every run, which moves the
# numbers by 2 %.
ENVIRONMENT = {**os.environ, "EIGS_HASH_KEY": "0123456789abcdef" * 2}

# formula: the arguments of benchmarks/dump_cnf.eigs; options: those of the
# solver. The conflicts are counted because a run with another number of them is
# another search.
# old_proof: the bytes of a proof that the run's --proof replaces, or 0.
Run = namedtuple("Run", "what formula options conflicts million_instructions old_proof", defaults=(0,))
# The reader that cuts long lines into pieces made the third and fourth rows
# 6 % and 13 % cheaper (2026-12-24).
RUNS = [
    Run("searching with long clauses", "tseitin 4 4 1", "--conflict-limit 2000", 2000, 1188),
    Run("searching with short clauses", "random-3sat 200 854 1", "--conflict-limit 2000", 2000, 2214),
    Run("falsifying a clause one literal at a time", "chain-clause 10000", "--conflict-limit 1", 1, 598),
    # and preparing the search, which ends at the first conflict
    Run("reading 60,000 clauses", "random-3sat 20000 60000 1", "--conflict-limit 1", 1, 1664),
    # and a search that needs no conflict after that
    Run("finding and solving 3,600 XORs", "tseitin 60 60 0", "--gf2", 0, 6420),
    # which is checked before the search; without one the run takes 90, and
    # with regex_match and pieces of 4 KiB it took 5,425
    Run("checking an old proof of 5 MB", "tseitin 4 4 1", "--conflict-limit 1", 1, 361, 5000000),
]
# Lines like those of a proof
PROOF_LINES = b"d 1 -23 456 -7890 12345 0\n1 -23 456 -7890 0\n"


def prepare(run, directory):
    """Write the formula of a run, and its old proof, and return the formula's path."""
    cnf = Path(directory, "formula.cnf")
    with cnf.open("w") as out:
        subprocess.run([EIGS, str(ROOT / "benchmarks/dump_cnf.eigs"), *run.formula.split()],
                       stdout=out, check=True, timeout=120)
    if run.old_proof:
        Path(directory, "old.drat").write_bytes(PROOF_LINES * (run.old_proof // len(PROOF_LINES)))
    return cnf


def command(run, cnf):
    """The solver's part of a run."""
    proof = ["--proof", str(cnf.parent / "old.drat")] if run.old_proof else []
    return [EIGS, str(ROOT / "minisat.eigs"), *run.options.split(), *proof, str(cnf)]


def measure(run):
    """The conflicts of a run and how many million instructions it takes."""
    with tempfile.TemporaryDirectory(prefix="eigenminisat-speed-") as directory:
        cnf, counts = prepare(run, directory), Path(directory, "counts")
        done = subprocess.run(["valgrind", "--tool=cachegrind", "--cache-sim=no", f"--cachegrind-out-file={counts}",
                               *command(run, cnf)],
                              capture_output=True, text=True, timeout=600, env=ENVIRONMENT)
        conflicts = re.search(r"^c cdcl: .* conflicts=(\d+)", done.stdout, re.M)
        if done.returncode not in (0, 10, 20) or not conflicts:
            sys.exit(f"{run.what}: exit status {done.returncode}\n{done.stdout}{done.stderr[-2000:]}")
        return int(conflicts[1]), round(int(re.search(r"^summary: (\d+)", counts.read_text(), re.M)[1]) / 1e6)


def problem(run, conflicts, million_instructions):
    """What is not as the table says, or None."""
    if conflicts != run.conflicts:
        return f"{conflicts} conflicts instead of {run.conflicts}"
    change = million_instructions - run.million_instructions
    if abs(change) > TOLERANCE * run.million_instructions:
        return (f"{million_instructions:,} million instructions instead of {run.million_instructions:,} "
                f"({change / run.million_instructions:+.0%})")
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--show", action="store_true", help="print what this solver takes and compare nothing")
    args = parser.parse_args()
    failed = 0
    with ThreadPoolExecutor() as pool:
        for run, (conflicts, instructions) in zip(RUNS, pool.map(measure, RUNS)):
            wrong = None if args.show else problem(run, conflicts, instructions)
            failed += wrong is not None
            print(f"{run.what}: " + (f"FAIL {wrong}" if wrong else f"{instructions:,} million instructions"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
