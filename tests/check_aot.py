#!/usr/bin/env python3
"""Compile minisat.eigs to a native program and check that it does exactly
what the interpreter does.

    python3 tests/check_aot.py --ouroboros DIR --eigenscript DIR [--output FILE]

--ouroboros is a checkout of InauguralSystems/ouroboros, the compiler, and
--eigenscript one of EigenScript, built: the native program links its runtime,
and the interpreter in it is the reference. Every command line runs in both.
Standard output, except for the times in it, standard error, the exit status
and the proof, or the file it would replace, must be the same.
"""
import argparse
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def arguments():
    parser = argparse.ArgumentParser(description="Compile minisat.eigs and compare the program with the interpreter.")
    parser.add_argument("--ouroboros", type=Path, required=True, help="a checkout of ouroboros")
    parser.add_argument("--eigenscript", type=Path, required=True, help="a checkout of EigenScript, built")
    parser.add_argument("--output", type=Path, help="where to leave the native program")
    args = parser.parse_args()
    args.build = args.ouroboros.resolve() / "aot/build.sh"
    args.interpreter = args.eigenscript.resolve() / "src/eigenscript"
    if not args.build.is_file():
        parser.error(f"{args.build} not found: --ouroboros is a checkout of ouroboros")
    if not os.access(args.interpreter, os.X_OK):
        parser.error(f"{args.interpreter} not found: --eigenscript is a checkout of EigenScript, built")
    return args


if __name__ == "__main__":
    ARGS = arguments()
    # support finds an interpreter when it is imported. It must be this one,
    # and none has to be on the PATH.
    os.environ["EIGENSCRIPT_BIN"] = str(ARGS.interpreter)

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
UNSAT = str(ROOT / "tests/fixtures/pigeonhole_3_2.cnf")
# Files that are there before a command line that names them runs: --proof
# replaces only one that looks like a proof. The last three are larger than the
# pieces in which the check matches a file: a proof, a word in a middle piece,
# and a line longer than a piece between others.
OLD_FILES = {
    "proof.drat": b"1 -2 0\nd 1 -2 0\n0\n",
    "cut.drat": b"1 -2 0\nd 1 -",
    "bad-cut.drat": b"1 -2 0\n0 1",
    "first-line-cut.drat": b"1 -2",
    "notes.txt": b"- buy milk\n",
    "zero-byte.drat": b"1 0\n\0",
    "accent.txt": "\u00e9 0\n".encode(),
    "pieces.drat": b"1 -2 0\n" * 20000 + b"d 1 -2 0\n" * 20000 + b"0\n",
    "late-word.drat": b"1 -2 0\n" * 20000 + b"x 0\n" + b"1 -2 0\n" * 20000,
    "long-line.drat": b"1 0\n" * 20000 + b"2 " * 40000 + b"0\n" + b"1 0\n" * 20000,
}
WITHOUT_ANSWER = (
    [], ["--help"], ["--version"], ["--bogus"], ["missing.cnf"], [str(ROOT / "minisat.eigs")],
    ["--conflict-limit", "x", SIMPLE], ["--restart-first", "0", SIMPLE], ["--proof", "/no/such", SIMPLE],
)


def command_lines():
    lines = [[*options, str(ROOT / f.path)] for f in MANIFEST
             for options in (*OPTIONS, *(BASELINES if f.name not in ONLY_CDCL else ()))]
    old = [["--proof", name, formula] for name in OLD_FILES for formula in (SIMPLE, UNSAT)]
    return lines + old + [list(line) for line in WITHOUT_ANSWER]


def behaviour(program, line):
    with tempfile.TemporaryDirectory(prefix="eigenminisat-aot-") as directory:
        for name in OLD_FILES.keys() & set(line):
            Path(directory, name).write_bytes(OLD_FILES[name])
        done = subprocess.run([*program, *line], cwd=directory, capture_output=True, text=True, timeout=300)
        files = {name: Path(directory, name).read_bytes() for name in ("proof", *OLD_FILES)
                 if Path(directory, name).exists()}
        return done.returncode, without_times(done.stdout), done.stderr, files


def compare(interpreted, native, lines):
    """The command lines that the two programs treat differently."""
    different = []
    with ThreadPoolExecutor(os.cpu_count()) as pool:
        for line, want, got in zip(lines, pool.map(lambda line: behaviour(interpreted, line), lines),
                                   pool.map(lambda line: behaviour(native, line), lines)):
            if want != got:
                different.append(line)
                print("DIFFERENT:", *line)
                for name, a, b in zip(("exit status", "stdout", "stderr", "files"), want, got):
                    if a != b:
                        print(f"  {name}\n    interpreted: {a!r:.600}\n    native:      {b!r:.600}")
    return different


def main(args):
    with tempfile.TemporaryDirectory(prefix="eigenminisat-aot-") as directory:
        output = (args.output or Path(directory, "minisat")).resolve()
        built = subprocess.run(["bash", str(args.build), str(ROOT / "minisat.eigs"), str(output)],
                               env={**os.environ, "EIGS_DIR": str(args.eigenscript.resolve()),
                                    "EIGS": str(args.interpreter)})
        if built.returncode:
            print(f"The compiler failed (exit {built.returncode}).", file=sys.stderr)
            return 1
        lines = command_lines()
        different = compare([str(args.interpreter), str(ROOT / "minisat.eigs")], [str(output)], lines)
    print(f"{len(lines)} command lines, {len(different)} different")
    return 1 if different else 0


if __name__ == "__main__":
    sys.exit(main(ARGS))
