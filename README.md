# EigenMiniSat

[![CI](https://github.com/InauguralSystems/EigenMiniSat/actions/workflows/ci.yml/badge.svg)](https://github.com/InauguralSystems/EigenMiniSat/actions/workflows/ci.yml)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/InauguralSystems/EigenMiniSat/badge)](https://securityscorecards.dev/viewer/?uri=github.com/InauguralSystems/EigenMiniSat)
[![tag](https://img.shields.io/github/v/tag/InauguralSystems/EigenMiniSat?label=version)](https://github.com/InauguralSystems/EigenMiniSat/tags)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

EigenMiniSat is a MiniSat-targeted SAT solver and benchmark suite written in
EigenScript. The point is twofold:

- port a well-known working solver toward MiniSat-style CDCL
- create repeatable benchmarks that expose EigenScript language/runtime gaps

Stress paths should not hide EigenScript gaps with local bypasses. When a
possible workaround is useful, EigenMiniSat should keep it as a comparison
benchmark and turn the pressure into a root or library decision.

It started from a correct DPLL baseline with DIMACS parsing, fixtures, and
generated benchmark families. Watched literals, clause activity, VSIDS-style
variable ordering, learnt clauses, and database reduction have since landed
(see Scope below).

## Usage

**Prerequisite for proof checks:** `tests/run_proof_check.sh` requires
`drat-trim`. Install it with
`git clone --depth 1 https://github.com/marijnheule/drat-trim /tmp/drat-trim && cc -O2 -o /tmp/drat-trim/drat-trim /tmp/drat-trim/drat-trim.c`,
then put it on `PATH` or set `DRAT_TRIM=/tmp/drat-trim/drat-trim`. A missing
checker is reported as `SKIP: drat-trim not installed` with exit status 3.

```bash
../EigenScript/src/eigenscript minisat.eigs tests/fixtures/simple_sat.cnf
../EigenScript/src/eigenscript minisat.eigs --watched tests/fixtures/simple_sat.cnf
../EigenScript/src/eigenscript minisat.eigs --persistent tests/fixtures/simple_sat.cnf
../EigenScript/src/eigenscript minisat.eigs --cdcl tests/fixtures/simple_sat.cnf
../EigenScript/src/eigenscript minisat.eigs --gf2 tests/corpus/xor_ladder_sat.cnf
../EigenScript/src/eigenscript minisat.eigs --bench --size 1
../EigenScript/src/eigenscript minisat.eigs --restart-bench --size 1
../EigenScript/src/eigenscript minisat.eigs --phase-bench --size 1
../EigenScript/src/eigenscript minisat.eigs --heuristic-bench --size 1
../EigenScript/src/eigenscript minisat.eigs --copy-bench --size 1
../EigenScript/src/eigenscript minisat.eigs --storage-bench --size 1
../EigenScript/src/eigenscript minisat.eigs --metadata-bench --size 1
../EigenScript/src/eigenscript minisat.eigs --parse-bench --size 1
../EigenScript/src/eigenscript minisat.eigs --scan-parse-bench --size 1
../EigenScript/src/eigenscript minisat.eigs --diagnostic-bench --size 1
../EigenScript/src/eigenscript minisat.eigs --file-bench --size 1
../EigenScript/src/eigenscript minisat.eigs --corpus-bench [--manifest tests/corpus/manifest.txt]
../EigenScript/src/eigenscript minisat.eigs --random-bench --size 1
../EigenScript/src/eigenscript minisat.eigs --proof-bench --size 1
../EigenScript/src/eigenscript minisat.eigs --cdcl --proof out.drat tests/corpus/pigeonhole_4_3.cnf
tests/run_smoke.sh
tests/run_proof_check.sh
benchmarks/run_trends.sh quick 1
benchmarks/run_trends.sh evidence 2 /tmp/eigenminisat-evidence.log
benchmarks/summarize_trend.sh /tmp/eigenminisat-evidence.log
```

The CLI prints MiniSat-like `s SATISFIABLE` or `s UNSATISFIABLE` lines for CNF
files, plus baseline counters. Benchmarks print `scan`, `watched`,
`persistent`, and `cdcl` lines per generated case with elapsed milliseconds,
variable count, clause count, decisions, propagations, and conflicts. The CDCL
line also reports learnt clauses, backjumps, conflict-resolution steps, variable
activity bumps/decays, heap operation counters, and learnt-clause database
counters. CDCL output also includes restart and phase-saving counters.
The experimental GF(2) arm is off by default. `--gf2` enables CMS09-style
recognition of complete XOR clause sets through arity 8 and prints the number
of XORs and their clause coverage. It reduces those XORs to RREF, immediately
answers on `0 = 1`, and otherwise adds implied units and equivalences before
the existing solver runs. The `certificate=` field says
what backs the answer: `certified` means `--cdcl --proof` wrote a DRAT file that
refutes the input CNF, `uncertified` means the refutation rests on elimination
(`0 = 1`, or derived clauses the CNF does not contain) so no DRAT file is
written, `none` means no proof was recorded, and `model-verified` means the SAT
model was checked against the original clauses. For a checkable proof of an
`uncertified` answer, rerun without `--gf2`. `tools/xor_census.sh` reports
the manifest-derived corpus population and the registered positive and
negative controls.
Clause-store counters show store-to-list copies, store-native conflict-analysis
scans, any remaining analysis list rebuilds, and direct compaction copies.
Compaction counters show when deleted learnt clauses are deferred or physically
removed, how many deleted clauses remain pending, and when watch lists are rebuilt.
`--restart-bench` compares the default geometric CDCL restart schedule with a
Luby schedule on the same generated cases and reports restart budgets, restart
indexes, cancellations, compaction, and elapsed milliseconds.
`--phase-bench` compares saved phase decisions with fixed positive and fixed
negative polarity on the same generated cases, reporting phase save/flip and
positive/negative decision counters.
`--heuristic-bench` sweeps combined restart and polarity policies across
pigeonhole, complete-graph coloring, and XOR pressure cases, then prints
per-policy counters plus per-case decision/conflict/restart ranges.
`--copy-bench` runs conflict-heavy generated cases through tight restart and
polarity policies, then reports store-to-list copy, store-native analysis scan,
remaining analysis rebuild, deferred compaction, watch-table rebuild, and direct
compaction-copy counters for deciding whether clause references should
stay local or become an EigenScript root primitive. It includes larger evidence
cases and lazy no-physical-compaction variants beside the default deferred
policy so larger cases can expose the copy/rebuild tradeoff directly. Summary
delta lines compare deferred and lazy maxima for compaction copies, watch
rebuilds, pending deleted clauses, and trail replays.
`--storage-bench` builds a solver-local clause-store adapter beside the
existing list-of-lists representation and compares list scanning, arena build,
flat scanning, adapter-mediated access, CDCL-style watch seeding,
reconstruction, deletion compaction, and reason-reference remapping costs. It
also prints per-case adapter overhead deltas for scan, watch seeding, and
compaction before treating arena pressure as a root request. Inline adapter
scan and watch-seeding rows use the same clause-store shape without helper
calls in the hot literal loop, separating data-shape pressure from helper-call
pressure.
`--metadata-bench` builds synthetic learnt-clause pressure, runs database
reduction, compacts deleted clauses, then runs repeated learnt-churn waves with
pinned reason references. It reports allocation, deletion, locked-clause, watch
rebuild, reason remap, direct compaction-copy, and trail replay counters
without needing a larger external CNF.
`--parse-bench` emits larger generated DIMACS fixtures, parses the generated
text back through the DIMACS parser, then solves the parsed clauses with CDCL.
`--scan-parse-bench` compares the current split/trim parser, a
character-scanning parser that shares the same diagnostics and output shape,
and C-backed token paths built on EigenScript `scan_int_tokens` and
`scan_ints`. The `scan_int_tokens` path keeps token text/spans while adding
integer validity and value metadata for diagnostics. The `scan_ints` path is
intentionally for validated DIMACS-style input and benchmark pressure.
`--diagnostic-bench` feeds malformed DIMACS text into the split/trim,
character-scanning, and token-span diagnostic parsers and reports error counts,
diagnostic text lengths, and checksums.
`--file-bench` writes the same generated fixtures through EigenScript temp-file
I/O, reparses them with `parse_dimacs_file`, removes the temp file, then solves
the parsed clauses with CDCL.
`--corpus-bench` loads checked-in DIMACS files from a pipe-delimited manifest.
The default corpus covers comments, multiline clauses, multi-clause lines,
graph coloring, pigeonhole, wide clauses, and parity/XOR SAT/UNSAT instances.
It also includes a small vendored structural corpus under
`tests/corpus/vendor/` with provenance notes for larger self-contained pressure.
`tests/check_corpus_diversity.py` normalizes every manifest formula and rejects
identical clause sets assigned to different families.  The two odd-wheel
coloring fixtures are regenerated with
`python3 tests/generate_graph_coloring_corpus.py`.
For each case it compares split/trim parsing, character scanning,
integer-aware token spans, and the C-backed `scan_ints` path before solving
with CDCL.
`--random-bench` generates random 3-SAT instances at the hard phase-transition
clause/variable ratio and solves them with CDCL, reporting per-case SAT/UNSAT
status and solver counters for search pressure on unstructured input.
`--proof-bench` measures the *shape* of the refutation rather than the time to
find it. On an UNSAT instance CDCL emits a resolution refutation — conflict
analysis is resolution and the learnt-clause sequence is the proof — so the run
reports three axes together: size (`size_resolutions`, `size_learnt_lits`,
`size_learnts`), clause space (`space_peak_learnts`, the high-water mark rather
than the surviving count), and depth (`depth_max_level`). Each family is a
ladder so growth is visible in one run, and a `proof ladder` summary line gives
the per-step size ratios. The three axes trade against each other, so a policy
that wins on size can lose on space — that tradeoff is the point of the mode
and a conflicts-only view hides it. Not part of `tests/run_smoke.sh`: the hard
families cost seconds per solve, so it runs as its own CI step (~18s at size 1).

## Proofs and the UNSAT oracle

A SAT answer self-verifies — check the model against the clauses. An UNSAT
answer has nothing to check it, so a bug that over-prunes the search reports
`s UNSATISFIABLE` and the whole suite still passes. `--proof` closes that hole:

```bash
../EigenScript/src/eigenscript minisat.eigs --cdcl --proof out.drat problem.cnf
drat-trim problem.cnf out.drat        # require rc 0 AND its s VERIFIED verdict
```

The emitted DRAT proof is one line per learnt clause plus a final empty clause,
and `drat-trim` — which shares no code with this solver — checks it
independently. `tests/run_proof_check.sh` runs this across the UNSAT corpus in
CI, including a planted-fault case that removes lemmas from a valid proof and
requires the checker to *reject* it. Without that negative control, a
misconfigured checker would pass everything.

Proof recording is additions-only, with no `d` deletion lines. Deletions are a
checker-speed optimization and never a soundness requirement: withholding them
leaves the checker with a superset of our clauses, which can only make a RUP
check succeed, never fail. Verification requires exit status 0 and exactly one
`s VERIFIED` status after splitting output on both CR and LF. `s TIMEOUT`, any
`MEMOUT`, `s NOT VERIFIED`, and missing or ambiguous verdicts all fail closed.
The CR split matters because line-anchored greps do not see drat-trim's
CR-prefixed verdict.

[`benchmarks/compare_native.py`](benchmarks/NATIVE_TIMING.md) compares a prebuilt
EMS AOT executable with native MiniSat on validated identical CNFs: five external
process wall samples, median/range, policy labels and binary/source provenance.
An optional second AOT executable joins the same schedule for measured A/B work.
Its explicit certificate-validation mode keeps the 3x3/4x4 VM anchors and uses
DRAT proofs or checked SAT models for larger rungs, with separate evidence labels
and bounded proof-off pilots before timing.

`benchmarks/run_trends.sh` records selected pressure outputs to ignored
timestamped logs under `benchmarks/runs/`. The default `quick` profile runs
solver tests, metadata compaction, copy pressure, scan parser comparison, and
the manifest corpus plus clause storage pressure. The `evidence` profile adds
generated fixture parse/text-build pressure and malformed-DIMACS diagnostics,
defaults to size `2` for bounded larger-case pressure, then appends a compact
summary of copy, metadata, storage, parser, diagnostic, corpus, and text-build
totals plus decision flags and active candidate-decision rows, including
whether the root-backed text builder beat repeated concat on that run; the
`full` profile runs every benchmark mode.
`docs/EIGENSCRIPT_FEEDBACK.md` tracks which benchmark pressure points currently
look like EigenScript root/runtime candidates, standard-library candidates, or
EigenMiniSat-local work.

## Scope

Current:

- DIMACS CNF parsing
- DPLL with unit propagation
- MiniSat-style literal encoding for watch-list indexing
- watched-literal propagation path for correctness and benchmark comparison
- persistent watched trail/backtracking path
- first CDCL path with reason/level arrays, learnt clauses, and backjumping
- budgeted, resumable CDCL sessions (`cdcl_begin`/`cdcl_step`) for
  cooperative hosts; the one-shot solve is re-derived from them
- EigenScript stdlib integer vectors for fixed CDCL reason, level, phase, and
  heap-position state
- MiniSat-style variable activity and a binary heap order structure for CDCL
- learnt-clause metadata, activity, locked-clause protection, and lazy reduction
- saved/fixed phase polarity benchmarks, geometric restarts, and Luby restart benchmarks
- combined restart/polarity heuristic stress benchmarks
- conflict-copy pressure benchmarks over clause-store CDCL counters
- larger copy-pressure evidence cases with deferred-vs-lazy delta summaries
- eager deleted-clause compaction with reason remapping and watch rebuild/replay
- flat clause arena benchmark for compact clause/vector storage pressure
- solver-local clause-store adapter for clause references, watch seeding, and
  compaction mapping pressure
- CDCL propagation, conflict analysis, learnt insertion, reduction, and
  compaction over the solver-local clause-store adapter
- store-native CDCL conflict analysis over clause references
- deferred CDCL clause-store compaction with watch-table rebuild and trail replay
- lazy CDCL compaction policy for no-physical-compaction benchmark comparisons
- clause-store copy/native-scan/rebuild counters for conflict analysis and
  direct compaction-copy pressure
- synthetic learnt metadata compaction and churn benchmark pressure
- larger generated DIMACS fixture families for parser and scale pressure
- file-backed generated DIMACS fixtures for write/read/temp cleanup pressure
- manifest-driven DIMACS corpus fixtures for real file-shape coverage
- small vendored structural corpus fixtures with provenance notes
- lightweight trend runner for repeatable pressure snapshots
- evidence trend profile for bounded larger-case decision runs
- active candidate-decision rows in evidence summaries
- root-pressure feedback ledger for EigenScript/std-lib/local decisions
- DIMACS parser diagnostics for header/count/token problems
- character-scanning DIMACS parser comparison path
- malformed DIMACS diagnostic benchmark pressure
- C-backed `scan_ints` DIMACS parser comparison path
- fixture correctness tests
- generated benchmark families
- random 3-SAT generator at the phase-transition ratio for search pressure

Next:

- EigenScript #366 (hot accessor-call overhead) is fixed upstream by the
  frameless leaf-accessor call path (PR #367, −62% helper-call overhead
  here); pinned-runtime numbers re-recorded on v0.24.0 (2026-07-03, n=5
  size 3): chain-unsat-240 helper-scan overhead median 0.616ms — the
  leaf-accessor fast path holds at the pin (details in
  docs/EIGENSCRIPT_FEEDBACK.md)
- keep deferred compaction as the solver default — the deferred-vs-lazy
  decision closed for deferred on size-2/3 wall-clock evidence
  (`docs/EIGENSCRIPT_FEEDBACK.md`)
- follow `decision_candidate` rows from evidence summaries when choosing the
  next solver-local, standard-library, or root/runtime experiment
- add true third-party CNF files only when provenance and size are suitable for
  routine local validation

## EigenScript Pressure

This repo is expected to stress:

- hot integer/list loops
- signed DIMACS literal conversion to MiniSat-style encoded literal indexes
- mutable list and dict state
- recursive search and backtracking
- parser/string throughput for DIMACS
- heap and queue library candidates, including pop/reinsert churn
- allocator behavior under clause metadata, learnt churn, and lazy deletion
- phase-saving and fixed-polarity decision churn across CDCL cases
- restart cancellation and phase-saving churn across repeated backtracking
- combined restart/polarity option sweeps across branch-heavy cases
- conflict-heavy copy pressure across tight restart and polarity policies
- restart schedule arithmetic and option plumbing for geometric/Luby comparison
- clause compaction, watch-table rebuild, and trail-replay overhead
- no-physical-compaction comparison pressure
- flat clause arena build/scan/reconstruct/watch-seeding/compaction pressure
- clause-store adapter lookup, watch seeding, and compaction mapping overhead
- per-case clause-store adapter overhead deltas
- inline-vs-helper clause-store overhead deltas
- helper-mediated hot paths preserved as stress surfaces
- CDCL clause-store propagation and conflict-analysis access patterns
- store-to-list copy counts, store-native analysis scans, remaining
  conflict-analysis rebuild literals, and direct compaction-copy literals
- deferred deleted-clause pressure and pending deleted clauses
- synthetic learnt-clause allocation, deletion, compaction, and churn pressure
- generated DIMACS string throughput and parse-token allocation
- temp-file write/read/remove overhead around parser throughput
- parser robustness across checked-in DIMACS formatting variants
- manifest parsing and corpus-family metadata plumbing
- repeatable trend-log capture without committing machine-local run output
- parser diagnostic overhead while validating larger CNF input
- malformed parser diagnostic text allocation and consistency checks
- character-at-a-time scanner overhead versus split/trim tokenization
- C-backed integer scan throughput versus EigenScript-side clause assembly
