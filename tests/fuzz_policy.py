#!/usr/bin/env python3
"""Make the CDCL solver learn and delete many clauses, under random policies.

    python3 tests/fuzz_policy.py [SEED [COUNT]] [--jobs N] [--selftest]

A policy may change the search but never the answer. Each formula is solved
with the default options and with three random sets that restart and delete
clauses very often. Every model must satisfy the clauses and every refutation
must pass drat-trim, deletions included, so no two answers can differ.

The formulas are too hard to be refuted without hundreds of learnt clauses.
Most carry two extra literals in every clause that turn out false once the
search starts. All clauses are then watched on the same two literals each time
the watch lists are rebuilt, which once made the solver lose clauses and call
an unsatisfiable formula satisfiable.

--selftest plants faults in a copy of the solver, which this must find.
"""
import random
import sys

from support import fuzz, model_problem, pigeonhole, proof_problem, random_clause, solve, write_cnf, xor_clauses


def parity_graph(rng):
    """One XOR per vertex of a random graph, over its edges, with an odd sum."""
    degree = rng.choice((4, 5))
    vertices = rng.randint(7, 11) if degree == 4 else 6
    while True:
        ends = [v for v in range(vertices) for _ in range(degree)]
        rng.shuffle(ends)
        edges = list(zip(ends[::2], ends[1::2]))
        if all(a != b for a, b in edges):
            break
    parity = [rng.randint(0, 1) for _ in range(vertices - 1)]
    parity.append(1 ^ sum(parity) & 1)
    return len(edges), [clause for v in range(vertices)
                        for clause in xor_clauses([e + 1 for e, edge in enumerate(edges) if v in edge], parity[v])]


def random3(rng):
    n = rng.randint(50, 80)
    return n, [random_clause(rng, n, 3) for _ in range(int(n * rng.uniform(4.0, 4.7)))]


def holes(rng):
    n = rng.randint(4, 5)
    return pigeonhole(n + 1, n)


FAMILIES = [parity_graph, random3, holes]


def guarded(rng, nvars, clauses):
    """Rename and shuffle everything, and put -a -b in front of each clause,
    where a and b are true in every model."""
    names = rng.sample(range(3, nvars + 3), nvars)
    signs = [rng.choice((1, -1)) for _ in range(nvars)]
    a, b, c = 1, 2, nvars + 3
    shuffled = []
    for clause in clauses:
        literals = [(names[abs(x) - 1] if x > 0 else -names[abs(x) - 1]) * signs[abs(x) - 1] for x in clause]
        shuffled.append([-a, -b] + rng.sample(literals, len(literals)))
    rng.shuffle(shuffled)
    return c, shuffled + [[a, c], [a, -c], [b, c], [b, -c]]


def random_policy(rng):
    return [f"--{name}={rng.choice(values)}" for name, values in (
        ("restart-policy", ("ema", "luby", "geometric")),
        ("restart-first", (2, 10, 50)),
        ("phase-policy", ("saved", "saved_negative", "positive", "negative")),
        ("var-decay", (0.6, 0.8, 0.95)),
        ("reduce-first", (1, 5, 30)),
        ("reduce-step", (1, 5)),
    )]


def check(seed, directory, seen):
    rng = random.Random(seed)
    nvars, clauses = FAMILIES[seed % len(FAMILIES)](rng)
    if rng.random() < 0.8:
        nvars, clauses = guarded(rng, nvars, clauses)
    cnf = directory / "formula.cnf"
    write_cnf(cnf, nvars, clauses)
    problems = []
    for run, policy in enumerate([[]] + [random_policy(rng) for _ in range(3)]):
        proof = directory / f"{run}.drat"
        answer = solve([*policy, "--model", "--proof", str(proof)], cnf)
        seen[answer.status] += 1
        if answer.status == "SAT":
            problem = model_problem(nvars, clauses, answer.model)
        elif answer.status == "UNSAT":
            problem = proof_problem(cnf, proof)
            seen["proofs"] += 1
        else:
            problem = answer.status
        if problem:
            problems.append(f"{' '.join(policy) or 'default options'}: {problem}")
        for name in ("conflicts", "reductions", "learnts_deleted", "restarts"):
            seen[name] += int(answer.counters.get(name, 0))
    return problems


# (what it breaks, file, text in it, its replacement)
PLANTS = [
    ("the search gives up after 100 conflicts", "minisat.eigs", '"conflict_limit": null', '"conflict_limit": 100'),
    ("the printed model has a wrong value", "minisat.eigs", "{v * model[v]}", "{v * model[1]}"),
    ("a clause that moves keeps the wrong watches", "lib/solver.eigs",
     "            olit[to] is l1\n            olit[to + 1.0] is l0\n",
     "            olit[to] is l0\n            olit[to + 1.0] is l1\n"),
    ("clauses past the end of the kept ones stay in use", "lib/solver.eigs",
     "    s.nodes is to\n", "    s.nodes is n\n"),
    ("a clause of the formula is deleted like a learnt one", "lib/solver.eigs",
     "        if keep > 0.0 and glue > 2.0:\n            if used > 0.0:\n",
     "        if keep > 0.0:\n            if glue == 0.0 and r % 64 == 0.0:\n                keep is 0.0\n            elif used > 0.0:\n"),
    ("a decision counts as implied when a learnt clause is shortened", "lib/solver.eigs",
     "                        seen[t] is 3.0\n                        clear[nclear] is t\n                        nclear is nclear + 1.0\n                        state is 0.0\n",
     "                        seen[t] is 2.0\n                        clear[nclear] is t\n                        nclear is nclear + 1.0\n"),
    ("the proof does not mention a clause that lost its false literals", "lib/solver.eigs",
     "            elif val[x] < 0.0:\n                false_lits is false_lits + 1.0\n",
     "            elif val[x] < 0.0:\n                false_lits is false_lits\n"),
    ("the proof deletes a clause that is still used", "lib/solver.eigs",
     "            elif (_cdcl_rank of [glue, e - k, r]) > cut:\n                keep is 0.0\n",
     "            elif (_cdcl_rank of [glue, e - k, r]) > cut:\n                keep is 0.0\n"
     "            elif proof != null:\n                _cdcl_proof_clause of [s, \"d \", l0, l1, k, 0.0]\n"),
]

if __name__ == "__main__":
    sys.exit(fuzz(check, 40, ["SAT", "UNSAT", "proofs", "learnts_deleted", "restarts"], PLANTS))
