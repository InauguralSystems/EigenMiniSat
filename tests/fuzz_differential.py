#!/usr/bin/env python3
"""Differential fuzzer for EigenMiniSat.

Complete correctness oracle:
  * all four solver paths (scan/watched/persistent/cdcl) must agree on SAT/UNSAT
  * SAT  -> the reported model must satisfy every input clause
  * UNSAT -> the DRAT proof must verify with drat-trim
  * all of the above again with --gf2: same verdict as the plain paths, and a
    certificate label that is true. "certified" means the DRAT file verifies
    against the ORIGINAL CNF; any other label means no file was written (#164).
    A --gf2 UNSAT that carries no proof is therefore still covered: the plain
    CDCL refutation of the same CNF is verified and the verdicts must agree.

A wrong SAT is caught by the model check; a wrong UNSAT is caught by drat-trim.
So any real soundness bug surfaces as a mismatch, not as silence.

Deliberately includes the shapes that break watched-literal solvers:
tautological clauses (x or ~x), duplicate literals, units, empty-ish inputs,
unused variables, repeated clauses. The xor_* families give --gf2 something to
eliminate, and their verdict is known by construction.
"""
import itertools, random, re, subprocess, sys, os, tempfile

ROOT = os.environ.get("EIGENMINISAT_ROOT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "benchmarks"))
import drat_verdict
EIGS = os.environ.get("EIGENSCRIPT_BIN") or os.path.join(ROOT, "..", "EigenScript", "src", "eigenscript")
DTRIM = os.environ.get("DRAT_TRIM") or "drat-trim"
MODES = [([], "scan"), (["--watched"], "watched"), (["--persistent"], "persistent"), (["--cdcl"], "cdcl")]
MODES += [(["--gf2"] + args, "gf2-" + name) for args, name in MODES]
KINDS = ["random3", "mixed_width", "tautology", "unit_heavy", "unused_vars", "dup_clauses", "xor_sat", "xor_unsat"]
EXPECTED = {"xor_sat": "SAT", "xor_unsat": "UNSAT"}


def xor_clauses(vs, rhs):
    """The complete 2^(k-1)-clause CNF encoding of XOR(vs) = rhs."""
    return [[-v if bit else v for v, bit in zip(vs, bits)]
            for bits in itertools.product([0, 1], repeat=len(vs)) if sum(bits) % 2 != rhs]


def gen_xor(rng, sat):
    """A shuffled parity chain x[i-2]^x[i-1]^x[i] = c around a hidden model.

    The chain has four solutions, and variables whose positions agree mod 3 are
    equivalent, so elimination always derives clauses the CNF does not contain.
    """
    n = rng.randint(8, 12)
    order = rng.sample(range(1, n + 1), n)
    hidden = [rng.randint(0, 1) for _ in range(n)]
    rows = [(i, i + 1, i + 2) for i in range(n - 2)]
    cl = []
    for row in rows:
        cl += xor_clauses([order[i] for i in row], sum(hidden[i] for i in row) % 2)
    if sat:
        for _ in range(rng.randint(1, n)):
            c = [(i, rng.randint(0, 1)) for i in rng.sample(range(n), 3)]
            c[0] = (c[0][0], hidden[c[0][0]])  # true in the hidden model
            cl.append([order[i] if val else -order[i] for i, val in c])
    elif rng.random() < 0.3:
        # Sum of two rows with the wrong parity: elimination itself finds 0 = 1.
        a, b = rng.sample(rows, 2)
        odd = sorted(set(a) ^ set(b))
        cl += xor_clauses([order[i] for i in odd], (sum(hidden[i] for i in odd) + 1) % 2)
    else:
        # Forbid each of the four solutions through some pair that identifies
        # it: the parity rows stay consistent, so CDCL has to finish the job.
        for flips in ((0, 0), (0, 1), (1, 0), (1, 1)):
            delta = [flips[0], flips[1], flips[0] ^ flips[1]]
            i, j = rng.sample(range(n), 2)
            while i % 3 == j % 3:
                i, j = rng.sample(range(n), 2)
            cl.append([-order[k] if hidden[k] ^ delta[k % 3] else order[k] for k in (i, j)])
    rng.shuffle(cl)
    return n, cl


def gen(rng, kind):
    """Return (nvars, clauses)."""
    if kind in ("xor_sat", "xor_unsat"):
        return gen_xor(rng, kind == "xor_sat")
    if kind == "random3":
        n = rng.randint(3, 14)
        m = int(n * rng.uniform(1.0, 6.0))
        cl = []
        for _ in range(m):
            k = min(3, n)
            vs = rng.sample(range(1, n + 1), k)
            cl.append([v if rng.random() < 0.5 else -v for v in vs])
        return n, cl
    if kind == "mixed_width":
        n = rng.randint(2, 12)
        m = int(n * rng.uniform(1.0, 5.0))
        cl = []
        for _ in range(m):
            k = rng.randint(1, min(5, n))
            vs = rng.sample(range(1, n + 1), k)
            cl.append([v if rng.random() < 0.5 else -v for v in vs])
        return n, cl
    if kind == "tautology":
        # clauses containing both x and ~x, plus duplicate literals
        n = rng.randint(2, 10)
        cl = []
        for _ in range(rng.randint(2, 3 * n)):
            r = rng.random()
            v = rng.randint(1, n)
            if r < 0.3:
                cl.append([v, -v] + ([rng.choice([1, -1]) * rng.randint(1, n)] if n > 1 else []))
            elif r < 0.6:
                cl.append([v, v, -rng.randint(1, n)])
            else:
                k = rng.randint(1, min(3, n))
                vs = rng.sample(range(1, n + 1), k)
                cl.append([x if rng.random() < 0.5 else -x for x in vs])
        return n, cl
    if kind == "unit_heavy":
        n = rng.randint(2, 12)
        cl = []
        for _ in range(rng.randint(1, n)):
            v = rng.randint(1, n)
            cl.append([v if rng.random() < 0.5 else -v])
        for _ in range(rng.randint(1, 3 * n)):
            k = rng.randint(1, min(3, n))
            vs = rng.sample(range(1, n + 1), k)
            cl.append([x if rng.random() < 0.5 else -x for x in vs])
        return n, cl
    if kind == "unused_vars":
        n = rng.randint(4, 14)
        live = max(1, n // 3)
        cl = []
        for _ in range(rng.randint(2, 4 * live)):
            k = rng.randint(1, min(3, live))
            vs = rng.sample(range(1, live + 1), k)
            cl.append([x if rng.random() < 0.5 else -x for x in vs])
        return n, cl
    if kind == "dup_clauses":
        n = rng.randint(2, 10)
        base = []
        for _ in range(rng.randint(2, 2 * n)):
            k = rng.randint(1, min(3, n))
            vs = rng.sample(range(1, n + 1), k)
            base.append([x if rng.random() < 0.5 else -x for x in vs])
        cl = []
        for c in base:
            cl.extend([c] * rng.randint(1, 3))
        return n, cl
    raise ValueError(kind)


def write_cnf(path, n, cl):
    with open(path, "w") as f:
        f.write(f"c fuzz\np cnf {n} {len(cl)}\n")
        for c in cl:
            f.write(" ".join(map(str, c)) + " 0\n")


def run(args, cnf, proof=None, model=False):
    cmd = [EIGS, "minisat.eigs"] + args
    if model:
        cmd.append("--model")
    if proof:
        cmd += ["--proof", proof]
    cmd.append(cnf)
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=120)
    out = p.stdout
    if "s SATISFIABLE" in out:
        return "SAT", out
    if "s UNSATISFIABLE" in out:
        return "UNSAT", out
    return f"ERR(rc={p.returncode})", out + p.stderr


def sat_ok(cl, model_true):
    for c in cl:
        if not any((l > 0 and l in model_true) or (l < 0 and -l not in model_true) for l in c):
            return False, c
    return True, None


def drat_check(cnf, proof):
    """Return None if drat-trim verifies the proof, else why it did not."""
    r = subprocess.run([DTRIM, cnf, proof], capture_output=True, text=True, timeout=300)
    verified, reason = drat_verdict.classify(r.returncode, (r.stdout + r.stderr).encode())
    return None if verified else f"DRAT NOT VERIFIED ({reason}, exit {r.returncode})"


def certificate_label(out):
    labels = re.findall(r"^c gf2_result .*\bcertificate=(\S+)", out, re.M)
    return labels[0] if len(labels) == 1 else f"<{len(labels)} labels>"


def main():
    seed0 = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 200
    work = tempfile.mkdtemp(prefix="eigfuzz-", dir=os.environ.get("FUZZ_WORKDIR") or tempfile.gettempdir())
    fails = []
    stats = {"SAT": 0, "UNSAT": 0, "verified": 0}
    gf2 = {}
    for i in range(count):
        rng = random.Random(seed0 + i)
        kind = KINDS[i % len(KINDS)]
        n, cl = gen(rng, kind)
        cnf = os.path.join(work, f"c{i}.cnf")
        write_cnf(cnf, n, cl)

        verdicts = {}
        for args, name in MODES:
            try:
                v, out = run(args, cnf, model=True)
            except subprocess.TimeoutExpired:
                v, out = "TIMEOUT", ""
            verdicts[name] = v
            if v.startswith("ERR") or v == "TIMEOUT":
                fails.append((i, kind, f"{name} -> {v}", cnf, out[:400]))
                continue
            if name.startswith("gf2-") and certificate_label(out) == "certified":
                fails.append((i, kind, f"{name} claims certified without --proof", cnf, out[:400]))
            # every path that says SAT must hand back a model that satisfies
            # every input clause -- this is what catches a wrong SAT
            if v == "SAT":
                vl = [l for l in out.splitlines() if l.startswith("v ")]
                if not vl:
                    fails.append((i, kind, f"{name} SAT but no v-line", cnf, out[:200]))
                    continue
                lits = [int(x) for x in vl[0][2:].split() if x != "0"]
                if len(lits) != n:
                    fails.append((i, kind, f"{name} v-line has {len(lits)} lits, expected {n}", cnf, vl[0][:200]))
                    continue
                true_set = {abs(l) for l in lits if l > 0}
                ok, bad = sat_ok(cl, true_set)
                if not ok:
                    fails.append((i, kind, f"{name} MODEL DOES NOT SATISFY clause {bad}", cnf, vl[0][:200]))

        uniq = set(verdicts.values())
        if len(uniq) > 1:
            fails.append((i, kind, f"PATH DISAGREEMENT {verdicts}", cnf, ""))
            continue

        verdict = verdicts["cdcl"]
        if EXPECTED.get(kind, verdict) != verdict:
            fails.append((i, kind, f"every path says {verdict}, constructed {EXPECTED[kind]}", cnf, ""))
            continue
        if verdict == "SAT":
            stats["SAT"] += 1
        elif verdict == "UNSAT":
            stats["UNSAT"] += 1
            proof = os.path.join(work, f"c{i}.drat")
            v2, _ = run(["--cdcl"], cnf, proof=proof)
            if v2 != "UNSAT" or not os.path.exists(proof):
                fails.append((i, kind, "proof run disagreed or no proof file", cnf, ""))
                continue
            problem = drat_check(cnf, proof)
            if problem:
                fails.append((i, kind, problem, cnf, ""))
                continue
            stats["verified"] += 1

            proof = os.path.join(work, f"c{i}.gf2.drat")
            v3, out = run(["--gf2", "--cdcl"], cnf, proof=proof)
            label = certificate_label(out)
            gf2[label] = gf2.get(label, 0) + 1
            if v3 != "UNSAT":
                fails.append((i, kind, f"gf2 proof run answered {v3}", cnf, out[:400]))
            elif label == "certified":
                problem = drat_check(cnf, proof) if os.path.exists(proof) else "no proof file"
                if problem:
                    fails.append((i, kind, f"gf2 certified but {problem}", cnf, ""))
            elif label != "uncertified":
                fails.append((i, kind, f"gf2 certificate label {label}", cnf, out[:400]))
            elif os.path.exists(proof):
                fails.append((i, kind, "gf2 uncertified UNSAT wrote a proof file", cnf, ""))

    print(f"instances={count}  SAT={stats['SAT']}  UNSAT={stats['UNSAT']}  proofs_verified={stats['verified']}")
    print("gf2 unsat: " + " ".join(f"{k}={gf2[k]}" for k in sorted(gf2)))
    print(f"failures={len(fails)}")
    for f in fails[:25]:
        print(f"  #{f[0]} [{f[1]}] {f[2]}\n    {f[3]}\n    {f[4][:300]}")
    print(f"workdir={work}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
