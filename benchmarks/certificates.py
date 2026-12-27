"""Whether an answer is proven: the model against the formula, and what drat-trim
said about the refutation. No solver takes part in either.
"""
import re
from array import array
from collections import namedtuple
from itertools import chain, pairwise

import drat_verdict

# All literals of the clauses in one array, with a 0 after each clause.
Formula = namedtuple("Formula", "variables literals")


def numbers(fields):
    for field in fields:
        # nine digits always fit in the array
        if not re.fullmatch(rb"-?[0-9]{1,9}", field):
            raise ValueError(f"not a number: {field[:20]!r}")
        yield int(field)


def read_formula(path):
    """The formula in a DIMACS file, or ValueError for anything malformed. Allowed are
    comment lines anywhere, clauses over several lines and clauses without literals."""
    with open(path, "rb") as stream:
        lines = (line for line in stream if line.strip() and not line.lstrip().startswith(b"c"))
        header = re.fullmatch(rb"\s*p\s+cnf\s+([0-9]{1,9})\s+([0-9]{1,9})\s*", next(lines, b""))
        if not header:
            raise ValueError("the formula does not start with a line 'p cnf VARIABLES CLAUSES'")
        literals = array("i", numbers(field for line in lines for field in line.split()))
    variables, clauses = map(int, header.groups())
    if literals and literals[-1] != 0:
        raise ValueError("the last clause does not end in 0")
    if literals.count(0) != clauses:
        raise ValueError(f"the header declares {clauses} clauses, the file has {literals.count(0)}")
    if max(map(abs, literals), default=0) > variables:
        raise ValueError(f"a literal is not one of the {variables} declared variables")
    return Formula(variables, literals)


def has_empty_clause(formula):
    return any(a == b == 0 for a, b in pairwise(chain([0], formula.literals)))


def model_fields(output):
    """The numbers in a solver's v lines, however it wraps them."""
    return b"".join(re.findall(rb"^v( .*)?$", output, re.M)).split()


def check_model(formula, fields):
    """ValueError unless the printed numbers, which must end in 0, satisfy every clause.
    Variables may be left out, as MiniSat does with unused ones: a clause that has a
    true literal has it whatever their values are."""
    model = list(numbers(fields))
    if not model or model.pop() != 0:
        raise ValueError("the model does not end in 0")
    if not all(0 < abs(x) <= formula.variables for x in model) or len({abs(x) for x in model}) != len(model):
        raise ValueError("the model has a literal that is 0, undeclared or of a variable it already set")
    true = set(model)
    satisfied = False
    for literal in formula.literals:
        if literal != 0:
            satisfied = satisfied or literal in true
        elif not satisfied:
            raise ValueError("the model does not satisfy every clause")
        else:
            satisfied = False


def refutation_result(returncode, output):
    """What a finished drat-trim run makes of a refutation, and a note. Only its own
    NOT VERIFIED rejects one; after any other failure to verify, nothing is known."""
    verified, reason = drat_verdict.classify(returncode, output)
    if verified:
        return "drat-verified", ""
    if returncode == 1 and reason == "NOT VERIFIED":
        return "drat-rejected", ""
    return "drat-error", f"rc={returncode} reason={reason}"
