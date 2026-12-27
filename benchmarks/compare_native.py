#!/usr/bin/env python3
"""Compare EigenMiniSat with MiniSat on the same formulas.

    python3 benchmarks/compare_native.py [options] FORMULA.cnf ...

How long a solver takes for a formula depends on how lucky its search is: the
same formula with other names for its variables can take ten times longer.
So both solvers get several copies of each formula, with other names, signs
and orders, and a Markdown table shows the median of every column: the CPU
seconds of the whole process, conflicts, propagations, and propagations per
second. In runs that are long enough for the start not to matter, the last one
compares the machinery alone, because a propagation is the same work in every
solver.

A copy is the same in every run, so that the table also shows what a change to
the solver does. The solvers take turns: a slow minute of the machine hits all
of them. All copies must get the same answer from everyone, as they are equally
satisfiable. benchmarks/dump_cnf.eigs writes formulas to compare on.
"""
import argparse
import os
import platform
import random
import re
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
from collections import namedtuple
from pathlib import Path

from certificates import read_formula
from common import ROOT, Failure, ems_report, require

NAMES = {"SATISFIABLE": "SAT", "UNSATISFIABLE": "UNSAT", "INDETERMINATE": "UNKNOWN", "UNKNOWN": "UNKNOWN"}
GRACE = 60  # seconds a solver may take to stop at its limit
Run = namedtuple("Run", "answer seconds conflicts propagations")


def read_ems(done):
    verdict, counters = ems_report(done.stdout, done.returncode)
    return NAMES[verdict], int(counters["conflicts"]), int(counters["propagations"])


def read_minisat(done):
    text = done.stdout.decode(errors="replace")
    verdicts = re.findall(r"^(SATISFIABLE|UNSATISFIABLE|INDETERMINATE)$", text, re.M)
    require(len(verdicts) == 1 and done.returncode == {"SAT": 10, "UNSAT": 20, "UNKNOWN": 0}[NAMES[verdicts[0]]],
            f"MiniSat: exit {done.returncode} with {verdicts}: {done.stderr[-300:]}")
    counts = [re.search(rf"^{name} *: *([0-9]+)", text, re.M) for name in ("conflicts", "propagations")]
    require(all(counts), "MiniSat: no conflicts or propagations in its report")
    return NAMES[verdicts[0]], *(int(count[1]) for count in counts)


def find(program, hint):
    """The path of a program: a file, or a name on the PATH. Sanitizer builds are
    refused: they run several times slower, and nothing in the output says so."""
    path = shutil.which(program)
    require(path, f"{program} not found; {hint}")
    require(not re.search(rb"__(asan|tsan|ubsan)_", Path(path).read_bytes()), f"{program} is a sanitizer build")
    return path


def renamed(formula, seed):
    """The text of the formula with other names, signs and orders, chosen by the seed."""
    rng = random.Random(seed)
    names = list(range(1, formula.variables + 1))
    rng.shuffle(names)
    names = [0] + [name * rng.choice((1, -1)) for name in names]
    clauses, clause = [], []
    for literal in formula.literals:
        if literal:
            clause.append(names[literal] if literal > 0 else -names[-literal])
        else:
            clauses.append(clause)
            clause = []
    for clause in clauses:
        rng.shuffle(clause)
    rng.shuffle(clauses)
    lines = [f"p cnf {formula.variables} {len(clauses)}"] + [" ".join(map(str, [*clause, 0])) for clause in clauses]
    return "\n".join(lines) + "\n"


def measure(command, read, limit):
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    try:
        done = subprocess.run(command, capture_output=True, timeout=limit + GRACE)
    except subprocess.TimeoutExpired as error:
        raise Failure(f"{' '.join(command)}: still running {GRACE} s after its limit") from error
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    answer, conflicts, propagations = read(done)
    seconds = after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime
    return Run(answer, seconds, conflicts, propagations)


def compare(solvers, path, copies, limit):
    """{solver: its runs}, one for each copy of the formula."""
    try:
        formula = read_formula(path)
    except OSError as error:
        raise Failure(f"{path}: {error.strerror}") from error
    except ValueError as error:
        raise Failure(f"{path}: {error}") from error
    runs = {name: [] for name in solvers}
    with tempfile.TemporaryDirectory(prefix="eigenminisat-compare-") as directory:
        copy = Path(directory, "copy.cnf")
        for seed in range(1, copies + 1):
            copy.write_text(renamed(formula, seed))
            for name, (command, read) in solvers.items():
                runs[name].append(measure([*command, str(copy)], read, limit))
    answers = {run.answer for results in runs.values() for run in results} - {"UNKNOWN"}
    require(len(answers) <= 1, f"{path}: the solvers disagree: {runs}")
    return runs


def table_row(formula, solver, runs):
    solved = [run for run in runs if run.answer != "UNKNOWN"]
    answer = f"{len(solved)} of {len(runs)} solved" if len(solved) < len(runs) else solved[0].answer
    seconds = statistics.median(run.seconds for run in runs)
    counts = [statistics.median(values) for values in (
        [run.conflicts for run in runs], [run.propagations for run in runs],
        [run.propagations / max(run.seconds, 0.001) for run in runs])]
    return f"| {formula} | {solver} | {answer} | {seconds:.2f} | " + " | ".join(f"{n:,.0f}" for n in counts) + " |"


def machine():
    model = re.search(r"model name\s*: (.*)", Path("/proc/cpuinfo").read_text())
    return f"{model[1] if model else platform.machine()}, {os.cpu_count()} CPUs"


def main():
    parser = argparse.ArgumentParser(description="Compare EigenMiniSat with MiniSat on the same formulas.")
    parser.add_argument("formulas", nargs="+", type=Path, metavar="FORMULA.cnf")
    parser.add_argument("--copies", type=int, default=5, help="renamed copies of each formula (5)")
    parser.add_argument("--time-limit", type=int, default=300, help="seconds per run (300)")
    parser.add_argument("--aot", type=Path, help="also run this native build (tests/check_aot.py --output)")
    parser.add_argument("--minisat", default="minisat")
    args = parser.parse_args()
    require(args.copies > 0, "--copies must be 1 or more")
    require(args.time_limit > 0, "--time-limit must be 1 or more")
    eigs = os.environ.get("EIGENSCRIPT_BIN") or shutil.which("eigenscript")
    eigs = find(eigs or str(ROOT.parent / "EigenScript/src/eigenscript"), "set EIGENSCRIPT_BIN to the runtime")
    limit = str(args.time_limit)
    solvers = {"EigenMiniSat": ([eigs, str(ROOT / "minisat.eigs"), "--time-limit", limit], read_ems)}
    if args.aot:
        native = find(str(args.aot.resolve()), "tests/check_aot.py --output builds it")
        solvers["EigenMiniSat, compiled"] = ([native, "--time-limit", limit], read_ems)
    minisat = find(args.minisat, "Debian and Ubuntu have a package minisat")
    solvers["MiniSat"] = ([minisat, f"-cpu-lim={limit}"], read_minisat)

    version = subprocess.run([eigs, "--version"], capture_output=True, text=True, check=True).stdout.strip()
    print(f"EigenScript {version}; {machine()}; medians over {args.copies} copies of each formula\n")
    print("| formula | solver | answer | CPU s | conflicts | propagations | per second |")
    print("|---|---|---|---:|---:|---:|---:|")
    for path in args.formulas:
        for name, runs in compare(solvers, path, args.copies, args.time_limit).items():
            print(table_row(path.stem, name, runs), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Failure as problem:
        sys.exit(f"compare_native.py: {problem}")
