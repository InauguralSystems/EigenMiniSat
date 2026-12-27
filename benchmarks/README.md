# Benchmarks

| To find out | Use |
|---|---|
| what a change does to the search | the [benchmark modes](#benchmark-modes) of `minisat.eigs`, before and after |
| what it does to the speed, and how far MiniSat is ahead | [`compare_native.py`](#times-against-minisat) |
| how many real instances are solved within a time limit | [`competition_run.py`](#sat-competition-baseline-131) |
| how refutations of one hard family grow | [`TSEITIN_LADDER.md`](TSEITIN_LADDER.md) |

The counters of a search (conflicts, propagations, resolutions and so on) are
the same on every machine and in every run. Times are not, so compare them only
on one idle machine. And one formula is one draw: with other names for its
variables, the same formula can take ten times as many conflicts. What makes
the solver better shows over many formulas, or over many copies of one.

## Benchmark modes

```bash
eigenscript minisat.eigs --policy-bench --size 2
```

`--size` is 1 unless you give it. Each mode prints one line of counters for each
run and stops with an error if an answer is wrong. It checks every model, and
every refutation of a formula whose answer is known. For random formulas that
means up to 60 variables, where a second solver finds the answer too.

| Mode | What it runs |
|---|---|
| `--bench` | two chains, a pigeonhole formula and groups of three variables of which two or more are true, with each of the four solvers |
| `--policy-bench` | five formulas under seven policies for restarts, phases and deletion; the runs are long enough to delete clauses from `--size 3` on |
| `--random-bench` | five random 3-SAT formulas with 4.27 clauses per variable, the hardest ratio |
| `--proof-bench` | growing formulas of three families under three restart policies, for the size of the refutations (`resolutions` in conflict analysis), the clauses they need at once (`peak_learnts`) and the deepest decision level (`max_level`) |
| `--parse-bench` | reading formulas that are plain, commented or damaged at the end |
| `--storage-bench` | reading the same clauses from nested lists, one list and one buffer, and turning each into the next |
| `--corpus-bench` | the files listed in `tests/corpus/manifest.txt`, or in another list given with `--manifest` |

In `--proof-bench`, the refutations of the pigeonhole formulas must grow
exponentially. That is a theorem (Haken 1985), so a ladder that does not is a
fault in the generator or in a counter. The Tseitin formulas are tori of three
rows, which have refutations that grow only in proportion to their length; tori
that grow in both directions are in the [Tseitin ladder](TSEITIN_LADDER.md). The
control has the same graph with an even charge. It is satisfiable and must stay
easy.

## Times against MiniSat

```bash
eigenscript benchmarks/dump_cnf.eigs tseitin 4 4 1 > torus.cnf
eigenscript benchmarks/dump_cnf.eigs random-3sat 200 854 1 > random.cnf
python3 benchmarks/compare_native.py torus.cnf random.cnf
```

Both solvers get the same five copies of each formula, with other names, signs
and orders, and the table shows the median of every column. `--copies` changes
the number. The copies are the same in every run, which makes the script useful
before and after a change as well. It stops if the solvers disagree.

The last column, propagations per second, compares the machinery alone, because
a propagation is the same work in every solver. It includes the time to start and
to read the formula, so it says little about runs of less than a second.
`--time-limit` is time on the clock for EigenMiniSat and CPU time for MiniSat, which
is the same only on an idle machine. `--aot FILE` adds the solver compiled to a
native program; `tests/check_aot.py --output FILE` builds one. `dump_cnf.eigs`
without arguments lists the formulas it can write.

On a 2.1 GHz Xeon with EigenScript 0.49.1 and MiniSat 2.2.1, for the two formulas
above and `pigeonhole 9 8`, with `--aot` and `--minisat /usr/bin/minisat` (the
compiled solver built by `tests/check_aot.py` with `AOT_ARCH=-march=x86-64-v3`):

| formula | solver | answer | CPU s | conflicts | propagations | per second |
|---|---|---|---:|---:|---:|---:|
| torus | EigenMiniSat | UNSAT | 0.51 | 4,670 | 35,367 | 69,693 |
| torus | EigenMiniSat, compiled | UNSAT | 0.57 | 4,670 | 35,367 | 61,801 |
| torus | MiniSat | UNSAT | 0.11 | 85,750 | 562,326 | 4,960,358 |
| random | EigenMiniSat | UNSAT | 11.96 | 40,409 | 1,508,082 | 127,810 |
| random | EigenMiniSat, compiled | UNSAT | 17.35 | 40,409 | 1,508,082 | 87,273 |
| random | MiniSat | UNSAT | 0.63 | 100,840 | 3,875,411 | 6,133,762 |
| pigeonhole | EigenMiniSat | UNSAT | 17.50 | 19,936 | 296,359 | 18,799 |
| pigeonhole | EigenMiniSat, compiled | UNSAT | 27.84 | 19,936 | 296,359 | 11,119 |
| pigeonhole | MiniSat | UNSAT | 0.18 | 45,050 | 528,792 | 2,839,219 |

EigenMiniSat needs fewer conflicts than MiniSat on all three, and makes 50 to 150
times fewer propagations per second. The compiled solver finds the same answers
with the same counters, but at present it is slower than the interpreted one:
the compiler lost most of its advantage when it moved to EigenScript 0.49
([ouroboros#422](https://github.com/InauguralSystems/ouroboros/issues/422)).

## SAT Competition baseline (#131)

This harness runs EigenMiniSat beside Kissat, CaDiCaL and MiniSat on instances of
the SAT Competition, and scores them as the competition does: by the number of
instances solved within a time limit, and by PAR-2, which charges an unsolved
instance twice the limit. The odd Tseitin torus ladder is measured in the same
run, by the same rules.

```bash
# The full measurement is the workflow "Competition baseline" (workflow_dispatch).
# Locally, with the five tools built:
python3 benchmarks/competition_run.py --output /tmp/competition \
  --kissat /path/kissat --cadical /path/cadical --minisat /usr/bin/minisat \
  --eigenscript /path/EigenScript/src/eigenscript --drat-trim /path/drat-trim
# What a pull request runs, with the same tool options:
python3 benchmarks/competition_run.py --output /tmp/smoke --smoke --limit 10 ...
# The sample, derived again offline, and its frame from the archived GBD databases:
python3 benchmarks/competition_select.py --check
python3 benchmarks/competition_select.py --check-frame
```

**Pre-registration** (on #131).
- Measured: each arm's solved count and PAR-2 at 60 s, over the 24 sampled
  instances and, separately, over the 7 rungs of the ladder.
- Arms: Kissat, Kissat again (the A/A pair), CaDiCaL, MiniSat 2.2, and
  EigenMiniSat on the EigenScript VM. A natively compiled EigenMiniSat is not an
  arm yet (#135).
- Scores: the *verified* score is the competition's, which counts an answer only
  with a verified certificate. The *cross-checked* score also credits an UNSAT
  that another arm's certificate or GBD's recorded result confirms. MiniSat writes
  no proofs, so every comparison with it (predictions P2 and P5) uses the
  cross-checked score for both arms. Comparisons among Kissat, CaDiCaL and
  EigenMiniSat use the verified score.
- Noise: the A/A pair fixes the resolution (see "Reading the tables").
- Decision: none. This is the baseline that later changes are measured against.

The one full run so far (its results are on #131) measured commit 40f27d1a, which
lies between 0.1.0 and 0.2.0. The solver has been rewritten since, and has not been
measured this way yet.

**Sample.** The population is every instance of the Global Benchmark Database
(GBD) with the label `main_YYYY` for 2017 or later: the main tracks, one combined
set for each year. Random 3-SAT comes from the random tracks instead, because the
main tracks have none. Instances over 25 MB are left out. Seed 131, fixed before
the first draw, draws four instances from each of six strata:

| stratum | rule (the named families first, then the labels; the first match wins) |
|---|---|
| tseitin | label contains `tseitin`; and `genurq` (Tseitin constraints on random regular graphs) |
| parity | label contains `parity` or `xor`, except `parity-games` and `xor-shifting`; and `lights-out` (a linear system over GF(2)) |
| pigeonhole | label contains `pigeon` or `php`; and `mutilated-chessboard`, `perfect-matching`, `subset-cardinality` (matching and counting principles) |
| random-3sat | `uniform-random` with 3 literals in every clause and \|clauses/variables − 4.267\| ≤ 0.1 |
| application | verification, model checking, BMC, equivalence checking, miters, cryptography, planning, scheduling, timetabling |
| other | every other main-track family |

A draw takes one instance from each family of the stratum, in an order keyed by
the seed, before it takes a second from any. Two changes of this design came
before the first measurement, with the same seed: Tseitin formulas became a
stratum, because the first draw had none, and the named families moved to the
stratum of what they encode.

- `competition_frame.json` is the frozen sampling frame: the hash, recorded result
  and size of every eligible instance, the numbers of excluded ones, and the
  SHA-256, dates and archived copies of the two GBD databases that `--refresh`
  built it from.
- `competition_manifest.json` is the sample drawn from that frame. `--check` and
  the harness derive it again and accept no other.
- `--check-frame` rebuilds the frame from the archived databases, and so also
  notices an instance that is missing from the frame.

The instances are downloaded from `benchmark-database.de/file/<hash>` at run time,
and the harness derives the hash again from what it got. Its `gbd_hash` agreed
with GBD's own `gbdc` 0.4.3 on 2,500 generated files, except for some that do not
end in white space, where gbdc loses the last number; such a file is refused.

All arms and drat-trim read the same file, the formula without its comment lines,
because drat-trim can take a comment for an empty clause. The harness makes sure
that nothing else was removed, makes the file read-only, and checks its SHA-256
after every run and every proof check.

**Arms.**
- Kissat 4.0.4, twice, and CaDiCaL 3.0.1, built from the commits pinned in the
  workflow.
- MiniSat 2.2.1, from Ubuntu 24.04's `1:2.2.1-8build1` package. The workflow
  accepts no other version.
- EigenMiniSat with its default solver, on the EigenScript version pinned in
  `ci.yml`.

All arms run on an instance, one after the other, before the next instance starts.
The order of the instances, and of the arms on each, is a permutation keyed by the
seed and written to `order.tsv`.

**Before anything is scored,** EigenMiniSat must print exactly what
`tests/fixtures/tseitin_torus_3x3_odd.stdout` and `tseitin_torus_4x4_odd.stdout`
say about the formulas beside them, times aside. Then comes the positive control:
every arm must solve the 3x3 formula within 10 s, with a refutation that drat-trim
verifies within 10 s. For MiniSat a plain UNSAT will do, as the formula is
unsatisfiable by construction. A broken solver, a wrong option or a broken checker
stops the run here, and never reads as an arm's score.

**Metric.** A run's time is the wall-clock time from the start of the solver's
process to its exit. Each solver has a session of its own. At the limit the whole
session is killed and the run is charged 120 s. Processes that a solver leaves
behind in its session are killed when it exits, and noted in its row.

**Answers.** An answer is exit status 10 with the line `s SATISFIABLE`, or 20 with
`s UNSATISFIABLE`; MiniSat says the same in its own words and in its result file.
It counts as solved, and its time enters PAR-2, only with a verified certificate:
- A SAT answer needs a model that satisfies every clause. The harness checks this
  itself. A model may leave out variables that no clause needs.
- An UNSAT answer needs a DRAT proof, written during the timed run, for which
  drat-trim exits 0 and prints `s VERIFIED`. The exit status alone is not enough,
  because drat-trim also exits 0 when it runs out of time or memory (#134). It gets
  the formula, the proof, and then the format of the proof (binary from Kissat and
  CaDiCaL, text from EigenMiniSat): it takes its first two arguments for files,
  whatever they are.
- A formula with an empty clause is unsatisfiable without a proof
  (`empty-clause`).

These answers are wrong. The run lists them and fails at its end:
- a model that does not satisfy the formula;
- a refutation that drat-trim rejects;
- an answer that contradicts a certified one or, where there is none, the recorded
  result.

These stop the run at once:
- a verified model and a verified refutation of one formula;
- a certified answer that contradicts the recorded result;
- an answer whose exit status and output do not say the same, or exit 0 without an
  answer and without a line that says unknown;
- an UNSAT answer without its proof. An empty proof file is no proof;
- a formula that changed.

Everything else is unsolved and is charged twice the limit: a run that reaches the
limit (`TIMEOUT`), one that gives up (`UNKNOWN`), one that ends with another exit
status and no answer, such as a crash (`ERROR`), and an UNSAT that is not verified,
which is each of MiniSat's and any whose check ends without a verdict or reaches its
own limit. A wrong answer that nothing refutes is therefore not noticed, but it is
never scored.

**Departures from the competition.**
- The limit is 60 s, not 5,000 s, because all runs must fit into one GitHub job of
  6 hours.
- The sample has 24 instances in equal strata, none over 25 MB. Larger ones take
  too long to download, hash and check.
- The machine is one GitHub-hosted ubuntu-24.04 runner. It runs one process at a
  time, with a cap of 12 GiB on the address space (`prlimit --as`).
- A proof check has 60 s; the competition allows far more.
- The cross-checked score, which is always shown beside the verified one.
- MiniSat's time has no proof logging in it and the other arms' has, so
  comparisons with MiniSat favour it by that much.

**Arithmetic.** The worst case is instances × (runs × limit + DRAT checks × check
limit + 30 s overhead) = 31 × (5 × 60 + 4 × 60 + 30) = 17,670 s, for 24 instances
and 7 rungs. The positive control adds at most 1 × (5 × 10 + 4 × 10 + 30) = 120 s,
so 17,790 s (296.5 min) in all. The builds take about 3 minutes, and the job may
take 355. After the downloads the harness computes the worst case again and refuses
to start if it does not fit into what is left of its 19,800 s budget. It never
shortens a run.

**Reading the tables.** `summary.md` has each arm's verified and cross-checked
figures for the sample, each stratum, each family and the ladder. The A/A pair, on
the sample only, gives the resolution in two forms:
- the sum over the instances of |PAR-2 difference|;
- the largest relative difference in wall time, over the pairs in which both runs
  solved the instance in at least 1 s. Between faster runs it measures how long a
  process takes to start; the figure over all pairs is printed too, and labelled so.

One run does not separate two arms whose PAR-2 totals differ by less than that sum,
or whose times differ by less than that maximum. The signed sum is only a
diagnostic, because opposite differences cancel in it.

**Outputs**, uploaded as the artifact `competition-baseline`:
- `results.csv`: a row for each run, with its verdict, certificate, scores and time;
- `summary.md` and `summary.json`: the tables;
- `run.json`: seeds, limits, the SHA-256 of the sample, the frame and every tool,
  versions, host, arithmetic, and how the run ended;
- `order.tsv` and `control.csv`: the run order, and the positive control's rows;
- `work/`: what each run printed, without the proofs;
- `failure.json`: why the run failed, if it did. One that stopped early has the
  status `incomplete` in `run.json`, and lacks the files that come later.

**On a pull request** that touches a file the harness reads, and on a push of one to
`main`, the workflow runs `--smoke`: the same steps with a SAT scheduling instance,
an UNSAT cover instance and the 3x3 rung, which every arm solves in well under the
10 s it gets. It fails unless each run ends with a verified certificate, or, for
MiniSat's UNSAT, a confirmed one. The workflow's path list is exactly the set of
files that the harness reads; `test_competition.py` derives that set. Kissat and
CaDiCaL are kept in GitHub's cache under the commits they are pinned to. A pull
request can read only what runs on `main` saved, which is why pushes run the smoke
too.

**Tests.** `test_competition.py` runs the harness with stand-ins for all five tools,
so it needs none of them. It covers the rules above, and compares the arithmetic, the
limits, the MiniSat version, the workflow's command and its path list with the code.
