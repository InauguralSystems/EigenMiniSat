#!/usr/bin/env python3
"""Compare the solvers with each other on small random formulas.

    python3 tests/fuzz_differential.py [SEED [COUNT]] [--jobs N] [--selftest]

Every formula goes to all four solvers, with and without --gf2. They must give
the same answer, and none of them is taken at its word:

  * SAT: the model must satisfy every clause.
  * UNSAT: the proof that --cdcl writes must pass drat-trim. With --gf2 it
    must say that there is no proof whenever it used a derived clause.

The formulas have the shapes that break solvers: clauses that are always true,
repeated literals and clauses, many units, unused variables, and XORs for --gf2
to combine. fuzz_policy.py is the one that makes the solver work hard.

--selftest plants faults in a copy of the solvers, which this must find.
"""
import random
import sys

from support import fuzz, model_problem, proof_problem, random_clause, solve, write_cnf, xor_clauses


def random3(rng):
    n = rng.randint(3, 14)
    return n, [random_clause(rng, n, 3) for _ in range(int(n * rng.uniform(1.0, 6.0)))]


def mixed_width(rng):
    n = rng.randint(2, 12)
    return n, [random_clause(rng, n, rng.randint(1, 5)) for _ in range(int(n * rng.uniform(1.0, 5.0)))]


def always_true(rng):
    """Clauses with both x and -x, and with the same literal twice."""
    n = rng.randint(2, 10)
    clauses = []
    for _ in range(rng.randint(2, 3 * n)):
        v, w = rng.randint(1, n), rng.choice((1, -1)) * rng.randint(1, n)
        clauses.append(rng.choice(([v, -v, w], [v, v, w], random_clause(rng, n, 3))))
    return n, clauses


def many_units(rng):
    n = rng.randint(2, 12)
    units = [random_clause(rng, n, 1) for _ in range(rng.randint(1, n))]
    return n, units + [random_clause(rng, n, rng.randint(1, 3)) for _ in range(rng.randint(1, 3 * n))]


def unused_variables(rng):
    n = rng.randint(4, 14)
    used = rng.sample(range(1, n + 1), n // 3)
    clauses = [random_clause(rng, len(used), rng.randint(1, 3)) for _ in range(rng.randint(2, 4 * len(used)))]
    return n, [[used[x - 1] if x > 0 else -used[-x - 1] for x in clause] for clause in clauses]


def repeated_clauses(rng):
    n = rng.randint(2, 10)
    clauses = [random_clause(rng, n, rng.randint(1, 3)) for _ in range(rng.randint(2, 2 * n))]
    return n, [clause for clause in clauses for _ in range(rng.randint(1, 3))]


def xor_chain(rng, satisfiable):
    """The XORs x[i] + x[i+1] + x[i+2] = c around a hidden model, shuffled.

    They have four solutions, and variables whose positions agree mod 3 are
    equivalent, so elimination always derives clauses the formula lacks.
    """
    n = rng.randint(8, 12)
    order = rng.sample(range(1, n + 1), n)
    hidden = [rng.randint(0, 1) for _ in range(n)]
    rows = [(i, i + 1, i + 2) for i in range(n - 2)]
    clauses = []
    for row in rows:
        clauses += xor_clauses([order[i] for i in row], sum(hidden[i] for i in row) % 2)
    if satisfiable:
        for _ in range(rng.randint(1, n)):
            literals = [(i, rng.randint(0, 1)) for i in rng.sample(range(n), 3)]
            literals[0] = literals[0][0], hidden[literals[0][0]]  # true in the hidden model
            clauses.append([order[i] if value else -order[i] for i, value in literals])
    elif rng.random() < 0.3:
        # the sum of two rows with the wrong parity: elimination finds 0 = 1
        a, b = rng.sample(rows, 2)
        odd = sorted(set(a) ^ set(b))
        clauses += xor_clauses([order[i] for i in odd], (sum(hidden[i] for i in odd) + 1) % 2)
    else:
        # Forbid each of the four solutions through a pair that identifies it.
        # The XORs stay consistent, so the solver has to finish the job.
        for flips in ((0, 0), (0, 1), (1, 0), (1, 1)):
            delta = flips[0], flips[1], flips[0] ^ flips[1]
            i, j = rng.sample(range(n), 2)
            while i % 3 == j % 3:
                i, j = rng.sample(range(n), 2)
            clauses.append([-order[k] if hidden[k] ^ delta[k % 3] else order[k] for k in (i, j)])
    rng.shuffle(clauses)
    return n, clauses


def wide_xor(rng, satisfiable):
    """One XOR of up to 8 variables, all of them fixed by units."""
    n = rng.randint(4, 8)
    values = [rng.randint(0, 1) for _ in range(n)]
    variables = rng.sample(range(1, n + 1), n)
    clauses = xor_clauses(variables, (sum(values) + (not satisfiable)) % 2)
    clauses += [[v if value else -v] for v, value in zip(variables, values)]
    rng.shuffle(clauses)
    return n, clauses


def some_xors(rng):
    """XORs that share variables. Some are none, for they have a clause twice
    instead of another."""
    n = rng.randint(6, 9)
    clauses = [random_clause(rng, n, 3) for _ in range(rng.randint(0, n))]
    for _ in range(rng.randint(3, 6)):
        clauses += xor_clauses(rng.sample(range(1, n + 1), rng.randint(2, 4)), rng.randint(0, 1))
        if rng.random() < 0.3:
            clauses[-1] = clauses[-2][::-1]
    rng.shuffle(clauses)
    return n, clauses


# (generator, the answer if it is known)
FAMILIES = [
    (random3, None), (mixed_width, None), (always_true, None), (many_units, None),
    (unused_variables, None), (repeated_clauses, None), (some_xors, None),
    (lambda rng: xor_chain(rng, True), "SAT"), (lambda rng: xor_chain(rng, False), "UNSAT"),
    (lambda rng: wide_xor(rng, True), "SAT"), (lambda rng: wide_xor(rng, False), "UNSAT"),
]


def check(seed, directory, seen):
    generate, expected = FAMILIES[seed % len(FAMILIES)]
    nvars, clauses = generate(random.Random(seed))
    cnf = directory / "formula.cnf"
    write_cnf(cnf, nvars, clauses)
    # drat-trim warns about a repeated literal in the formula as if the proof had it
    distinct = directory / "distinct.cnf"
    write_cnf(distinct, nvars, [list(dict.fromkeys(clause)) for clause in clauses])
    problems, statuses = [], {}
    for solver in ("--scan", "--watched", "--persistent", "--cdcl"):
        for gf2 in ([], ["--gf2"]):
            mode = " ".join([solver, *gf2])
            proof = directory / f"{mode}.drat"
            wants_proof = ["--proof", str(proof)] if solver == "--cdcl" else []
            answer = solve([solver, *gf2, "--model", *wants_proof], cnf)
            statuses[mode] = answer.status
            problem = None
            if answer.status == "SAT":
                problem = model_problem(nvars, clauses, answer.model)
            elif answer.status == "UNSAT" and wants_proof:
                if answer.has_proof:
                    problem = proof_problem(distinct, proof)
                    seen["proofs"] += 1
                elif "\nc no proof: the refutation uses what --gf2 derived\n" not in answer.out or not gf2:
                    problem = "says nothing about a proof"
                elif proof.stat().st_size:
                    problem = "says that there is no proof, but wrote one"
                else:
                    seen["refuted_by_gf2"] += 1
            if problem:
                problems.append(f"{mode}: {problem}")
    if set(statuses.values()) - {"SAT", "UNSAT"} or len(set(statuses.values())) != 1:
        problems.append(f"the answers are {statuses}")
    elif expected and statuses["--cdcl"] != expected:
        problems.append(f"every answer is {statuses['--cdcl']}, but the formula was built to be {expected}")
    else:
        seen[statuses["--cdcl"]] += 1
    return problems


# (what it breaks, file, text in it, its replacement)
PLANTS = [
    ("the plain solvers never try whether variable 1 is false", "lib/dpll.eigs",
     "                if decided > 0:\n", "                if decided > 1:\n"),
    ("a XOR gets the wrong parity", "lib/xor.eigs", "group[0] is 1 - (", "group[0] is ("),
    ("a refutation from derived clauses is written as a proof", "minisat.eigs",
     "(gf2.inconsistent or gf2.added > 0)", "gf2.inconsistent"),
    ("the proof has wrong literals", "lib/solver.eigs",
     "        local k is slot[lits[i]]\n        if k == 0.0:\n            k is _cdcl_new_name of [s, lits[i]]\n",
     "        local k is slot[s.neg[lits[i]]]\n        if k == 0.0:\n            k is _cdcl_new_name of [s, s.neg[lits[i]]]\n"),
    ("the printed model has a wrong value", "minisat.eigs", "{v * model[v]}", "{v * model[1]}"),
]

if __name__ == "__main__":
    sys.exit(fuzz(check, 80, ["SAT", "UNSAT", "proofs", "refuted_by_gf2"], PLANTS))
