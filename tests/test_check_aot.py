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
from support import EIGS, ROOT, proof_piece

CNF = str(ROOT / "tests/fixtures/pigeonhole_3_2.cnf")
LINES = [["--model", CNF], ["--proof", "proof", CNF], ["--bogus"], ["--proof", "notes.txt", CNF]]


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
            ("a file it keeps", 'minisat "$@"; code=$?; [ ! -e notes.txt ] || : > notes.txt; exit $code', LINES[3:]),
        ):
            with self.subTest(what):
                self.assertEqual(self.differences(script), lines)

    def test_old_files_are_kept_and_replaced(self):
        """So the comparison sees the check of an old proof decide both ways."""
        program = [EIGS, str(ROOT / "minisat.eigs")]
        kept = {name: check_aot.behaviour(program, ["--proof", name, check_aot.UNSAT])[3][name] == old
                for name, old in check_aot.OLD_FILES.items()}
        self.assertEqual({name for name, same in kept.items() if same},
                         {"bad-cut.drat", "first-line-cut.drat", "notes.txt", "zero-byte.drat", "accent.txt",
                          "late-word.drat"})

    def test_every_old_file_is_compared(self):
        lines = check_aot.command_lines()
        for name in check_aot.OLD_FILES:
            for formula in check_aot.SIMPLE, check_aot.UNSAT:
                self.assertIn(["--proof", name, formula], lines)

    def test_old_files_reach_later_pieces(self):
        """late-word.drat has its word in neither the first piece nor the last,
        and the other two are replaced only if every piece ends with a line. A
        piece ends at the first newline at least proof_piece() bytes from its
        start, or at the end."""
        piece, old = proof_piece(), check_aot.OLD_FILES
        self.assertGreater(len(old["pieces.drat"]), 3 * piece)
        late = old["late-word.drat"]
        at = late.index(b"x")
        self.assertGreater(at, late.index(b"\n", piece))
        # the piece of the word ends at this newline or before it
        self.assertLess(late.index(b"\n", at + piece), len(late) - 1)
        text = old["long-line.drat"]
        line = max(text.split(b"\n"), key=len)
        at = text.index(line)
        self.assertGreater(len(line), piece)
        self.assertGreater(at, text.index(b"\n", piece))
        self.assertGreater(len(text) - at - len(line), piece)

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
