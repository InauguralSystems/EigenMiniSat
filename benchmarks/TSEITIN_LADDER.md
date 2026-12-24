# Tseitin torus ladder — pre-registration

Registered **2026-07-29 ~11:10 CDT, before any ladder data was collected.**
Predictions below are committed ahead of the run so the result can falsify
them. Do not edit the predictions after reading results — append an outcome
section instead.

> **2026-12-24:** version 0.2.0 replaced the solver. Its counters are **regime
> D**, in the [last section](#regime-d-version-020). Everything before that
> section is about earlier versions; commit 4a360f0 is the last one that has
> their options and scripts. Two corrections for all of them: `max_level`, which
> the text calls depth, is the deepest decision level of the search and not the
> depth of a refutation. And the lower bound for tori is not Urquhart's (1987),
> which is for formulas on expander graphs, and a torus is none. A torus holds a
> square grid of its smaller side, and the formula on an n x n grid needs
> refutations of size 2^Omega(n) (Dantchev and Riis, FOCS 2001). So the bound
> 2^Omega(min(rows, cols)) and the two axes below stand.

> **2026-07-30:** every counter in this document up to the *Post-soundness-fix
> status* section at the bottom was measured on the pre-fix solver (#74,
> `clause_locked`). Read that section before comparing against any number here.

> **2026-08-11 — READ THIS FIRST.** This document is chronological and its
> counters span **three regimes**, not counting regime D: A
> (pre-`clause_locked`), B (ALL-OLD: post-`clause_locked`, pre-#84/#85/#86),
> and C (the defaults from then until 0.2.0). A figure's
> section position is NOT a reliable regime label. The regime table and the
> record of A to C live in **"Re-measurement complete — 2026-08-11"**, before
> the last section; the flat 4x4→4x5 multiplier alone is x5.77 (A), x5.06 (B), or
> x1.42 (C) depending on regime. Cite nothing from the middle of this document
> without checking that section.

## What is being measured

Resolution refutation size, clause space, and depth for Tseitin formulas over
a `rows x cols` toroidal grid with odd total charge (UNSAT). CDCL emits a
resolution refutation, so `resolutions` / `learnt_lits` are proof-size
measurements, `peak_learnts` is clause space, `max_level` is depth.

Tseitin refutations require size `2^Omega(e)` where `e` is the graph's
expansion (Urquhart 1987). For an `r x c` torus the expansion is governed by
`min(r, c)`. That gives two distinct axes, and separating them is the point of
this ladder:

- **Expansion axis** — the square cases `3x3, 4x4, 5x5`. This is where the
  exponential is claimed to live.
- **Fixed-expansion axis** — `4x4, 4x5, 4x6, 4x7`. The formula grows while
  `min(r,c)` stays at 4, so hardness should grow much more slowly.

## Prior measurements (already banked, this box)

*(REGIME A — pre-`clause_locked`; superseded twice, see the header note.)*

| case | resolutions | conflicts | wall |
|---|---|---|---|
| 3x3-odd | 1,974 | 673 | ~1.7s |
| 4x4-odd | 95,516 | 27,388 | ~450s |

3x3 → 4x4 is **x48 in resolutions** for one step of the expansion axis.
Reference for the cheap axis, measured at rows=3: 3x3 → 3x4 → 3x5 → 3x6 gave
resolutions 1,974 → 5,008 → 6,747 → 11,888 (x2.5, x1.3, x1.8).

## Ladder and caps

Ordered cheap-and-certain first, with 5x5 placed early enough to get real time.

| order | case | cap |
|---|---|---|
| 1 | 4x4 | 30 min (re-confirm the banked number) |
| 2 | 4x5 | 90 min |
| 3 | 5x5 | 6 h |
| 4 | 4x6 | 3 h |
| 5 | 4x7 | 3 h |

## Predictions

1. **Expansion axis stays exponential.** 5x5 resolutions `>= 20x` the 4x4
   figure, i.e. `>= ~1.9M`. A 5x5 result within ~5x of 4x4 falsifies the claim
   that `min(rows,cols)` is the hardness axis — suspect the generator (is the
   charge actually odd? are all four incident edges distinct?) before
   suspecting Urquhart.
2. **Fixed-expansion axis is much flatter.** Each 4xN → 4x(N+1) step multiplies
   resolutions by roughly 1.3x–5x, matching the rows=3 reference. A step above
   ~20x would mean the rectangular axis is also exponential and the
   two-axis story is wrong.
3. **Space grows far slower than size.** `peak_learnts` grows sub-linearly in
   `resolutions` — the learnt-DB reduction bounds it. If `peak_learnts` tracks
   `resolutions` proportionally, clause-DB reduction is not doing its job and
   that is a solver finding, not a proof-complexity one.
4. **5x5 may not finish.** Extrapolating x48 on size and the observed
   ~265x wall-clock blowup from 3x3 → 4x4, 5x5 plausibly exceeds the 6h cap.
   A capped result is still a result: the progress trajectory
   (conflicts vs elapsed) is banked either way and bounds the answer from
   below.

## Where results land

`~/eigenminisat-runs/tseitin-ladder/` — **never `/tmp`**, which this box wipes
on its daily ~05:57 reboot.

- `banked.log` — one `DONE` / `TIMEOUT` / `KILLED` line per case: the record.
- `results.log` — full driver history including every attempt.
- `<case>.log` — per-case progress trajectory, accumulated across attempts.

## Operational notes

- `benchmarks/run_tseitin_ladder.sh` is **resumable and idempotent**: cases
  already in `banked.log` are skipped, so re-running after the daily reboot
  continues the ladder. Re-running is always the correct recovery action.
- A `@reboot` cron entry relaunches it automatically after the daily reboot.
- A `flock` guard prevents the cron resume from racing a manual run — this is
  a 4GB box and the ladder must be the only heavy job.
- Progress lines are emitted every 300s with `stdbuf -oL`, so a case killed
  mid-run still leaves a conflicts-vs-time trajectory instead of nothing.
- Proof (DRAT) recording is deliberately **off** for this ladder: proofs buffer
  whole in memory and a multi-million-step refutation would exhaust RAM.

## Amendment 1 — 2026-07-29 12:50 CDT (mid-run, operational only)

Recorded while the run is in progress, before any conclusion is drawn.
**No prediction above is edited.** Only a timeout cap changed; a cap is an
operational parameter, not a hypothesis, and 4x5 produces the same number
whenever it is produced.

**What happened.** 4x4 closed in 429s (95,516 resolutions, matching the
previously banked figure exactly through the budgeted-session path). 4x5 then
**exhausted its 90-minute cap without closing**, having reached 452,569
resolutions at 4,959s and still climbing.

**Consequence for the schedule.** The 4xN axis is materially slower at
`min = 4` than the rows=3 reference suggested, so the 3h caps on 4x6 and 4x7
are near-certain to time out as well. That would spend ~6h producing lower
bounds on the *cheap* axis while 4x5 — the case that actually tests
prediction 2 — stays unmeasured.

**Change.** `benchmarks/tseitin_second_pass.sh` waits for the first pass to
release the ladder lock and re-runs **4x5 with a 4.5h cap** in the idle window
before the ~05:57 reboot. Nothing else is altered.

**Standing of prediction 2 as of this amendment.** Predicted band was
1.3x-5x per 4xN step, with ~20x set as the falsification threshold. Observed
so far: `>= 4.74x` and *unfinished*, so this is a lower bound, not a
measurement. The narrow band will be exceeded; whether the two-axis story
breaks depends on where 4x5 actually lands, and a lower bound cannot settle
that. This is exactly why the cap was raised rather than the prediction
reworded.

**Standing of prediction 1.** Unaffected, and note that a *timeout* can still
confirm it: prediction 1 is a `>=` claim (5x5 `>=` ~1.9M resolutions), so a
5x5 that exceeds that figure without closing confirms it from below. Only a
5x5 that closes *small* could falsify it.

## Amendment 2 — 2026-07-29 18:50 CDT (mid-run, operational only)

Again: **no prediction above is edited.** Only the remaining schedule changes.

**State after the first pass.**

| case | resolutions | wall | status | ratio vs 4x4 |
|---|---|---|---|---|
| 4x4 | 95,516 | 429s | DONE | — |
| 4x5 | >= 452,569 | >5,400s | TIMEOUT | **>= 4.74x** |
| 5x5 | >= 1,194,575 | >21,600s | TIMEOUT | **>= 12.5x** |

**Both registered ratio predictions are unresolved, and neither is confirmed.**
5x5 reached only 12.5x against a `>= 20x` prediction, so prediction 1 is *not*
confirmed from below the way Amendment 1 hoped — it needs ~1.9M and stopped at
1.19M. Observed steady rates: 4x5 ~91 resolutions/s, 5x5 ~57 resolutions/s.

**My time estimates in the original registration were wrong by roughly 5-10x.**
Stating that plainly rather than quietly re-tuning: the caps were set from a
3x3->4x4 extrapolation that badly underestimated how the per-conflict cost
grows with the formula. That estimation error, not the hardware, is what cost
this run its headroom.

**Change.** 4x6 was killed mid-run (strictly harder than a 4x5 that could not
close in 90 min, so a guaranteed timeout), 4x7 dropped, and the whole
remaining window given to **4x5 alone with a 9.5h cap** (18:50 -> 04:20,
leaving buffer before the ~05:57 reboot). The `@reboot` cron now resumes the
same single-case plan.

**Why 4x5 and not 5x5**, given ~10.9h left and only room for one:
- A closed case is a **measurement**; every other outcome is a bound. 4x5 is
  by far the likeliest of the remaining cases to close, so it is the only
  route to a second real number tonight.
- Prediction 2 is the claim most likely to be *wrong* — the whole two-axis
  framing rests on the rectangular axis being flat, and at `>= 4.74x` it is
  already leaving the predicted 1.3x-5x band. Testing your own weakest claim
  beats adding support to the stronger one.
- 5x5 would need ~9.25h from scratch just to cross 1.9M (the search is
  deterministic, so a shorter re-run only re-treads the same trajectory and
  banks nothing new). That would buy a one-directional bound instead of a
  measurement.

**Left open, and worth a follow-up run:** 5x5's `>= 12.5x` sits well below the
48x measured for 3x3 -> 4x4. If 5x5's true ratio lands near 15-25x, the
expansion-axis multiplier is *decreasing*, which contradicts the rising-
multiplier pattern pigeonhole shows. This ladder cannot settle that on this
hardware — it needs either much more time or a faster runtime.

# Outcome

Banked 2026-07-29 20:40 CDT. Written after the predictions above, which are
unedited. **5x5 is still running** — see the open item at the end.

## Measurements (closed cases only)

| case | vars | clauses | resolutions | conflicts | learnt_lits | peak_learnts | max_level | wall |
|---|---|---|---|---|---|---|---|---|
| 3x3 | 18 | 72 | 1,974 | 673 | 3,557 | 143 | 11 | 1.7s |
| 4x4 | 32 | 128 | 95,516 | 27,388 | 208,781 | 832 | 20 | 429s |
| 4x5 | 40 | 160 | 551,098 | 135,285 | 1,109,225 | 1,619 | 27 | 6,285s |

## Prediction 2 — band missed, core claim CONFIRMED

Predicted 1.3x-5x per fixed-expansion step, with ~20x as the falsification
threshold. **Measured 4x4 -> 4x5 = 5.77x.**

The narrow band is missed (5.77 > 5), so the prediction as stated is wrong at
the margin. The claim it was testing survives cleanly: 5.77x is nowhere near
the 20x that would mean the rectangular axis is also exponential.

**The axis separation is real and now measured on both sides with closed cases:**

> **REGIME A** (pre-`clause_locked`). The x48.4 / x5.77 pair below is correct
> *for this regime* — 95,516/1,974 and 551,098/95,516 — and is not
> interchangeable with the x52.3 / x5.06 pair quoted later (regime B) or the
> x20.2 / x1.42 pair from the re-measurement (regime C). The "8.4x steeper"
> claim in this section was retracted 2026-07-30 on methodological grounds; see
> the retraction below.

| axis | step | multiplier |
|---|---|---|
| expansion (`min(r,c)` grows) | 3x3 -> 4x4 | **x48.4** |
| fixed-expansion (formula grows) | 4x4 -> 4x5 | **x5.77** |

The expansion axis is **8.4x steeper per step**. That is the ladder's central
result and it holds.

## Prediction 3 — CONFIRMED

Space grows far slower than size; the size/space ratio climbs steadily, so
learnt-DB reduction is bounding clause space rather than letting it track proof
size.

| case | resolutions | peak_learnts | size/space |
|---|---|---|---|
| 3x3 | 1,974 | 143 | 14 |
| 4x4 | 95,516 | 832 | 115 |
| 4x5 | 551,098 | 1,619 | 340 |

## Prediction 4 — correct

5x5 did exceed its 6h cap, and the trajectory bounded it from below as designed.

## Calibration lesson

4x5 closed at **6,285s** against an original cap of 5,400s — it missed by
**884 seconds, under 15 minutes.** The first cap was within ~15% of sufficient
and still produced nothing but a bound. Two things follow for future long runs
on this box: budget caps with a real margin rather than a point estimate, and
prefer one case with generous headroom over several that each nearly finish.
A case that nearly closes banks exactly as little as one that never starts.

## Open: prediction 1

Unresolved. 5x5 needs `>= ~1.9M` resolutions to confirm; the 6h attempt reached
1,194,575 (`>= 12.5x`) without closing. Relaunched 2026-07-29 20:35 with an
8.5h cap. Outcomes:

- closes anywhere `>= 1.9M` -> prediction 1 confirmed
- closes below `~1.9M` -> prediction 1 **falsified**, and the expansion-axis
  multiplier is *decreasing* (48.4x then under 20x), which would contradict the
  rising-multiplier pattern pigeonhole shows and is the more interesting result
- times out again -> bound tightens toward ~18x, still unresolved

Note the asymmetry: a timeout can confirm this prediction but cannot falsify
it. Only a closed 5x5 can do that.

## Prediction 1 — UNRESOLVED (final, 2026-07-30 05:05)

5x5 timed out again at the 8.5h cap: **1,549,543 resolutions = 16.22x**, short
of the `>= 20x` threshold by 360,777. Not confirmed, not falsified. Two
attempts totalling 14.5h of compute produced only a lower bound, and because
there is no single-solve resume the second attempt re-derived the first
attempt's entire trajectory before adding anything.

| attempt | cap | reached | ratio |
|---|---|---|---|
| 1 | 6h | 1,194,575 | >= 12.5x |
| 2 | 8.5h | 1,549,543 | >= 16.22x |

### Root cause of every bad estimate this run: the rate decays

Measured on attempt 2 — resolutions/s falls by half over the run as the learnt
database grows:

| elapsed | resolutions | rate |
|---|---|---|
| 0.4 h | 157,860 | 76 res/s |
| 1.3 h | 400,993 | 65 res/s |
| 2.6 h | 660,221 | 52 res/s |
| 4.4 h | 980,865 | 45 res/s |
| 6.3 h | 1,267,570 | 39 res/s |
| 8.4 h | 1,549,543 | 35 res/s |

Every projection made during this run extrapolated an early-phase rate and
therefore overshot — three times, in the same direction, for the same reason.
**Any cap or ETA for this workload must assume a decaying rate.** A linear
extrapolation from the first hour is worthless. If 5x5's true size is near the
48x that 3x3 -> 4x4 showed (~4.6M resolutions), finishing it in the
interpreter needs on the order of 40h, not one night.

### What should have been done first

1. **Probe before scheduling.** A 10-minute run measuring rate *and its decay*
   would have shown 5x5 was out of reach and collapsed the five-case ladder
   into one decision. Instead the whole schedule was extrapolated from a single
   data point (3x3 -> 4x4).
2. **Check that a timeout is recoverable before relying on timeouts.** The
   design leaned on "a capped case still yields a trajectory." True, but nearly
   worthless: with no resume the trajectory cannot be extended, only
   re-derived. That makes cap sizing a bet-the-run decision rather than a
   hedge, and it was sized as though it were a hedge.
3. **Question the runtime instead of accepting it.** "The square axis goes
   intractable under the interpreter" was recorded as a *finding* and then a
   night was spent confirming it, while `ouroboros/aot` exists. Fixing the
   instrument comes before spending nights measuring around it.

### Recommended next step — not another night of interpreter 5x5

Either of these before any further 5x5 attempt:

- **AOT feasibility probe** (`ouroboros/aot`): can the solver be compiled, and
  what is the real speedup on this workload? If it lands anywhere near the
  order of magnitude the AOT path has shown elsewhere, 5x5 becomes a
  single-session run rather than a multi-day one.
- **Serializable CDCL session state.** `cdcl_begin`/`cdcl_step` is already a
  checkpoint mechanism in every respect except that the session cannot be
  written to disk and reloaded. With that, a capped run resumes instead of
  restarting, and long-run cap sizing stops being load-bearing.

The ladder's central result (axis separation, x48.4 vs x5.77) does not depend
on 5x5 and stands. *(2026-08-11: those are regime-A figures, and the "8.4x
steeper" reading of them is retracted immediately below; the separation itself
was later re-confirmed under regime C — see the final section.)*

# Adversarial review — 2026-07-30

Review of this document's own claims. Two are withdrawn.

## F1 — RETRACTED: the axis-separation result

The "expansion axis is 8.4x steeper" headline compared **steps with unequal
variable increments**: 3x3 -> 4x4 adds 14 variables, 4x4 -> 4x5 adds 8. Part of
the x48.4 vs x5.77 gap is simply the bigger jump.

Normalised per variable:

| step | axis | +vars | ratio | per-variable |
|---|---|---|---|---|
| 3x3 -> 4x4 | expansion | +14 | x48.39 | 1.319x |
| 4x4 -> 4x5 | flat | +8 | x5.77 | 1.245x |
| 4x5 -> 5x5 | expansion | +10 | `>=`x2.81 | `>=`1.109x |

Growth per variable is **monotonically decreasing and indifferent to which axis
moved.** And the one clean single-dimension expansion step available
(4x5 -> 5x5, where `min` goes 4 -> 5) is `>=`2.81x — *lower* than the flat
step's 5.77x, i.e. currently the opposite direction.

Note the design confound: starting from a square torus you cannot raise
`min(r,c)` without adding both a row and a column, so "square cases" bundles
expansion with a double-size jump. The step that breaks the confound is a
**size-matched pair: 4x6 (48 vars, min=4) vs 5x5 (50 vars, min=5)**. 4x6 was
killed mid-run as "more of the same on the cheap axis" — that judgement
destroyed the control for the headline claim.

**Status: the two-axis story is unsupported by this data.** Prediction 2's
falsification threshold (20x) still was not crossed, so nothing here shows the
rectangular axis *is* exponential either. The question is open, and 4x6 is the
cheapest experiment that would move it.

## F2 — WITHDRAWN: prediction 3 was vacuous

"Space grows sub-linearly in size" is true but says nothing about Tseitin.
`resolutions` is cumulative and unbounded; `peak_learnts` is pinned to the
reduction schedule — `learnt_limit` starts at 4 and grows +2 per reduce run, so
`peak_learnts ~= 4 + 2 * reduce_runs` (143, 832, 1619, 1842 imply ~70, ~414,
~808, ~919 reduce runs). The ratio climbing is a restatement of the DB policy.
A real size-vs-space result needs proof space for a *fixed* refutation.

## F3 — REFUTED (a review hypothesis, not a prior claim)

Hypothesis: the rate decay (76 -> 35 res/s) is an implementation artifact,
because `count_active_learnts` is O(total clauses) and runs every conflict.
Tested with an incrementally maintained counter: 4x4 went 429.2s -> **410.4s,
just 4.4%**, with byte-identical counters. **Refuted.** The decay is not that
scan, and the conclusion that 5x5 is out of reach under the interpreter stands.

## F4 — the O(1) counter is a bad trade regardless

It introduces an invariant only `build_cdcl_state` maintains. The hand-built
`reduce_state` in `tests/test_solver.eigs` broke instantly with "cannot compare
none and num". `count_active_learnts` derives from the arrays and needs no
invariant — worth keeping for 4%, especially with the EigenOS ROM-bundle path
constructing state independently.

## What survives the review

- **The generator is genuine.** Every edge appears in exactly two vertices'
  incident lists, every vertex has degree 4 with four distinct edges, verified
  for 3x3, 3x4, 4x4, 4x5, 5x5, 3x7, 6x4. That incidence-exactly-2 property is
  what makes XOR-ing all vertex constraints cancel every edge and leave
  `0 = sum(charges)`, so odd charge really does imply UNSAT.
- **The closed measurements**: 3x3 = 1,974, 4x4 = 95,516, 4x5 = 551,098.
- **The DRAT oracle.** Only one `add_cdcl_clause` site emits (learnt=1);
  compaction does not route through it, so there is no double-emission. With
  drat-trim verification plus the planted-fault rejection, the claim holds.
- **Pigeonhole == coloring**, refined: the CNFs are *not* byte-identical (clause
  order differs) but have identical variable and clause counts and produce
  byte-identical solver counters. Same principle, as claimed.

# Post-soundness-fix status — 2026-07-30

Every counter above this section was measured on the **pre-fix solver**: the
`clause_locked` position-0 bug (fixed in `0a9fe58`, #74) let learnt clauses
still serving as reasons be deleted, so the search trajectory — and therefore
every counter — differs under the fixed solver. The UNSAT verdicts stand (odd
charge is UNSAT by construction), but pre-fix counters must not be compared
against post-fix runs.

Post-fix re-measurements (this box, same generator, default policies):

| case | resolutions | conflicts | wall | pre-fix banked |
|---|---|---|---|---|
| 3x3-odd | 1,850 | 619 | ~2.2s | 1,974 / 673 |
| 4x4-odd | 96,733 | 27,421 | ~671s | 95,516 / 27,388 |

- Counter shifts are small (3x3 −6.3%, 4x4 +1.3% in resolutions) — the searches
  are different but the family's shape is unchanged. The 3x3 → 4x4 step is now
  **x52.3** (was x48.4).
- Wall times are single runs (counter claims need n=1; the solver is
  deterministic). The 4x4 wall (671s vs ~450s pre-fix) is not a measured
  regression claim — the fix makes `clause_locked` O(width) and the box was not
  idle; an n=5 comparison would be needed to attribute it.
- **4x5 and 5x5 were not re-measured at the time of writing** (4x5 cost 6,285s
  pre-fix, 5x5 never closed in 14.5h), and this document then treated AOT as
  the critical path for both — the AOT probe run 2026-07-30 **failed to
  compile** (`dot_assign` statement emission missing, 72 sites in
  `lib/solver.eigs`, filed as ouroboros#86).
  **Superseded 2026-08-11:** both closed on the VM under the corrected policy
  (4x5 = 47,961 in 136 s; 5x5 = 355,962 in 4.02 h) — see "Re-measurement
  complete" below. AOT was never the blocker; the #84/#85/#86 defects were.
  ouroboros#86 remains open on its own merits, but this document should no
  longer be read as putting the ladder on its critical path.
- The review's retractions (F1 axis-separation, F2 vacuous space prediction)
  are methodological and stand regardless of the counter shifts. "The closed
  measurements" listed under *What survives the review* survive only as
  pre-fix values — superseded by the table here for 3x3 and 4x4, and 4x5's
  551,098 carries the pre-fix caveat until re-measured.

## Third regime check — EigenScript #772 (v0.34.0, 2026-07-31): NO-OP at these sizes

EigenScript #772 (fixed in v0.34.0) revealed the runtime had been silently
breaking the running loop every 1e8 cumulative *in-frame* iterations, which
put every long ladder run under suspicion of a third counter regime.
Re-measured on the released v0.34.0 (tag-verified binary):

| case | resolutions | conflicts | vs post-clause_locked bank |
|---|---|---|---|
| 3x3-odd | 1,850 | 619 | **byte-identical** |
| 4x4-odd | 96,733 | 27,421 | **byte-identical** (655s wall) |

The pre-#772 cap counter reset at every call frame, and this harness solves
via `cdcl_begin`/`cdcl_step` with a 300-conflict budget per step — each step
is its own frame and stays far under 1e8 iterations, so the cap never fired
inside the ladder. **Regimes 2 and 3 coincide: the post-clause_locked bank
(2026-07-30) stands as-is on v0.34.0.** Only two counter regimes exist in
this document: pre-clause_locked (all numbers above the post-fix section)
and post-clause_locked (its table, unchanged by #772). Caveat kept: this
no-op finding is about the *stepped* harness — a monolithic solve call at 4x5+
scale on a pre-v0.34.0 runtime could still have crossed 1e8 in one frame,
so the 4x5 551,098 figure keeps its pre-fix caveat on both counts.

## Off-box control launch — 2026-07-31 (operational note, no new predictions)

The F1-retraction control (**4x6, 48 vars, min=4 vs 5x5, 50 vars, min=5**)
launched as two HF Space CPU lanes — `ems-tseitin-4x6` and `ems-tseitin-5x5`,
tag `tseitin-control-2026-07-31`, results to the private
`InauguralSystems/eigenminisat-results` dataset. Pins: EigenScript v0.34.0
(tag), EigenMiniSat 92cb48b. Harness: `benchmarks/tseitin_ladder.eigs`
(stepped sessions, progress every 300s), no cap — the calibration lesson
applied; periodic log uploads mean a killed lane still banks a bound.

**Preflight gate, run per-lane before the long case:** 3x3 and 4x4 must
reproduce the post-clause_locked v0.34.0 bank **byte-identically**
(1,850/619 and 96,733/27,421 resolutions/conflicts). Counters are the result
of record and the control compares lane counters against the devbox-banked
4x4, so cross-host counter portability is load-bearing; a preflight mismatch
kills the lane loudly and is itself a finding. Wall times from the lanes are
per-host color only and must not be compared with devbox walls.

What the control decides when both cases close: if 5x5 resolutions clearly
exceed 4x6's at matched size (~±2 vars), the expansion axis survives the F1
retraction; if they land close, the "min(r,c) is the hardness axis" story is
dead at this scale. Prediction 1's `>= 20x` threshold (>= ~1.9M resolutions
vs the 4x4 bank) also finally resolves if 5x5 closes.

## Control result — 2026-08-05: both lanes closed; the expansion axis survives

Both control lanes closed UNSAT with green preflights (3x3 and 4x4
byte-identical to the devbox v0.34.0 bank on both lanes, so every number
below is one counter regime — post-clause_locked — and directly comparable).
The 4x6 lane was then reused to re-measure 4x5 post-fix, retiring the last
pre-fix figure in the ladder.

**The post-clause_locked bank, now complete (resolutions / conflicts):**

> **REGIME: ALL-OLD** (post-`clause_locked`, pre-#84/#85/#86). Every figure in
> this table measures the old DB/heuristic policy as much as the formula family.
> Superseded for all axis conclusions by the re-measurement section at the end
> of this document — see it before citing any multiplier below.

| case | vars | min(r,c) | resolutions | conflicts | host |
|---|---|---|---|---|---|
| 3x3 | 18 | 3 | 1,850 | 619 | devbox + both lanes (preflight) |
| 4x4 | 32 | 4 | 96,733 | 27,421 | devbox + both lanes (preflight) |
| 4x5 | 40 | 4 | 489,112 | 118,082 | HF lane (supersedes pre-fix 551,098) |
| 4x6 | 48 | 4 | 3,798,224 | 695,815 | HF lane |
| 5x5 | 50 | 5 | 13,292,633 | 3,305,826 | HF lane |

**The control verdict: at matched size, min=5 costs x3.50 what min=4 costs**
(5x5 = 13,292,633 vs 4x6 = 3,798,224; 50 vs 48 vars). That is not "close" —
the expansion axis survives its retraction *as measured at this scale*. The
per-variable view that drove the F1 retraction agrees now that the control
exists: the flat step 4x5→4x6 grows x7.77 over 8 added vars (x1.29/var),
while the cross-axis step 4x6→5x5 jumps x3.50 over 2 added vars (x1.87/var).
Raising min(r,c) is the more expensive way to add variables, which is what
"expansion drives hardness" predicts and what the pre-retraction data could
not legitimately show.

**Prediction 1 — CONFIRMED under ALL-OLD; DOES NOT SURVIVE re-measurement.**
The threshold was 5x5 >= 20x the 4x4 bank (>= ~1.9M resolutions). Measured
under ALL-OLD: **x137.4**. Re-measured under the corrected policy:
**x10.51** — *below* the >= x20 threshold, so the same pre-registered
prediction fails. See "Re-measurement complete" at the end of this document.

For the axis ladder as measured under ALL-OLD: the expansion steps are
3x3→4x4 = x52.3 and 4x4→5x5 = x137.4 — the multiplier itself grows, as an
exponential-in-min(r,c) family should — while the flat steps at min=4 run
x5.06, x7.77. **The growth of the expansion multiplier is the part that does
not reproduce**; under the corrected policy the expansion multiplier *shrinks*
(x20.15 then x10.51). The axis *separation* does survive. Do not cite the
"multiplier itself grows" claim without reading the re-measurement section.

Scope kept honest: this is one family, one size point per step, an
upper-bound instrument (the solver's refutation bounds proof size from
above), and the x3.50 is a two-case comparison, not a fitted curve. It
settles what the retraction demanded settled — the size-matched control now
exists and it did not kill the axis — nothing more.

Operational notes for the next long lane: free HF Spaces auto-sleep on HTTP
inactivity (dataset polling generates none) — the 5x5 lane slept at 24.0h /
8.55M resolutions and was restarted 2026-08-02; the deterministic rerun
retraced and closed at 76.6h wall (run-1 partial preserved as
`run1-partial-24h.log` in the dataset). Keep-alive pings must target the
Space itself; a devbox cron entry (every 30 min) plus a daily monotone
frontier snapshot in the dataset is the pattern that held. Wall times above
are per-host color; counters are the record.

---

## Re-measurement complete — 2026-08-11 (#84 / #85 / #86, closes #94)

Every number above was measured under three CDCL defects that have since been
fixed, and all three change the search:

- **#84** — variable activity never rescaled, so `var_inc` saturated at 1e308 on
  conflict 13,828 and VSIDS collapsed to static lowest-index-first branching.
  3x3 (619 conflicts) ran entirely in the healthy regime; 4x4 (27,388) spent
  most of its run in the degenerate one; 4x5 and beyond were wholly degenerate.
- **#85** — the deletion key packed LBD and activity into one scalar with a
  fixed 1e6 factor, so LBD stopped being the major term at ~13,805 conflicts.
- **#86** — the learnt DB was sized by a constant (4, +2 per reduce run) rather
  than against the instance.

Re-measured on the same instance and binary, options-selected arms
([docs/history/BASELINE.md](../docs/history/BASELINE.md) has the full table):

### The three regimes

Every banked figure belongs to one of three counter regimes. **Cite the regime
with the number** — position in this document is not a label, and reading a
figure by which section it sits in is how ALL-OLD counters ended up proposed as
an acceptance gate in ouroboros#86.

| regime | 3x3 | 4x4 | 4x5 | 4x6 | 5x5 |
|---|---|---|---|---|---|
| **A. pre-`clause_locked`** (to 2026-07-29) | 1,974 | 95,516 | 551,098 | — | — |
| **B. ALL-OLD** (post-`clause_locked`, pre-#84/#85/#86) | 1,850 | 96,733 | 489,112 | 3,798,224 | 13,292,633 |
| **C. new defaults** (until 0.2.0, EigenMiniSat 6754b29) | **1,681** | **33,873** | **47,961** | not re-measured | **355,962** |

Regime C conflicts: 3x3 = 592, 4x4 = 9,986, 4x5 = 12,787, 5x5 = 87,981.

**5x6 added 2026-08-11 (regime C only — never measured under any earlier
regime): 613,347 resolutions / 172,150 conflicts** (60 vars, 240 clauses,
peak_learnts 26,794, max_level 40; lane `ems-tseitin-5x6-newpolicy`, 45.5 min
wall under the `unobserved:` harness — preflights byte-identical, so the
harness provably leaves search untouched). This was the rung #88 estimated at
~103M resolutions / >= 25 days from regime-B multipliers; measured, it is 168x
smaller and ~800x faster. It gives the flat axis a second anchor:
**flat at min=5 is 5x5→5x6 = x1.72 (1.056/var)**, against flat at min=4's
x1.42 (1.044/var) and expansion's 1.140–1.239/var — the axis separation
replicates at two independent flat anchors (1.079x at the min-5 anchor, 1.091x
at the min-4 anchor). Search-quality gap vs native MiniSat grows with size:
8.4x fewer conflicts at 4x4, 25x at 5x5, **45x at 5x6**.
Regime B is the arm every pre-2026-08-09 conclusion in this document was
measured under; the ALL-OLD option arm reproduces it to within 1.3%, so the
banked figures are sound *for the policy they were measured under*.

Regime C lanes: `ems-tseitin-4x5-newpolicy` and `ems-tseitin-5x5-newpolicy`,
EigenScript v0.39.0, EigenMiniSat 6754b29, banked under `tseitin-repolicy/` in
the results dataset with an explicit `policy` field in each summary. Both lanes
gated on a 3x3 + 4x4 preflight matching regime C byte-identically — which
checks cross-host counter portability *and* proves which policy the lane ran.

### The reduction grows steeply with instance size

| case | B (ALL-OLD) | C (new defaults) | reduction |
|---|---|---|---|
| 3x3 | 1,850 | 1,681 | 1.10x |
| 4x4 | 96,733 | 33,873 | 2.86x |
| 4x5 | 489,112 | 47,961 | 10.20x |
| 5x5 | 13,292,633 | 355,962 | **37.34x** |

5x5 wall on the same Space class went **275,935 s (76.6 h) -> 14,487 s
(4.02 h), a 19.05x speedup** — smaller than the 37x resolution gain because the
instance-sized DB costs more per conflict (0.165 s vs 0.083 s, and
peak_learnts 13,864 vs 5,164). **The two figures are not interchangeable**: use
19x for any throughput or scheduling argument, 37x only for proof size.

### What survives, and what does not

**SURVIVES — the axis separation.** Anchored at 4x4, per variable:

| axis | step | +vars | B (ALL-OLD) | C (new defaults) |
|---|---|---|---|---|
| expansion (min 4→5) | 4x4→5x5 | +18 | x137.42 (1.315/var) | x10.51 (**1.140/var**) |
| flat (min stays 4) | 4x4→4x5 | +8 | x5.06 (1.225/var) | x1.42 (**1.044/var**) |

Expansion 1.140/var vs flat 1.044/var = **1.091x** under regime C, against
1.073x under regime B. Raising `min(r,c)` remains the more expensive way to add
variables, and the separation is marginally *wider* under the corrected policy.
This is the first time the comparison has had both sides under one policy.

**DOES NOT SURVIVE — the growth of the expansion multiplier.**

| | 3x3→4x4 | 4x4→5x5 | trend |
|---|---|---|---|
| B (ALL-OLD) | x52.3 | x137.4 | grows |
| C (new defaults) | **x20.2** | **x10.5** | **shrinks** |
| per-var, B | 1.327 | 1.315 | ~flat |
| per-var, C | 1.239 | 1.140 | decreasing |

The "multiplier itself grows, as an exponential-in-min(r,c) family should"
reading above was measuring the DB/heuristic policy, not the formula family.
**Prediction 1 also fails under regime C**: its threshold was 5x5 >= x20 the
4x4 bank, and the measured value is **x10.51**. A pre-registered prediction
that passed under ALL-OLD does not reproduce under the corrected policy.

That asymmetry is the actual result of this re-measurement. It discriminated
between a claim about the formula family (separation — survives) and a claim
about the solver policy (multiplier growth — does not), which is precisely what
a single-regime ladder could never have done. The negative banks.

### Scope note added 2026-08-11: this ladder is runtime-bound, not compute-bound

Native MiniSat 2.2.1 on the byte-identical CNFs, on the devbox (today
`benchmarks/dump_cnf.eigs` emits them): 4x4 in **0.25 s**, 4x5 in
1.66 s, 5x5 in 8.30 s, 5x6 in 31.64 s, 6x6 in **230.61 s**. The entire ladder,
including rungs this document treats as out of reach, closes in under four
minutes.

The off-box lanes, the multi-hour runs and the revival conditions in #88 exist
because EigenMiniSat is ~1,163x slower than a reference C solver on the same
instance — of which **88% is EigenScript observer entropy computed on every
assignment** (EigenScript#915; measured ceiling 8.50x). This does not weaken any
result above — our search is genuinely *better*, needing 25x fewer conflicts
than MiniSat at 5x5 — but it does relocate the constraint. Rung reachability
here is a statement about runtime throughput, not about proof complexity.

## 6x6 added — regime C (lane finished 2026-09-16, banked 2026-09-29)

Pre-registered in [#100](https://github.com/InauguralSystems/EigenMiniSat/issues/100) on 2026-08-11, before any 6x6 data
existed. Outcome and arithmetic are in [its outcome comment](https://github.com/InauguralSystems/EigenMiniSat/issues/100#issuecomment-5900775409).

| case | vars | clauses | resolutions | conflicts | peak_learnts | max_level | restarts | status |
|---|---|---|---|---|---|---|---|---|
| 6x6 | 72 | 288 | **7,214,821** | **2,461,909** | 383,208 | 45 | 19 | UNSAT |

Regime C (EigenScript v0.39.0, EigenMiniSat 6816837, `unobserved:` harness). Preflight byte-identical: 3x3 =
1,681/592, 4x4 = 33,873/9,986. n=1. Lane `ems-tseitin-6x6-newpolicy` on hf-space-cpu-basic. The wall time is
932,774 s (10.80 d), per-host color and not comparable across hosts. The raw log and summary are in
`InauguralSystems/eigenminisat-results` under `tseitin-repolicy/tseitin-torus-6x6-odd/`.

Against the registered predictions:
- **P1 fails the shrink hypothesis.** 5x5→6x6 = **x20.27**, above the x10.51 boundary. The expansion steps read
  x20.15, x10.51, x20.27, so the x10.51 step was the outlier, not the start of a trend.
- **P2: the separation holds at min=6.** Per var, the step is **1.147** over +22 vars, above 1.08 and clearly out
  of the 1.044–1.056 flat band.
- **P3 breaks the trend.** The conflict gap vs native MiniSat (49,373,234 at 6x6) is **20.05x**, after 8.4x, 25x
  and 45x. Below 25x, so the growth does not continue at this rung.

Pre-committed follow-up: the 4x9 size-matched control (72 vars at min=4 against 6x6's 72 vars at min=6). It is
filed as its own pre-registered issue, [#117](https://github.com/InauguralSystems/EigenMiniSat/issues/117).

## Regime D (version 0.2.0)

Version 0.2.0 has a new solver, and **regime D** is what its default options do.
Measured on 2026-12-23 and 24, on EigenScript v0.49.1. Regimes A, B and C above
belong to older versions.

One run of each rung, on the formula as the generator prints it:

| case | vars | clauses | resolutions | conflicts | propagations | peak_learnts | max_level | restarts |
|---|---|---|---|---|---|---|---|---|
| 3x3 | 18 | 72 | 1,243 | 339 | 1,567 | 330 | 10 | 0 |
| 4x4 | 32 | 128 | 26,612 | 5,341 | 31,470 | 4,292 | 18 | 0 |
| 4x5 | 40 | 160 | 47,113 | 7,930 | 54,141 | 4,298 | 21 | 0 |
| 4x6 | 48 | 192 | 65,169 | 12,564 | 76,534 | 9,019 | 27 | 0 |
| 4x9 | 72 | 288 | 332,511 | 72,435 | 392,113 | 27,505 | 40 | 141 |
| 5x5 | 50 | 200 | 348,503 | 62,102 | 406,180 | 25,468 | 26 | 72 |
| 5x6 | 60 | 240 | 341,489 | 76,039 | 400,062 | 26,702 | 34 | 139 |
| 6x6 | 72 | 288 | 3,494,934 | 933,442 | 4,225,087 | 93,720 | 41 | 1,505 |

drat-trim verified all eight refutations. The complete output for 3x3 and 4x4 is
in `tests/fixtures/`, and CI compares it byte for byte. To repeat a rung:

```bash
eigenscript benchmarks/dump_cnf.eigs tseitin 5 5 1 > torus.cnf
eigenscript minisat.eigs --proof torus.drat torus.cnf
drat-trim torus.cnf torus.drat -I
```

### One run is one draw

A formula with other names for its variables, other signs and another order is
exactly as hard: every refutation of one is a refutation of the other. But the
solver then searches differently. These are nine such copies of each rung, and
three of 6x6; `compare_native.py --copies 9` makes the same ones:

| case | vars | resolutions, least | median | most | conflicts, median | MiniSat 2.2.1, median conflicts |
|---|---|---|---|---|---|---|
| 3x3 | 18 | 1,306 | 2,886 | 3,500 | 602 | 744 (1.2x) |
| 4x4 | 32 | 20,710 | 30,221 | 42,523 | 4,670 | 84,002 (18x) |
| 4x5 | 40 | 35,485 | 58,909 | 286,723 | 11,603 | 226,577 (20x) |
| 4x6 | 48 | 45,358 | 102,479 | 151,560 | 19,032 | 655,970 (34x) |
| 4x9 | 72 | 86,262 | 132,876 | 436,338 | 27,446 | 4,685,482 (171x) |
| 5x5 | 50 | 255,715 | 351,423 | 1,490,830 | 66,514 | 2,289,181 (34x) |
| 5x6 | 60 | 177,046 | 785,578 | 2,891,328 | 174,007 | 10,000,740 (57x) |
| 6x6 | 72 | 3,663,273 | 4,094,761 | 4,609,600 | 952,965 | 52,134,685 (55x) |

The copies of 5x6 differ by a factor of 16. **Every other table in this document
has one run of each rung**, so any step in them can be off by such a factor, and
so can a comparison of two regimes. In the first table of this section, for
example, 5x6 looks easier than 5x5.

The steps between the medians, with the interval that holds 90% of 4,000 bootstrap
samples of the copies:

| axis | step | +vars | medians | per variable | single runs |
|---|---|---|---|---|---|
| expansion (min 3→4) | 3x3→4x4 | +14 | x10.5 | 1.183 (1.149–1.208) | x21.4 |
| expansion (min 4→5) | 4x4→5x5 | +18 | x11.6 | 1.146 (1.126–1.187) | x13.1 |
| expansion (min 5→6) | 5x5→6x6 | +22 | x11.7 | 1.118 (1.094–1.134) | x10.0 |
| flat (min 4) | 4x4→4x5 | +8 | x1.95 | 1.087 (1.011–1.247) | x1.77 |
| flat (min 4) | 4x4→4x6 | +16 | x3.39 | 1.079 (1.026–1.098) | x2.45 |
| flat (min 4) | 4x4→4x9 | +40 | x4.40 | 1.038 (1.026–1.056) | x12.5 |
| flat (min 5) | 5x5→5x6 | +10 | x2.24 | 1.084 (0.946–1.171) | x0.98 |

- **The two axes stay apart.** With 72 variables each, 6x6 takes 31 times the
  resolutions of 4x9 (interval 18 to 43). And 4x9 takes only 0.38 times those of
  5x5, although it has 22 variables more.
- **The expansion steps show no trend**: x10.5, x11.6 and x11.7. The growth that
  regime B showed and the shrinking that regime C showed came from single runs.
- One more column at the same minimum (4x4→4x5, 5x5→5x6) changes less than the
  copies differ, so nine copies do not say how much it costs.
- Three copies of 6x6 are few, and its interval says less than the others.

[#117](https://github.com/InauguralSystems/EigenMiniSat/issues/117) registered
predictions about 4x9 for regime C. These numbers come from another solver and do
not decide them.
