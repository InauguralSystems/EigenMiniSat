# Changelog

Versions follow [Semantic Versioning](https://semver.org/). Before 1.0, a change
that breaks programs raises the second number.

## [0.2.0] - unreleased

The solver is new. It answers correctly where earlier versions did not, needs
much less time and memory, and its answers can be checked with other programs.

**Do not use earlier versions for answers that matter.** In 0.1.0, `--cdcl` can
learn clauses that do not follow from the formula; no wrong answer from it is
known, but nothing would show one. Commits after 0.1.0, up to 4a360f0, call some
unsatisfiable formulas satisfiable (#168).

### Breaking

- EigenScript 0.49.1 or later is required.
- The exit status is 10 for a satisfiable formula, 20 for an unsatisfiable one,
  0 when a limit was reached and 1 after an error. It was 0 for every answer.
- The `s` line comes after the `c` lines. It came first.
- `--cdcl` is the default. The solver that was the default is now `--scan`.
- `--compact-policy` is gone. An option given twice and a second file are errors,
  as are `--size 0` and a `--proof` path with a file that is no proof.
- The counters on the `c` lines have other names, and fewer of them remain.
  `propagations` of `--cdcl` counts the literals taken from the queue, as MiniSat
  does; it counted the implied ones.
- Benchmarks: `--policy-bench` replaces `--restart-bench`, `--phase-bench` and
  `--heuristic-bench`; `--parse-bench` includes `--scan-parse-bench` and
  `--diagnostic-bench`; `--copy-bench`, `--metadata-bench` and `--file-bench`
  are gone, as is what they measured.
- Scripts: `tests/check_aot.py` replaces `run_native_oracle.sh`, a new
  `benchmarks/compare_native.py` replaces the old one and `props_per_second.sh`,
  and `dump_cnf.eigs` replaces `dump_tseitin_cnf.eigs`.
  `run_trends.sh`, `summarize_trend.sh` and the scripts of the Tseitin ladder are
  gone.
- Library, solving: `solve_cnf_cdcl` takes the options that
  `solve_cnf_cdcl_with_options` took. The options have new names and are checked.
  The counters in a result have the names of the `c cdcl:` line. The DPLL solvers
  moved from `lib/solver.eigs` to `lib/dpll.eigs`. All functions that the README
  does not list are internal.
- Library, reading: `parse_dimacs_text` and `parse_dimacs_file` replace four
  variants each. `clauses` is one buffer with a 0 after each clause;
  `clause_lists` makes lists of it. `ok` is a bool. The fields `declared_vars`,
  `declared_clauses`, `max_var`, `header_seen`, `clause_count_ok`, `var_count_ok`
  and `error_count` are gone. A file that cannot be read raises an error.

### Added

- `--model` prints the satisfying assignment, `--proof PATH` writes a DRAT
  refutation that drat-trim can check.
- `--time-limit` and `--conflict-limit`, with the answer `s UNKNOWN`.
- `--gf2` finds the XOR constraints in a formula and solves them by elimination
  before the search (#133).
- Options for restarts, phases, activities and clause deletion, `--verbose`,
  `--quiet`, `--version`, and `-` for standard input.
- `import eigenminisat` after `eigenscript --pkg add`.
- Sessions, which solve in steps: `cdcl_begin`, `cdcl_step`, `cdcl_result`.
  They take more clauses (`cdcl_add_clause`) and assumptions (`cdcl_assume`)
  between solves, and name the assumptions that contradict the formula.
- SATLIB files with their `%` trailer can be read (#83).
- `--proof-bench` shows how refutations grow with the formula. The SAT
  Competition harness compares the solver with Kissat, CaDiCaL and MiniSat
  (#131).

### Changed

- The CDCL solver keeps its state in flat arrays, propagates over linked watch
  lists with the other watched literal stored beside them, restarts and deletes
  learnt clauses by their glue, and minimizes learnt clauses completely.
- The DPLL solvers no longer use recursion, so that formulas with thousands of
  variables do not end in a stack overflow.
- Reading a formula takes a fraction of the time and memory, also when its
  lines are long. A damaged file is refused with the line of the mistake.
- Only `lib/solver.eigs` is needed to embed the solver. It loads nothing.

### Fixed

- Wrong `s SATISFIABLE` answers after learnt clauses were deleted (#168), and
  learnt clauses that did not follow from the formula. Every model is now
  checked against the formula before the answer is printed.
- Activities that ran into the largest number, after which decisions no longer
  depended on them (#84, #85), and a limit on learnt clauses that did not depend
  on the formula (#86).
- Proof checks count only drat-trim's `s VERIFIED` (#134, #114).

## [0.1.0] — 2026-07-01

### CDCL Solver
- MiniSat-style clause minimization (litRedundant / first-UIP redundant literal removal)
- LBD-based clause management (Glucose-style glue clauses, LBD ≤ 2 kept forever)
- Lazy watch cleanup (skip eager detach, rely on propagation-time skip)
- Raised compaction thresholds (50% waste / 64 min, matching MiniSat)

### Benchmarks
- Random 3-SAT generator (`--random-bench --size N`) at phase transition
- Validated on real random structure up to uf150 (150 vars, 645 clauses)

### EigenScript Integration
- Consume `list_truncate` and `sort_by` builtins
- Sort-based `reduce_learnt_db` (O(n log n) replaces O(n²) scan loop)
- O(1) `clause_locked` via first-watched-literal reason check
- Generation-counted `bump_clause_activity` (O(n) dedup)

## [Initial Release]

- DIMACS CNF parser with split/trim, character-scan, and C-backed scan paths
- DPLL solver with unit propagation
- Watched literal propagation (basic and persistent)
- Full CDCL with conflict analysis, first-UIP, activity heap, restarts
- Geometric and Luby restart schedules
- Phase-saving and fixed-polarity comparison
- Clause store with flat arena and compaction
- Benchmark suite with generated families (chain, pigeonhole, graph-coloring, XOR/parity)
- Manifest-driven DIMACS corpus
- Comprehensive `test_solver.eigs` correctness suite
