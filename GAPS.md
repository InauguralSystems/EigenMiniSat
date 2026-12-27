# Gaps in EigenScript

This solver is also a test of the language: what it lacks, or does badly, shows
here and is fixed there. The tables list what was found and is still open. A row
goes when the EigenScript version in `ci.yml` has the fix, together with the way
around it. What earlier versions of the solver found is in
[`docs/history/GAPS.md`](docs/history/GAPS.md).

ES is [EigenScript](https://github.com/InauguralSystems/EigenScript), OU is
[ouroboros](https://github.com/InauguralSystems/ouroboros), its compiler.

## What the solver works around

| Gap | Issue | Here |
|---|---|---|
| The compiled solver is slower than the interpreted one, because numeric parameters are boxed | [OU#422] | It is distributed as source; `tests/check_aot.py` compares the answers of the two, not their speed |
| A number that comes from `len`, `num` or `floor` slows down the loop it bounds | [ES#3296] | `+ 0` or `+ 0.0` after it in the hot functions |
| A negative integer literal, `not i`, `if i:` and `//` take a loop out of compiled code | [ES#3298] | The hot functions do without them |
| At most four loops of a function are compiled | [ES#3299] | The hot functions have no more, except `_cdcl_minimize`, which runs once per conflict |
| A dict takes ever longer to add a key once there are some 100,000 different ones; fixed after v0.49.1 | [ES#3276] | `lib/xor.eigs` keeps its table in a `buffer` |
| A lambda that uses a variable of its function, and the elements of a `byte_buffer`, do not compile to a native program | [OU#337], [OU#449] | `lib/xor.eigs` uses neither |
| `range` builds a list first and takes no more than 1,000,000 elements | [ES#3243] | `loop while` over variables, clauses and literals |
| `trim` keeps a vertical tab and a form feed | [ES#3293] | `_dimacs_blanks` in `lib/dimacs.eigs` |
| No builtin only answers whether a text matches a regular expression: `regex_match` also asks for every group, which takes ten times as long and up to 16 bytes for every byte of the text | [ES#3330] | `looks_like_proof` in `minisat.eigs` uses `regex_find`, which asks for no group but copies every match |
| The `args` module cannot be told which options take a value | [ES#3288] | `minisat.eigs` reads its arguments itself |
| `write` does not notice that standard output failed | [ES#3286] | Answers go through `print` |
| `exec_capture` cuts off output after 10 MB | [ES#3287] | Compressed formulas are refused, not decompressed |
| `random_int` uses the lowest bits of its generator: 1,000 seeds give 4 different sequences of coin flips | [ES#3310] | `random_between` in `lib/families.eigs` |
| `--lint` checks only the first file it is given | [ES#3292] | CI calls it once per file |
| A question word assigned with `is` at the end of a block in a function does nothing, and makes the whole program observed and more than twice as slow | [ES#3316] | CI lints every file, and `tests/test_cli.py` checks that nothing is observed |
| A function cannot set a variable of a loaded file, unless its own file sets it too | [ES#3234] | `tests/test_solver.eigs` and `tests/fuzz_sessions.eigs` set `_CDCL_MAX_CELLS`, and `tests/test_dimacs.eigs` `_DIMACS_STEP`, at their top level |

## What users can run into

| Gap | Issue | Effect |
|---|---|---|
| A buffer made by `buffer` holds at most 10,000,000 numbers | [ES#3295] | The limits on variables and literals in the README |
| A failed read looks like the end of the file | [ES#3285] | A formula on a bad disk is refused as damaged, without the real reason |
| A file can only be read whole, and not beyond 512 MiB | [ES#3291] | The text of the formula stays in memory while it is read, and `--proof` reads an old proof whole to check every line of it |
| `read_line` reads a line of any length | [ES#3313] | A formula on a named pipe or a socket is measured line by line, so one line can take more memory than the README allows |
| A dropped list or dict, and what it holds, can stay in memory until the collector's next pass | [ES#3303], [ES#3308] | A formula with a comment line after every clause takes 1.8 times the memory to read, and a program that uses the package can need more memory than the data it keeps |
| `write_text` cannot append | [ES#3302] | A proof stays in memory until the search ends |
| A program cannot react to Ctrl-C | [ES#3289] | An interrupted search ends without its counters; `--time-limit` prints them |
| `--bundle` leaves out files, loses arguments after the 253rd and leaves files behind | [ES#3284], [ES#3279], [ES#3278], [ES#3277] | The solver is not offered as a bundled program |

## Found here, not in the way

| Gap | Issue |
|---|---|
| Regular expressions: anchors after a match, an exhausted `regexec`, quadratic `regex_find`, another meaning once a window is open | [ES#3282], [ES#3283], [ES#3300], [ES#3331] |
| `dispatch` with its arguments in a variable leaks what the handler returns | [ES#3301] |
| `int_vector_fill` takes many times what `fill` takes | [ES#3297] |
| A stack overflow prints thousands of lines | [ES#3290] |
| `--pkg` accepts a package that cannot be imported | [ES#3280] |
| `--bundle` can destroy its input | [ES#3281] |
| Compiled programs: `len` walks the list, a wrong function is called, an exit status is lost, memory is not freed | [OU#430], [OU#451], [OU#431], [OU#432], [OU#452], [OU#231] |

[ES#3234]: https://github.com/InauguralSystems/EigenScript/issues/3234
[ES#3243]: https://github.com/InauguralSystems/EigenScript/issues/3243
[ES#3276]: https://github.com/InauguralSystems/EigenScript/issues/3276
[ES#3277]: https://github.com/InauguralSystems/EigenScript/issues/3277
[ES#3278]: https://github.com/InauguralSystems/EigenScript/issues/3278
[ES#3279]: https://github.com/InauguralSystems/EigenScript/issues/3279
[ES#3280]: https://github.com/InauguralSystems/EigenScript/issues/3280
[ES#3281]: https://github.com/InauguralSystems/EigenScript/issues/3281
[ES#3282]: https://github.com/InauguralSystems/EigenScript/issues/3282
[ES#3283]: https://github.com/InauguralSystems/EigenScript/issues/3283
[ES#3284]: https://github.com/InauguralSystems/EigenScript/issues/3284
[ES#3285]: https://github.com/InauguralSystems/EigenScript/issues/3285
[ES#3286]: https://github.com/InauguralSystems/EigenScript/issues/3286
[ES#3287]: https://github.com/InauguralSystems/EigenScript/issues/3287
[ES#3288]: https://github.com/InauguralSystems/EigenScript/issues/3288
[ES#3289]: https://github.com/InauguralSystems/EigenScript/issues/3289
[ES#3290]: https://github.com/InauguralSystems/EigenScript/issues/3290
[ES#3291]: https://github.com/InauguralSystems/EigenScript/issues/3291
[ES#3292]: https://github.com/InauguralSystems/EigenScript/issues/3292
[ES#3293]: https://github.com/InauguralSystems/EigenScript/issues/3293
[ES#3295]: https://github.com/InauguralSystems/EigenScript/issues/3295
[ES#3296]: https://github.com/InauguralSystems/EigenScript/issues/3296
[ES#3297]: https://github.com/InauguralSystems/EigenScript/issues/3297
[ES#3298]: https://github.com/InauguralSystems/EigenScript/issues/3298
[ES#3299]: https://github.com/InauguralSystems/EigenScript/issues/3299
[ES#3300]: https://github.com/InauguralSystems/EigenScript/issues/3300
[ES#3301]: https://github.com/InauguralSystems/EigenScript/issues/3301
[ES#3302]: https://github.com/InauguralSystems/EigenScript/issues/3302
[ES#3303]: https://github.com/InauguralSystems/EigenScript/issues/3303
[ES#3308]: https://github.com/InauguralSystems/EigenScript/issues/3308
[ES#3310]: https://github.com/InauguralSystems/EigenScript/issues/3310
[ES#3313]: https://github.com/InauguralSystems/EigenScript/issues/3313
[ES#3316]: https://github.com/InauguralSystems/EigenScript/issues/3316
[ES#3330]: https://github.com/InauguralSystems/EigenScript/issues/3330
[ES#3331]: https://github.com/InauguralSystems/EigenScript/issues/3331
[OU#231]: https://github.com/InauguralSystems/ouroboros/issues/231
[OU#337]: https://github.com/InauguralSystems/ouroboros/issues/337
[OU#422]: https://github.com/InauguralSystems/ouroboros/issues/422
[OU#430]: https://github.com/InauguralSystems/ouroboros/issues/430
[OU#431]: https://github.com/InauguralSystems/ouroboros/issues/431
[OU#432]: https://github.com/InauguralSystems/ouroboros/issues/432
[OU#449]: https://github.com/InauguralSystems/ouroboros/issues/449
[OU#451]: https://github.com/InauguralSystems/ouroboros/issues/451
[OU#452]: https://github.com/InauguralSystems/ouroboros/issues/452
