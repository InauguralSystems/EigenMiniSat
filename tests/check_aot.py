#!/usr/bin/env python3
"""Compile minisat.eigs to a native program and check that it does exactly
what the interpreter does.

    python3 tests/check_aot.py --ouroboros DIR --eigenscript DIR [--output FILE]

--ouroboros is a checkout of InauguralSystems/ouroboros, the compiler, and
--eigenscript one of EigenScript, built: the native program links its runtime,
and the interpreter in it is the reference. Every command line runs in both.
Standard output, except for the times in it, standard error, the exit status
and the proof must be the same.
"""
import argparse
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from support import ROOT, without_times
from test_corpus import MANIFEST, ONLY_CDCL

OPTIONS = (
    ["--model"],
    ["--gf2", "--model"],
    ["--verbose"],
    ["--quiet"],
    ["--conflict-limit", "7"],
    ["--proof", "proof"],
    ["--proof", "proof", "--reduce-first", "1", "--reduce-step", "1"],
    ["--proof", "proof", "--reduce-first", "5", "--proof-deletions", "false"],
    ["--restart-policy", "luby", "--restart-first", "2"],
    ["--restart-policy", "geometric", "--phase-policy", "positive", "--var-decay", "0.6"],
)
BASELINES = ["--scan", "--model"], ["--watched", "--model"], ["--persistent", "--model"]
SIMPLE = str(ROOT / "tests/fixtures/simple_sat.cnf")
WITHOUT_ANSWER = (
    [], ["--help"], ["--version"], ["--bogus"], ["missing.cnf"], [str(ROOT / "minisat.eigs")],
    ["--conflict-limit", "x", SIMPLE], ["--restart-first", "0", SIMPLE], ["--proof", "/no/such", SIMPLE],
)


def command_lines():
    lines = [[*options, str(ROOT / f.path)] for f in MANIFEST
             for options in (*OPTIONS, *(BASELINES if f.name not in ONLY_CDCL else ()))]
    return lines + [list(line) for line in WITHOUT_ANSWER]


def behaviour(program, line):
    with tempfile.TemporaryDirectory(prefix="eigenminisat-aot-") as directory:
        done = subprocess.run([*program, *line], cwd=directory, capture_output=True, text=True, timeout=300)
        proof = Path(directory, "proof")
        return (done.returncode, without_times(done.stdout), done.stderr,
                proof.read_text() if proof.exists() else None)


def compare(interpreted, native, lines):
    """The command lines that the two programs treat differently."""
    different = []
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        for line, want, got in zip(lines, pool.map(lambda line: behaviour(interpreted, line), lines),
                                   pool.map(lambda line: behaviour(native, line), lines)):
            if want != got:
                different.append(line)
                print("DIFFERENT:", *line)
                for name, a, b in zip(("exit status", "stdout", "stderr", "proof"), want, got):
                    if a != b:
                        print(f"  {name}\n    interpreted: {a!r:.600}\n    native:      {b!r:.600}")
    return different


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ouroboros", type=Path, required=True)
    parser.add_argument("--eigenscript", type=Path, required=True)
    parser.add_argument("--output", type=Path, help="where to leave the native program")
    args = parser.parse_args()
    eigs = args.eigenscript.resolve() / "src/eigenscript"
    with tempfile.TemporaryDirectory(prefix="eigenminisat-aot-") as directory:
        output = (args.output or Path(directory, "minisat")).resolve()
        subprocess.run(["bash", str(args.ouroboros.resolve() / "aot/build.sh"), str(ROOT / "minisat.eigs"), str(output)],
                       env={**os.environ, "EIGS_DIR": str(args.eigenscript.resolve()), "EIGS": str(eigs)}, check=True)
        lines = command_lines()
        different = compare([str(eigs), str(ROOT / "minisat.eigs")], [str(output)], lines)
    print(f"{len(lines)} command lines, {len(different)} different")
    return 1 if different else 0


if __name__ == "__main__":
    sys.exit(main())
