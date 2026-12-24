#!/usr/bin/env python3
"""The competition harness with stand-ins for every tool: no solver runs, nothing is
downloaded. A stand-in speaks the output contract of the real tool, and its mode says what
it does wrong; the test then names the check that must notice."""
import contextlib
import csv
import hashlib
import io
import json
import lzma
import os
import re
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import common
import competition_run as runner
import competition_select as select
from test_workflows import loaded_by

ARMS = tuple(runner.ARMS)
SAT = b"p cnf 2 1\n1 2 0\n"
UNSAT = b"p cnf 1 2\n1 0\n-1 0\n"
# Inputs and the hash that GBD's own gbdc 0.4.3 computes for them.
GBDC = [
    (b"c comment\np cnf 3 2\n1 -2 0\n3 0\n", "e8f7bd612409cfb57be740d3ecddfb6f"),
    (b"p cnf 3 2\r\n1 -2 0\r\n3 0\r\n", "e8f7bd612409cfb57be740d3ecddfb6f"),
    (b"p cnf 3 2\n1\n -2 0 3\n0\n", "e8f7bd612409cfb57be740d3ecddfb6f"),
    (b"p cnf 3 2\n1 -2 0 c trailing comment\n3 0\n", "e8f7bd612409cfb57be740d3ecddfb6f"),
    (b"p cnf 3 2\n+1 -2 0\n3 0\n", "e8f7bd612409cfb57be740d3ecddfb6f"),
    (b"p cnf 3 2\n\n\n  1   -2\t0\n   c indented\n3 0\n\n", "e8f7bd612409cfb57be740d3ecddfb6f"),
    (b"p cnf 4 2\n1 -2 0\n3 4\n", "57ebda82d67bef329351598959cd7314"),
    (b"p cnf 3 3\n0\n1 -2 0\n3 0\n", "ccfc0f1e3e69a5d01fbf42b88fb9dbb9"),
    (b"p cnf 3 2\n01 -2 0\n3 0\n", "a6647e3408bd077d58be8d47b1216cea"),
    (SAT, "4a2a81c6e15de07704f091753d10ba32"),
    (UNSAT, "673c3d2399f86574afca269499120ad5"),
]

# Stands in for the tool ROLE; the lines that set ROLE, MODE and ROOT go in front. It is
# started hundreds of times, so it imports only what starts fast.
STUB = r'''
import os, resource, sys, time

def finish(code, *lines):
    if lines:
        print(*lines, sep="\n")
    sys.exit(code)

def read(path):
    with open(path, "rb") as stream:
        return stream.read()

def write(path, data):
    with open(path, "wb") as stream:
        stream.write(data)

args = sys.argv[1:]
if args == ["--version"]:
    finish(0, ROLE + " 1.2.3", "more")
if os.environ.get("LC_ALL") == "of the caller":
    finish(3, "c the caller's locale reached " + ROLE)
if ROLE == "eigenscript" and args[0].endswith("dump_cnf.eigs"):
    size = ("4", "4") if MODE == "generator-size" else tuple(args[2:4])
    sys.stdout.buffer.write(read(ROOT + "/tests/fixtures/tseitin_torus_%sx%s_odd.cnf" % size))
    finish(1 if MODE == "generator-exit" else 0)
if ROLE == "eigenscript" and "--proof" not in args:  # the preflight
    output = read(args[-1].replace(".cnf", ".stdout")).replace(b"*", b"0.25")
    if MODE.startswith("drift") and MODE[6:] in args[-1]:
        output = output.replace(b" conflicts=", b" conflicts=1")
    sys.stdout.buffer.write(output)
    finish(0 if MODE == "preflight-exit" else 20)
cnf = args[-1] if ROLE == "eigenscript" else args[0]
formula = read(cnf)
header = formula.split(b"\n", 1)[0]
if any(line.lstrip()[:1] == b"c" for line in formula.split(b"\n")):
    finish(3, "c a comment reached " + ROLE)
small = header in (b"p cnf 2 1", b"p cnf 1 2")
if MODE == "slow":
    time.sleep(120)
if MODE == "rewrites":  # turns the formula into one that its answer below fits
    os.chmod(cnf, 0o644)
    write(cnf, b"p cnf 1 2\n1 0\n-1 0\n" if ROLE == "drat-trim" else b"p cnf 2 1\n1 2 0\n")

if ROLE == "drat-trim":
    # The real one reads its first two arguments, whatever they are, and then the format.
    refutation = {"-I": b"0\n", "-i": b"a\0"}.get(args[2])
    verified = read(args[1]) == refutation and header in (b"p cnf 1 2", b"p cnf 18 72")
    if MODE == "times-out" or (MODE == "times-out-small" and small):
        finish(0, "s TIMEOUT")
    if MODE == "trivial":
        finish(1, "\rc trivial UNSAT", "s VERIFIED")
    if verified or MODE in ("verifies-all", "rewrites"):
        if not (MODE == "rejects-cadical" and "cadical" in args[1]):
            finish(0, "\rs VERIFIED")
    finish(1, "", "s NOT VERIFIED")

ems, minisat = ROLE == "eigenscript", ROLE == "minisat"
report = ["conflicts             : 0              (0 /sec)", "CPU time              : 0.001 s"]
proof = args[args.index("--proof") + 1] if ems else args[1]  # MiniSat's result file
if MODE == "silent":
    finish(0)
if MODE == "crash" or (MODE == "crash-small" and small):
    sys.stderr.write("out of %d bytes\n" % resource.getrlimit(resource.RLIMIT_AS)[0])
    finish(1)
if MODE == "gives-up":
    if minisat:
        finish(0, *report, "INDETERMINATE")
    finish(0, "c UNKNOWN" if ROLE == "cadical" else "s UNKNOWN")
if MODE == "forks":
    os.spawnlp(os.P_NOWAIT, "sleep", "sleep", "120")
sat = (header == b"p cnf 2 1") != MODE.startswith("lies") or MODE == "rewrites"
model = ["-1", "-2 0"] if MODE == "bad-model" else ["1", "-2 0"]
code = {"exit-0": 0, "exit-1": 1, "lies-exit-1": 1, "other-exit": 20 if sat else 10}.get(MODE, 10 if sat else 20)
answer = "SATISFIABLE" if sat else "UNSATISFIABLE"
if minisat:
    if MODE != "exit-1":  # the answer is only in the output
        write(proof, ("SAT\n" + " ".join(model) + "\n" if sat else "UNSAT\n").encode())
    if MODE not in ("exit-0", "no-status-line"):  # the answer is only in the result file
        report.append(answer)
    finish(code, *report)
if MODE != "no-proof":
    write(proof, b"" if sat or MODE == "empty-proof" else b"0\n" if ems else b"a\0")
if ems:
    print("c vars=2 clauses=1 read_seconds=0.0")
    print("c cdcl: decisions=0 conflicts=0 seconds=0.0")
    print("c no proof: the formula was not refuted" if sat else "c proof written, 2 bytes")
if MODE != "no-status-line":
    print("s " + answer)
if MODE == "answers-twice":
    print("s " + answer)
if MODE == "two-answers":
    print("s UNKNOWN")
finish(code, *("v " + line for line in model if sat and (not ems or "--model" in args)))
'''


class Harness(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="eigenminisat-competition-")
        self.addCleanup(directory.cleanup)
        self.dir = Path(directory.name)
        self.formulas = {"sat": SAT, "unsat": UNSAT}
        self.break_only()

    def stub(self, role, mode):
        path = self.dir / f"{role}-{mode}"
        path.write_text(f"#!{sys.executable} -S\nROLE, MODE, ROOT = {(role, mode, str(common.ROOT))}\n{STUB}")
        path.chmod(0o700)
        return path

    def break_only(self, **modes):
        """Stand-ins for all tools: the named ones (drat_trim for drat-trim) in a mode, the others clean."""
        self.tools = {tool: self.stub(tool, modes.get(tool.replace("-", "_"), "clean"))
                      for tool in ("kissat", "cadical", "minisat", "eigenscript", "drat-trim")}

    def tool_options(self):
        return [text for tool, path in self.tools.items() for text in (f"--{tool}", str(path))]

    def context(self, limit=10, proof_limit=10, budget=600):
        return runner.Context(Path(tempfile.mkdtemp(dir=self.dir)), self.tools, limit, proof_limit, 4096,
                              time.monotonic() + budget, dict(os.environ))

    def run_case(self, name, expected=None, arms=ARMS, **limits):
        """The rows of one instance, by arm. `expected` is the recorded result."""
        ctx = self.context(**limits)
        source = ctx.work / "source.cnf"
        source.write_bytes(self.formulas[name])
        case = {"id": name, "kind": "competition", "stratum": "s", "family": "f", "expected": expected or name,
                **runner.prepare(source, ctx.work / "input.cnf")}
        with contextlib.redirect_stdout(io.StringIO()):
            rows = {r["arm"]: r for r in runner.measure([(case, arms)], ctx, ctx.work / "results.csv")}
        self.assertEqual(sorted(rows), sorted(arms))
        self.assertEqual([*ctx.work.glob("runs/*/proof"), *ctx.work.glob("runs/*/result")], [])
        return rows

    def main(self, *options, ladder=(), rows=(("sat", SAT, "sat"), ("unsat", UNSAT, "unsat"))):
        """Run the whole harness on a sample of (stratum, formula, recorded result)."""
        frame, manifest, cache = self.dir / "frame.json", self.dir / "manifest.json", self.dir / "cache"
        cache.mkdir(exist_ok=True)
        for _, data, _ in rows:
            (cache / f"{digest(data)}.cnf.xz").write_bytes(lzma.compress(data))
        frame.write_text(json.dumps(frame_for(rows)))
        manifest.write_text(json.dumps(select.derive_manifest(frame_for(rows))))
        output = Path(tempfile.mkdtemp(dir=self.dir)) / "output"
        with (patch.object(runner, "FRAME", frame), patch.object(runner, "MANIFEST", manifest),
              contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as error):
            status = runner.main(["--output", str(output), "--cache", str(cache), "--limit", "10",
                                  "--ladder", *ladder, *options, *self.tool_options()])
        self.assertEqual(status, 1 if error.getvalue() else 0)
        return status, output


def digest(data):
    return runner.gbd_hash(io.BytesIO(data))


def frame_for(rows):
    """A frozen frame that holds one family in each stratum."""
    strata = {}
    for stratum, data, result in rows:
        item = strata.setdefault(stratum, {"excluded": {}, "families": {}, "pool": {}})
        item["pool"].setdefault("f", []).append([digest(data), result, len(data)])
        item["families"]["f"] = {"eligible": len(item["pool"]["f"]), "excluded": 0}
    return {"schema": 1, "issue": "synthetic", "seed": 131, "per_stratum": 1, "max_bytes": 1 << 30,
            "first_main_year": 2017, "random_3sat": {}, "rules": [], "not_parity": {}, "structure": {}, "gbd": {},
            "design_history": [], "population": {"gbd_rows_with_a_track": len(rows), "outside_population": 0},
            "strata": strata}


def read_csv(path):
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def read_json(path):
    return json.loads(path.read_text())


class Answers(Harness):
    """How the runs on one instance are judged."""

    def test_only_proven_answers_are_solved(self):
        # The checker's stand-in verifies only if the formula and the proof come first and
        # the format of the proof after them, and if the proof is in that format.
        sat, unsat = self.run_case("sat"), self.run_case("unsat")
        self.assertEqual({arm: r["certificate"] for arm, r in sat.items()}, dict.fromkeys(ARMS, "model-verified"))
        self.assertEqual({arm: r["certificate"] for arm, r in unsat.items()},
                         {**dict.fromkeys(ARMS, "drat-verified"), "minisat": "no-proof+agrees"})
        self.assertEqual({arm: r["note"] for arm, r in unsat.items()},
                         {**dict.fromkeys(ARMS, "proof 2 bytes"), "minisat": ""})
        for r in [*sat.values(), *unsat.values()]:
            verified = r["certificate"] != "no-proof+agrees"
            self.assertEqual((r["solved"], r["solved_crosschecked"]), (int(verified), 1))
            self.assertEqual((r["par2_s"], r["par2_crosschecked_s"]),
                             (r["wall_s"] if verified else 20, r["wall_s"]))

    def test_an_invalid_model_is_a_wrong_answer(self):
        for role in ("kissat", "cadical", "minisat", "eigenscript"):
            with self.subTest(role):
                self.break_only(**{role: "bad-model"})
                row, = self.run_case("sat", arms=("ems" if role == "eigenscript" else role,)).values()
                self.assertEqual((row["verdict"], row["certificate"], row["solved"], row["solved_crosschecked"],
                                  row["par2_s"]), ("WRONG-SAT", "model-invalid", 0, 0, 20))

    def test_an_unsat_that_a_model_or_the_recorded_result_contradicts_is_wrong(self):
        self.break_only(minisat="lies")
        for expected, arms in (("unknown", ARMS), ("sat", ("minisat",))):
            with self.subTest(expected):
                row = self.run_case("sat", expected=expected, arms=arms)["minisat"]
                self.assertEqual((row["verdict"], row["solved_crosschecked"]), ("WRONG-UNSAT", 0))

    def test_an_unsat_that_nothing_can_check_is_never_solved(self):
        self.break_only(kissat="gives-up", cadical="gives-up", eigenscript="gives-up", minisat="lies")
        row = self.run_case("sat", expected="unknown")["minisat"]
        self.assertEqual((row["verdict"], row["certificate"]), ("UNSAT", "no-proof+unchecked"))
        self.assertEqual((row["solved"], row["solved_crosschecked"], row["par2_s"], row["par2_crosschecked_s"]),
                         (0, 0, 20, 20))

    def test_a_refutation_that_the_checker_cannot_finish_is_never_solved(self):
        self.break_only(kissat="lies", drat_trim="slow")
        row = self.run_case("sat", expected="unknown", arms=("kissat",), proof_limit=0.1)["kissat"]
        self.assertEqual((row["verdict"], row["certificate"]), ("UNSAT", "drat-timeout+unchecked"))
        self.assertEqual((row["solved"], row["solved_crosschecked"], row["par2_s"]), (0, 0, 20))

    def test_a_rejected_refutation_is_wrong_even_when_the_answer_is_right(self):
        self.break_only(drat_trim="rejects-cadical")
        rows = self.run_case("unsat", expected="unknown")
        self.assertEqual((rows["cadical"]["verdict"], rows["cadical"]["certificate"]),
                         ("WRONG-UNSAT", "drat-rejected"))
        self.assertEqual(rows["kissat"]["certificate"], "drat-verified")

    def test_a_checker_without_a_verdict_verifies_nothing(self):
        # exit 0 without "s VERIFIED"; "s VERIFIED" with exit 1; the time limit
        for mode, certificate in (("times-out", "drat-error+agrees"), ("trivial", "drat-error+agrees"),
                                  ("slow", "drat-timeout+agrees")):
            with self.subTest(mode):
                self.break_only(drat_trim=mode)
                row = self.run_case("unsat", arms=("ems",), proof_limit=0.1 if mode == "slow" else 10)["ems"]
                self.assertEqual((row["certificate"], row["solved"], row["solved_crosschecked"]),
                                 (certificate, 0, 1))

    def test_an_unsat_without_its_proof_stops_the_run(self):
        for role, arm in (("kissat", "kissat"), ("cadical", "cadical"), ("eigenscript", "ems")):
            for mode in ("no-proof", "empty-proof"):
                with self.subTest(role=role, mode=mode):
                    self.break_only(**{role: mode})
                    message = f"{arm}: UNSAT on unsat without the requested proof"
                    with self.assertRaisesRegex(common.Failure, message):
                        self.run_case("unsat", arms=(arm,))

    def test_two_contradicting_certificates_stop_the_run(self):
        self.break_only(kissat="lies", drat_trim="verifies-all")
        with self.assertRaisesRegex(common.Failure, "both a verified model and a verified refutation"):
            self.run_case("sat", expected="unknown")

    def test_a_certificate_against_the_recorded_result_stops_the_run(self):
        with self.assertRaisesRegex(common.Failure, "certified SAT contradicts the recorded result unsat"):
            self.run_case("sat", expected="unsat")

    def test_an_answer_and_its_exit_status_need_each_other(self):
        for role, mode, message in (
                ("kissat", "exit-1", "kissat: an answer with exit 1"),
                ("kissat", "other-exit", "kissat: exit 20 needs exactly the line s UNSATISFIABLE"),
                ("kissat", "no-status-line", "kissat: exit 10 needs exactly the line s SATISFIABLE"),
                ("kissat", "answers-twice", "kissat: exit 10 needs exactly the line s SATISFIABLE"),
                ("kissat", "two-answers", "kissat: exit 10 needs exactly the line s SATISFIABLE"),
                ("cadical", "exit-0", "cadical: an answer with exit 0"),
                ("eigenscript", "exit-0", "ems: an answer with exit 0"),  # what version 0.1 did
                ("eigenscript", "lies-exit-1", "ems: an answer with exit 1"),
                ("eigenscript", "other-exit", "ems: exit 20 needs exactly the line s UNSATISFIABLE"),
                ("eigenscript", "no-status-line", "ems: exit 10 needs exactly the line s SATISFIABLE"),
                ("minisat", "exit-0", "minisat: an answer with exit 0"),  # only in its result file
                ("minisat", "exit-1", "minisat: an answer with exit 1"),  # only in its output
                ("minisat", "no-status-line", "exactly one verdict"),
                ("minisat", "other-exit", "native stdout/result/exit disagree"),
                ("kissat", "silent", "kissat: exit 0 without an answer"),
                ("eigenscript", "silent", "ems: exit 0 without an answer")):
            with self.subTest(role=role, mode=mode):
                self.break_only(**{role: mode})
                with self.assertRaisesRegex(common.Failure, message):
                    self.run_case("sat", arms=("ems" if role == "eigenscript" else role,))

    def test_no_answer_is_not_solved(self):
        # Giving up is no error. A crash is; its row has the solver's complaint, here the memory cap.
        for mode, verdict, note in (("gives-up", "UNKNOWN", "rc=0"),
                                    ("crash", "ERROR", f"rc=1 out of {4096 << 20} bytes")):
            with self.subTest(mode):
                self.break_only(kissat=mode, cadical=mode, minisat=mode, eigenscript=mode)
                for r in self.run_case("sat").values():
                    self.assertEqual((r["verdict"], r["certificate"], r["note"]), (verdict, "", note))
                    self.assertEqual((r["solved"], r["solved_crosschecked"], r["par2_s"]), (0, 0, 20))

    def test_a_timeout_is_charged_twice_the_limit(self):
        self.break_only(kissat="slow")
        row = self.run_case("sat", arms=("kissat",), limit=0.1)["kissat"]
        self.assertEqual((row["verdict"], row["timed_out"], row["solved"]), ("TIMEOUT", 1, 0))
        self.assertEqual((row["par2_s"], row["par2_crosschecked_s"]), (0.2, 0.2))

    def test_a_formula_changed_by_a_solver_stops_the_run(self):
        self.break_only(kissat="rewrites")  # it has to make the file writable first
        with self.assertRaisesRegex(common.Failure, "the formula changed during run 0001-kissat"):
            self.run_case("unsat", expected="unknown", arms=("kissat",))

    def test_a_formula_changed_by_the_checker_stops_the_run(self):
        # Kissat calls a satisfiable formula UNSAT, and the checker makes that true. No other
        # arm runs, so no certificate could contradict it.
        self.break_only(kissat="lies", drat_trim="rewrites")
        with self.assertRaisesRegex(common.Failure, "the formula changed during the check of run 0001-kissat"):
            self.run_case("sat", expected="unknown", arms=("kissat",))

    def test_an_empty_clause_needs_no_proof(self):
        self.formulas["unsat"] = b"p cnf 2 2\n1 2 0\n0\n"
        self.break_only(kissat="empty-proof", drat_trim="slow")
        rows = self.run_case("unsat", proof_limit=0.1)
        self.assertEqual({(r["certificate"], r["solved"]) for r in rows.values()}, {("empty-clause", 1)})

    def test_processes_left_behind_are_killed_and_noted(self):
        self.break_only(kissat="forks")
        row = self.run_case("sat", arms=("kissat",))["kissat"]
        self.assertEqual((row["certificate"], row["note"]), ("model-verified", "killed 1 process(es) left behind"))
        record = read_json(next(self.dir.glob("*/runs/*-kissat/process.json")))
        self.assertEqual(common.session_members(record["leftover"]["session_id"]), [])

    def test_a_run_is_never_shortened_to_fit_the_budget(self):
        for arm, needed in (("kissat", 20), ("minisat", 10)):  # with and without a proof check
            with self.subTest(arm):
                self.run_case("sat", arms=(arm,), budget=needed + 5)
                with self.assertRaisesRegex(common.Failure, f"budget exhausted before run 0001-{arm}"):
                    self.run_case("sat", arms=(arm,), budget=needed - 1)


class Preparation(Harness):
    def test_gbd_hash_is_gbdcs(self):
        for data, expected in GBDC:
            with self.subTest(data):
                self.assertEqual(digest(data), expected)

    def prepare_gbd(self, packed, name=UNSAT):
        """Prepare the instance with the hash of `name` from a cached file."""
        cache = Path(tempfile.mkdtemp(dir=self.dir))
        (cache / f"{digest(name)}.cnf.xz").write_bytes(packed)
        instance = {"hash": digest(name), "stratum": "s", "family": "f", "gbd_result": "unsat"}
        return runner.prepare_gbd(instance, cache / "instance", cache)

    def test_every_arm_and_the_checker_read_one_file_without_comments(self):
        case = self.prepare_gbd(lzma.compress(b"c first\np cnf 1 2\n  c 1 0\n1 0\n-1 0\nc last"))
        self.assertEqual(case["cnf"].read_bytes(), UNSAT)
        self.assertEqual(case["cnf"].stat().st_mode & 0o777, 0o444)
        self.formulas["unsat"] = b"c first\n" + UNSAT + b"c last\n"
        self.assertEqual({r["solved_crosschecked"] for r in self.run_case("unsat").values()}, {1})

    def test_a_download_must_be_the_instance(self):
        for packed, message in ((lzma.compress(UNSAT + b"1 0\n"), "the downloaded instance hashes to"),
                                (lzma.compress(UNSAT)[:-9], "is not a complete .xz file"),
                                (UNSAT, "is not a complete .xz file"),
                                (lzma.compress(b"<html>"), "is not hashable DIMACS")):
            with self.subTest(message), self.assertRaisesRegex(common.Failure, f"{digest(UNSAT)}: .*{message}"):
                self.prepare_gbd(packed)

    def test_a_download_that_fails_is_tried_again_and_never_kept(self):
        target = self.dir / "instance.cnf.xz"
        for failures in (2, 3):
            requests = []

            def fetch(url, path, timeout):
                requests.append(url)
                path.write_bytes(b"part")
                if len(requests) <= failures:
                    raise OSError("4 of 9 bytes arrived")

            with (self.subTest(failures=failures), patch.object(common, "fetch", fetch),
                  patch.object(runner.time, "sleep", lambda seconds: None)):
                if failures < 3:
                    runner.download("0" * 32, target)
                    target.unlink()
                else:
                    with self.assertRaisesRegex(common.Failure, "download failed 3 times: .*4 of 9 bytes arrived"):
                        runner.download("0" * 32, target)
                self.assertEqual(requests, ["https://benchmark-database.de/file/" + "0" * 32] * 3)
                self.assertFalse(target.exists())

    def test_nothing_but_comments_may_go(self):
        def lossy(source, cnf):
            kept = [line for line in source.read_bytes().splitlines(keepends=True) if line[:1] != b"c"]
            cnf.write_bytes(b"".join(kept[:-1]) + instead)

        for site, prepare in (("source.cnf", lambda ctx: self.prepare_gbd(lzma.compress(UNSAT))),
                              ("generator/stdout", lambda ctx: runner.prepare_rung("3x3", ctx.work, ctx)),
                              ("3x3_odd.cnf", lambda ctx: runner.positive_control(ARMS, ctx, ctx.work))):
            # without the last clause, and with another one in its place
            for instead, message in ((b"", "clauses, the file has"),
                                     (b"1 0\n", "more than its comments was removed")):
                with self.subTest(site=site, message=message), patch.object(runner, "strip_comments", lossy):
                    with self.assertRaisesRegex(common.Failure, f"{site}: .*{message}"):
                        prepare(self.context())

    def test_a_generator_that_fails_or_prints_another_rung(self):
        for mode, message in (("generator-exit", "the generator exited 1"),
                              ("generator-size", "the generator printed 32 variables and 128 clauses")):
            with self.subTest(mode):
                self.break_only(eigenscript=mode)
                _, output = self.main("--arms", "minisat", ladder=["3x3"])
                self.assertEqual(read_json(output / "failure.json")["error"], f"tseitin-3x3-odd: {message}")


def aa_rows(*pairs):
    """The A/A rows of some instances: Kissat's PAR-2, the second Kissat's, and who solved it."""
    return [{"instance": f"i{index}", "arm": arm, "wall_s": seconds, "par2_s": seconds, "solved": solved}
            for index, (a, b, solved_a, solved_b) in enumerate(pairs)
            for arm, seconds, solved in (("kissat", a, solved_a), ("kissat-aa", b, solved_b))]


class Scores(Harness):
    def test_counts_and_par2(self):
        runs = {  # (instance, verdict, certificate, wall) with a limit of 10 s: every kind of certificate
            "kissat": [("a", "TIMEOUT", "", 10.5), ("b", "UNSAT", "drat-verified", 1.0),
                       ("c", "UNKNOWN", "", 0.1)],
            "kissat-aa": [("a", "SAT", "model-verified", 2.0), ("b", "UNSAT", "drat-timeout+agrees", 1.5),
                          ("c", "UNKNOWN", "", 0.1)],
            "cadical": [("a", "WRONG-SAT", "model-invalid", 0.5), ("b", "UNSAT", "drat-verified", 0.7),
                        ("c", "UNKNOWN", "", 0.1)],
            "minisat": [("a", "SAT", "model-verified", 0.3), ("b", "UNSAT", "no-proof+agrees", 0.4),
                        ("c", "UNSAT", "no-proof+unchecked", 0.2)],
            "ems": [("a", "ERROR", "", 0.2), ("b", "UNSAT", "drat-verified", 3.0), ("c", "TIMEOUT", "", 10.4)],
        }
        rows = []
        for arm in runs:
            for instance, verdict, certificate, wall in runs[arm]:
                solved = certificate in runner.CERTIFIED
                crosschecked = solved or certificate.endswith("+agrees")
                rows.append({"instance": instance, "kind": "competition", "stratum": "s", "family": "f",
                             "arm": arm, "verdict": verdict, "certificate": certificate, "wall_s": wall,
                             "solved": int(solved), "par2_s": wall if solved else 20,
                             "solved_crosschecked": int(crosschecked),
                             "par2_crosschecked_s": wall if crosschecked else 20})
        summary = runner.summarize(rows, ARMS, [{"id": "a"}, {"id": "b"}, {"id": "c"}], 10)
        columns = ("solved", "sat", "unsat", "par2_total_s", "unsat_agrees", "solved_crosschecked",
                   "par2_crosschecked_total_s", "unsat_unchecked", "timeouts", "unknown_or_error")
        self.assertEqual({arm: tuple(v[name] for name in columns) for arm, v in summary["competition"].items()},
                         {"kissat": (1, 0, 1, 41.0, 0, 1, 41.0, 0, 1, 1),
                          "kissat-aa": (1, 1, 0, 42.0, 1, 2, 23.5, 0, 0, 1),
                          "cadical": (1, 0, 1, 40.7, 0, 1, 40.7, 0, 0, 1),
                          "minisat": (1, 1, 0, 40.3, 1, 2, 20.7, 1, 0, 0),
                          "ems": (1, 0, 1, 43.0, 0, 1, 43.0, 0, 1, 1)})
        self.assertEqual([(r["instance"], r["arm"]) for r in summary["wrong"]], [("a", "cadical")])

    def test_every_run_must_be_there_once(self):
        rows = list(self.run_case("sat").values())
        runner.summarize(rows, ARMS, [{"id": "sat"}], 10)
        for name, broken in (("missing", rows[:-1]), ("twice", [*rows[:-1], rows[0]]), ("none", [])):
            with self.subTest(name), self.assertRaisesRegex(common.Failure, "run population"):
                runner.summarize(broken, ARMS, [{"id": "sat"}] if broken else [], 10)

    def test_an_instances_rows_are_on_disk_before_the_next_instance_is_judged(self):
        ctx = self.context()
        path, found, judge = ctx.work / "results.csv", [], runner.judge
        cases = []
        for name in self.formulas:
            (ctx.work / name).write_bytes(self.formulas[name])
            cases.append({"id": name, "kind": "competition", "stratum": "s", "family": "f", "expected": name,
                          **runner.prepare(ctx.work / name, ctx.work / f"{name}.cnf")})

        def note(case, outcomes):
            found.append([r["instance"] for r in read_csv(path)])
            return judge(case, outcomes)

        with patch.object(runner, "judge", note), contextlib.redirect_stdout(io.StringIO()):
            runner.measure([(case, ["kissat"]) for case in cases], ctx, path)
        self.assertEqual(found, [[], ["sat"]])

    def test_the_order_is_a_seeded_permutation(self):
        cases = [{"id": f"case{index}"} for index in range(40)]
        plan = runner.schedule(cases, ARMS, 131)
        self.assertEqual(plan, runner.schedule(cases[::-1], ARMS[::-1], 131))
        self.assertEqual(sorted(case["id"] for case, _ in plan), sorted(case["id"] for case in cases))
        self.assertTrue(all(sorted(arms) == sorted(ARMS) for _, arms in plan))
        self.assertGreater(len({tuple(arms) for _, arms in plan}), 10)
        self.assertNotEqual([case for case, _ in plan], cases)
        other = runner.schedule(cases, ARMS, 132)
        self.assertNotEqual([case for case, _ in plan], [case for case, _ in other])
        self.assertNotEqual({case["id"]: arms for case, arms in plan}, {case["id"]: arms for case, arms in other})

    def test_the_noise_floor_is_a_magnitude(self):
        def figures(pairs):
            aa = runner.noise_floor(aa_rows(*pairs))
            return (aa["par2_abs_diff_total_s"], aa["par2_abs_diff_median_s"],
                    aa["par2_signed_diff_total_s_diagnostic"])

        for name, pairs, total, median, signed in (
                ("second run slower", [(1.0, 11.0, 1, 1)], 10.0, 10.0, -10.0),
                ("second run faster", [(11.0, 1.0, 1, 1)], 10.0, 10.0, 10.0),
                ("equal", [(5.0, 5.0, 1, 1)], 0.0, 0.0, 0.0),
                ("opposite differences", [(1.0, 10.0, 1, 1), (10.0, 1.0, 1, 1)], 18.0, 9.0, 0.0),
                ("each solves one", [(59.0, 120.0, 1, 0), (120.0, 59.0, 0, 1)], 122.0, 61.0, 0.0)):
            with self.subTest(name):
                self.assertEqual(figures(pairs), (total, median, signed))
                self.assertEqual(figures([(b, a, sb, sa) for a, b, sa, sb in pairs]), (total, median, -signed))
        aa = runner.noise_floor(aa_rows((59.0, 120.0, 1, 0), (120.0, 59.0, 0, 1)))
        self.assertEqual((aa["solved_status_disagreements"], aa["both_solved"], aa["median_abs_diff_s"]),
                         (2, 0, None))
        aa = runner.noise_floor(aa_rows((1.0, 3.0, 1, 1), (2.0, 2.5, 1, 1)))
        self.assertEqual((aa["median_abs_diff_s"], aa["max_rel_diff"]), (1.25, 1.0))
        # relative differences count only pairs in which both runs took 1 s
        aa = runner.noise_floor(aa_rows((1.0, 3.0, 1, 1), (0.001, 0.02, 1, 1), (0.5, 9.0, 1, 1)))
        self.assertEqual((aa["pairs_at_least_min_solve"], aa["max_rel_diff"], aa["max_rel_diff_all_pairs"]),
                         (1, 1.0, 1.809524))

    def test_the_noise_floor_as_text(self):
        # Three competition pairs, one of them of millisecond solves, and a ladder pair that
        # must not count.
        def rows(kind, *pairs, **more):
            return [dict(r, kind=kind, stratum="s", family="f", verdict="SAT", certificate="model-verified",
                         solved_crosschecked=1, par2_crosschecked_s=r["par2_s"], **more) for r in aa_rows(*pairs)]

        runs = rows("competition", (1.0, 11.0, 1, 1), (12.0, 2.0, 1, 1), (0.001, 0.02, 1, 1))
        runs += [dict(r, instance="rung") for r in rows("ladder", (1.0, 100.0, 1, 1))]
        cases = [{"id": name} for name in ("i0", "i1", "i2", "rung")]
        summary = runner.summarize(runs, ("kissat", "kissat-aa"), cases, 60)
        self.assertEqual((summary["aa"]["pairs"], summary["aa"]["par2_abs_diff_total_s"]), (3, 20.019))
        text = runner.markdown(summary, runs, {"proof_limit_s": 60, "memory_mb": 1, "order_seed": 1,
                                               "manifest_seed": 1, "subset": None, "positive_control": "x"})
        for part in ("sum of |delta PAR-2| over the 3 competition pairs = 20.019000 s "
                     "(median |delta PAR-2| 10.0 s)",
                     "relative wall difference over the 2 pairs whose two runs both solved in at least 1 s "
                     "(the stated rule: faster solves measure process-launch jitter): median 154.8%, max 166.7%.",
                     "All 3 pairs both runs solved, millisecond solves included (launch jitter, not a "
                     "resolution): median 166.7%, max 181.0%",
                     "PAR-2 totals differ by |D| < 20.019000 s, or their wall times by less than that max.",
                     "Diagnostic only, not a resolution: the signed sum of (kissat - kissat-aa) PAR-2 = "
                     "-0.019000 s"):
            with self.subTest(part):
                self.assertIn(part, text)


class WholeRun(Harness):
    def test_the_defaults_measure_everything(self):
        args = runner.arguments(["--output", "x", *self.tool_options()])
        self.assertEqual((args.arms, args.ladder, args.smoke), (list(ARMS), list(runner.LADDER), False))
        self.assertEqual(args.proof_limit, args.limit)

    def test_the_command_line(self):
        for name, value in (("limit", "0"), ("limit", "nan"), ("proof-limit", "-1"), ("memory-mb", "0"),
                            ("budget-seconds", "0")):
            with self.subTest(name, value=value), self.assertRaisesRegex(common.Failure, "must be positive"):
                runner.arguments(["--output", "x", *self.tool_options(), f"--{name}", value])
        for tool in list(self.tools):
            with self.subTest(tool), patch.dict(self.tools):
                del self.tools[tool]
                with self.assertRaisesRegex(common.Failure, f"--{tool} is required"):
                    runner.arguments(["--output", "x", *self.tool_options()])

    def test_the_results_need_a_new_directory(self):
        before = sorted(self.dir.iterdir())
        with contextlib.redirect_stderr(io.StringIO()) as error:
            status = runner.main(["--output", str(self.dir), "--budget-seconds", "1", *self.tool_options()])
        self.assertEqual((status, sorted(self.dir.iterdir())), (1, before))
        self.assertIn("File exists", error.getvalue())

    def test_the_results_may_be_relative_to_any_directory(self):
        args = runner.arguments(["--output", "x/y", *self.tool_options()])
        self.assertEqual(args.output, Path.cwd() / "x/y")

    def test_a_clean_run(self):
        with patch.dict(os.environ, LC_ALL="of the caller"):
            status, output = self.main("--limit", "11", "--proof-limit", "12", "--memory-mb", "2048")
        self.assertEqual(status, 0)
        rows = read_csv(output / "results.csv")
        plan = [line.split("\t") for line in (output / "order.tsv").read_text().splitlines()]
        self.assertEqual([int(r["order"]) for r in rows], list(range(1, 11)))
        self.assertEqual([(r["instance"], r["arm"]) for r in rows],
                         [(case, arm) for case, arms in plan for arm in arms.split(",")])
        summary, run = read_json(output / "summary.json"), read_json(output / "run.json")
        self.assertEqual(run["order_seed"], 131)  # the sample's
        self.assertEqual(plan, [[case["id"], ",".join(arms)] for case, arms in
                                runner.schedule([{"id": digest(SAT)}, {"id": digest(UNSAT)}], ARMS, 131)])
        self.assertEqual({arm: v["solved"] for arm, v in summary["competition"].items()},
                         {**dict.fromkeys(ARMS, 2), "minisat": 1})
        self.assertEqual(summary["aa"]["pairs"], 2)
        self.assertEqual((run["status"], run["subset"]), ("complete", None))
        self.assertEqual({tool: item["sha256"] for tool, item in run["tools"].items()},
                         {tool: common.sha256(path) for tool, path in self.tools.items()})
        self.assertEqual({tool: item["version"].split(":")[0] for tool, item in run["tools"].items()},
                         {"kissat": "kissat 1.2.3", "cadical": "cadical 1.2.3", "eigenscript": "eigenscript 1.2.3",
                          "minisat": "unknown", "drat-trim": "unknown"})
        self.assertEqual([run["frame_sha256"], run["manifest_sha256"]],
                         [common.sha256(self.dir / name) for name in ("frame.json", "manifest.json")])
        self.assertIn("every arm solved tseitin-3x3-odd with a completed certificate", run["positive_control"])
        self.assertEqual(sorted((r["arm"], r["solved_crosschecked"]) for r in read_csv(output / "control.csv")),
                         sorted((arm, "1") for arm in ARMS))
        for runs, limits in (("control/runs", (runner.CONTROL_LIMIT, runner.CONTROL_LIMIT)), ("runs", (11, 12))):
            for pattern, limit in zip(("*/process.json", "*/drat-trim/process.json"), limits):  # solvers, checker
                records = [read_json(path) for path in (output / "work" / runs).glob(pattern)]
                self.assertEqual({(record["timeout_seconds"], *record["command"][:2]) for record in records},
                                 {(limit, "prlimit", f"--as={2048 << 20}")})
        self.assertNotIn("SUBSET", (output / "summary.md").read_text())
        self.assertFalse((output / "failure.json").exists())

    def test_the_seed_of_the_order(self):
        orders = []
        for seed in (131, 134):
            _, output = self.main("--arms", "minisat", "--order-seed", str(seed))
            orders.append((output / "order.tsv").read_text())
            plan = runner.schedule([{"id": digest(SAT)}, {"id": digest(UNSAT)}], ["minisat"], seed)
            self.assertEqual(orders[-1], "".join(f"{case['id']}\tminisat\n" for case, _ in plan))
            self.assertEqual(read_json(output / "run.json")["order_seed"], seed)
        self.assertNotEqual(*orders)

    def test_the_tables_show_both_scores(self):
        # MiniSat's UNSAT counts only in the cross-checked score, so both have to be there.
        _, output = self.main(ladder=["3x3"])
        summary, text = read_json(output / "summary.json"), (output / "summary.md").read_text()
        self.assertIn("any comparison involving MiniSat reads the cross-checked columns for BOTH arms", text)
        # The rung counts in the ladder's figures and in no other.
        self.assertEqual({r["expected"] for r in read_csv(output / "results.csv") if r["kind"] == "ladder"}, {"unsat"})
        self.assertEqual([summary[part]["ems"]["n"] for part in ("competition", "ladder")], [2, 1])
        self.assertEqual({name: data["ems"]["n"] for name, data in summary["strata"].items()}, {"sat": 1, "unsat": 1})
        self.assertEqual({name: data["ems"]["n"] for name, data in summary["families"].items()}, {"f": 2})

        def tables(first):
            """The tables whose first column has this name, as {row name: {column: cell}}."""
            found = []
            for part in text.split(f"\n| {first} | ")[1:]:
                lines = f"{first} | {part}".split("\n\n")[0].splitlines()
                header, _, *lines = [[cell.strip() for cell in line.strip("|").split("|")] for line in lines]
                found.append({line[0]: dict(zip(header, line, strict=True)) for line in lines})
            return found

        for label, noun in (("strata", "stratum"), ("families", "family")):
            expected = {name: {noun: name, "n": str(data["ems"]["n"])} for name, data in summary[label].items()}
            for name, data in summary[label].items():
                for arm, v in data.items():
                    expected[name][f"{arm} verified"] = f"{v['solved']} / {v['par2_total_s']:.2f}"
                    expected[name][f"{arm} cross-checked"] = (
                        f"{v['solved_crosschecked']} / {v['par2_crosschecked_total_s']:.2f}")
            self.assertEqual(tables(noun), [expected])
        for part, shown in zip(("competition", "ladder"), tables("arm"), strict=True):
            self.assertEqual(
                {arm: (row["solved (verified)"], row["solved (cross-checked)"]) for arm, row in shown.items()},
                {arm: (str(v["solved"]), str(v["solved_crosschecked"])) for arm, v in summary[part].items()})
        minisat = summary["strata"]["unsat"]["minisat"]
        self.assertEqual((minisat["solved"], minisat["solved_crosschecked"]), (0, 1))
        rung = tables("rung")[0]["tseitin-3x3-odd"]
        self.assertEqual([arm for arm in ARMS if rung[arm].endswith("*")], ["minisat"])

    def smoke(self, *options):
        """The smoke, on a sample that also has an instance that is none of its own."""
        more = b"p cnf 2 2\n1 2 0\n1 -2 0\n"
        rows = ("more", more, "sat"), ("sat", SAT, "sat"), ("unsat", UNSAT, "unsat")
        with patch.object(runner, "SMOKE", (digest(SAT), digest(UNSAT))):
            return self.main("--smoke", *options, rows=rows)

    def test_the_smoke(self):
        status, output = self.smoke()
        self.assertEqual(status, 0)
        self.assertEqual({r["instance"] for r in read_csv(output / "results.csv")},
                         {digest(SAT), digest(UNSAT), "tseitin-3x3-odd"})
        self.assertEqual(read_json(output / "summary.json")["smoke_failures"], [])
        text, subset = (output / "summary.md").read_text(), read_json(output / "run.json")["subset"]
        self.assertIn("not the baseline", subset)
        self.assertTrue(text.startswith(f"**SUBSET RUN: {subset}.**"))
        self.assertIn("Every arm solved every smoke instance with a completed certificate.", text)

    def test_the_smokes_instances_are_one_of_each_in_the_frame(self):
        frame, _ = runner.load_sample()
        self.assertCountEqual([instance["hash"] for instance in runner.smoke_instances(frame)], runner.SMOKE)
        for smoke in ((runner.SMOKE[0],), (runner.SMOKE[0], "f" * 32), ()):
            with self.subTest(smoke), patch.object(runner, "SMOKE", smoke):
                with self.assertRaisesRegex(common.Failure, "the smoke needs one SAT and one UNSAT instance"):
                    runner.smoke_instances(frame)

    def test_a_smoke_instance_that_an_arm_misses(self):
        # The arm or the checker passes the control, and fails on the two instances.
        sat, unsat = digest(SAT), digest(UNSAT)
        for tool, mode, failures in (
                ("eigenscript", "crash-small", [f"{sat} ems: ERROR - (needs model-verified)",
                                                f"{unsat} ems: ERROR - (needs drat-verified)"]),
                ("drat_trim", "times-out-small", [
                    f"{unsat} ems: UNSAT drat-error+agrees (needs drat-verified)",
                    f"{unsat} kissat: UNSAT drat-error+agrees (needs drat-verified)"])):
            with self.subTest(tool):
                self.break_only(**{tool: mode})
                status, output = self.smoke("--arms", "kissat", "ems")
                self.assertEqual(status, 1)
                self.assertCountEqual(read_json(output / "summary.json")["smoke_failures"], failures)
                self.assertTrue(read_json(output / "run.json")["status"].startswith("failed: smoke"))
                self.assertIn("smoke", read_json(output / "failure.json")["error"])
                self.assertEqual((output / "summary.md").read_text().count("- FAILED: "), len(failures))

    def test_a_broken_tool_stops_the_run_before_anything_is_scored(self):
        for tool, mode, arm, found in (
                ("kissat", "gives-up", "kissat", "UNKNOWN"), ("kissat", "crash", "kissat-aa", "ERROR"),
                ("cadical", "gives-up", "cadical", "UNKNOWN"), ("minisat", "gives-up", "minisat", "UNKNOWN"),
                ("eigenscript", "crash", "ems", "ERROR"), ("drat_trim", "times-out", "ems", "UNSAT drat-error")):
            with self.subTest(tool=tool, arm=arm):
                self.break_only(**{tool: mode})
                status, output = self.main("--arms", arm)
                self.assertEqual(status, 1)
                error = read_json(output / "failure.json")["error"]
                self.assertIn("positive control failed before any scored run", error)
                self.assertIn(f"tseitin-3x3-odd {arm}: {found}", error)
                self.assertEqual([r["arm"] for r in read_csv(output / "control.csv")], [arm])
                self.assertFalse((output / "results.csv").exists())
                self.assertEqual(read_json(output / "run.json")["status"], "incomplete")

    def test_a_control_that_takes_too_long(self):
        for tool, found in (("kissat", "TIMEOUT -"), ("drat_trim", "UNSAT drat-timeout[+]agrees")):
            with self.subTest(tool), patch.object(runner, "CONTROL_LIMIT", 1):
                self.break_only(**{tool: "slow"})
                _, output = self.main("--arms", "kissat")
                self.assertRegex(read_json(output / "failure.json")["error"],
                                 f"^positive control failed .*: tseitin-3x3-odd kissat: {found} ")

    def test_the_preflight(self):
        for mode, found in (("drift-3x3", "stdout is not tseitin_torus_3x3_odd.stdout"),
                            ("drift-4x4", "stdout is not tseitin_torus_4x4_odd.stdout"),
                            ("preflight-exit", "EigenMiniSat exited 0 on tseitin_torus_3x3_odd.cnf")):
            with self.subTest(mode):
                self.break_only(eigenscript=mode)
                status, output = self.main("--arms", "ems")
                self.assertEqual(status, 1)
                self.assertRegex(read_json(output / "failure.json")["error"], f"^preflight: .*{found}$")
                self.assertFalse((output / "control.csv").exists())

    def test_a_wrong_answer_fails_the_run(self):
        self.break_only(kissat="bad-model")
        status, output = self.main("--arms", "kissat")
        self.assertEqual((status, read_json(output / "run.json")["status"]), (1, "failed: wrong answers"))
        self.assertIn("wrong answers", read_json(output / "failure.json")["error"])
        listed = (output / "summary.md").read_text().split("## WRONG ANSWERS (the run fails)")[1]
        self.assertEqual(listed.strip(), f"- {digest(SAT)} kissat: WRONG-SAT model-invalid "
                                         "the model does not satisfy every clause")

    def test_a_sample_that_does_not_fit_the_budget(self):
        status, output = self.main("--arms", "minisat", "--budget-seconds", "60")
        self.assertEqual(status, 1)
        self.assertIn("does not fit the remaining budget", read_json(output / "failure.json")["error"])
        self.assertFalse((output / "results.csv").exists())


class Documents(Harness):
    """What the README and the workflow say about the harness, against its code."""
    README = common.ROOT / "benchmarks/README.md"
    WORKFLOW = common.ROOT / ".github/workflows/competition.yml"

    def test_the_arithmetic(self):
        args = runner.arguments(["--output", "x", "--arms", "minisat", "--ladder",
                                 "--minisat", str(self.tools["minisat"])])
        instances = len(read_json(runner.MANIFEST)["instances"]) + len(runner.LADDER)
        arms, checks, control = len(ARMS), len(runner.PROOF_ARMS), runner.CONTROL_LIMIT
        worst = runner.worst_case(instances, ARMS, args.limit, args.limit)
        first = runner.worst_case(1, ARMS, control, control)
        total = [(instances, arms, args.limit, checks, args.limit, runner.OVERHEAD, worst)]
        before = [(arms, control, checks, control, runner.OVERHEAD, first, worst + first, (worst + first) / 60)]
        readme = " ".join(self.README.read_text().split())  # its lines wrap anywhere
        for name, text, whole, positive in (
                ("README", readme, r"= (\d+) × \((\d+) × (\d+) \+ (\d+) × (\d+) \+ (\d+)\) = ([\d,]+) s",
                 r"adds at most 1 × \((\d+) × (\d+) \+ (\d+) × (\d+) \+ (\d+)\) = ([\d,]+) s, "
                 r"so ([\d,]+) s \(([\d.]+) min\) in all"),
                ("workflow", self.WORKFLOW.read_text(),
                 r"(\d+) instances x \((\d+) runs x (\d+) s \+ (\d+) DRAT checks x (\d+) s \+ (\d+) s\) "
                 r"= ([\d,]+) s",
                 r"1 control x \((\d+) runs x (\d+) s \+ (\d+) DRAT checks x (\d+) s \+ (\d+) s\) "
                 r"= ([\d,]+) s, so ([\d,]+) s = ([\d.]+) min")):
            for pattern, expected in ((whole, total), (positive, before)):
                with self.subTest(document=name, expected=expected):
                    found = [tuple(float(value.replace(",", "")) for value in match)
                             for match in re.findall(pattern, text)]
                    self.assertEqual(found, expected)
            with self.subTest(document=name):
                self.assertIn(f"{args.budget_seconds:,.0f} s budget", text)
        for claim in (f"a cap of {args.memory_mb >> 10} GiB on the address space",
                      f"solved count and PAR-2 at {args.limit:g} s", f"the run is charged {2 * args.limit:g} s"):
            self.assertIn(claim, readme)

    def test_the_workflows_command(self):
        workflow, readme = self.WORKFLOW.read_text(), " ".join(self.README.read_text().split())
        # a dispatched run has no option of its own; every other event measures the README's smoke
        subset = re.findall(r"SUBSET: \$\{\{ github\.event_name != 'workflow_dispatch' && '(.+)' \|\| '' }}", workflow)
        self.assertEqual(len(subset), 1)
        self.assertIn(f"competition_run.py --output /tmp/smoke {subset[0]} ...", readme)
        command = workflow.split("python3 benchmarks/competition_run.py ")[1].split("\n\n")[0]
        self.assertIn('"${subset[@]}"', command)
        self.assertCountEqual(re.findall(r"--([\w-]+)", command), ["output", *self.tools])
        minutes, = re.findall(r"timeout-minutes: (\d+)", workflow)
        self.assertIn(f"the job may take {minutes}", readme)
        args = runner.arguments(["--output", "x", *self.tool_options()])
        self.assertGreaterEqual(60 * int(minutes) - args.budget_seconds, 600)  # for the builds

    def test_minisat_is_the_package_that_the_readme_names(self):
        workflow = self.WORKFLOW.read_text()
        claimed = re.findall(r"MiniSat 2\.2\.1, from Ubuntu 24\.04's `([^`]+)` package", self.README.read_text())
        self.assertEqual(len(claimed), 1)
        self.assertEqual(re.findall(r"MINISAT_VERSION: (\S+)", workflow), claimed)
        self.assertIn('sudo apt-get install -y -q "minisat=$MINISAT_VERSION"', workflow)
        self.assertIn('if [ "$installed" != "$MINISAT_VERSION" ]; then', workflow)

    def test_a_version_is_never_silently_empty(self):
        silent = self.dir / "silent"
        silent.write_text("#!/bin/sh\nexit 3\n")
        silent.chmod(0o700)
        self.assertEqual(runner.version(silent), "unknown: --version printed nothing (exit 3)")
        self.assertTrue(runner.version(self.dir / "missing").startswith("unknown: --version failed:"))

    def test_the_workflow_runs_for_exactly_what_the_harness_reads(self):
        """The files that a whole run opens or hands to a child, the files that the workflow
        names, and all that these import or load."""
        read, watching = {self.WORKFLOW.relative_to(common.ROOT).as_posix()}, True

        def note(value):
            path = Path(os.fsdecode(value)).resolve()
            if path.is_file() and common.ROOT in path.parents:
                read.add(path.relative_to(common.ROOT).as_posix())

        def hook(event, args):  # cannot be removed again
            if watching and event == "open" and not isinstance(args[0], int):
                note(args[0])
            elif watching and event == "subprocess.Popen":
                for value in args[1]:
                    note(value)

        sys.addaudithook(hook)
        try:
            runner.load_sample()
            status, _ = self.main(ladder=["3x3"])
        finally:
            watching = False
        self.assertEqual(status, 0)
        workflow = self.WORKFLOW.read_text()
        steps = workflow.split("\n    steps:")[1]
        read |= {name for name in re.findall(r"[\w.][\w./-]*", steps) if (common.ROOT / name).is_file()}
        pending = list(read)
        while pending:
            new = loaded_by(pending.pop()) - read
            read |= new
            pending += new
        for event in "pull_request", "push":
            listed = re.search(rf"\n  {event}:\n    branches: \[main\]\n    paths:\n((?:      - .+\n)+)", workflow)
            self.assertEqual(re.findall(r"- (.+)", listed[1]), sorted(read), event)


class Sample(Harness):
    def test_the_committed_sample_is_the_draw_from_the_frozen_frame(self):
        self.assertEqual(self.check(), 0)
        frame, manifest = runner.load_sample()
        self.assertEqual((len(manifest["instances"]), frame["seed"]), (24, 131))

        def swap(sample):
            first, second = sample["instances"][:2]
            first["hash"], second["hash"] = second["hash"], first["hash"]

        def relabel(sample):
            first = sample["instances"][0]
            first["gbd_result"] = "sat" if first["gbd_result"] != "sat" else "unsat"

        for name, change in (
                ("swapped hashes", swap), ("another result", relabel),
                ("an instance twice", lambda sample: sample["instances"].append(sample["instances"][0])),
                ("an instance less", lambda sample: sample["instances"].pop()),
                ("another count", lambda sample: sample["strata"]["parity"].update(selected=5)),
                ("another population", lambda sample: sample["population"].update(outside_population=1))):
            broken = json.loads(json.dumps(manifest))
            change(broken)
            path = self.dir / "broken.json"
            path.write_text(json.dumps(broken))
            with self.subTest(name), patch.object(runner, "MANIFEST", path):
                with self.assertRaisesRegex(common.Failure, "is not the draw re-derived from the frozen frame"):
                    runner.load_sample()
                self.assertEqual(self.check("--manifest", str(path)), 1)

    def check(self, *options, mode="--check"):
        """The exit status of competition_select.py; what it prints is kept."""
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            status = select.main([mode, *options])
        self.printed = printed.getvalue()
        return status

    def test_the_frames_own_accounting(self):
        frame = read_json(runner.FRAME)
        select.validate_frame(frame)

        def rows(frame):
            return frame["strata"]["tseitin"]["pool"]["tseitin-formulas"]

        for name, change in (
                ("a row less", lambda frame: rows(frame).pop()),
                ("a hash twice", lambda frame: rows(frame)[1].__setitem__(0, rows(frame)[0][0])),
                ("a malformed hash", lambda frame: rows(frame)[0].__setitem__(0, "x" * 32)),
                ("another result", lambda frame: rows(frame)[0].__setitem__(1, "maybe")),
                ("an empty file", lambda frame: rows(frame)[0].__setitem__(2, 0)),
                ("too large a file", lambda frame: rows(frame)[0].__setitem__(2, frame["max_bytes"] + 1)),
                ("a family without counts", lambda frame: frame["strata"]["tseitin"]["pool"].update(
                    unlisted=[["f" * 32, "unsat", 10]])),
                ("another count of exclusions", lambda frame: frame["strata"]["tseitin"]["excluded"].update(
                    more=2)),
                ("another population", lambda frame: frame["population"].update(outside_population=1))):
            broken = json.loads(json.dumps(frame))
            change(broken)
            with self.subTest(name), self.assertRaises(ValueError):
                select.validate_frame(broken)

    def test_the_frame_against_the_archived_databases(self):
        # Small GBD databases: five instances in each stratum, and two "ktf" more in "other".
        directory = Path(tempfile.mkdtemp(dir=self.dir))
        meta, base = directory / "meta.db", directory / "base.db"
        with contextlib.closing(sqlite3.connect(meta)) as m, contextlib.closing(sqlite3.connect(base)) as b:
            m.execute("CREATE TABLE features (hash TEXT, family TEXT, result TEXT)")
            m.execute("CREATE TABLE track (hash TEXT, value TEXT)")
            b.execute("CREATE TABLE features (hash TEXT, bytes TEXT, variables TEXT, clauses TEXT, cls3 TEXT)")
            for family, count in (("tseitin-formulas", 5), ("minimum-disagreement-parity", 5), ("pigeon-hole", 5),
                                  ("uniform-random", 5), ("cryptography", 5), ("coloring", 5), ("ktf", 2)):
                random = family == "uniform-random"
                for index in range(count):
                    name = hashlib.md5(f"{family}{index}".encode()).hexdigest()
                    m.execute("INSERT INTO features VALUES (?, ?, 'unsat')", (name, family))
                    m.execute("INSERT INTO track VALUES (?, ?)", (name, "random_2010" if random else "main_2020"))
                    b.execute("INSERT INTO features VALUES (?, '1000', '100', '426', ?)",
                              (name, "426" if random else "0"))
            m.commit()
            b.commit()
        files = ("--frame", str(directory / "frame.json"), "--manifest", str(directory / "manifest.json"))
        self.assertEqual(self.check("--meta", str(meta), "--base", str(base), *files, mode="--refresh"), 0)
        frame = read_json(directory / "frame.json")
        for name, path in (("meta", meta), ("base", base)):
            frame["gbd"][name]["archive"] = path.as_uri()

        def statuses(frame):
            """What --check and --check-frame say about a frame and the sample drawn from it."""
            (directory / "frame.json").write_text(select.dump_frame(frame))
            (directory / "manifest.json").write_text(json.dumps(select.derive_manifest(frame)))
            return self.check(*files), self.check(*files, mode="--check-frame")

        self.assertEqual(statuses(frame), (0, 0))

        def move_out(frame):
            frame["strata"]["other"]["pool"].pop("ktf")
            counts = frame["strata"]["other"]["families"].pop("ktf")
            frame["population"]["outside_population"] += counts["eligible"] + counts["excluded"]

        # The sample fits each of these frames, so only the databases can tell.
        for name, change in (("a family moved out", move_out), ("seed", lambda frame: frame.update(seed=132)),
                             ("size cap", lambda frame: frame.update(max_bytes=2 * frame["max_bytes"])),
                             ("population", lambda frame: frame["population"].update(
                                 gbd_rows_with_a_track=frame["population"]["gbd_rows_with_a_track"] + 5,
                                 outside_population=frame["population"]["outside_population"] + 5))):
            changed = json.loads(json.dumps(frame))
            change(changed)
            with self.subTest(name):
                self.assertEqual(statuses(changed), (0, 1))
                self.assertIn("differs from the frame rebuilt", self.printed)
        with self.subTest("another database"):
            data = meta.read_bytes()
            meta.write_bytes(data + b"x")
            self.assertEqual(statuses(frame), (0, 1))
            self.assertIn("archived meta database", self.printed)
            self.assertIn("does not hash to", self.printed)
            meta.write_bytes(data)
        with self.subTest("no database"):
            frame["gbd"]["base"]["archive"] = (directory / "missing.db").as_uri()
            self.assertEqual(statuses(frame), (0, 1))
            self.assertIn("cannot fetch the archived", self.printed)

    def test_the_strata(self):
        expected = {"tseitin-formulas": "tseitin", "minimum-disagreement-parity": "parity", "xor-chain": "parity",
                    "parity-games": "other", "xor-shifting": "other", "relativized-pigeon-hole": "pigeonhole",
                    "sudoku-php": "pigeonhole", "hardware-model-checking": "application",
                    "cryptography-simon": "application", "circuit-equialence-checking": "application",
                    "coloring": "other", "genurq": "tseitin", "lights-out": "parity",
                    "mutilated-chessboard": "pigeonhole", "perfect-matching": "pigeonhole",
                    "subset-cardinality": "pigeonhole"}
        self.assertEqual({family: select.main_stratum(family) for family in expected}, expected)
        # The frozen frame was built with these rules, and has every family where they put it.
        frame = select.load_frame()
        self.assertEqual({name: frame[name] for name in select.design()}, select.design())
        self.assertEqual(frame["design_history"], select.DESIGN_HISTORY)
        for stratum, item in frame["strata"].items():
            with self.subTest(stratum):
                if stratum == "random-3sat":
                    self.assertEqual(set(item["families"]), {"uniform-random"})
                else:
                    self.assertEqual({select.main_stratum(family) for family in item["families"]}, {stratum})

    def test_who_is_eligible(self):
        def row(family="coloring", track="main_2017", size=1000, clauses=426, cls3=0, tracks=()):
            return {"family": family, "tracks": {track, *tracks}, "bytes": size, "variables": 100,
                    "clauses": clauses, "cls3": cls3}

        def random(clauses=426, track="random_2010", others=0):
            return row("uniform-random", track, clauses=clauses, cls3=clauses - others)

        for name, instance, expected in (
                ("a main track since 2017", row(), "other"),
                ("an older main track", row(track="main_2016"), None),
                ("both", row(track="main_2016", tracks=["main_2018"]), "other"),
                ("another track", row(track="agile_2017"), None),
                ("the largest", row(size=25_000_000), "other"),
                ("too large", row(size=25_000_001), "over 25000000 bytes"),
                ("no size", row(size=None), "missing GBD base features"),
                ("random 3-SAT", random(), "random-3sat"),
                ("random 3-SAT of another track", random(track="agile_2017"), None),
                ("random, one clause not of length 3", random(others=1), None),
                ("random 3-SAT, ratio 4.17", random(417), "random-3sat"),
                ("random 3-SAT, ratio 4.36", random(436), "random-3sat"),
                ("random 3-SAT, ratio 4.16", random(416), None),
                ("random 3-SAT, ratio 4.37", random(437), None)):
            with self.subTest(name):
                members, excluded, _, outside = select.classify({"hash": instance})
                found = [stratum for stratum, rows in members.items() if rows]
                found += [reason for reasons in excluded.values() for reason in reasons]
                self.assertEqual((found, outside), ([expected], 0) if expected else ([], 1))

    def test_the_draw_spreads_over_families_and_is_seeded(self):
        rows = [{"family": family, "hash": f"{family}{index}"}
                for family, size in (("a", 3), ("b", 1), ("c", 2)) for index in range(size)]
        chosen = select.draw("s", rows, 131, 4)
        self.assertEqual(len({row["family"] for row in chosen[:3]}), 3)
        self.assertEqual(chosen, select.draw("s", rows[::-1], 131, 4))
        self.assertNotEqual(chosen, select.draw("s", rows, 132, 4))
        self.assertCountEqual(select.draw("s", rows, 131, 6), rows)
        with self.assertRaisesRegex(ValueError, "6 eligible instances, 7 required"):
            select.draw("s", rows, 131, 7)


if __name__ == "__main__":
    unittest.main()
