# Contributing

## Setting up

Build EigenScript and put it on the `PATH` as the
[README](README.md#getting-started) shows. CI uses the version named in
[`ci.yml`](.github/workflows/ci.yml). The tests also need Python 3.11 or later,
and [drat-trim](https://github.com/marijnheule/drat-trim) to check proofs:

```bash
git clone https://github.com/marijnheule/drat-trim.git
git -C drat-trim checkout --detach 2e3b2dc0ecf938addbd779d42877b6ed69d9a985
cc -O2 -o drat-trim/drat-trim drat-trim/drat-trim.c
export PATH="$PWD/drat-trim:$PATH"
```

To use other programs than those on the `PATH`, set `EIGENSCRIPT_BIN` and
`DRAT_TRIM`.

## Testing

| Command | What it checks |
|---|---|
| `tests/run_smoke.sh` | all that needs only Python and EigenScript, about a minute |
| `tests/run_proof_check.sh` | refutations, with drat-trim |
| `python3 -m unittest discover -s benchmarks -p 'test_*.py'` | the benchmark scripts and the workflows |
| `eigenscript --lint FILE` | one EigenScript file |

CI runs them on every pull request. After a change in `lib/`, also run the
fuzzers for longer than CI does. They take a first seed and a number of cases,
and print how to repeat a case that fails:

```bash
python3 tests/fuzz_differential.py 1000 500      # every solver on the same formulas
python3 tests/fuzz_policy.py 1000 100            # long searches under all options
eigenscript tests/fuzz_sessions.eigs 1000 5000   # sessions, assumptions, added clauses
python3 tests/fuzz_dimacs.py 1000 5000           # the DIMACS reader
```

A weekly workflow runs them with new seeds, and pull requests that change the
solver run it too. It also

- breaks the solver on purpose and requires that the three Python fuzzers notice
  (`--selftest`);
- compiles the solver with
  [ouroboros](https://github.com/InauguralSystems/ouroboros) and compares the
  program with the interpreted one (`tests/check_aot.py`);
- counts the instructions of a few fixed runs with valgrind, and fails when one
  is 5 % off the number in `tests/check_speed.py`. If the change is meant, put
  the numbers that `tests/check_speed.py --show` prints there.

## Where things are

| File | Content |
|---|---|
| `minisat.eigs` | the command line |
| `eigenminisat.eigs` | the package, what `import eigenminisat` gives |
| `lib/solver.eigs` | the CDCL solver; its header explains the data layout |
| `lib/dpll.eigs` | the three DPLL solvers |
| `lib/xor.eigs` | parity constraints, for `--gf2` |
| `lib/dimacs.eigs` | reading and writing DIMACS |
| `lib/families.eigs`, `lib/bench.eigs` | generated formulas and the benchmarks |
| `tests/corpus/manifest.txt` | formulas with known answers |
| [`benchmarks/`](benchmarks/README.md) | comparisons with other solvers |

## What a change needs

- **A test that fails without it.**
- **`lib/solver.eigs` stays one file** that loads nothing, touches no files and
  keeps its public functions, because EigenOS builds it into an application.
- **Function variables are `local`.** Without it, an assignment changes a
  variable of the same name at the top level of the file, and EigenOS puts
  `lib/solver.eigs` into one file with its own program.
- **Speed is measured.** Run `benchmarks/compare_native.py` before and after,
  on the same idle machine. The counters of a search are the same on every
  machine, so for them one run is enough.
- **A formula in the corpus says where it comes from**, in a comment, and has a
  row in `tests/corpus/manifest.txt`.
- **A gap in EigenScript is filed there**, with a small program that shows it,
  and listed in [`GAPS.md`](GAPS.md), even if there is a way around it.
- **A changelog entry, if users will notice.** Put it in a file of its own,
  `changes/CATEGORY/ISSUE-short-name.md`, as it should read in the changelog.
  The categories are `breaking`, `added`, `changed`, `removed` and `fixed`.

## Releasing

1. Set the new version in `eigs.json` and in `minisat.eigs`, and in the table of
   `SECURITY.md` if the second number changes.
2. Move the entries from `changes/` to the section of the new version at the top
   of `CHANGELOG.md`, which you make if it is not there, and give it the date.
3. Merge that to `main`. When CI has passed there, run the workflow "Fuzz,
   native build, speed" by hand.
4. Tag that commit: `git tag -a vX.Y.Z -m "EigenMiniSat X.Y.Z"`, then
   `git push origin vX.Y.Z`.
5. Make a GitHub release of the tag, with the new section of the changelog as
   its text.

A published tag never moves, because packages pin the commit it had.
