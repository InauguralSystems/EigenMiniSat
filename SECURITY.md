# Security policy

## Reporting a vulnerability

Please report it privately, by mail to `contact@inauguralsystems.com` with
`[SECURITY]` in the subject. Include the command, the input file and the output
of `eigenscript minisat.eigs --version` and `eigenscript --version`.

## What counts

EigenMiniSat reads formulas and options, writes the proof file you name, and
opens no network connections. A formula or an option that makes it do anything
else is a vulnerability.

A wrong answer is not, but it is the most urgent kind of bug: please open a
[public issue](https://github.com/InauguralSystems/EigenMiniSat/issues/new/choose),
so that everyone who relies on the solver learns of it.

A formula can always make a solver run for a long time or use a lot of memory.
That is not a vulnerability either. If you solve formulas from people you do not
trust, set the limits that the [README](README.md#command-line) describes.

Problems in the EigenScript runtime belong to the
[EigenScript repository](https://github.com/InauguralSystems/EigenScript/security).

## Supported versions

| Version | Supported |
|---|---|
| 0.2.x | yes |
| 0.1.0, and commits before 0.2.0 | no |

In 0.1.0, `--cdcl` can learn clauses that do not follow from the formula. No
wrong answer from it is known, but it cannot write a proof, so nothing would
show one. Later commits, up to 4a360f0, call some unsatisfiable formulas
satisfiable ([#168](https://github.com/InauguralSystems/EigenMiniSat/issues/168)).
