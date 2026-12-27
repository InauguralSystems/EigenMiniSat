#!/usr/bin/env python3
"""SAT Competition baseline (#131): solved count and PAR-2 per arm, every answer checked.

Kissat, Kissat again (the A/A pair, whose difference is the noise), CaDiCaL, MiniSat 2.2
and EigenMiniSat solve a seeded sample of competition instances (competition_select.py)
and the odd Tseitin torus ladder, one process at a time, in an order drawn from a seed.

Only a model that satisfies the formula, or a refutation that drat-trim verified, makes an
instance solved. An answer that a certificate or the recorded result refutes fails the run.
benchmarks/README.md has all the rules, and where they depart from the competition's.
"""
import argparse
import csv
import hashlib
import json
import lzma
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path

import certificates
import common
import competition_select as select
from common import ROOT, Failure, require

MANIFEST = select.MANIFEST
FRAME = select.FRAME
# Every arm and the tool it runs.
ARMS = {"kissat": "kissat", "kissat-aa": "kissat", "cadical": "cadical", "minisat": "minisat",
        "ems": "eigenscript"}
PROOF_ARMS = tuple(arm for arm in ARMS if arm != "minisat")  # MiniSat 2.2 writes no proofs
LADDER = ("3x3", "4x4", "4x5", "4x6", "5x5", "5x6", "6x6")
FIXTURES = [ROOT / f"tests/fixtures/tseitin_torus_{rung}_odd.cnf" for rung in ("3x3", "4x4")]
CONTROL = FIXTURES[0]  # what every arm must solve before anything is scored
# Two instances of the frozen frame, one SAT (scheduling) and one UNSAT (cover), picked
# because every arm solves them well inside the smoke's 10 s, not by their size.
SMOKE = ("69f6dd335626a9b71bfc6f2332f52b9d", "0928111a3d5d5ce05dffb83cb5982eba")
# Seconds.
CONTROL_LIMIT = 10  # per run and per proof check of the positive control
UNTIMED_LIMIT = 600  # per run of the preflight and of the ladder's generator
OVERHEAD = 30  # per instance, for reading it and checking models, in the budget arithmetic
AA_MIN_SOLVE_S = 1.0  # A/A relative differences use only pairs whose two runs both took this long

ANSWERS = {10: "SAT", 20: "UNSAT"}  # by exit status
CERTIFIED = ("model-verified", "drat-verified", "empty-clause")
FIELDS = ("order", "instance", "kind", "stratum", "family", "expected", "arm", "verdict", "certificate",
          "solved", "wall_s", "par2_s", "solved_crosschecked", "par2_crosschecked_s", "timed_out", "returncode",
          "note")


@dataclass
class Context:
    """What the runs of one phase have in common."""
    work: Path
    tools: dict
    limit: float  # seconds per solver run
    proof_limit: float  # seconds per proof check
    memory_mb: int
    deadline: float  # of the whole harness
    environment: dict
    order: int = 0  # runs started so far

    def timed(self, command, directory, limit):
        """Run a solver or a proof check: under the memory cap, and it may time out."""
        return common.run_process(["prlimit", f"--as={self.memory_mb << 20}", "--", *map(str, command)],
                                  directory, limit, self.environment, allow_timeout=True)

    def untimed(self, command, directory):
        """Run anything else, which has to finish, and return its exit status."""
        limit = common.remaining(self.deadline, UNTIMED_LIMIT)
        return common.run_process(command, directory, limit, self.environment)["returncode"]


def gbd_hash(stream):
    """GBD's instance identity (gbdc CNF::gbdhash): MD5 over the clause tokens joined
    by single spaces, comment and header lines skipped, a final unterminated
    clause closed with 0. Fuzz-tested against gbdc 0.4.3: the only differences
    are files that end without trailing whitespace and skip a comment or header
    line in gbdc's last 16 KiB buffer, whose re-alignment drops the final token.
    Such a file mismatches its manifest hash here and fails; it never passes."""
    digest = hashlib.md5()
    inside = started = seen = False
    plain = re.compile(rb"[ \t\x0b\x0c]*-?[0-9]+(?:[ \t\x0b\x0c]+-?[0-9]+)*[ \t\x0b\x0c\r]*\n?")
    for raw in stream:
        seen = True
        if b"\r" not in raw.rstrip(b"\r\n") and plain.fullmatch(raw):
            tokens = raw.split()
            digest.update((b" " if started else b"") + b" ".join(tokens))
            started, inside = True, tokens[-1] != b"0"
            continue
        for part in raw.split(b"\r"):
            out = []
            for token in part.split():
                if not inside and token[:1] in (b"c", b"p"):
                    break
                if re.fullmatch(rb"[-+]?[0-9]+", token) is None:
                    raise ValueError(f"unexpected DIMACS token {token[:20]!r}")
                token = token[1:] if token[:1] == b"+" else token
                out.append(token)
                inside = token != b"0"
            if out:
                digest.update((b" " if started else b"") + b" ".join(out))
                started = True
    require(seen, "empty CNF")
    if inside:
        digest.update(b" 0")
    return digest.hexdigest()


def download(digest, target, attempts=3):
    url = f"{select.GBD}/file/{digest}"
    partial = target.with_name(target.name + ".part")
    for attempt in range(1, attempts + 1):
        try:
            common.fetch(url, partial, 120)
            os.replace(partial, target)
            return
        except OSError as error:
            if attempt == attempts:
                raise Failure(f"download failed {attempts} times: {url}: {error}") from error
            time.sleep(10 * attempt)


def prepare_gbd(instance, directory, cache):
    """Download an instance by its GBD hash and derive that hash again from the bytes."""
    digest = instance["hash"]
    directory.mkdir(parents=True)
    packed = (cache or directory) / f"{digest}.cnf.xz"
    if not packed.is_file():
        download(digest, packed)
    source = directory / "source.cnf"
    try:
        with lzma.open(packed) as stream, source.open("wb") as out:
            shutil.copyfileobj(stream, out, 1 << 20)
        with source.open("rb") as stream:
            actual = gbd_hash(stream)
    except (lzma.LZMAError, EOFError) as error:
        raise Failure(f"{digest}: {packed} is not a complete .xz file: {error}") from error
    except ValueError as error:
        raise Failure(f"{digest}: the downloaded instance is not hashable DIMACS: {error}") from error
    require(actual == digest, f"{digest}: the downloaded instance hashes to {actual}")
    prepared = prepare(source, directory / "input.cnf")
    source.unlink()
    return {"id": digest, "kind": "competition", "stratum": instance["stratum"], "family": instance["family"],
            "expected": instance["gbd_result"], **prepared}


def prepare_rung(rung, directory, ctx):
    """A rung of the ladder, from the repository's generator. tests/test_corpus.py compares
    what that prints with a torus of its own; here the size must be the rung's."""
    name = f"tseitin-{rung}-odd"
    code = ctx.untimed([ctx.tools["eigenscript"], ROOT / "benchmarks/dump_cnf.eigs", "tseitin", *rung.split("x"), "1"],
                       directory / "generator")
    require(code == 0, f"{name}: the generator exited {code}")
    prepared = prepare(directory / "generator/stdout", directory / "input.cnf")
    rows, columns = map(int, rung.split("x"))
    variables, literals = prepared["formula"]
    require((variables, literals.count(0)) == (2 * rows * columns, 8 * rows * columns),
            f"{name}: the generator printed {variables} variables and {literals.count(0)} clauses")
    return {"id": name, "kind": "ladder", "stratum": "ladder", "family": "tseitin-torus-odd", "expected": "unsat",
            **prepared}


def prepare(source, cnf):
    """Write the formula that every arm and drat-trim read, and make sure that only comment
    lines went. It is read-only, and its hash is checked after every run that read it."""
    strip_comments(source, cnf)
    try:
        formula = certificates.read_formula(cnf)
        require(formula == certificates.read_formula(source), f"{source}: more than its comments was removed")
    except ValueError as error:
        raise Failure(f"{source}: {error}") from error
    os.chmod(cnf, 0o444)
    return {"cnf": cnf, "sha256": common.sha256(cnf), "formula": formula,
            "empty_clause": certificates.has_empty_clause(formula)}


def strip_comments(source, cnf):
    """drat-trim, once told the format of the proof, reads a comment after the header as an
    empty clause, and then calls any formula trivially unsatisfiable."""
    with open(source, "rb") as stream, open(cnf, "wb") as out:
        out.writelines(line for line in stream if line.lstrip()[:1] != b"c")


def check_unchanged(case, when):
    require(common.sha256(case["cnf"]) == case["sha256"], f"{case['id']}: the formula changed during {when}")


def preflight(ctx):
    """EigenMiniSat must print exactly what the repository expects of it on both torus
    fixtures, times aside, so that a broken runtime or solver is found before any timed run."""
    for cnf in FIXTURES:
        directory = ctx.work / "preflight" / cnf.stem
        code = ctx.untimed([ctx.tools["eigenscript"], ROOT / "minisat.eigs", cnf], directory)
        require(code == 20, f"preflight: EigenMiniSat exited {code} on {cnf.name}")
        output = common.without_times((directory / "stdout").read_bytes())
        require(output == cnf.with_suffix(".stdout").read_bytes(),
                f"preflight: {directory}/stdout is not {cnf.stem}.stdout")
        print(f"PREFLIGHT {cnf.stem}: PASS", flush=True)


def solver_command(arm, tools, cnf, directory):
    tool, proof = tools[ARMS[arm]], directory / "proof"
    if arm == "minisat":
        return [tool, cnf, directory / "result"]
    if arm == "ems":
        return [tool, ROOT / "minisat.eigs", "--model", "--proof", proof, cnf]
    return [tool, cnf, proof]


def read_answer(arm, code, directory):
    """What a run that ended by itself says: SAT, UNSAT, UNKNOWN or ERROR.

    An answer is an exit status and the line that belongs to it. One without the other
    is a broken arm, not a score, and stops the run; so does exit 0 without the line that
    says unknown. Any other exit without an answer, such as a crash, is an ERROR: the
    instance is not solved.
    """
    output, result = (directory / "stdout").read_bytes(), directory / "result"
    lines = output.splitlines()
    if code in ANSWERS:
        if arm == "minisat":
            common.native_report(output, result, code)
        else:
            answer = b"s SATISFIABLE" if code == 10 else b"s UNSATISFIABLE"
            status = [line for line in lines if line.startswith(b"s ")]
            require(status == [answer],
                    f"{arm}: exit {code} needs exactly the line {answer.decode()}, got {status}")
        return ANSWERS[code]
    if result.is_file():
        lines += result.read_bytes().splitlines()[:1]
    claims = {b"s SATISFIABLE", b"s UNSATISFIABLE", b"SATISFIABLE", b"UNSATISFIABLE", b"SAT", b"UNSAT"}
    require(not claims & set(lines), f"{arm}: an answer with exit {code}")
    require(code != 0 or {b"s UNKNOWN", b"c UNKNOWN", b"INDETERMINATE"} & set(lines),
            f"{arm}: exit 0 without an answer and without saying so")
    return "ERROR" if code else "UNKNOWN"


def certify(case, arm, verdict, directory, ctx):
    """What proves an answer, or fails to, and a note about it."""
    if verdict == "SAT":
        # native_report has checked the first line of MiniSat's result file
        fields = ((directory / "result").read_bytes().split()[1:] if arm == "minisat"
                  else certificates.model_fields((directory / "stdout").read_bytes()))
        try:
            certificates.check_model(case["formula"], fields)
        except ValueError as error:
            return "model-invalid", str(error)
        return "model-verified", ""
    if case["empty_clause"]:
        # unsatisfiable by itself; drat-trim reports "s VERIFIED" with exit 1 here
        return "empty-clause", ""
    if arm not in PROOF_ARMS:
        return "no-proof", ""
    proof = directory / "proof"
    size = proof.stat().st_size if proof.is_file() else 0
    require(size > 0, f"{arm}: UNSAT on {case['id']} without the requested proof")
    # drat-trim opens its first two arguments whatever they are, so the format comes last:
    # Kissat and CaDiCaL write binary proofs, EigenMiniSat writes text.
    record = ctx.timed([ctx.tools["drat-trim"], case["cnf"], proof, "-I" if arm == "ems" else "-i"],
                       directory / "drat-trim", ctx.proof_limit)
    if record["timed_out"]:
        certificate, reason = "drat-timeout", f"after {ctx.proof_limit:g} s"
    else:
        certificate, reason = certificates.refutation_result(record["returncode"],
                                                             (directory / "drat-trim/stdout").read_bytes())
    return certificate, f"proof {size} bytes {reason}".strip()


def run_arm(case, arm, ctx):
    """One solver on one formula."""
    ctx.order += 1
    name = f"{ctx.order:04d}-{arm}"
    needed = ctx.limit + (ctx.proof_limit if arm in PROOF_ARMS else 0)
    require(ctx.deadline - time.monotonic() >= needed, f"budget exhausted before run {name}; no run is shortened")
    print(f"RUN {ctx.order} {case['id']} {arm}", flush=True)
    directory = ctx.work / "runs" / name
    record = ctx.timed(solver_command(arm, ctx.tools, case["cnf"], directory), directory, ctx.limit)
    check_unchanged(case, f"run {name}")
    certificate = note = ""
    verdict = "TIMEOUT" if record["timed_out"] else read_answer(arm, record["returncode"], directory)
    if verdict in ANSWERS.values():
        certificate, note = certify(case, arm, verdict, directory, ctx)
        check_unchanged(case, f"the check of run {name}")
    elif verdict != "TIMEOUT":
        complaint = (directory / "stderr").read_bytes()[-200:].decode(errors="replace")
        note = " ".join([f"rc={record['returncode']}", *complaint.split()])
    if record["leftover"]:
        killed = f"killed {len(record['leftover']['signaled_pids'])} process(es) left behind"
        note = f"{killed}; {note}" if note else killed
    for path in (directory / "proof", directory / "result"):  # proofs are large
        path.unlink(missing_ok=True)
    return {"order": ctx.order, "arm": arm, "verdict": verdict, "certificate": certificate, "note": note,
            "record": record}


def judge(case, outcomes):
    """Decide which answers are wrong and which are solved. Certified answers say what is
    true; without one, the recorded result does."""
    certified = {o["verdict"] for o in outcomes if o["certificate"] in CERTIFIED}
    require(len(certified) <= 1, f"{case['id']}: both a verified model and a verified refutation")
    recorded = {"sat": "SAT", "unsat": "UNSAT"}.get(case["expected"])
    truth = next(iter(certified), recorded)
    require(recorded in (None, truth),
            f"{case['id']}: certified {truth} contradicts the recorded result {case['expected']}")
    for o in outcomes:
        answered = o["verdict"] in ANSWERS.values()
        refuted = o["certificate"] in ("model-invalid", "drat-rejected") or truth not in (None, o["verdict"])
        o["wrong"] = answered and refuted
        o["solved"] = o["certificate"] in CERTIFIED
        if answered and not o["wrong"] and not o["solved"]:
            o["certificate"] += "+agrees" if truth else "+unchecked"
        o["solved_crosschecked"] = o["solved"] or o["certificate"].endswith("+agrees")
    return outcomes


def row(case, outcome, limit):
    """A line of results.csv."""
    wall = round(outcome["record"]["wall_ns"] / 1e9, 6)
    return {"order": outcome["order"], "instance": case["id"], "kind": case["kind"], "stratum": case["stratum"],
            "family": case["family"], "expected": case["expected"], "arm": outcome["arm"],
            "verdict": "WRONG-" + outcome["verdict"] if outcome["wrong"] else outcome["verdict"],
            "certificate": outcome["certificate"], "solved": int(outcome["solved"]), "wall_s": wall,
            "par2_s": wall if outcome["solved"] else 2 * limit,
            "solved_crosschecked": int(outcome["solved_crosschecked"]),
            "par2_crosschecked_s": wall if outcome["solved_crosschecked"] else 2 * limit,
            "timed_out": int(outcome["record"]["timed_out"]), "returncode": outcome["record"]["returncode"],
            "note": outcome["note"]}


def schedule(cases, arms, seed):
    """The order of the instances, and of the arms on each: permutations keyed by the seed."""
    key = select.key
    return [(case, sorted(arms, key=lambda arm: key(seed, "arm", case["id"], arm)))
            for case in sorted(cases, key=lambda case: key(seed, "instance", case["id"]))]


def measure(plan, ctx, path):
    """Run every arm of the plan and write the rows, each instance's as soon as it is judged."""
    rows = []
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, FIELDS)
        writer.writeheader()
        for case, arms in plan:
            outcomes = judge(case, [run_arm(case, arm, ctx) for arm in arms])
            finished = [row(case, outcome, ctx.limit) for outcome in outcomes]
            writer.writerows(finished)
            stream.flush()
            rows += finished
    return rows


def totals(rows, arms):
    """The scores of each arm over some rows."""
    scores = {}
    for arm in arms:
        mine = [r for r in rows if r["arm"] == arm]
        scores[arm] = {"n": len(mine), "solved": sum(r["solved"] for r in mine),
                       "sat": sum(r["solved"] and r["verdict"] == "SAT" for r in mine),
                       "unsat": sum(r["solved"] and r["verdict"] == "UNSAT" for r in mine),
                       "par2_total_s": round(sum(r["par2_s"] for r in mine), 3),
                       "par2_mean_s": round(statistics.fmean(r["par2_s"] for r in mine), 3) if mine else None,
                       "unsat_agrees": sum(r["certificate"].endswith("+agrees") for r in mine),
                       "solved_crosschecked": sum(r["solved_crosschecked"] for r in mine),
                       "par2_crosschecked_total_s": round(sum(r["par2_crosschecked_s"] for r in mine), 3),
                       "unsat_unchecked": sum(r["certificate"].endswith("+unchecked") for r in mine),
                       "timeouts": sum(r["verdict"] == "TIMEOUT" for r in mine),
                       "unknown_or_error": sum(r["verdict"] in ("UNKNOWN", "ERROR") for r in mine)}
    return scores


def noise_floor(rows):
    """Kissat against itself. The resolution is a magnitude, the sum of |PAR-2 difference|
    over the pairs: opposite differences cancel in the signed sum, which is only a diagnostic."""
    runs = {}
    for r in rows:
        runs.setdefault(r["instance"], {})[r["arm"]] = r
    pairs = [(item["kissat"], item["kissat-aa"]) for item in runs.values()
             if {"kissat", "kissat-aa"} <= item.keys()]
    both = [(a["wall_s"], b["wall_s"]) for a, b in pairs if a["solved"] and b["solved"]]
    relative = [abs(x - y) / ((x + y) / 2) for x, y in both if x + y > 0]
    # The stated rule: between millisecond solves a relative difference measures how long
    # a process takes to start, so the resolution leaves out pairs with a run under 1 s.
    slow = [abs(x - y) / ((x + y) / 2) for x, y in both if min(x, y) >= AA_MIN_SOLVE_S]
    deltas = [abs(a["par2_s"] - b["par2_s"]) for a, b in pairs]
    return {"pairs": len(pairs), "both_solved": len(both),
            "solved_status_disagreements": sum(a["solved"] != b["solved"] for a, b in pairs),
            "par2_abs_diff_total_s": round(sum(deltas), 3),
            "par2_abs_diff_median_s": round(statistics.median(deltas), 6) if deltas else None,
            "median_abs_diff_s": round(statistics.median(abs(x - y) for x, y in both), 6) if both else None,
            "rel_diff_min_solve_s": AA_MIN_SOLVE_S, "pairs_at_least_min_solve": len(slow),
            "median_rel_diff": round(statistics.median(slow), 6) if slow else None,
            "max_rel_diff": round(max(slow), 6) if slow else None,
            "median_rel_diff_all_pairs": round(statistics.median(relative), 6) if relative else None,
            "max_rel_diff_all_pairs": round(max(relative), 6) if relative else None,
            "par2_signed_diff_total_s_diagnostic": round(sum(a["par2_s"] - b["par2_s"] for a, b in pairs), 3)}


def summarize(rows, arms, cases, limit):
    done = sorted((r["instance"], r["arm"]) for r in rows)
    require(done and done == sorted((case["id"], arm) for case in cases for arm in arms),
            f"run population: {len(rows)} rows are not one for each of {len(cases)} instances x {len(arms)} arms")
    competition = [r for r in rows if r["kind"] == "competition"]

    def by(field):
        return {value: totals([r for r in competition if r[field] == value], arms)
                for value in sorted({r[field] for r in competition})}

    return {"limit_s": limit, "par2_penalty_s": 2 * limit, "arms": list(arms),
            "competition": totals(competition, arms),
            "ladder": totals([r for r in rows if r["kind"] == "ladder"], arms),
            "strata": by("stratum"), "families": by("family"),
            "aa": noise_floor(competition) if {"kissat", "kissat-aa"} <= set(arms) else None,
            "wrong": [r for r in rows if r["verdict"].startswith("WRONG-")]}


# The columns of the tables of totals.
LABELS = {
    "n": "n", "solved": "solved (verified)", "sat": "SAT", "unsat": "UNSAT", "par2_total_s": "PAR-2 total (s)",
    "par2_mean_s": "PAR-2 mean (s)", "unsat_agrees": "UNSAT confirmed, not verified",
    "solved_crosschecked": "solved (cross-checked)", "par2_crosschecked_total_s": "PAR-2 total, cross-checked (s)",
    "unsat_unchecked": "UNSAT unchecked", "timeouts": "timeouts", "unknown_or_error": "unknown/error"}


def table(header, lines):
    """A markdown table whose first column is a name and whose others are numbers."""
    rule = ["---"] + ["---:"] * (len(header) - 1)
    return [f"| {' | '.join(line)} |" for line in (header, rule, *lines)] + [""]


def totals_table(data):
    def cell(value):
        return f"{value:.2f}" if isinstance(value, float) else str(value)

    return table(["arm", *LABELS.values()],
                 [[arm, *(cell(v[name]) for name in LABELS)] for arm, v in data.items()])


def markdown(summary, rows, meta):
    arms, limit = summary["arms"], summary["limit_s"]
    out = [f"**SUBSET RUN: {meta['subset']}.**", ""] if meta["subset"] else []
    out += ["# SAT Competition baseline (EigenMiniSat #131)", "",
            f"Time limit {limit:g} s per run (PAR-2 penalty {2 * limit:g} s), DRAT checks capped at "
            f"{meta['proof_limit_s']:g} s, {meta['memory_mb']} MiB address space per process. "
            f"Order seed {meta['order_seed']}; manifest seed {meta['manifest_seed']}. "
            f"Arms: {', '.join(arms)}.", "",
            "Verified columns count only a checked model or a refutation drat-trim verified, as in the "
            "competition. Cross-checked columns also credit an UNSAT that another arm's certificate or GBD's "
            "record confirms (a declared departure). An UNSAT nothing confirms (unchecked) counts in neither, "
            "and is charged twice the limit.", "",
            "Reading rule (pre-registered, amendment 1 on #131): any comparison involving MiniSat reads the "
            "cross-checked columns for BOTH arms, because MiniSat writes no proofs and its verified figures "
            "hold only its SAT answers. Comparisons among Kissat, CaDiCaL and EMS read the verified columns.", "",
            f"Positive control before any scored run: {meta['positive_control']}.", "",
            "## Competition sample", "", *totals_table(summary["competition"])]
    for label, noun in (("strata", "stratum"), ("families", "family")):
        out += [f"## Solved / PAR-2 total (s) per {noun}, verified and cross-checked", ""]
        out += table([noun, "n", *(f"{arm} {score}" for arm in arms for score in ("verified", "cross-checked"))],
                     [[name, str(data[arms[0]]["n"]),
                       *(cell for v in data.values() for cell in (
                           f"{v['solved']} / {v['par2_total_s']:.2f}",
                           f"{v['solved_crosschecked']} / {v['par2_crosschecked_total_s']:.2f}"))]
                      for name, data in summary[label].items()])
    ladder = {}
    for r in rows:
        if r["kind"] == "ladder":
            ladder.setdefault(r["instance"], {})[r["arm"]] = (
                f"{r['wall_s']:.2f}" + ("" if r["solved"] else "*") if r["solved_crosschecked"] else r["verdict"])
    if ladder:
        out += ["## Tseitin ladder (odd torus, same metric)", "", *totals_table(summary["ladder"]),
                *table(["rung", *arms], [[name, *(ladder[name][arm] for arm in arms)] for name in sorted(ladder)]),
                "Seconds; * marks an UNSAT confirmed by the construction or another arm, not verified.", ""]
    aa = summary["aa"]
    if aa:
        def share(value):
            return "n/a (no such pair)" if value is None else f"{value:.1%}"

        out += ["## A/A noise floor (Kissat twice, same binary and options; competition instances only)", "",
                f"Resolution: sum of |delta PAR-2| over the {aa['pairs']} competition pairs = "
                f"{aa['par2_abs_diff_total_s']:.6f} s (median |delta PAR-2| {aa['par2_abs_diff_median_s']} s); "
                f"relative wall difference over the {aa['pairs_at_least_min_solve']} pairs whose two runs both "
                f"solved in at least {aa['rel_diff_min_solve_s']:g} s (the stated rule: faster solves measure "
                f"process-launch jitter): median {share(aa['median_rel_diff'])}, max {share(aa['max_rel_diff'])}. "
                f"Two arms are not resolved by this run when their PAR-2 totals differ by |D| < "
                f"{aa['par2_abs_diff_total_s']:.6f} s, or their wall times by less than that max.", "",
                f"All {aa['both_solved']} pairs both runs solved, millisecond solves included (launch jitter, not "
                f"a resolution): median {share(aa['median_rel_diff_all_pairs'])}, max "
                f"{share(aa['max_rel_diff_all_pairs'])}; median |dt| {aa['median_abs_diff_s']} s. "
                f"Solved-status disagreements: {aa['solved_status_disagreements']}.", "",
                f"Diagnostic only, not a resolution: the signed sum of (kissat - kissat-aa) PAR-2 = "
                f"{aa['par2_signed_diff_total_s_diagnostic']:.6f} s; opposite deltas cancel in it.", ""]
    if summary.get("smoke_failures") is not None:
        out += ["## Smoke", "",
                *([f"- FAILED: {line}" for line in summary["smoke_failures"]]
                  or ["Every arm solved every smoke instance with a completed certificate."]), ""]
    if summary["wrong"]:
        out += ["## WRONG ANSWERS (the run fails)", "",
                *(f"- {r['instance']} {r['arm']}: {r['verdict']} {r['certificate']} {r['note']}"
                  for r in summary["wrong"]), ""]
    return "\n".join(out)


def version(path):
    """The first line the tool prints for --version, or "unknown: <why>"; never empty."""
    try:
        result = subprocess.run([str(path), "--version"], capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as error:
        return f"unknown: --version failed: {error}"
    lines = result.stdout.decode(errors="replace").strip().splitlines()
    return lines[0] if lines else f"unknown: --version printed nothing (exit {result.returncode})"


def worst_case(instances, arms, limit, proof_limit):
    """Seconds until everything is measured if every run and every proof check takes its whole limit."""
    return instances * (len(arms) * limit + sum(arm in PROOF_ARMS for arm in arms) * proof_limit + OVERHEAD)


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", required=True, type=Path, help="new directory for the results")
    parser.add_argument("--arms", nargs="+", choices=ARMS, default=list(ARMS), help="default: all")
    parser.add_argument("--ladder", nargs="*", choices=LADDER, default=list(LADDER),
                        help="odd torus rungs, default: all")
    parser.add_argument("--limit", type=float, default=60, help="seconds per solver run; PAR-2 charges twice this")
    parser.add_argument("--proof-limit", type=float, help="seconds per drat-trim check, default: --limit")
    parser.add_argument("--memory-mb", type=int, default=12288,
                        help="address-space cap of each solver and checker")
    parser.add_argument("--budget-seconds", type=float, default=19800, help="wall time for the whole harness")
    parser.add_argument("--order-seed", type=int, help="seed of the run order, default: the sample's")
    parser.add_argument("--cache", type=Path, help="directory that keeps the downloaded .cnf.xz files")
    parser.add_argument("--smoke", action="store_true",
                        help="only two easy instances and the 3x3 rung, which every arm must solve; "
                             "not the baseline")
    for tool in ("kissat", "cadical", "minisat", "eigenscript", "drat-trim"):
        parser.add_argument("--" + tool, type=Path)
    args = parser.parse_args(argv)
    args.output = args.output.resolve()  # the tools run in the repository, not here
    args.arms = [arm for arm in ARMS if arm in args.arms]
    args.ladder = [rung for rung in LADDER if rung in (["3x3"] if args.smoke else args.ladder)]
    if args.proof_limit is None:
        args.proof_limit = args.limit
    require(all(value > 0 for value in (args.limit, args.proof_limit, args.memory_mb, args.budget_seconds)),
            "limits must be positive")
    needed = {ARMS[arm] for arm in args.arms}
    if set(args.arms) & set(PROOF_ARMS):
        needed.add("drat-trim")
    if args.ladder:
        needed.add("eigenscript")
    args.tools = {}
    for tool in sorted(needed):
        path = getattr(args, tool.replace("-", "_"))
        require(path is not None, f"--{tool} is required")
        args.tools[tool] = common.executable(path)
    return args


def load_sample():
    """The frozen frame and the committed sample, which must be exactly the seeded draw from it."""
    frame = select.load_frame(FRAME)
    manifest = json.loads(MANIFEST.read_text())
    require(manifest == select.derive_manifest(frame),
            f"{MANIFEST} is not the draw re-derived from the frozen frame {FRAME}")
    return frame, manifest


def smoke_instances(frame):
    """The SMOKE instances, as the frozen frame records them."""
    picks = [{"hash": digest, "stratum": stratum, "family": family, "gbd_result": result, "bytes": size}
             for stratum, item in frame["strata"].items()
             for family, pool in item["pool"].items() for digest, result, size in pool if digest in SMOKE]
    require(sorted(pick["gbd_result"] for pick in picks) == ["sat", "unsat"],
            "the smoke needs one SAT and one UNSAT instance of the frozen frame")
    return picks


def unproven(rows):
    """The runs without a completed certificate: a verified model, a verified refutation, or
    for MiniSat, which writes no proof, an UNSAT that is confirmed."""
    failures = []
    for r in rows:
        want = ("model-verified" if r["expected"] == "sat" else
                "drat-verified" if r["arm"] in PROOF_ARMS else "no-proof+agrees")
        if r["certificate"] != want:
            failures.append(f"{r['instance']} {r['arm']}: {r['verdict']} {r['certificate'] or '-'} (needs {want})")
    return failures


def positive_control(arms, ctx, output):
    """Before anything is scored, every arm must prove the 3x3 odd torus unsatisfiable. A
    broken solver, checker or command line stops the run here instead of reading as a score."""
    ctx = replace(ctx, work=ctx.work / "control", limit=CONTROL_LIMIT, proof_limit=CONTROL_LIMIT)
    ctx.work.mkdir()
    case = {"id": "tseitin-3x3-odd", "kind": "control", "stratum": "control", "family": "tseitin-torus-odd",
            "expected": "unsat", **prepare(CONTROL, ctx.work / "input.cnf")}
    failures = unproven(measure([(case, arms)], ctx, output / "control.csv"))
    require(not failures,
            f"positive control failed before any scored run (see control.csv): {'; '.join(failures)}")
    return f"every arm solved {case['id']} with a completed certificate within {CONTROL_LIMIT} s (control.csv)"


def describe(args, manifest):
    """What run.json says about a run before it starts."""
    cpu = re.search(r"^model name\s*: (.*)$", Path("/proc/cpuinfo").read_text(), re.M)
    return {"status": "incomplete", "manifest_sha256": common.sha256(MANIFEST),
            "frame_sha256": common.sha256(FRAME), "manifest_seed": manifest["seed"],
            "order_seed": manifest["seed"] if args.order_seed is None else args.order_seed,
            "arms": args.arms, "ladder": args.ladder, "limit_s": args.limit, "proof_limit_s": args.proof_limit,
            "memory_mb": args.memory_mb, "budget_s": args.budget_seconds,
            "subset": f"smoke: {', '.join(SMOKE)} and the 3x3 rung, which every arm must solve; not the baseline"
                      if args.smoke else None,
            "tools": {name: {"path": str(path), "sha256": common.sha256(path),
                             "version": version(path) if name in ("kissat", "cadical", "eigenscript")
                             else "unknown: no version flag; the SHA-256 identifies it"}
                      for name, path in args.tools.items()},
            "minisat_package": common.native_package(args.tools["minisat"]) if "minisat" in args.tools else None,
            "host": {"platform": platform.platform(), "python": platform.python_version(), "cpus": os.cpu_count(),
                     "cpu": cpu[1] if cpu else "", "loadavg_at_start": os.getloadavg()}}


def run_baseline(args, frame, manifest, deadline):
    started, output = time.monotonic(), args.output
    meta = describe(args, manifest)

    def save(**news):
        meta.update(news)
        common.write_json(output / "run.json", meta)

    save()
    instances = smoke_instances(frame) if args.smoke else manifest["instances"]
    print(f"Competition baseline: {len(instances)} GBD instances, ladder {' '.join(args.ladder) or 'none'}, "
          f"arms {','.join(args.arms)}, limit {args.limit:g}s, DRAT cap {args.proof_limit:g}s", flush=True)
    ctx = Context(output / "work", args.tools, args.limit, args.proof_limit, args.memory_mb, deadline,
                  dict(os.environ, LC_ALL="C"))
    ctx.work.mkdir()
    if "ems" in args.arms:
        preflight(ctx)
    save(positive_control=positive_control(args.arms, ctx, output))
    print(f"POSITIVE CONTROL: {meta['positive_control']}", flush=True)

    if args.cache:
        args.cache.mkdir(parents=True, exist_ok=True)
    cases = []
    for instance in instances:
        print(f"PREPARE {instance['hash']} ({instance['stratum']}/{instance['family']})", flush=True)
        cases.append(prepare_gbd(instance, ctx.work / "instances" / instance["hash"], args.cache))
    for rung in args.ladder:
        print(f"PREPARE tseitin-{rung}-odd", flush=True)
        cases.append(prepare_rung(rung, ctx.work / "ladder" / rung, ctx))

    checks = sum(arm in PROOF_ARMS for arm in args.arms)
    worst = worst_case(len(cases), args.arms, args.limit, args.proof_limit)
    left = deadline - time.monotonic()
    save(arithmetic={"instances": len(cases), "runs_per_instance": len(args.arms),
                     "drat_checks_per_instance": checks, "overhead_per_instance_s": OVERHEAD, "worst_case_s": worst,
                     "remaining_after_preparation_s": round(left, 1),
                     "positive_control_worst_case_s": worst_case(1, args.arms, CONTROL_LIMIT, CONTROL_LIMIT)})
    print(f"ARITHMETIC {len(cases)} x ({len(args.arms)} x {args.limit:g} + {checks} x {args.proof_limit:g} "
          f"+ {OVERHEAD}) = {worst:.0f}s worst case; {left:.0f}s of budget remain", flush=True)
    require(worst <= left, "the worst case does not fit the remaining budget; shrink the sample or the limits")

    plan = schedule(cases, args.arms, meta["order_seed"])
    (output / "order.tsv").write_text("".join(f"{case['id']}\t{','.join(arms)}\n" for case, arms in plan))
    rows = measure(plan, ctx, output / "results.csv")
    summary = summarize(rows, args.arms, cases, args.limit)
    if args.smoke:
        summary["smoke_failures"] = unproven(rows)
    common.write_json(output / "summary.json", summary)
    (output / "summary.md").write_text(markdown(summary, rows, meta))
    problem = ("wrong answers" if summary["wrong"] else
               "smoke runs without a completed certificate" if summary.get("smoke_failures") else None)
    save(status=f"failed: {problem}" if problem else "complete", elapsed_s=round(time.monotonic() - started, 1))
    require(not problem, f"{problem}: see {output}/summary.md")
    print(f"SUMMARY COMPLETE instances={len(cases)} arms={len(args.arms)} runs={len(rows)} wrong=0 "
          f"artifacts={output}")


def main(argv=None):
    started = time.monotonic()
    output = None
    try:
        args = arguments(argv)
        frame, manifest = load_sample()
        args.output.mkdir(parents=True)
        output = args.output
        run_baseline(args, frame, manifest, started + args.budget_seconds)
        return 0
    except (Failure, OSError, ValueError, KeyError) as error:
        if output is not None:
            common.write_json(output / "failure.json", {"status": "failed", "error": str(error)})
        print(f"FAIL {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
