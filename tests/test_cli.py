#!/usr/bin/env python3
"""The command line of minisat.eigs: exit status, output lines, what it
refuses, limits and proof files. Needs no drat-trim (see run_proof_check.sh)."""
import functools
import json
import lzma
import os
import random
import re
import resource
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from support import EIGS, ROOT, model_problem, pigeonhole, proof_piece, sanitized, solve, without_times, write_cnf

SOLVERS = ([], ["--cdcl"], ["--scan"], ["--watched"], ["--persistent"])
SAT = 3, [[1, 2], [-1, 3], [-2, -3]]
UNSAT = 2, [[1, 2], [1, -2], [-1, 2], [-1, -2]]
# v1 xor v2, v2 xor v3, v1 xor v3: only the sum of all three is a contradiction
XORS = 3, [[1, 2], [-1, -2], [2, 3], [-2, -3], [1, 3], [-1, -3]]
# v3 and v4 both equal v1 xor v2, and clauses that are no XOR need them to differ
MIXED = 5, [[1, 2, -3], [1, -2, 3], [-1, 2, 3], [-1, -2, -3], [1, 2, -4], [1, -2, 4], [-1, 2, 4], [-1, -2, -4],
            [3, 4, 5], [3, 4, -5], [-3, -4, 5], [-3, -4, -5]]

# In a program with this code, checking an old proof takes two seconds longer,
# on any machine, and says that it ran.
SLOW_CHECK = """
right_looks_like_proof is looks_like_proof
define looks_like_proof(text) as:
    print of "c slow check"
    usleep of 2000000
    return right_looks_like_proof of text
"""

# A value for every search option, and what shows that the solver used it.
SEARCH_OPTIONS = {
    "--restart-policy": ("none", lambda c, base: c["restarts"] == "0"),
    "--restart-first": ("3", lambda c, base: int(c["restarts"]) > int(base["restarts"])),
    "--restart-growth": ("9", None),  # needs the geometric policy, see below
    "--restart-margin": ("9", lambda c, base: c["restarts"] == "0"),
    "--phase-policy": ("negative", lambda c, base: c != base),
    "--var-decay": ("0.5", lambda c, base: c != base),
    "--reduce-policy": ("none", lambda c, base: c == base),
    "--reduce-first": ("40", lambda c, base: int(c["reductions"]) > 0),
    "--reduce-step": ("40", lambda c, base: c == base),
    "--proof-deletions": ("false", lambda c, base: c == base),
}


class CommandLine(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="eigenminisat-cli-")
        self.addCleanup(directory.cleanup)
        self.dir = Path(directory.name)
        write_cnf(self.dir / "sat.cnf", *SAT)
        write_cnf(self.dir / "unsat.cnf", *UNSAT)
        write_cnf(self.dir / "xors.cnf", *XORS)
        write_cnf(self.dir / "mixed.cnf", *MIXED)
        write_cnf(self.dir / "php.cnf", *pigeonhole(6, 5))
        write_cnf(self.dir / "hard.cnf", *pigeonhole(11, 10))
        (self.dir / "bad.cnf").write_text("p cnf 2 2\n1 2 0\n-1 x 0\n")
        (self.dir / "link.drat").symlink_to("unsat.cnf")

    def run_cli(self, *args, program=str(ROOT / "minisat.eigs"), **options):
        options = {"capture_output": True, "text": True, "timeout": 60, **options}
        return subprocess.run([EIGS, program, *args], cwd=self.dir, **options)

    def check_refused(self, done, reason):
        """One line on stderr that says why, exit status 1 and no answer."""
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertNotRegex(done.stdout, "(?m)^s ")
        self.assertRegex(done.stderr, r"\Aminisat\.eigs: .*\n\Z")
        self.assertIn(reason, done.stderr)

    def altered(self, file, code):
        """A copy of the program with more code at the end of one library, or,
        in minisat.eigs, just before it calls main."""
        shutil.copytree(ROOT / "lib", self.dir / "lib")
        shutil.copy(ROOT / "minisat.eigs", self.dir)
        if file == "minisat.eigs":
            path = self.dir / file
            text = path.read_text()
            self.assertTrue(text.endswith("\nmain of null\n"))
            path.write_text(text.removesuffix("main of null\n") + code + "\nmain of null\n")
        else:
            with (self.dir / "lib" / file).open("a") as stream:
                stream.write(code)
        return "minisat.eigs"

    def peak_memory(self, *args):
        """Run the program, and return its exit status, its stderr and the most
        memory it held at once (its peak resident set), in bytes."""
        with tempfile.TemporaryFile(dir=self.dir) as err:
            child = subprocess.Popen([EIGS, str(ROOT / "minisat.eigs"), *args], cwd=self.dir,
                                     stdout=subprocess.DEVNULL, stderr=err)
            began = time.monotonic()
            # os.wait4 says what the process used; Popen.wait does not
            pid, status, usage = os.wait4(child.pid, os.WNOHANG)
            while pid == 0:
                if time.monotonic() - began > 60:
                    # not child.kill(), which may reap the process first
                    os.kill(child.pid, signal.SIGKILL)
                time.sleep(0.01)
                pid, status, usage = os.wait4(child.pid, os.WNOHANG)
            child.returncode = os.waitstatus_to_exitcode(status)
            err.seek(0)
            # in kilobytes on Linux, and in bytes on macOS
            return child.returncode, err.read().decode(), usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)

    def solve(self, *args):
        *options, name = args
        return solve(options, self.dir / name)

    # solve() checks that the exit status fits the one status line
    def test_answers(self):
        for solver in SOLVERS:
            for gf2 in ([], ["--gf2"]):
                with self.subTest(solver=solver, gf2=gf2):
                    self.assertEqual(self.solve(*solver, *gf2, "sat.cnf").status, "SAT")
                    self.assertEqual(self.solve(*solver, *gf2, "unsat.cnf").status, "UNSAT")
                    self.assertEqual(self.solve(*solver, *gf2, "xors.cnf").status, "UNSAT")

    def test_the_counters_name_the_solver(self):
        for solver in SOLVERS:
            name = (solver or ["--cdcl"])[0][2:]
            self.assertRegex(self.solve(*solver, "sat.cnf").out, rf"(?m)^c {name}: decisions=")

    def test_models(self):
        wide = 3000, [[1, 2], [-3000, -7]]
        write_cnf(self.dir / "wide.cnf", *wide)
        # its values fill the line, so that the final 0 needs another one
        full = 28, [[-1], [-2]] + [[v] for v in range(3, 29)]
        write_cnf(self.dir / "full.cnf", *full)
        for solver in SOLVERS:
            for name, formula in (("sat.cnf", SAT), ("wide.cnf", wide), ("full.cnf", full)):
                with self.subTest(solver=solver, formula=name):
                    answer = self.solve(*solver, "--model", name)
                    self.assertEqual(answer.status, "SAT")
                    self.assertIsNone(model_problem(*formula, answer.model))
                    values = [len(line) for line in answer.out.splitlines() if line.startswith("v")]
                    self.assertEqual(max(values), {"sat.cnf": 10, "wide.cnf": 77, "full.cnf": 78}[name])
        self.assertIsNone(self.solve("sat.cnf").model)
        self.assertIsNone(self.solve("--model", "unsat.cnf").model)

    def from_everywhere(self, text, **options):
        """The result with this text on standard input, for each kind of it."""
        run = functools.partial(self.run_cli, "--quiet", "-", **options)
        yield "a pipe", run(input=text)
        # Node.js gives its children a socket, which has no name to open.
        ours, theirs = socket.socketpair()
        with ours, theirs:
            ours.sendall(text.encode())
            ours.shutdown(socket.SHUT_WR)
            yield "a socket", run(stdin=theirs)
        # A file is read from where the last reader stopped.
        with (self.dir / "note.txt").open("w+b", buffering=0) as named, tempfile.TemporaryFile(buffering=0) as deleted:
            for name, file in ("a file", named), ("a deleted file", deleted):
                file.write(b"not DIMACS\n" + text.encode())
                file.seek(len(b"not DIMACS\n"))
                yield name, run(stdin=file)
        # Nobody else opens the pipe once all has been written.
        os.mkfifo(self.dir / "pipe")
        reader = os.open(self.dir / "pipe", os.O_RDONLY | os.O_NONBLOCK)
        (self.dir / "pipe").write_text(text)
        os.set_blocking(reader, True)
        with open(reader) as pipe:
            yield "a named pipe", run(stdin=pipe)

    def test_standard_input(self):
        text = (self.dir / "php.cnf").read_text()
        for name, done in self.from_everywhere(text):
            self.assertEqual((done.stdout, done.stderr), ("s UNSATISFIABLE\n", ""), name)
        for nothing in {"input": ""}, {"stdin": subprocess.DEVNULL}, {"preexec_fn": lambda: os.close(0)}:
            self.check_refused(self.run_cli("-", **nothing), "standard input is empty or cannot be read")

    def test_a_writer_that_is_late(self):
        """Reading from a pipe that does not block would fail at first."""
        reader, writer = os.pipe()
        os.set_blocking(reader, False)
        with open(reader) as pipe, subprocess.Popen([EIGS, str(ROOT / "minisat.eigs"), "--quiet", "-"], stdin=pipe,
                                                    stdout=subprocess.PIPE, text=True) as program:
            time.sleep(0.5)
            with open(writer, "w") as late:
                late.write((self.dir / "unsat.cnf").read_text())
            self.assertEqual(program.communicate(timeout=60)[0], "s UNSATISFIABLE\n")

    def test_the_longest_standard_input(self):
        program = self.altered("dimacs.eigs", "\n_DIMACS_MAX_BYTES is 100\n")
        for size in 100, 101:
            # A line of the comment that fills it is not read as a whole.
            text = (self.dir / "sat.cnf").read_text() + "c"
            for name, done in self.from_everywhere(text + "x" * (size - len(text)), program=program):
                with self.subTest(size=size, of=name):
                    if size == 100:
                        self.assertEqual((done.returncode, done.stderr), (10, ""))
                    else:
                        self.check_refused(done, "-: more than 100 bytes")
            (self.dir / "pipe").unlink()
        # Nobody can tell whether a file is a proof if it cannot be read.
        (self.dir / "old.drat").write_text("1 0\n" * 25)
        self.assertEqual(self.run_cli("--proof", "old.drat", "unsat.cnf", program=program).returncode, 20)
        (self.dir / "old.drat").write_text("1 0\n" * 26)
        self.check_refused(self.run_cli("--proof", "old.drat", "unsat.cnf", program=program),
                           "--proof would overwrite 'old.drat', which has more than 100 bytes, too many to check that it is a proof")
        self.assertEqual((self.dir / "old.drat").read_text(), "1 0\n" * 26)

    def test_a_proof_that_cannot_be_read(self):
        """Is not taken for something else. Root can read any file, so the test
        makes reading fail."""
        program = self.altered("dimacs.eigs", """
right_read is read_text
define read_text(path, cap) as:
    if path == "old.drat":
        throw of {"kind": "io", "message": "read_text: 'old.drat': Permission denied"}
    return right_read of [path, cap]
""")
        (self.dir / "old.drat").write_text("1 0\n")
        self.check_refused(self.run_cli("--proof", "old.drat", "unsat.cnf", program=program),
                           "--proof would overwrite 'old.drat', which cannot be read to check that it is a proof: Permission denied")

    def test_quiet_prints_only_the_answer(self):
        done = self.run_cli("--quiet", "--model", "--gf2", "sat.cnf")
        self.assertEqual({line[0] for line in done.stdout.splitlines()}, {"s", "v"})

    def test_refusals(self):
        """One line on stderr, exit status 1, no answer and no file changed."""
        (self.dir / "hard link").hardlink_to(self.dir / "unsat.cnf")
        (self.dir / "sat.cnf.xz").write_bytes(lzma.compress((self.dir / "sat.cnf").read_bytes()))
        (self.dir / "diary").write_text("dear diary\n")
        before = {p.name: p.read_bytes() for p in self.dir.iterdir()}
        os.mkfifo(self.dir / "pipe")
        for args, reason in (
            ([], "no formula given"),
            (["sat.cnf", "unsat.cnf"], "one formula at a time"),
            (["missing.cnf"], "'missing.cnf': No such file"),
            (["."], "Is a directory"),
            (["--bogus", "sat.cnf"], "unknown option --bogus"),
            (["sat.cnf", "-x"], "unknown option -x"),
            (["-=x", "sat.cnf"], "unknown option -=x"),
            (["--=", "sat.cnf"], "unknown option --=;"),
            (["-xrestart-first", "5", "sat.cnf"], "unknown option -xrestart-first"),
            (["--restart_first", "5", "sat.cnf"], "unknown option --restart_first"),
            (["--model=1", "sat.cnf"], "--model takes no value"),
            (["--model", "--model", "sat.cnf"], "--model is given twice"),
            (["--cdcl", "--scan", "sat.cnf"], "one solver at a time"),
            (["--bench", "--random-bench"], "one benchmark at a time"),
            (["--bench", "sat.cnf"], "--bench takes no formula"),
            (["--size", "2", "sat.cnf"], "--size needs a benchmark"),
            (["--manifest", "m", "sat.cnf"], "--manifest needs --corpus-bench"),
            (["--corpus-bench", "--size", "2"], "--corpus-bench takes no --size"),
            (["--corpus-bench"], "no manifest at 'tests/corpus/manifest.txt'"),
            (["--bench", "--size", "0"], "--size cannot be 0"),
            (["--bench", "--size", "1001"], "--size must be between 1 and 1000"),
            (["--bench", "--model"], "--bench takes no --model"),
            (["--time-limit", "5", "--random-bench"], "--random-bench takes no --time-limit"),
            (["--corpus-bench", "--quiet"], "--corpus-bench takes no --quiet"),
            (["--bench", "--manifest", "m"], "--bench takes no --manifest"),
            (["--bench", "--size", "1.5"], "--size cannot be 1.5"),
            (["--conflict-limit", "-3", "sat.cnf"], "--conflict-limit cannot be -3"),
            (["--conflict-limit", "0", "sat.cnf"], "--conflict-limit cannot be 0"),
            (["--conflict-limit", "2.5", "sat.cnf"], "--conflict-limit cannot be 2.5"),
            (["--corpus-bench", "--manifest", "."], "minisat.eigs: '.': Is a directory"),
            (["--time-limit", "soon", "sat.cnf"], "--time-limit needs a number, not 'soon'"),
            (["--time-limit", "nan", "sat.cnf"], "--time-limit"),
            (["sat.cnf", "--proof"], "--proof needs a value"),
            (["--proof", "--model", "unsat.cnf"], "--proof needs a value"),
            (["--restart-policy", "Luby", "sat.cnf"], "restart_policy must be one of"),
            (["--restart-first", "0", "sat.cnf"], "restart_first must be between"),
            (["--restart-first", "ten", "sat.cnf"], "--restart-first needs a number, not 'ten'"),
            (["--proof-deletions", "0", "sat.cnf"], "--proof-deletions must be true or false, not '0'"),
            (["--scan", "--restart-first", "5", "sat.cnf"], "--restart-first needs the --cdcl solver"),
            (["--watched", "--proof", "p", "sat.cnf"], "--proof needs the --cdcl solver"),
            (["--persistent", "--time-limit", "5", "sat.cnf"], "--time-limit needs the --cdcl solver"),
            (["--scan", "--verbose", "sat.cnf"], "--verbose needs the --cdcl solver"),
            (["--verbose", "--quiet", "sat.cnf"], "--verbose or --quiet"),
            (["--proof", "unsat.cnf", "unsat.cnf"], "--proof would overwrite 'unsat.cnf', which does not look like a proof"),
            (["--proof", "./unsat.cnf", "unsat.cnf"], "--proof would overwrite './unsat.cnf', which does not look like a proof"),
            (["--proof", "link.drat", "unsat.cnf"], "which does not look like a proof"),
            (["--proof", "hard link", "unsat.cnf"], "which does not look like a proof"),
            (["--proof", "sat.cnf", "unsat.cnf"], "which does not look like a proof"),
            (["--proof", "sat.cnf.xz", "unsat.cnf"], "which does not look like a proof"),
            (["--proof", "diary", "unsat.cnf"], "which does not look like a proof"),
            (["--proof", "/dev/stdout", "unsat.cnf"], "--proof needs a file of its own"),
            (["--proof", "//dev/./stdout", "unsat.cnf"], "--proof needs a file of its own"),
            (["--proof", "/dev/stderr", "unsat.cnf"], "--proof needs a file of its own"),
            (["--proof", "-", "unsat.cnf"], "--proof needs a file of its own"),
            (["--proof", "no/such", "unsat.cnf"], "the proof cannot be written: 'no/such': No such file"),
            (["--proof", ".", "unsat.cnf"], "--proof needs a file of its own, not '.'"),
            (["--proof", "pipe", "unsat.cnf"], "--proof needs a file of its own, not 'pipe'"),
        ):
            with self.subTest(args=args):
                done = self.run_cli(*args)
                self.check_refused(done, reason)
                # and before the search, not after it
                self.assertNotIn("c cdcl:", done.stdout)
        (self.dir / "pipe").unlink()
        self.assertEqual({p.name: p.read_bytes() for p in self.dir.iterdir()}, before)

    def test_option_values(self):
        """Refused also when --gf2 leaves nothing to search for."""
        for args in ["unsat.cnf"], ["--gf2", "xors.cnf"], ["missing.cnf"]:
            done = self.run_cli("--restart-policy", "Luby", *args)
            self.check_refused(done, 'option restart_policy must be one of ema, luby, geometric, none; got "Luby"\n')

    def test_only_a_proof_is_replaced(self):
        """Every line counts, not only how the file begins."""
        path = self.dir / "old"
        # more than three of the pieces that the file is checked in, a line
        # longer than one, and the first piece of many alone
        many, long = b"1 -2 0\n" * 30000, b"2 " * 40000 + b"0\n"
        self.assertGreater(len(many), 3 * proof_piece())
        self.assertGreater(len(long), proof_piece())
        edge = many[:many.index(b"\n", proof_piece()) + 1]

        def short(text):
            return (len(text), text[:12], text[-12:]) if len(text) > 30 else text

        for text in (b"- buy milk\n- only copy\n", b"2024-01-01,5\n", b"1 2 3\n4 5 6\n", b"---\na: 1\n",
                     b"-----BEGIN PRIVATE KEY-----\nabc\n", b"d is for dog\n", b"12345", b"0", b"10\n20\n",
                     b"1 0\n\n1 0\n", b"0\n\0", many + b"hello\n" + many, many + b"hello",
                     # far beyond the pieces that a check which gave up early would read
                     many * 100 + b"hello\n",
                     # almost lines of a proof, whole and cut short
                     b"01 0\n", b"+1 0\n", b"--1 0\n", b"1 00\n", b"1 0\r\n", b"1 0\r2 0\r", b"1 0 \n", b"1  0\n",
                     b"1\t0\n", b" 1 0\n", b"1 0\n-0\n", b"1 0\nd\n", b"d1 0\n", b"d  1 0\n", b"d\t1 0\n",
                     b"dd 1 0\n", b"d d 1 0\n", b"a 1 0\n", b"1 0\nd-1 0\n", b"\xef\xbb\xbf1 0\n",
                     b"1 0\n0 1", b"1 0\n-0", b"1 0\n00", b"1 0\n01", b"1 0\n--", b"1 0\n--1", b"1 0\n--1 2",
                     b"1 0\n+", b"1 0\n+1", b"1 0\n+1 2", b"1 0\n1-2", b"1 0\n1  2", b"1 0\n1\t2", b"1 0\n 1",
                     b"1 0\nd1", b"1 0\nd d", b"1 0\nd d 1", b"1 0\nd  1", b"1 0\nd\t1", b"1 0\ndd", b"1 0\ndd 1",
                     b"1 0\na", b"1 0\na 1", many + b"0 1", many + b"1  2", many + b"d-1"):
            for formula in "sat.cnf", "unsat.cnf":
                with self.subTest(text=short(text), formula=formula):
                    path.write_bytes(text)
                    self.check_refused(self.run_cli("--proof", "old", formula), "which does not look like a proof")
                    self.assertEqual(path.read_bytes(), text)
        # the last line of a proof may be cut short, a line be longer than a
        # piece and a literal of either sign have any number of digits, zeros
        # among them, in a whole line or at the end of a cut one; and the last
        # piece may hold only the line that was cut short
        for text in (b"", b"0\n", b"d 1 -2 0\n0\n", b"10 -200 3 0\n", b"1 0\nd", b"1 0\nd ", b"1 0\n-",
                     b"1 0\n10", b"1 0\n-1", b"1 0\nd 1 -23", b"1 0\n10 -200 3", b"1 0\n2 -305", b"1 0\n2 0",
                     many, many + b"d 1 ", edge + b"d 1", b"1 0\n" + long + many, many + long + many):
            with self.subTest(text=short(text)):
                path.write_bytes(text)
                self.assertEqual(self.run_cli("--proof", "old", "unsat.cnf").returncode, 20)
                self.assertNotEqual(path.read_bytes(), text)

    def test_an_old_proof_is_checked_in_pieces(self):
        """It takes the memory of its text and a little more. Matched whole,
        this proof needed 87 MB, four times its size."""
        old = b"1 -2 0\n" * 3000000
        (self.dir / "old").write_bytes(old)
        done = self.run_cli("--proof", "old", "unsat.cnf", env={**os.environ, "EIGS_MAX_HEAP": "40000000"})
        self.assertEqual((done.returncode, done.stderr), (20, ""))
        self.assertNotEqual((self.dir / "old").read_bytes(), old)

    def test_a_long_line_of_an_old_proof_needs_little_memory(self):
        """A piece holds a whole line, and is copied a few times. With
        regex_match, glibc also kept 8 to 16 bytes for every byte of it, and
        this line of 20 MB, the repro of #170, took 368 MB. It takes less than
        100 MB now."""
        if sanitized():
            self.skipTest("a sanitizer build holds more memory for itself")
        old = b"1 0\n" + b"1 22 333 " * 2222222 + b"0\n"
        (self.dir / "old").write_bytes(old)
        status, stderr, peak = self.peak_memory("--proof", "old", "unsat.cnf")
        self.assertEqual((status, stderr), (20, ""))
        self.assertNotEqual((self.dir / "old").read_bytes(), old)
        self.assertLess(peak, 100000000)

    def test_a_memory_limit_does_not_refuse_an_old_proof(self):
        """glibc takes a regexec that runs out of memory for no match
        (EigenScript#3283). With regex_match, this proof needed about 95 MB of
        address space, and at 60 MB it was refused as no proof. It needs about
        39 MB now."""
        if sanitized():
            self.skipTest("a sanitizer build needs more address space than this")
        old = b"1 0\n" + b"2 " * 2000000 + b"0\n"
        (self.dir / "old").write_bytes(old)

        def limit_memory():
            resource.setrlimit(resource.RLIMIT_AS, (60000000, 60000000))
        done = self.run_cli("--proof", "old", "unsat.cnf", preexec_fn=limit_memory)
        self.assertEqual((done.returncode, done.stderr), (20, ""))
        self.assertNotEqual((self.dir / "old").read_bytes(), old)

    def test_the_time_limit_counts_checking_an_old_proof(self):
        """The clock starts before the arguments are checked, the old proof
        among them. It used to start after them, so that the limit came on top
        of the check, which nothing interrupts."""
        for options in [], ["--gf2"]:
            with self.subTest(options=options):
                (self.dir / "old").write_bytes(b"1 -2 0\n" * 3000000)
                done = self.run_cli(*options, "--time-limit", "0.01", "--proof", "old", "hard.cnf")
                self.assertEqual(done.returncode, 0, done.stderr)
                # neither --gf2 nor the search began, so there are no counters,
                # and the time printed counts from the same start as the limit
                self.assertNotRegex(done.stdout, r"(?m)^c gf2:")
                self.assertRegex(done.stdout, r"(?m)^c cdcl: seconds=\S+$")
                self.assertGreaterEqual(float(re.search(r"(?m)^c cdcl: seconds=(\S+)$", done.stdout)[1]), 0.01)
                self.assertTrue(done.stdout.endswith("\nc stopped: time limit\ns UNKNOWN\n"), done.stdout)

    def test_the_search_gets_the_time_the_check_leaves(self):
        """A check of an old proof that takes part of the time limit leaves the
        rest to the search."""
        program = self.altered("minisat.eigs", SLOW_CHECK)
        (self.dir / "old").write_bytes(b"1 -2 0\n")
        began = time.monotonic()
        done = self.run_cli("--time-limit", "3", "--proof", "old", "hard.cnf", program=program)
        wall = time.monotonic() - began
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertRegex(done.stdout, r"(?m)^c slow check$")
        found = re.search(r"(?m)^c cdcl: decisions=[1-9][0-9]* .* seconds=(\S+)$", done.stdout)
        self.assertIsNotNone(found, done.stdout)
        # 3 and a little; 5 if the search had the whole limit after the check
        self.assertLess(float(found[1]), 4, done.stdout)
        self.assertLess(wall, 4, done.stdout)
        self.assertTrue(done.stdout.endswith("\nc stopped: time limit\ns UNKNOWN\n"), done.stdout)

    def test_the_times_of_a_run_with_an_old_proof(self):
        """read_seconds counts only the reading of the formula, not the check
        of an old proof, which takes most of these runs. The times of the
        search and of --gf2 count from the start, the check included."""
        for options in [], ["--gf2"]:
            with self.subTest(options=options):
                (self.dir / "old").write_bytes(b"1 -2 0\n" * 3000000)
                began = time.monotonic()
                done = self.run_cli(*options, "--proof", "old", "unsat.cnf")
                wall = time.monotonic() - began
                self.assertEqual(done.returncode, 20, done.stderr)
                read = float(re.search(r"(?m)^c vars=.* read_seconds=(\S+)$", done.stdout)[1])
                times = [float(t) for t in re.findall(r"(?m)^c (?:cdcl|gf2):.* seconds=(\S+)$", done.stdout)]
                self.assertEqual(len(times), 1 + len(options), done.stdout)
                for total in times:
                    self.assertGreater(total, wall / 3, (wall, done.stdout))
                    self.assertLess(read, total / 2, done.stdout)

    def test_a_mistake_leaves_the_last_proof(self):
        """A mistake that shows before the search begins does not cost a proof
        that took hours."""
        (self.dir / "p.drat").write_text("d 1 0\n")
        (self.dir / "large.cnf").write_text("p cnf 5000000 1\n1 0\n")
        for args, reason in ((["--restart-policy", "Luby", "unsat.cnf"], "option restart_policy"),
                             (["missing.cnf"], "No such file"),
                             (["bad.cnf"], "is not an integer"),
                             (["large.cnf"], "at most 4999999 are supported")):
            done = self.run_cli("--proof", "p.drat", *args)
            self.assertEqual((done.returncode, "\ns " in done.stdout), (1, False))
            self.assertIn(reason, done.stderr)
            self.assertEqual((self.dir / "p.drat").read_text(), "d 1 0\n")

    def test_a_formula_the_proof_would_replace(self):
        """Also when the formula has no name on the command line."""
        with (self.dir / "unsat.cnf").open() as formula:
            self.check_refused(self.run_cli("--proof", "link.drat", "-", stdin=formula), "which does not look like a proof")
        for proof in "answer.txt", "/dev/stdout", "/dev/stderr":
            with (self.dir / "answer.txt").open("w") as answer:
                done = self.run_cli("--proof", proof, "unsat.cnf", capture_output=False,
                                    stdout=answer, stderr=subprocess.PIPE)
            self.assertEqual((done.returncode, "\ns " in (self.dir / "answer.txt").read_text()), (1, False))
            self.assertIn("--proof needs a file of its own", done.stderr)
        (self.dir / "-").write_text("mine")
        self.check_refused(self.run_cli("--proof", "-", "unsat.cnf"), "--proof needs a file of its own")

    def test_a_proof_takes_memory_for_what_it_writes(self):
        """Not for every variable the problem line declares. This formula needs
        435 MB without a proof and 467 MB with it; with a name made in advance
        for each literal, it needed 856 MB and two seconds more."""
        (self.dir / "declared.cnf").write_text("p cnf 2000000 2\n1 0\n-1 0\n")
        done = self.run_cli("--proof", "declared.drat", "declared.cnf", env={**os.environ, "EIGS_MAX_HEAP": "600000000"})
        self.assertEqual((done.returncode, done.stderr), (20, ""))
        self.assertEqual((self.dir / "declared.drat").read_text(), "0\n")

    def test_out_of_memory(self):
        rng = random.Random(5)
        clauses = [[rng.choice((1, -1)) * rng.randint(1, 20000) for _ in range(3)] for _ in range(60000)]
        write_cnf(self.dir / "lines.cnf", 20000, clauses)
        header, *rest = (self.dir / "lines.cnf").read_text().splitlines()
        # A long line is read in pieces as well, so this needs no more memory.
        (self.dir / "one-line.cnf").write_text(f"{header}\n{' '.join(rest)}\n")
        for name in "lines.cnf", "one-line.cnf":
            done = self.run_cli(name, env={**os.environ, "EIGS_MAX_HEAP": "14000000"})
            self.check_refused(done, "minisat.eigs: heap cap exceeded\n")
            self.assertIn("read_seconds", done.stdout, name)
        done = self.run_cli("-", input="c" * 10000000, env={**os.environ, "EIGS_MAX_HEAP": "8000000"})
        self.check_refused(done, "minisat.eigs: heap cap exceeded\n")
        # A long line that cannot be the problem line is refused before its
        # words are scanned, which would take 170 times its size.
        (self.dir / "long-first-line.cnf").write_text("x " * 2000000 + "\np cnf 1 1\n1 0\n")
        done = self.run_cli("long-first-line.cnf", env={**os.environ, "EIGS_MAX_HEAP": "50000000"})
        self.check_refused(done, "long-first-line.cnf: line 1: expected the problem line")
        # After it, a long line is scanned a piece at a time, and only until
        # there are enough errors. This took 900 MB and ten seconds.
        (self.dir / "long-line.cnf").write_text("p cnf 1 1\n1 0\n" + "x " * 2000000 + "\n")
        done = self.run_cli("long-line.cnf", env={**os.environ, "EIGS_MAX_HEAP": "50000000"})
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stderr.splitlines(), ["minisat.eigs: long-line.cnf: line 3: 'x' is not an integer"] * 10
                         + ["minisat.eigs: long-line.cnf: and more"])
        # What follows the end of a SATLIB formula took 70 times its size.
        (self.dir / "satlib.cnf").write_text("p cnf 1 1\n1 0\n%\n" + "1 0\n" * 1000000)
        done = self.run_cli("satlib.cnf", env={**os.environ, "EIGS_MAX_HEAP": "50000000"})
        self.check_refused(done, "satlib.cnf: line 3: '%' ends a SATLIB formula, but more than a 0 follows")
        # An indented comment is a comment, and its words take no memory.
        (self.dir / "comment.cnf").write_text("p cnf 3 2\n1 2 0\n  c " + "word " * 1600000 + "\n-1 3 0\n")
        done = self.run_cli("comment.cnf", env={**os.environ, "EIGS_MAX_HEAP": "50000000"})
        self.assertEqual((done.returncode, done.stderr), (10, ""))

    def test_a_wrong_model_is_not_printed(self):
        """The command line checks the model with the clauses it read."""
        program = self.altered("solver.eigs", """
right_result is cdcl_result
define cdcl_result(session) as:
    local result is right_result of session
    if result.model != null:
        result.model is [0 - value for value in result.model]
    return result
""")
        write_cnf(self.dir / "units.cnf", 2, [[1], [-2]])
        done = self.run_cli("units.cnf", program=program)
        self.check_refused(done, "internal error: the assignment found does not satisfy the formula")

    def test_a_malformed_formula_is_not_solved(self):
        for solver in SOLVERS:
            done = self.run_cli(*solver, "bad.cnf")
            self.assertEqual((done.returncode, done.stdout), (1, ""))
            self.assertRegex(done.stderr, r"\Aminisat\.eigs: bad\.cnf: line 3: ")

    def test_every_error_of_a_formula_is_shown(self):
        (self.dir / "worse.cnf").write_text("p cnf 2 2\n1 x 0\n2 0\ny 0\n")
        done = self.run_cli("worse.cnf")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (
            1, "", "minisat.eigs: worse.cnf: line 2: 'x' is not an integer\n"
                   "minisat.eigs: worse.cnf: line 4: 'y' is not an integer\n"))

    def test_more_than_a_million_variables(self):
        """`range` stops at 1,000,000 numbers, so it must not count variables
        or the literals of a clause."""
        many = 1000001, [list(range(1, 1000002)), [-1], [-2]]
        write_cnf(self.dir / "many.cnf", *many)
        with ThreadPoolExecutor() as pool:
            answers = pool.map(lambda solver: self.solve(*solver, "--model", "many.cnf"), SOLVERS[1:])
            for solver, answer in zip(SOLVERS[1:], answers):
                with self.subTest(solver=solver):
                    self.assertEqual((answer.status, model_problem(*many, answer.model)), ("SAT", None))

    def test_too_many_variables(self):
        for nvars in 5000000, 20000000:
            write_cnf(self.dir / "huge.cnf", nvars, [[1]])
            for options in ["--cdcl"], ["--scan"], ["--gf2"]:
                done = self.run_cli(*options, "huge.cnf")
                self.check_refused(done, f"{nvars} variables; at most 4999999 are supported\n")
        write_cnf(self.dir / "most.cnf", 4999999, [[-1, 4999999], [1, -4999999], [1]])
        self.assertEqual(self.solve("--gf2", "most.cnf").status, "SAT")

    def test_conflict_limit(self):
        answer = self.solve("--conflict-limit", "5", "php.cnf")
        self.assertEqual((answer.status, answer.counters["conflicts"]), ("UNKNOWN", "5"))
        self.assertIn("\nc stopped: conflict limit\n", answer.out)
        needed = self.solve("--conflict-limit", "100000", "php.cnf")
        self.assertEqual(needed.status, "UNSAT")
        needed = int(needed.counters["conflicts"])
        self.assertEqual(self.solve("--conflict-limit", str(needed), "php.cnf").status, "UNSAT")
        self.assertEqual(self.solve("--conflict-limit", str(needed - 1), "php.cnf").status, "UNKNOWN")
        self.assertEqual(self.solve("--conflict-limit=1", "php.cnf").counters["conflicts"], "1")
        # A search of many short steps, each of them a decision and none a conflict.
        write_cnf(self.dir / "pairs.cnf", 400, [[v, v + 200] for v in range(1, 201)])
        answer = self.solve("--conflict-limit", "1", "pairs.cnf")
        self.assertEqual((answer.status, answer.counters["decisions"]), ("SAT", "400"))

    def test_time_limit(self):
        # The time spent on reading counts, here two seconds of waiting. The
        # search has two more, in case the machine is busy.
        with subprocess.Popen("sleep 2; cat hard.cnf", shell=True, cwd=self.dir, stdout=subprocess.PIPE) as late:
            done = self.run_cli("--time-limit", "4", "-", stdin=late.stdout)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertTrue(done.stdout.endswith("\nc stopped: time limit\ns UNKNOWN\n"), done.stdout)
        self.assertRegex(done.stdout, r"(?m)^c cdcl: decisions=[1-9]")
        seconds = float(re.search(r"(?m)^c cdcl: .* seconds=(\S+)$", done.stdout)[1])
        self.assertGreaterEqual(seconds, 4)
        self.assertLess(seconds, 5.9)
        # and read_seconds counts those two seconds of waiting
        read = float(re.search(r"(?m)^c vars=.* read_seconds=(\S+)$", done.stdout)[1])
        self.assertGreater(read, 1, done.stdout)
        # The limit holds before the search as well.
        write_cnf(self.dir / "large.cnf", 40000, [[v, v + 20000] for v in range(1, 20001)])
        self.assertRegex(self.solve("--gf2", "--time-limit", "20", "large.cnf").out, "(?m)^c gf2:.* complete=true ")
        for *options, limit, name in ["0", "xors.cnf"], ["--gf2", "0", "xors.cnf"], ["0.005", "large.cnf"]:
            answer = self.solve(*options, "--time-limit", limit, name)
            self.assertEqual((answer.status, answer.counters.get("decisions")), ("UNKNOWN", None))
            self.assertIn("\nc stopped: time limit\n", answer.out)
            self.assertNotIn("c gf2:", answer.out)

    def test_time_for_gf2(self):
        """The elimination gets half of the time that is left after reading the
        formula, which takes two seconds here, or after checking an old proof,
        which takes as long."""
        program = self.altered("minisat.eigs", SLOW_CHECK + """
right_simplify is gf2_simplify_until
define gf2_simplify_until(nvars, clauses, deadline) as:
    if deadline != null:
        deadline is deadline - (monotonic_ms of null)
    print of f"c left: {deadline}"
    return right_simplify of [nvars, clauses, null]
""")
        self.assertIn("\nc left: null\n", self.run_cli("--gf2", "sat.cnf", program=program).stdout)
        with subprocess.Popen("sleep 2; cat sat.cnf", shell=True, cwd=self.dir, stdout=subprocess.PIPE) as late:
            reading = self.run_cli("--gf2", "--time-limit", "10", "-", program=program, stdin=late.stdout)
        (self.dir / "old").write_bytes(b"1 -2 0\n")
        checking = self.run_cli("--gf2", "--time-limit", "10", "--proof", "old", "sat.cnf", program=program)
        self.assertRegex(checking.stdout, r"(?m)^c slow check$")
        for done in reading, checking:
            left = float(re.search(r"(?m)^c left: (\S+)$", done.stdout)[1])
            # 4000 on a fast machine; 3000 would be half of the whole limit,
            # and 5000 half of the limit counted from after the check
            self.assertTrue(3100 < left < 4100, (left, done.stdout))

    def test_gf2_leaves_the_search_room(self):
        """What --gf2 adds stays in the formula, so it fills the clause storage
        to the last cell that cdcl_begin takes, and no further."""
        program = self.altered("xor.eigs", "\n_XOR_MAX_CELLS is 20000\n")
        with (self.dir / "lib" / "solver.eigs").open("a") as file:
            file.write("\n_CDCL_MAX_CELLS is 20000\n")
        # 2699 equalities in a chain take 16194 of the 20000 cells, and --gf2
        # adds 632 of them again: 19986 cells. Two more refused the formula.
        write_cnf(self.dir / "chain.cnf", 2700, [c for v in range(1, 2700) for c in ([-v, v + 1], [v, -v - 1])])
        done = self.run_cli("--gf2", "chain.cnf", program=program)
        self.assertEqual((done.returncode, done.stderr), (10, ""))
        self.assertRegex(done.stdout, r"(?m)^c gf2: .* complete=false added=1264 ")

    def test_the_search_gets_what_gf2_derived(self):
        without, derived = (self.solve(*options, "mixed.cnf").counters["conflicts"] for options in ([], ["--gf2"]))
        self.assertLess(int(derived), int(without))

    def test_progress(self):
        answer = self.solve("--verbose", "--time-limit", "1.5", "hard.cnf")
        self.assertRegex(answer.out, r"(?m)^c after \d+ s: decisions=[1-9][0-9]* propagations=")

    def test_nothing_is_observed(self):
        """The runtime watches every assignment of a program in which one statement
        asks about a variable, and the solver then takes twice as long."""
        done = self.run_cli("--quiet", "sat.cnf", env={**os.environ, "EIGS_OBS_GATE_STATS": "1"})
        self.assertEqual(done.returncode, 10, done.stderr)
        units = re.findall(r"(?m)^obs-gate: (\w+) ", done.stderr)
        self.assertTrue(units, done.stderr)
        self.assertEqual(set(units), {"unobserved"}, done.stderr)
        self.assertIn("\nobs-gate: observe-calls 0\n", "\n" + done.stderr)

    def test_the_clock_changes_nothing(self):
        """A time limit or progress lines only make the search look at the clock,
        which the speed gate's exact counts rely on."""
        plain = self.run_cli("--conflict-limit", "3000", "hard.cnf")
        self.assertIn("\nc stopped: conflict limit\ns UNKNOWN\n", plain.stdout)
        for options in ["--time-limit", "1000"], ["--verbose"]:
            timed = self.run_cli(*options, "--conflict-limit", "3000", "hard.cnf")
            self.assertEqual(without_times(timed.stdout), without_times(plain.stdout), options)

    def test_proof(self):
        proof = self.dir / "p.drat"
        for old in "", "-1 0\n", "d 1 2 0\n", "0\n":
            proof.write_text(old)
            self.assertIn("\nc proof written, ", self.solve("--proof", str(proof), "unsat.cnf").out)
        proof.write_text("1 0\n" * 9999)
        answer = self.solve("--proof", str(proof), "php.cnf")
        self.assertEqual(answer.status, "UNSAT")
        self.assertTrue(proof.read_text().endswith("\n0\n"))
        self.assertNotIn("1 0\n1 0\n", proof.read_text())
        # A reader may leave at the status line, so the proof comes first.
        written = answer.out.index(f"c proof written, {proof.stat().st_size} bytes\n")
        self.assertLess(written, answer.out.index("s UNSATISFIABLE"))

    def test_a_proof_that_does_not_fit(self):
        """As on a full disk, only the proof itself is too long to be written."""
        def limit_files():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (1000, 1000))
        done = self.run_cli("--proof", "p.drat", "php.cnf", preexec_fn=limit_files)
        self.check_refused(done, "the formula is unsatisfiable, but its proof cannot be written: 'p.drat': File too large")

    def test_proof_paths(self):
        # A formula from a pipe has no path to compare with that of the proof.
        for _ in range(2):
            with subprocess.Popen(["cat", "unsat.cnf"], cwd=self.dir, stdout=subprocess.PIPE) as cat:
                done = self.run_cli("--quiet", "--proof", "p.drat", "/dev/fd/0", stdin=cat.stdout)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (20, "s UNSATISFIABLE\n", ""))
        # Nobody mistakes a part of a file name for the answer.
        done = self.run_cli("--proof", "a\ns SATISFIABLE\nb", "unsat.cnf")
        self.assertEqual(re.findall("(?m)^s .*", done.stdout), ["s UNSATISFIABLE"])
        done = self.run_cli("--proof", "/dev/null", "unsat.cnf", capture_output=False, stdout=subprocess.DEVNULL)
        self.assertEqual(done.returncode, 20)

    def test_a_proof_file_is_empty_when_there_is_no_proof(self):
        proof = self.dir / "p.drat"
        for args, status, reason in (
            (["sat.cnf"], "SAT", "the formula was not refuted"),
            (["--conflict-limit", "5", "php.cnf"], "UNKNOWN", "the formula was not refuted"),
            (["--gf2", "xors.cnf"], "UNSAT", "the refutation uses what --gf2 derived"),
            (["--gf2", "mixed.cnf"], "UNSAT", "the refutation uses what --gf2 derived"),
        ):
            with self.subTest(args=args):
                proof.write_text("0\n")
                answer = self.solve("--proof", str(proof), *args)
                self.assertEqual(answer.status, status)
                self.assertIn(f"c no proof: {reason}\n", answer.out)
                self.assertEqual(proof.read_text(), "")

    def test_benchmarks(self):
        """One line for each run. The program itself checks the answers."""
        lines = {mode: self.run_cli(f"--{mode}-bench").stdout for mode in ("policy", "random", "parse", "storage")}
        self.assertEqual({mode: out.count("\n") for mode, out in lines.items()},
                         {"policy": 35, "random": 5, "parse": 9, "storage": 3})
        # deleting no clauses changes nothing here, and any other policy does
        conflicts = re.findall(r"(?m)^policy \S+ random-3sat-60-7: .* conflicts=(\d+)", lines["policy"])
        self.assertEqual((len(conflicts), len(set(conflicts))), (7, 6))
        self.assertEqual(re.findall(r"(?m)^parse (\w+) .* ok=(\w+)", lines["parse"]),
                         [("plain", "true"), ("commented", "true"), ("damaged", "false")] * 3)

    def test_benchmark_size(self):
        cases = [re.findall(r"(?m)^scan (\S+):", self.run_cli("--bench", *size).stdout)
                 for size in ([], ["--size", "1"], ["--size", "2"])]
        self.assertEqual(cases[0], ["chain-sat-20", "chain-unsat-20", "pigeonhole-3-2", "xor-triangle-3"])
        self.assertEqual(cases[1:], [cases[0], ["chain-sat-40", "chain-unsat-40", "pigeonhole-4-3", "xor-triangle-4"]])

    def test_corpus_bench(self):
        rows = {
            "a|sat.cnf|SAT|3|3|f\nb|unsat.cnf|UNSAT|2|4|f\n": None,
            "# nothing\n": "m.txt lists no files",
            "a|sat.cnf|SAT|3|3\n": "m.txt: line 1: expected name|path|",
            "\na|sat.cnf|MAYBE|3|3|f\n": "m.txt: line 2: expected name|path|",
            "a|sat.cnf|SAT|three|3|f\n": "m.txt: line 1: expected name|path|",
            "a|missing.cnf|SAT|3|3|f\n": "'missing.cnf': No such file",
            "a|bad.cnf|SAT|2|2|f\n": "bad.cnf: line 3: ",
            "a|sat.cnf|UNSAT|3|3|f\n": "a: SAT, but it is UNSAT",
            "a|sat.cnf|SAT|3|4|f\n": "sat.cnf: 3 variables and 3 clauses, but the manifest has 3 and 4",
        }
        for manifest, reason in rows.items():
            with self.subTest(manifest=manifest):
                (self.dir / "m.txt").write_text(manifest)
                done = self.run_cli("--corpus-bench", "--manifest", "m.txt")
                if reason:
                    self.check_refused(done, reason)
                else:
                    self.assertEqual((done.returncode, done.stderr), (0, ""))
                    self.assertEqual(re.findall(r"(?m)^corpus cdcl (\w+): status=(\w+)", done.stdout),
                                     [("a", "SAT"), ("b", "UNSAT")])

    def test_a_lost_answer_is_an_error(self):
        for args in ["unsat.cnf"], ["--help"], ["--version"], ["--parse-bench"]:
            with open("/dev/full", "w") as full, self.subTest(args=args):
                done = self.run_cli(*args, capture_output=False, stdout=full, stderr=subprocess.PIPE)
                self.assertEqual((done.returncode, done.stderr), (
                    1, "minisat.eigs: stdout write failed: No space left on device\n"))

    def test_search_options_reach_the_solver(self):
        def counters(*args):
            answer = self.solve(*args, "php.cnf")
            self.assertEqual(answer.status, "UNSAT", args)
            return {k: v for k, v in answer.counters.items() if k != "seconds"}
        base = counters()
        for name, (value, shows) in SEARCH_OPTIONS.items():
            with self.subTest(option=name):
                changed = counters(name, value)
                if shows:
                    self.assertTrue(shows(changed, base), changed)
        geometric = ["--restart-policy", "geometric", "--restart-first", "5"]
        self.assertNotEqual(counters(*geometric), counters(*geometric, "--restart-growth", "9"))
        often = ["--reduce-first", "40"]
        self.assertNotEqual(counters(*often), counters(*often, "--reduce-step", "4"))
        self.assertNotEqual(counters(*often), counters(*often, "--reduce-policy", "none"))
        for deletions in "true", "false":
            self.solve(*often, "--proof", str(self.dir / deletions), "--proof-deletions", deletions, "php.cnf")
            self.assertEqual("\nd " in (self.dir / deletions).read_text(), deletions == "true")

    def test_help_names_every_search_option(self):
        listing = self.dir / "options.eigs"
        listing.write_text(f'load_file of "{ROOT / "lib/solver.eigs"}"\n'
                           "for name in keys of (cdcl_default_options of null):\n    print of name\n")
        names = subprocess.run([EIGS, str(listing)], capture_output=True, text=True, check=True).stdout.split()
        names = {"--" + name.replace("_", "-") for name in names} - {"--proof"}
        self.assertEqual(names, set(SEARCH_OPTIONS))
        done = self.run_cli("--help")
        self.assertEqual(done.returncode, 0)
        section = done.stdout.split("Search options")[1].split("Benchmarks")[0]
        self.assertEqual(set(re.findall(r"(?m)^  (--\S+) ", section)), names)
        self.assertEqual(self.run_cli("-h").stdout, done.stdout)

    def test_version(self):
        done = self.run_cli("--version")
        version = json.loads((ROOT / "eigs.json").read_text())["version"]
        self.assertEqual((done.returncode, done.stdout), (0, f"EigenMiniSat {version}\n"))


if __name__ == "__main__":
    unittest.main()
