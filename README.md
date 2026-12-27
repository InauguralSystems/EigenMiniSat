# EigenMiniSat

[![CI](https://github.com/InauguralSystems/EigenMiniSat/actions/workflows/ci.yml/badge.svg)](https://github.com/InauguralSystems/EigenMiniSat/actions/workflows/ci.yml)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/InauguralSystems/EigenMiniSat/badge)](https://securityscorecards.dev/viewer/?uri=github.com/InauguralSystems/EigenMiniSat)
[![version](https://img.shields.io/github/v/tag/InauguralSystems/EigenMiniSat?label=version&sort=semver)](https://github.com/InauguralSystems/EigenMiniSat/tags)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A SAT solver written in [EigenScript](https://github.com/InauguralSystems/EigenScript).
Give it a formula in conjunctive normal form and it finds an assignment that
makes the formula true, or proves that there is none. It works on the command
line and as a package for EigenScript programs, and its answers can be checked
without trusting it: a satisfying assignment against the formula, a refutation
with [drat-trim](https://github.com/marijnheule/drat-trim).

The solver is a modern CDCL solver in the line of
[MiniSat](https://github.com/niklasso/minisat): two watched literals, learnt
clauses with recursive minimization, activity-ordered decisions, restarts,
deletion of learnt clauses by glue, incremental solving under assumptions. See
[Speed](#speed) for what to expect of it.

## Getting started

You need EigenScript 0.49.1 or later in the 0.x series, built from source with a
C compiler and make. EigenMiniSat is tested on Linux.

```bash
git clone --branch v0.49.1 https://github.com/InauguralSystems/EigenScript.git
make -C EigenScript
export PATH="$PWD/EigenScript/src:$PATH"

git clone https://github.com/InauguralSystems/EigenMiniSat.git
cd EigenMiniSat
eigenscript minisat.eigs --model tests/fixtures/simple_sat.cnf
```

This prints:

```
c vars=3 clauses=3 read_seconds=0.001
c cdcl: decisions=2 propagations=3 conflicts=0 restarts=0 learnts=0 learnt_literals=0 minimized_literals=0 resolutions=0 active_learnts=0 peak_learnts=0 max_level=2 reductions=0 learnts_deleted=0 fixed=0 seconds=0.008
s SATISFIABLE
v 1 2 3 0
```

If it says `undefined variable 'false'` instead, the `eigenscript` that your
shell finds is an older one.

## Command line

```
eigenscript minisat.eigs [OPTION]... FILE
```

`FILE` is a formula in DIMACS CNF; `-` reads standard input. The output follows
the rules of the SAT Competition:

| Line | Meaning | Exit status |
|---|---|---|
| `s SATISFIABLE` | there is a satisfying assignment; `--model` prints it as `v` lines | 10 |
| `s UNSATISFIABLE` | there is none | 20 |
| `s UNKNOWN` | a limit was reached; a `c stopped:` line says which | 0 |
| no `s` line | something is wrong, for example with the file; stderr says what | 1 |

Lines that start with `c` are comments: the size of the formula, the counters
of the search and the time in seconds. `--quiet` leaves them out.

| Option | Effect |
|---|---|
| `--model` | print the satisfying assignment |
| `--proof PATH` | write a DRAT refutation to `PATH`, replacing the one that is there |
| `--time-limit SEC` | stop after about `SEC` seconds, counted from the start |
| `--conflict-limit N` | stop after `N` conflicts; this limit is the same on every machine |
| `--gf2` | first solve the XOR constraints in the formula, see [below](#parity-constraints) |
| `--verbose` | print the counters every few seconds |

`--help` lists the rest: the search options, three DPLL solvers kept as
baselines, and the benchmarks, which [`benchmarks/README.md`](benchmarks/README.md)
describes.

**What it reads.** Comment lines may stand anywhere, and the lines `%` and `0`
may follow the formula, as in the SATLIB archives. A clause without literals
makes a formula unsatisfiable. Everything else has to be exact: a word that is
not an integer, a literal beyond the declared variables or a clause count that
does not match is an error with a line number, never a guess. Decompress a file
on the way in: `gzip -dc FILE | eigenscript minisat.eigs -`.

**Limits.** 4,999,999 variables, just under 10,000,000 literals and clause ends
together, 512 MiB of text. When learnt clauses fill the clause storage, the
solver deletes them early; it answers `s UNKNOWN` if the formula leaves too
little room for that. The time limit counts from the start, but it cannot end
the reading of the file or the preparation of the search, which take about 1.8
seconds together for 600,000 clauses on a 2.1 GHz Xeon, nor the check of an old
proof ([below](#checking-an-answer)). To limit memory, use `ulimit -v`: the
runtime then ends with status 71 and `out of memory` on stderr. The runtime's
own `EIGS_MAX_HEAP` (a number of bytes) ends the solver with status 1 instead,
but it does not count everything the runtime uses, and under it the runtime
compiles nothing, so the solver takes about twice as long.

## Checking an answer

A satisfying assignment is checked against the formula before `s SATISFIABLE`
is printed. An `s UNSATISFIABLE` can be checked by a program that shares no code
with this one:

```bash
eigenscript minisat.eigs --proof refutation.drat tests/corpus/pigeonhole_4_3.cnf
drat-trim tests/corpus/pigeonhole_4_3.cnf refutation.drat    # prints "s VERIFIED"
```

The solver keeps the proof in memory and writes it when the search has ended,
before the `s` line appears, so `PATH` has to be a file and not a pipe. A file
that is there already is replaced only when each of its lines is written the way
the solver writes a line of a proof: nonzero integers without `+` or leading
zeros, each followed by one space, then `0`, perhaps after `d `. The last line
may be cut short, as a full disk leaves it, unless it is the only one. Any other
file is kept and the solver stops with an error, even when the file is a proof
with other spacing or CRLF line ends: remove it yourself. So a mistyped path
does not cost you a formula, whose `p` line is no line of a proof, nor notes in
words. A file of nothing but lines of that form, though, such as the clauses of
a formula without its `p` line, cannot be told from a proof, and is replaced. To
check the file, the solver reads all of it, so one of more than 512 MiB has to
be removed first. The check takes about a second for 200 MB on a 2.3 GHz Xeon;
the bytes of a last line that was cut short take about four times as long as the
others. The file stays empty when the formula was not refuted, and when the
refutation uses what `--gf2` derived, because a checker only knows the clauses
in the file.

## Parity constraints

CNF writes a XOR of *k* variables as 2^(*k*-1) clauses, and there are small
systems of XORs that no CDCL solver refutes in reasonable time. `--gf2` finds
the XORs of up to eight variables in a formula and solves them by elimination
over GF(2) before the search. A contradiction among them is the answer;
otherwise the search gets the variables they fix and the pairs they make equal
or opposite, as clauses added to the formula. Under a time limit all this gets
half of the time that is left after reading. One group of XORs that share
variables gets at most 128 MB, which holds 27,000 XORs over as many variables,
and fewer over more. When either runs out, the `c gf2:` line says
`complete=false` and the search has to find the rest. Without a time limit a
large dense group can take long: on a 2.1 GHz Xeon, 10,000 XORs of six variables
chosen at random out of 10,000 take about 55 seconds, and the time grows faster
than the square of the group's size.

It helps where XORs meet, as in Tseitin formulas, parity problems and
cryptography. A formula without any takes about 0.15 seconds longer for every
100,000 clauses, and a tenth more memory. The option is off by default because
its refutations have no DRAT proof.

## Using it from EigenScript

```bash
eigenscript --pkg add InauguralSystems/eigenminisat https://github.com/InauguralSystems/EigenMiniSat.git
```

A version tag at the end of that command pins the version.

A clause is a list of literals: `3` says that variable 3 is true, `-3` that it
is false. Variables are numbered from 1.

```eigenscript
import eigenminisat

# 1 or 2; if 1 then 3; if 2 then 3
local clauses is [[1, 2], [-1, 3], [-2, 3]]
local result is eigenminisat.solve_cnf_cdcl of [3, clauses]
print of result.status
for variable in [1, 2, 3]:
    print of f"{variable} is {result.model[variable] == 1}"
```
```output
SAT
1 is true
2 is true
3 is true
```

A formula from a file:

```eigenscript
import eigenminisat

local formula is eigenminisat.parse_dimacs_file of "formula.cnf"
if formula.ok:
    print of (eigenminisat.solve_cnf_cdcl of [formula.nvars, formula.clauses]).status
else:
    print of formula.errors
```
```output
SAT
```

A session solves in steps, so that a program can do other work in between, and
it keeps what it has learnt from one question to the next:

```eigenscript
import eigenminisat

define answer(session) as:
    local status is "RUNNING"
    loop while status == "RUNNING":
        # at most 1000 decisions and conflicts, then control comes back
        status is eigenminisat.cdcl_step of [session, 1000]
    return status

local session is eigenminisat.cdcl_begin of [4, [[1, 2], [-1, 3], [-2, 3]]]
print of (answer of session)

# The same formula if 3 were false and 4 true. The core names the assumptions
# that cannot hold together.
eigenminisat.cdcl_assume of [session, [4, -3]]
print of (answer of session)
print of (eigenminisat.cdcl_result of session).core

# Assumptions hold for one solve. Now one more clause:
eigenminisat.cdcl_add_clause of [session, [-3, -4]]
print of (answer of session)
print of (eigenminisat.cdcl_result of session).model[4]
```
```output
SAT
UNSAT
[-3]
SAT
-1
```

| Function | Result |
|---|---|
| `solve_cnf_cdcl of [nvars, clauses, options]` | the result, solved to the end |
| `cdcl_begin of [nvars, clauses, options]` | a session |
| `cdcl_step of [session, budget]` | after at most `budget` decisions and conflicts: `"RUNNING"`, `"SAT"`, `"UNSAT"` or `"UNKNOWN"` |
| `cdcl_result of session` | a dict: `status`, `model`, `core`, `why_unknown`, `proof` and the counters |
| `cdcl_assume of [session, literals]` | solve once with these literals true |
| `cdcl_add_clause of [session, clause]` | add a clause, during a solve or after it |
| `cdcl_take_proof of session` | the DRAT text recorded since the last call |
| `cdcl_default_options of null` | the options and their defaults |
| `model_satisfies of [nvars, clauses, model]` | whether the model satisfies every clause |
| `parse_dimacs_file of path`, `parse_dimacs_text of text` | a dict: `ok`, `errors`, `nvars`, `nclauses`, `clauses` |
| `dimacs_text of [nvars, clauses]` | the formula as DIMACS text |
| `clause_lists of clauses` | parsed clauses as a list of lists |

In a `model`, element *v* is `1` if variable *v* is true and `-1` if it is false;
element 0 is not used. The clauses of a parsed formula are one buffer with a 0
after each clause. All functions that take clauses accept that too, and it needs
much less memory than lists. A file that cannot be read raises an error; a
damaged formula has `ok` false and the reasons in `errors`.

If the answer `"UNSAT"` rests on assumptions, the proof ends with the clause
that says so: some assumption in the core is false. To check it, add the
literals of the core to the formula, one clause for each.

A call that is interrupted, for example because the memory ran out, leaves a
session with the status `"BROKEN"`. After that, every call but `cdcl_result`
raises an error, and `cdcl_result` has that status and no model.

`options` is a dict and can be left out. Unknown names and values out of range
raise an error, and so do literals out of range and formulas beyond the limits
[above](#command-line).

| Option | Default | Meaning |
|---|---|---|
| `restart_policy` | `"ema"` | restart when recent learnt clauses are worse than average; `"luby"` and `"geometric"` follow a schedule, `"none"` never restarts |
| `restart_first` | `50` | fewest conflicts between restarts, and the unit of the two schedules |
| `restart_growth` | `1.5` | factor between the intervals of `"geometric"` |
| `restart_margin` | `1.2` | how much worse than average counts for `"ema"` |
| `phase_policy` | `"saved"` | the value a decision tries first: `"saved"` and `"saved_negative"` repeat the variable's last value, starting from true and from false; `"positive"` and `"negative"` always use the same one |
| `var_decay` | `0.95` | how fast the activity of a variable fades, from 0.5 to 0.999 |
| `reduce_policy` | `"glue"` | delete the worse half of the unused learnt clauses from time to time; `"none"` deletes only those that are always true by then |
| `reduce_first` | `2000` | conflicts before the first deletion |
| `reduce_step` | `300` | how much that interval grows each time, at least 1 |
| `proof` | `false` | record a DRAT refutation |
| `proof_deletions` | `true` | record deleted clauses in it, which makes checking faster |

The same input and options always give the same search and the same counters.
`--gf2` and the DPLL solvers are not part of the package.

[`lib/solver.eigs`](lib/solver.eigs) is the whole CDCL solver in one file that
loads nothing and touches no files. It runs unmodified on the freestanding
EigenScript runtime; [EigenOS](https://github.com/InauguralSystems/EigenOS)
builds it into a desktop application.

## Speed

EigenMiniSat is a correct solver first. It runs on the EigenScript VM, which makes
each step of the search slower than in a native solver. On a 2.1 GHz Xeon with
EigenScript 0.49.1, against MiniSat 2.2.1 and CaDiCaL 1.7.3 (medians of five runs):

- A satisfiable random formula of 300,000 variables and 800,000 clauses takes 7.0
  seconds, 0.8 of them to read the file, and 160 MB. MiniSat takes 2.5 seconds and
  120 MB, CaDiCaL 1.4 seconds and 160 MB.
- When the search needs many conflicts, EigenMiniSat needs fewer of them than
  MiniSat but makes 50 to 150 times fewer propagations per second. An
  unsatisfiable random formula of 200 variables takes 12 seconds against
  MiniSat's 0.6, and nine pigeons in eight holes 17.5 seconds against 0.2.

So it is the right tool where a solver has to run inside an EigenScript program,
and not for formulas that take a native solver more than seconds.
[`benchmarks/README.md`](benchmarks/README.md#times-against-minisat) has the whole
table and the commands, and [the Tseitin ladder](benchmarks/TSEITIN_LADDER.md) how
the time grows on formulas that are hard by construction.

## Development

[`CONTRIBUTING.md`](CONTRIBUTING.md) explains how to run the tests and what a
change needs. The project also serves EigenScript as a demanding program: gaps
in the language that turn up here are fixed there, and
[`GAPS.md`](GAPS.md) keeps track of them.

## License

[MIT](LICENSE). One function follows MiniSat; [`NOTICE.md`](NOTICE.md) has its
copyright notice and license.
