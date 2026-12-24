#!/usr/bin/env python3
"""check_aot.py must notice every kind of difference. The "native programs"
here are shell scripts around the interpreter."""
import contextlib
import io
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


if __name__ == "__main__":
    unittest.main()
