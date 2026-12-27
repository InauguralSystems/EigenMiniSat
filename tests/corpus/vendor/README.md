# Formulas in the style of SATLIB

Small formulas from families that
[SATLIB](https://www.cs.ubc.ca/~hoos/SATLIB/benchm.html) distributes. They were
generated here; they are not copies of its files. `tests/test_corpus.py` builds
the pigeonhole and the odd-wheel formula a second time and compares.

Each file ends with the lines `%` and `0`, as every file in the SATLIB `uf` and
`uuf` archives does. These lines are not part of the formula. A reader that
takes the `0` for a clause makes every such file unsatisfiable (#83), and only a
file that has the trailer shows it, so keep it when you change them.

The first line of `satlib_style_xor_triangle_8.cnf` calls it parity pressure,
but it holds no XOR: in each of eight separate triples of variables, at least
two are true.
