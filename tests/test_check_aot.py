#!/usr/bin/env python3
"""check_aot.py must notice every kind of difference. The "native programs"
here are shell scripts around the interpreter."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import check_aot
from support import EIGS, ROOT

CNF = str(ROOT / "tests/fixtures/pigeonhole_3_2.cnf")
LINES = [["--model", CNF], ["--proof", "proof", CNF], ["--bogus"]]


class Compare(unittest.TestCase):
    def differences(self, script):
        with tempfile.TemporaryDirectory(prefix="eigenminisat-aot-") as directory:
            native = Path(directory, "native")
            native.write_text(f'#!/bin/bash\nminisat() {{ "{EIGS}" "{ROOT}/minisat.eigs" "$@"; }}\n{script}\n')
            native.chmod(0o755)
            with contextlib.redirect_stdout(io.StringIO()):
                return check_aot.compare([EIGS, str(ROOT / "minisat.eigs")], [str(native)], LINES)

    def test_the_same_behaviour(self):
        self.assertEqual(self.differences('minisat "$@"'), [])

    def test_differences(self):
        for what, script, lines in (
            ("exit status", 'minisat "$@"; exit 0', LINES),
            ("a counter", 'minisat "$@" | sed s/conflicts=/conflicts=1/; exit ${PIPESTATUS[0]}', LINES[:2]),
            ("stderr", 'minisat "$@" 2>/dev/null', LINES[2:]),
            ("the proof", 'minisat "$@"; code=$?; [ ! -e proof ] || echo 0 >> proof; exit $code', LINES[1:2]),
        ):
            with self.subTest(what):
                self.assertEqual(self.differences(script), lines)

    def test_every_formula_is_compared(self):
        lines = check_aot.command_lines()
        for formula in check_aot.MANIFEST:
            self.assertGreaterEqual(sum(str(ROOT / formula.path) in line for line in lines), 10, formula.name)


class CommandLine(unittest.TestCase):
    """The interpreter is the one in --eigenscript. No other has to be found,
    and one elsewhere is not used: here support could find none."""

    def check(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "tests/check_aot.py"), *args], capture_output=True,
                              text=True, env={**os.environ, "EIGENSCRIPT_BIN": "/nonexistent/eigenscript"}, timeout=60)

    def test_the_interpreter_given_is_the_one_used(self):
        with tempfile.TemporaryDirectory(prefix="eigenminisat-aot-") as directory:
            eigenscript = Path(directory, "eigenscript").resolve()
            (eigenscript / "src").mkdir(parents=True)
            (eigenscript / "src/eigenscript").symlink_to(EIGS)
            compiler = Path(directory, "ouroboros")
            (compiler / "aot").mkdir(parents=True)
            seen = Path(directory, "seen")
            (compiler / "aot/build.sh").write_text(f'echo "$EIGS" "$EIGS_DIR" > "{seen}"\nexit 3\n')
            done = self.check("--ouroboros", str(compiler), "--eigenscript", str(eigenscript))
            self.assertEqual((done.returncode, done.stderr), (1, "The compiler failed (exit 3).\n"))
            self.assertEqual(seen.read_text().split(), [str(eigenscript / "src/eigenscript"), str(eigenscript)])

    def test_directories_without_what_they_need(self):
        with tempfile.TemporaryDirectory(prefix="eigenminisat-aot-") as directory:
            empty = Path(directory).resolve()
            done = self.check("--ouroboros", directory, "--eigenscript", directory)
            self.assertEqual(done.returncode, 2, done.stderr)
            self.assertIn(f"{empty}/aot/build.sh not found", done.stderr)
            (empty / "aot").mkdir()
            (empty / "aot/build.sh").write_text("exit 3\n")
            done = self.check("--ouroboros", directory, "--eigenscript", directory)
            self.assertEqual(done.returncode, 2, done.stderr)
            self.assertIn(f"{empty}/src/eigenscript not found", done.stderr)


if __name__ == "__main__":
    unittest.main()
