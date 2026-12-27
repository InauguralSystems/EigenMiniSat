"""What the Python tests share: running minisat.eigs, checks of its answers that
use none of its code, and the loop of the fuzzers."""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import traceback
from collections import Counter, namedtuple
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "benchmarks"))
import drat_verdict

# The tree under test; another one when a planted fault is being looked for.
ROOT = Path(os.environ.get("EIGENMINISAT_ROOT") or HERE.parent)


def program(variable, name, elsewhere=None):
    """The full path of a program: what `variable` in the environment says, else
    `name` on the PATH, else `elsewhere`. None if it is not there."""
    path = shutil.which(os.environ.get(variable) or shutil.which(name) or elsewhere or name)
    return path and os.path.abspath(path)


EIGS = program("EIGENSCRIPT_BIN", "eigenscript", HERE.parent.parent / "EigenScript/src/eigenscript")
DRAT_TRIM = program("DRAT_TRIM", "drat-trim")
if EIGS is None:
    sys.exit("eigenscript not found. CONTRIBUTING.md says how to set it up.")

EXIT_CODE = {"SATISFIABLE": 10, "UNSATISFIABLE": 20, "UNKNOWN": 0}


class Answer(namedtuple("Answer", "status model counters out err code")):
    """`status` is SAT, UNSAT, UNKNOWN, or says what is wrong with the output."""

    @property
    def has_proof(self):
        return re.search(r"(?m)^c proof written, \d+ bytes$", self.out) is not None


def solve(args, cnf, timeout=120):
    """Run minisat.eigs on a file and read its answer."""
    try:
        done = subprocess.run([EIGS, str(ROOT / "minisat.eigs"), *args, str(cnf)],
                              capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return Answer(f"no answer in {timeout} s", None, {}, "", "", None)
    lines = done.stdout.splitlines()
    status = [line[2:] for line in lines if line.startswith("s ")]
    if len(status) != 1 or EXIT_CODE.get(status[0]) != done.returncode:
        status = f"exit {done.returncode} with status lines {status}: {done.stderr[:300]}"
    else:
        status = {"SATISFIABLE": "SAT", "UNSATISFIABLE": "UNSAT"}.get(status[0], status[0])
    model = [int(x) for line in lines if line.startswith("v ") for x in line.split()[1:]]
    counters = [line for line in lines if re.match(r"c (cdcl|scan|watched|persistent):", line)]
    counters = dict(re.findall(r"(\w+)=(\S+)", counters[0])) if counters else {}
    return Answer(status, model or None, counters, done.stdout, done.stderr, done.returncode)


def proof_piece():
    """PROOF_PIECE in minisat.eigs, so that tests can make old proofs that the
    check takes in several pieces."""
    found = re.search(r"(?m)^PROOF_PIECE is (\d+)$", (ROOT / "minisat.eigs").read_text())
    if found is None:
        raise LookupError(f"{ROOT / 'minisat.eigs'} has no line 'PROOF_PIECE is N'")
    return int(found.group(1))


def sanitized():
    """Whether the interpreter is a sanitizer build, which cannot run under a
    limit on its address space."""
    return re.search(rb"__(asan|tsan|ubsan)_", Path(EIGS).read_bytes()) is not None


def without_times(output):
    """The part of the output that must be the same in every run: no times, and
    no progress lines, which only a run that takes long enough prints."""
    output = re.sub(r"(?m)^c after \d+ s: .*\n", "", output)
    return re.sub(r"(?m)^(c .*seconds=)\S+$", r"\1*", output)


def read_cnf(path):
    """(nvars, clauses) of a well-formed file, without the solver's reader."""
    nvars, clauses, clause = None, [], []
    for line in Path(path).read_text().splitlines():
        if line.strip() == "%":
            break
        if line.startswith("p"):
            nvars = int(line.split()[2])
        elif not line.startswith("c"):
            for literal in map(int, line.split()):
                if literal:
                    clause.append(literal)
                else:
                    clauses.append(clause)
                    clause = []
    return nvars, clauses


def write_cnf(path, nvars, clauses):
    lines = [f"p cnf {nvars} {len(clauses)}"] + [" ".join(map(str, [*c, 0])) for c in clauses]
    Path(path).write_text("\n".join(lines) + "\n")


def model_problem(nvars, clauses, model):
    """None if the v lines hold a complete model of the clauses, else why not."""
    if model is None:
        return "no model"
    if [abs(x) for x in model] != list(range(1, nvars + 1)) + [0]:
        return f"the model does not list variables 1 to {nvars} and a final 0"
    true = set(model)
    for clause in clauses:
        if not true.intersection(clause):
            return f"the model does not satisfy {clause}"
    return None


def proof_problem(cnf, proof, timeout=300):
    """None if drat-trim verifies the proof of the formula and has nothing to
    warn about, such as deleting a clause that is not there, else why not."""
    if DRAT_TRIM is None:
        sys.exit("drat-trim not found. CONTRIBUTING.md says how to set it up.")
    try:
        done = subprocess.run([DRAT_TRIM, str(cnf), str(proof)], capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return f"drat-trim: no verdict in {timeout} s"
    output = done.stdout + done.stderr
    verified, reason = drat_verdict.classify(done.returncode, output)
    if not verified:
        return f"drat-trim: {reason}, exit {done.returncode}"
    warning = re.search(rb"WARNING: [^\r\n]*", output)
    return f"drat-trim: {warning[0].decode(errors='replace')}" if warning else None


def pigeonhole(pigeons, holes):
    """At least one hole for every pigeon, at most one pigeon for every hole."""
    def var(pigeon, hole):
        return pigeon * holes + hole + 1
    clauses = [[var(p, h) for h in range(holes)] for p in range(pigeons)]
    clauses += [[-var(a, h), -var(b, h)] for h in range(holes) for b in range(pigeons) for a in range(b)]
    return pigeons * holes, clauses


def random_clause(rng, nvars, size):
    return [rng.choice((v, -v)) for v in rng.sample(range(1, nvars + 1), min(size, nvars))]


def xor_clauses(variables, rhs):
    """The 2^(k-1) clauses that say that the variables add up to rhs."""
    rows = range(1 << len(variables))
    return [[-v if row >> i & 1 else v for i, v in enumerate(variables)]
            for row in rows if row.bit_count() % 2 != rhs]


def fuzz(check, count, needed, plants):
    """The command line of a fuzzer: [SEED [COUNT]] [--jobs N] [--selftest].

    check(seed, directory, seen) looks at one random case. It returns a list of
    problems and counts in `seen` what the case reached. A run of `count`
    cases or more also fails when it never reached one of `needed`: it would
    say nothing about it.

    --selftest runs with every fault in `plants`, a list of (what it breaks,
    file, text in it, its replacement), in a copy of the tree. The run must fail.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("seed", nargs="?", type=int, default=0)
    parser.add_argument("count", nargs="?", type=int, default=count)
    parser.add_argument("--jobs", type=int, default=os.cpu_count())
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        parser.error("COUNT must be 1 or more")
    if args.selftest:
        return selftest(plants, args)

    work = Path(tempfile.mkdtemp(prefix="eigenminisat-fuzz-"))

    def run(seed):
        directory = work / str(seed)
        directory.mkdir()
        seen = Counter()
        try:
            problems = check(seed, directory, seen)
        except Exception:
            problems = [traceback.format_exc()]
        if not problems:
            shutil.rmtree(directory)
        return seed, problems, seen

    total = Counter()
    failed = []
    with ThreadPoolExecutor(args.jobs) as pool:
        for seed, problems, seen in pool.map(run, range(args.seed, args.seed + args.count)):
            total += seen
            if problems:
                failed.append(seed)
            for problem in problems:
                print(f"FAIL seed {seed}: {problem}")
            if problems:
                print(f"  files: {work / str(seed)}\n  repeat: python3 {sys.argv[0]} {seed} 1", flush=True)
    print(f"{args.count} cases from seed {args.seed}, {len(failed)} failed:",
          " ".join(f"{name}={total[name]}" for name in sorted(total)))
    missed = [name for name in needed if total[name] == 0] if args.count >= count else []
    if missed:
        print("FAIL: no case reached", ", ".join(missed))
    if not failed:
        shutil.rmtree(work)
    return 1 if failed or missed else 0


def selftest(plants, args):
    """The fuzzer must find every fault, and nothing without them."""
    with tempfile.TemporaryDirectory(prefix="eigenminisat-plant-") as directory:
        shutil.copytree(ROOT / "lib", Path(directory, "lib"))
        shutil.copy(ROOT / "minisat.eigs", directory)

        def run():
            return subprocess.run([sys.executable, sys.argv[0], str(args.seed), str(args.count), "--jobs", str(args.jobs)],
                                  env={**os.environ, "EIGENMINISAT_ROOT": directory, "TMPDIR": directory},
                                  capture_output=True, text=True)

        done = run()
        if done.returncode != 0 or not plants:
            print(f"FAIL: no use looking for {len(plants)} faults: exit {done.returncode} without one\n"
                  f"{done.stdout}{done.stderr}")
            return 1
        missed = 0
        for what, name, old, new in plants:
            file = Path(directory, name)
            text = file.read_text()
            if text.count(old) != 1:
                print(f"FAIL: the text to break is not in {name} exactly once: {what}")
                missed += 1
                continue
            file.write_text(text.replace(old, new))
            # what does not even start shows nothing about the fuzzer
            done = subprocess.run([EIGS, str(Path(directory, "minisat.eigs")), "--version"],
                                  capture_output=True, text=True)
            if done.returncode == 0:
                done = run()
            file.write_text(text)
            found = [line for line in done.stdout.splitlines() if line.startswith("FAIL seed")]
            if done.returncode == 1 and found:
                print(f"ok   found: {what}\n       {found[0][:150]}")
            else:
                print(f"FAIL not found: {what} (exit {done.returncode}) {done.stderr[-300:]}")
                missed += 1
    return 1 if missed else 0
