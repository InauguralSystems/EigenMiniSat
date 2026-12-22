# CLAUDE.md

Guidance for working in this repository.

## What this is

EigenMiniSat is a **SAT solver written in EigenScript**, working its
way from a correct DPLL baseline toward a MiniSat/Glucose-style CDCL
implementation. The repo has two missions:

1. Ship a working solver (DIMACS in, `s SATISFIABLE` / `s UNSATISFIABLE`
   out, with MiniSat-shaped counters).
2. **Stress EigenScript itself** — every bench mode is also a
   pressure surface for a runtime/stdlib decision. When a workaround
   would speed the solver up, keep it as a *comparison benchmark*
   so the data drives a root or library decision instead of hiding
   it locally.

Sibling stress repo to EigenGauntlet, EigenRegex, and Tidepool. The
solver's progress is real; the benchmarks are the forcing function.

## Toolchain

EigenScript is **not** vendored. Point at a built binary:

```bash
EIGS=${EIGENSCRIPT_BIN:-../EigenScript/src/eigenscript}
$EIGS minisat.eigs tests/fixtures/simple_sat.cnf
```

The tested runtime is the pin in `.github/workflows/ci.yml`. Solver code must
also keep running on v0.43.0, the version `run_native_oracle.sh` is locked to
until the AOT blockers in `GAPS.md` clear (so `bit_shr`, not `//`, and no
`true`/`false` literals).
CI builds and tests against the EigenScript tag pinned in
`.github/workflows/ci.yml`: the correctness suite is green — all
`test_solver.eigs` assertions and the full `run_smoke.sh` pass. The
`Inline tiny accessors in CDCL hot path` commit captures the hoist
pattern needed for the inline-cache JIT — now load-bearing for the CDCL
hot path.

## Run / test / benchmark

```bash
EIGS=../EigenScript/src/eigenscript

# Solve a CNF file with each propagation path
$EIGS minisat.eigs                       tests/fixtures/simple_sat.cnf  # DPLL
$EIGS minisat.eigs --watched             tests/fixtures/simple_sat.cnf  # watched literals
$EIGS minisat.eigs --persistent          tests/fixtures/simple_sat.cnf  # persistent watch trail
$EIGS minisat.eigs --cdcl                tests/fixtures/simple_sat.cnf  # CDCL

# Correctness sweep (fixtures, parser shapes, generated cases)
./tests/run_smoke.sh

# External oracle for UNSAT: emit DRAT refutations and have drat-trim check them
# Prerequisite: drat-trim on PATH, or set DRAT_TRIM. Missing tool exits 3.
DRAT_TRIM=/path/to/drat-trim ./tests/run_proof_check.sh

# Trend logs into benchmarks/runs/ (ignored)
./benchmarks/run_trends.sh quick    1   # quick profile, size 1
./benchmarks/run_trends.sh evidence 2 /tmp/eigenminisat-evidence.log  # bounded larger-case decisions
./benchmarks/run_trends.sh full         # every bench mode
./benchmarks/summarize_trend.sh /tmp/eigenminisat-evidence.log
```

The bench modes (`--bench`, `--restart-bench`, `--phase-bench`,
`--copy-bench`, `--storage-bench`, `--metadata-bench`, `--parse-bench`,
`--scan-parse-bench`, `--diagnostic-bench`, `--file-bench`,
`--corpus-bench`, `--heuristic-bench`, `--random-bench`, `--proof-bench`) each
isolate a specific pressure surface — see `README.md` for the per-mode counter
list. `--proof-bench` is the odd one out: it measures the refutation's shape
(size / space / depth), not the runtime, and is deliberately NOT in
`run_smoke.sh` because the hard families cost seconds per solve. It runs as its
own CI step.

## Layout

(`ls lib/ tests/` for the inventory. The parts that aren't obvious:)

- `lib/solver.eigs` holds **all four solver paths** (DPLL / watched /
  persistent / CDCL) — a change to one usually needs the others checked.
- `benchmarks/runs/` is gitignored and machine-local; `benchmarks/run_trends.sh`
  takes a profile (`quick` / `evidence` / `full`).
- `docs/EIGENSCRIPT_FEEDBACK.md` — root/stdlib/local decisions by pressure
  point; `GAPS.md` — per-friction ledger (same format as Tidepool / EigenRegex).

## Architecture notes

- **Solver paths layer**: DPLL → watched literals → persistent watch
  trail → CDCL. Each is selectable on the CLI so benchmarks can
  isolate any single one. Don't delete the older paths — they're
  comparison baselines.
- **MiniSat-style literal encoding**: signed DIMACS lits convert to
  unsigned `lit = 2*var + sign` for O(1) watch indexing. Conversion is
  hot — `lib/solver.eigs`'s inline pattern is load-bearing.
- **CDCL state lives in stdlib integer vectors** (reason, level,
  phase, heap-position) — not generic lists. This was a deliberate
  choice driven by `--copy-bench` / `--storage-bench` evidence.
- **Clause-store adapter** (solver-local) sits beside the
  list-of-lists representation. `--storage-bench` compares them.
- **Compaction modes**: deferred (default) vs lazy
  (no-physical-compaction) — `--copy-bench` reports both so the
  tradeoff is visible.

## Hard-won rules

- **Don't bypass an EigenScript gap silently.** If a workaround would
  help, keep both paths and let the bench compare them. The data
  decides whether it becomes a root, a library, or stays local.
- **Declare function variables with `local`.** A plain `x is ...` writes any
  existing outer `x`, including a runtime builtin of that name. CI lints
  every `.eigs` file; lint catches the builtin case, not the rest.
- **Hoist hot-path globals to function locals** so the v0.12.0+ JIT's
  inline caches fire (the `Inline tiny accessors` commit pattern).
- **n=5 for any perf claim.** Trend logs help — `run_trends.sh evidence`
  emits a compact summary line for paste-into-commit-msg style
  comparisons. **This is a wall-time rule, not a counter rule.** The solver
  is deterministic: conflicts, resolutions, learnts, peak_learnts and
  max_level are byte-identical across runs of the same input and policy
  (verified). Claims about *counters* need n=1; re-running them five times
  is wasted budget.
- **CDCL on UNSAT emits a resolution refutation**, so `resolutions` /
  `learnt_lits` are proof-size measurements, not just search telemetry, and
  the restart policy is not only a perf knob — CDCL *with* restarts
  p-simulates general resolution while without them it is weaker. Changing
  restart behavior changes which proof system is being measured.
- **A DRAT check requires exit 0 AND exactly one `s VERIFIED` verdict.** Parse
  status lines after splitting on both carriage returns and newlines; do not
  use a line-anchored grep because drat-trim prefixes the verdict with a CR.
  `s TIMEOUT`, any `MEMOUT`, `s NOT VERIFIED`, or a missing/ambiguous verdict
  is not verification. Keep the planted-fault cases in `run_proof_check.sh`.
- **`xor_triangle_case` is the easy XOR regime**, not a hardness probe: it is
  SAT and closes with zero conflicts. The hard parity family is
  `tseitin_torus_case` (odd charge). Keep both — the matched odd/even pair at
  the same size is the control showing the blowup is the parity obstruction
  and not the encoding.
- **Pigeonhole and complete-graph coloring are the same family.** k(n+1) with
  n colors is pigeonhole relabelled; `--proof-bench` shows them producing
  byte-identical size/space/depth triples. A change that helps only these two
  is exploiting counting structure — check it against Tseitin before
  believing it generalizes.
- **Don't add a "true third-party" CNF file** unless its provenance
  and size are routine-validation friendly. The vendored structural
  corpus is the bar.

## Solver correctness: what actually gates it

- **`--proof` + drat-trim is the only thing that catches unsound search.** It
  found a real soundness bug on 2026-07-30 (see below) that every assertion in
  the suite missed, because the *answer* was still UNSAT — pigeonhole is
  unsatisfiable either way. A correct verdict reached by unsound reasoning is
  invisible to a status assertion.
- **`--model` emits DIMACS v-lines** so a SAT answer is externally checkable
  too. Without it only UNSAT had an oracle.
- **`tests/fuzz_differential.py`** — random instances across eight shape
  families (incl. tautological clauses, duplicate literals, unit-heavy, unused
  vars, SAT/UNSAT parity chains), all four solver paths must agree with and
  without `--gf2`, `certificate=certified` must be true, SAT models checked, UNSAT proofs
  drat-trim'd. **`tests/fuzz_policy.py`** — the same oracle across compaction /
  restart / phase policies on conflict-rich instances. Run both after any
  change to propagation, conflict analysis, reduction or compaction.
- **Small instances do not exercise the hard code.** 0 of 180 random instances
  reached compaction; 4 reached clause-DB reduction. Reaching compaction needs
  `--compact-policy eager` plus a few hundred conflicts. Any test that matters
  for reduction/compaction must say so explicitly.
- **`clause_locked` must scan the whole clause** (fixed 2026-07-30). It checked
  position 0, which is wrong here: unlike MiniSat this solver never swaps
  literals into slots 0/1, it tracks watch POSITIONS in `watch_a`/`watch_b`,
  propagation moves them to arbitrary indices, and `rebuild_watches` resets
  them to 0/1 regardless of which literal is asserting. So a learnt clause
  still serving as a reason looked unlocked, got deleted, and the next
  compaction remapped `state.reason[v]` to -1 — after which conflict analysis
  reads an implied literal as a decision and can learn an unsound clause.
  drat-trim REJECTED the resulting refutations. Regression:
  `tests/fixtures/pigeonhole_6_5.cnf` under eager+luby in `run_proof_check.sh`.
- **Counters banked before 2026-07-30 came from the buggy solver and shift
  under the fix** — more clauses are correctly kept locked, so the search
  differs. Tseitin 3x3 went 673 -> 619 learnt clauses. Re-measure before
  comparing anything to a pre-fix number.

## Proof complexity surface

The solver doubles as a proof-complexity instrument, because a CDCL refutation
*is* a resolution refutation:

- `--cdcl --proof FILE` writes a DRAT refutation; `drat-trim` verifies it.
  This is the only external oracle the UNSAT path has ever had — before it,
  an over-pruning bug reported UNSAT and every assertion still passed.
- `--proof-bench` reports size / space / depth per policy per family.
- The two UNSAT families are hard for *different* reasons: pigeonhole by
  counting (Haken 1985, 2^Omega(n)) and Tseitin by parity plus graph expansion
  (Urquhart 1987, 2^Omega(min(rows,cols))). Both must blow up exponentially;
  a ladder that comes back polynomial means the generator or the counters
  are broken, not that the theorem is wrong. That makes the bench
  self-validating in the way a planted fault validates a checker.
- Measured on the worst-case target (ASUS X540NA, 2-core Celeron N3350,
  4 GB): pigeonhole resolutions 39 -> 210 -> 1276 -> 12397 for
  n = 3..6 (x5.4, x6.1, x9.7, multiplier rising).
- **Tseitin closed measurements — ALWAYS CITE THE REGIME.** Three regimes
  exist (CURRENT defaults, ALL-OLD, pre-clause_locked) and their counters
  differ by more than an order of magnitude at the same size. Position in a
  document is not a label; reading a figure by which section it sits in is
  how ALL-OLD counters got proposed as an AOT acceptance gate (ouroboros#86).
  Every number lives in `benchmarks/TSEITIN_LADDER.md`, the record of record.
  Every lane preflights 3x3 + 4x4 byte-identically against its own regime,
  which checks cross-host portability *and* proves which policy the lane
  ran; lane summaries carry an explicit `policy` field. Cross-host wall
  times are color only. Wall-time and resolution ratios are not
  interchangeable (the instance-sized DB costs more per conflict): use the
  wall ratio for throughput arguments, the resolution ratio only for proof
  size.
- **Expansion vs flat axis: cite only the size-matched, single-policy
  comparison in the ladder doc** (4x6 vs 5x5 — raising min(r,c) is the
  expensive way to add variables at this scale). Two earlier claims are
  retracted; do not cite them: the "8.4x steeper" axis (unequal variable
  increments), and "expansion-step multipliers grow" (it measured the
  DB/heuristic policy, not the formula family; under one policy the
  multiplier shrinks and Prediction 1 fails).
- **Historical VM comparison (pre-AOT baseline).** Native MiniSat 2.2.1 on
  the byte-identical CNFs (`benchmarks/dump_tseitin_cnf.eigs` emits them) closes
  the *entire* ladder on the devbox in under four minutes: 4x4 = 0.25 s,
  4x5 = 1.66 s, 5x5 = 8.30 s, 5x6 = 31.64 s, 6x6 = 230.61 s. EMS's VM was ~1,163x
  slower at 4x4, of which **88% was EigenScript observer entropy computed on
  every assignment** (EigenScript#915, since fixed upstream; see `GAPS.md`). EMS used 25x fewer
  conflicts than MiniSat at 5x5 in that comparison. These wall times and the 1,163x gap
  describe that historical VM run. The current production AOT comparison is
  recorded in `benchmarks/NATIVE_AOT_2026-09-10.md`: 4x4 is 10.144 s versus
  native 0.266 s (five-run medians, regime C for EMS, native defaults for MiniSat).
  Rung reachability here depends on runtime speed as well as search. MiniSat is also usable as a second
  external UNSAT oracle alongside drat-trim.
- **Do not read `resolutions` / `peak_learnts` as a size-vs-space finding.**
  That ratio climbs by construction: `resolutions` is cumulative and unbounded
  while `peak_learnts` is pinned to the reduction schedule (since #86:
  `nClauses * 1/3` floored at 4, growing x1.1 per reduce run; the pre-#86
  schedule was `4 + 2 * reduce_runs`). It measures the DB policy, not the
  formula family. A real size-vs-space result needs proof space for a *fixed*
  refutation, not a policy-capped high-water mark.
- **Keep public reduction independent of historical counters.** An earlier
  per-state active-count cache bought **4.4%** at 4x4 in the then-current VM
  regime (429.2s -> 410.4s), but broke the hand-built `reduce_state` in
  `tests/test_solver.eigs`. The 2026-09-10 regime-C 4x4 production AOT profile
  puts the repeated scan at 36% inclusive, so `cdcl_step` checks its existing
  cumulative `stats.learnts - stats.learnt_deleted` before calling the reducer. This
  identity applies to sessions created by `cdcl_begin`: each learnt addition
  and deletion updates those counters, and compaction only removes clauses
  already counted as deleted. `reduce_learnt_db` and `count_active_learnts`
  still derive from the arrays for public callers and hand-built states.
  `tests/test_active_learnts.eigs` independently scans after every budget-1
  step and requires deletion, compaction and subsequent learnt additions;
  it also derives the exact reduction trigger from the prior arrays, new
  learnt count and prior limit, checking equality and strict crossing.
  Full result fields and proof text must match the one-shot API, but that
  comparison alone cannot catch a schedule error shared by both APIs.
- **Long-run caps need margin, not point estimates.** 4x5 closed at 6,285s
  against a 5,400s cap — missed by under 15 minutes and banked nothing but a
  bound. A case that nearly closes banks exactly as little as one that never
  started. Prefer one case with generous headroom over several that each nearly
  finish.

Honest ceiling: measurement bounds proof size from *above*. Every result that
matters in proof complexity is a lower bound, and those are theorems. This
instrument validates that a family behaves as theory predicts and falsifies
"that family is easy" claims — it does not settle anything.

## Current state

CDCL working with watched literals, learnt-clause activity and
locked-clause protection, lazy + eager reduction, geometric and Luby
restarts, saved-phase polarity, MiniSat-style activity heap,
LBD-based (Glucose-style) clause management, and budgeted, resumable
CDCL sessions (`cdcl_begin`/`cdcl_step`) from which the one-shot solve
is re-derived (`lib/solver.eigs` is composition-free). The benchmark
surface is mature — most current work is data-driven decisions out of
`docs/EIGENSCRIPT_FEEDBACK.md`.

## Gotchas

- `gmon.out` is gprof output from past profiling — don't commit it.
- `benchmarks/runs/*` is ignored on purpose (machine-local trend logs).
- The bench surface is large; don't add modes silently — update the
  README mode table when adding one, and decide up-front which
  pressure surface it isolates.
- Don't compare bench numbers across hosts; the README's pressure
  inventory is meaningful, the absolute milliseconds are not.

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
