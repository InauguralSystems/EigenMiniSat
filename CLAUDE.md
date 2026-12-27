# CLAUDE.md

Guidance for working in this repository. [README.md](README.md) is the user
guide. [CONTRIBUTING.md](CONTRIBUTING.md) has the set-up, the test commands, the
layout and the release procedure.

## What this is

A SAT solver written in EigenScript, for two purposes:

1. A solver people can use: right answers that other programs can check, and a
   command line and a library that do not change without a reason.
2. A demanding program for EigenScript. What the language lacks, or does badly,
   shows here and is fixed there. File it upstream with a small program that
   shows it and a "Done when" list, and add it to [GAPS.md](GAPS.md). A way
   around it may stay in the code only with both.

## Rules that were paid for

### Right answers

- **A right answer can come from wrong reasoning.** In July 2026 the solver
  deleted clauses that it still needed, learnt clauses that did not follow, and
  answered UNSAT for formulas that are UNSAT. Every test passed; only drat-trim
  objected. After any change to propagation, conflict analysis or clause
  deletion run `tests/run_proof_check.sh` and the fuzzers.
- **Small formulas do not reach the hard code.** By default clauses are deleted
  only after 2,000 conflicts. A test of deletion has to lower `reduce_first` and
  check that deletions happened. The wrong answers of #168 passed every test for
  this reason.
- **A proof counts only if drat-trim exits with 0 and prints one `s VERIFIED`.**
  It also exits with 0 after its own time limit, and puts a carriage return
  before the verdict. Use `benchmarks/drat_verdict.py`.
- **A check that finds nothing may be broken.** The Python fuzzers take
  `--selftest`, which breaks the solver on purpose and requires that they notice.
  Do the same for a new check.

### The core, `lib/solver.eigs`

- EigenOS pastes the file unmodified into an application for a machine without a
  file system. It must load nothing, read no files and no clock. EigenOS calls
  `cdcl_begin of [nvars, clauses, null]` and `cdcl_step of [session, budget]`,
  reads `session.stats.conflicts`, `.decisions` and `.learnts`, and tests against
  `main` here.
- The rules for the hot functions, in the header of the file, were measured.
  Measure before you break one: count instructions with
  `valgrind --tool=cachegrind`, since times vary too much. With `EIGS_HASH_KEY`
  set to the same 32 hexadecimal digits, a run repeats its count to 0.5 %.
- `range` refuses more than 1,000,000 elements and a buffer more than
  10,000,000. Loops over variables, clauses or literals use `loop while` or
  `for x in list`.
- Keep the three DPLL solvers in `lib/dpll.eigs`. They are the baseline of the
  benchmarks and share no code with the core, so they check it too.

### Numbers

- The same input and options give the same search on every machine, so the
  counters of a run are exact. But one formula says little: under other names
  for its variables, the same formula can take ten times as many conflicts.
  Judge a change over many formulas, or over many copies of one, and times only
  on an idle machine. `benchmarks/compare_native.py` makes the copies.
- `tests/fixtures/*.stdout` record the counters of two searches. Only a change
  that is meant to alter the search may alter them; `tests/test_corpus.py` says
  how to record them again.
- A number for a Tseitin formula means nothing without its regime, the version of
  the solver's policies that produced it. They differ by more than ten times.
  [`benchmarks/TSEITIN_LADDER.md`](benchmarks/TSEITIN_LADDER.md) has the regimes.
- Pigeonhole formulas and colorings of complete graphs are the same formulas with
  other names, so `--proof-bench` runs only pigeonhole. A change that helps only
  them exploits counting; look at Tseitin and random formulas too.
  `xor_triangle_case` has no XOR in it, despite its name: it is easy and tests no
  hardness.
- A CDCL refutation is a resolution proof, so its size bounds the shortest proof
  from above. Lower bounds are theorems; no measurement gives one.

### Names that other repositories rely on

- EigenScript's release check runs the unit tests in `benchmarks/`,
  `tests/run_smoke.sh`, `tests/run_proof_check.sh`,
  `tests/run_regime_c_check.sh` and `minisat.eigs --proof-bench --size 1`. Its
  benchmarks use `minisat.eigs --bench --size 5`.
- It reads the version of EigenScript from the `git clone --branch` line in
  `.github/workflows/ci.yml`, and so do the other workflows here. There must be
  exactly one.
- The rules for `main` require one check, the job `test` in `ci.yml`. It has to
  wait for every other job there.

## This design is pre-v1 and mostly written by older models — question it

**90% or more of this repo, and of EigenScript and the AOT it runs on, was
designed by Claude sessions running models many generations old.** Newer
models keep arriving that are substantially stronger, the ecosystem is
**pre-v1**, and there are no external consumers to break. A decision you
find in the tree — here or upstream — carries **no authority from
seniority**.

That applies in both directions, and the second one is the point of a
consumer repo. When you hit a rough edge in the runtime, the standing rule
is already to surface it as an upstream issue rather than work around it
silently. Add to that: ask whether the thing you hit is a **law** of the
language or an **earlier decision**. The tell is writing, or thinking,
*"X must be true because the runtime does Y."*

Bought 2026-08-28 (ouroboros#127 / DMG). The AOT then compiled a program's
main file but emitted `load_file` as a runtime call, so loaded modules were
interpreted by the linked VM (since fixed, ouroboros#129 — the reasoning is
the lesson, not the state). A real bug in that seam was found, minimised,
fixed and verified — and reported as "unlocking the AOT multiplier for
DMG". Measured on being challenged: DMG is 3,288 lines, 818 compiled and
2,470 interpreted, including the 128-function opcode dispatch. Every
emulated instruction ran interpreted, so the fix made it *run* and could not
make it *faster*. A whole investigation cycle had treated that design as
terrain, and the capability to do it the other way already existed upstream
for another purpose.
