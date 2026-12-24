#!/usr/bin/env python3
"""certificates.py: which files are formulas, which models satisfy them, and what a
drat-trim run proves."""
import tempfile
import unittest
from pathlib import Path

import certificates


class Certificates(unittest.TestCase):
    def read(self, data):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "formula.cnf"
            path.write_bytes(data)
            return certificates.read_formula(path)

    def test_formulas(self):
        for data in (b"p cnf 2 2\n1 -2 0\n2 0\n",
                     b"c first\n\n  c indented\np cnf 2 2\nc 1 2 0\n1 -2 0 2 0\n c last",
                     b"p cnf 2 2\r\n1\r\n-2 0\r\n2 0\r\n",
                     b"  p\tcnf  2 2 \n1 -2\n0 2\n0"):
            with self.subTest(data):
                formula = self.read(data)
                self.assertEqual((formula.variables, list(formula.literals)), (2, [1, -2, 0, 2, 0]))
        self.assertEqual(tuple(map(list, self.read(b"p cnf 0 0\n")[1:])), ([],))
        self.assertNotEqual(self.read(b"p cnf 2 1\n1 0\n"), self.read(b"p cnf 3 1\n1 0\n"))

    def test_malformed_formulas(self):
        header, number = "does not start with a line 'p cnf VARIABLES CLAUSES'", "not a number"
        for data, message in (
                (b"", header), (b"c p cnf 1 1\n1 0\n", header), (b"1 0\n", header), (b"p cnf\n2 1\n1 0\n", header),
                (b"p cnf 2\n1 0\n", header), (b"p cnf 2 1 0\n1 0\n", header), (b"p cnf -2 1\n1 0\n", header),
                (b"p cnf x 1\n1 0\n", header), (b"p dnf 2 1\n1 0\n", header), (b"%\np cnf 2 1\n1 0\n", header),
                (b"p cnf 2 1\n1 x 0\n", number), (b"p cnf 2 1\n1 2.0 0\n", number), (b"p cnf 2 1\n+1 0\n", number),
                (b"p cnf 2 1\n1 c 0\n", number), (b"p cnf 2 1\n1 0\n%\n0\n", number),
                (b"p cnf 2 1\np cnf 2 1\n1 0\n", number), (b"p cnf 2 1\n1 9999999999 0\n", number),
                (b"p cnf 2 1\n1 2\n", "last clause does not end in 0"),
                (b"p cnf 2 1\n1 0 2\n", "last clause does not end in 0"),
                (b"p cnf 2 2\n1 0\n", "declares 2 clauses, the file has 1"),
                (b"p cnf 2 1\n1 0\n2 0\n", "declares 1 clauses, the file has 2"),
                (b"p cnf 2 1\n1 -3 0\n", "not one of the 2 declared variables")):
            with self.subTest(data), self.assertRaisesRegex(ValueError, message):
                self.read(data)

    def test_empty_clauses(self):
        for expected, files in ((True, (b"p cnf 2 2\n1 2 0\n0\n", b"p cnf 2 2\n0\n1 2 0\n", b"p cnf 0 1\n0\n")),
                                (False, (b"p cnf 2 2\n1 2 0\n-1 0\n", b"p cnf 0 0\n"))):
            for data in files:
                with self.subTest(data):
                    self.assertEqual(certificates.has_empty_clause(self.read(data)), expected)

    def test_model_lines(self):
        for output, fields in ((b"c 1\ns SATISFIABLE\nv 1 -2\nv 3\nv\nv 0\n", [b"1", b"-2", b"3", b"0"]),
                               (b"v 1 -2 0\r\n", [b"1", b"-2", b"0"]), (b"c v 1 0\nvalue 1\n -v 1\n", [])):
            with self.subTest(output):
                self.assertEqual(certificates.model_fields(output), fields)

    def test_models(self):
        formula = self.read(b"p cnf 3 2\n1 2 0\n-1 3 0\n")
        for model in (b"1 -2 3 0", b"3 -1 2 0", b"2 -1 0", b"1 3 0"):  # some leave variables out
            with self.subTest(model):
                certificates.check_model(formula, model.split())
        for message, models in (
                ("does not end in 0", (b"", b"1 -2 3", b"1 0 3")), ("not a number", (b"1 x 0",)),
                ("0, undeclared or of a variable it already set", (b"1 3 0 0", b"1 3 -4 0", b"1 3 3 0", b"1 -1 3 0")),
                ("does not satisfy every clause", (b"0", b"-1 -2 3 0", b"1 2 -3 0", b"1 2 0"))):
            for model in models:
                with self.subTest(model), self.assertRaisesRegex(ValueError, message):
                    certificates.check_model(formula, model.split())
        for data in (b"p cnf 2 2\n0\n1 2 0\n", b"p cnf 2 2\n1 2 0\n0\n"):  # no model has an empty clause
            with self.subTest(data), self.assertRaisesRegex(ValueError, "does not satisfy every clause"):
                certificates.check_model(self.read(data), b"1 2 0".split())

    def test_refutations(self):
        for expected, runs in (
                ("drat-verified", ((0, b"c\n\rs VERIFIED\n"),)), ("drat-rejected", ((1, b"\ns NOT VERIFIED\n"),)),
                ("drat-error", ((1, b"\rc trivial UNSAT\ns VERIFIED\n"), (0, b"s NOT VERIFIED\n"), (0, b"s TIMEOUT\n"),
                                (0, b"c MEMOUT\n"), (0, b""), (-9, b"")))):
            for code, output in runs:
                with self.subTest(code=code, output=output):
                    self.assertEqual(certificates.refutation_result(code, output)[0], expected)


if __name__ == "__main__":
    unittest.main()
