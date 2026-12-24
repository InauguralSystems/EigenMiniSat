#!/usr/bin/env bash
# The tests that need drat-trim: refutations of the corpus, and random formulas
# through every solver. Exits with 3 if there is no drat-trim on the PATH or in
# DRAT_TRIM.
set -euo pipefail
# a relative path means another file after the cd
for name in EIGENSCRIPT_BIN DRAT_TRIM; do
    if [[ ${!name:-} == [!/]*/* ]]; then
        export "$name=$PWD/${!name}"
    fi
done
cd "$(dirname "$0")/.."
if ! command -v "${DRAT_TRIM:-drat-trim}" >/dev/null; then
    cat >&2 <<'END'
drat-trim not found. Put it on the PATH or set DRAT_TRIM. CI builds it so:
    git clone https://github.com/marijnheule/drat-trim.git /tmp/drat-trim
    git -C /tmp/drat-trim checkout --detach 2e3b2dc0ecf938addbd779d42877b6ed69d9a985
    cc -O2 -o /tmp/drat-trim/drat-trim /tmp/drat-trim/drat-trim.c
END
    exit 3
fi
python3 -m unittest discover -s tests -p test_proofs.py
python3 tests/fuzz_differential.py
