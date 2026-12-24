#!/usr/bin/env bash
# Every test that needs only Python and the EigenScript runtime, and one run
# of each benchmark, which checks its own answers. run_proof_check.sh has the
# tests that need drat-trim.
# Usage: tests/run_smoke.sh [BENCHMARK SIZE]
set -euo pipefail
# a relative path means another file after the cd
if [[ ${EIGENSCRIPT_BIN:-} == [!/]*/* ]]; then
    export EIGENSCRIPT_BIN=$PWD/$EIGENSCRIPT_BIN
fi
cd "$(dirname "$0")/.."
eigs=${EIGENSCRIPT_BIN:-$(command -v eigenscript || echo ../EigenScript/src/eigenscript)}
if ! command -v "$eigs" >/dev/null; then
    echo "$eigs not found. CONTRIBUTING.md says how to set it up." >&2
    exit 3
fi

# A test that stops early exits with 0 too, so look for its last line.
run_eigs() {
    local output
    if output=$("$eigs" "$@" 2>&1) && [[ $output == *_ALL_PASS ]]; then
        echo "$1: ${output##*$'\n'}"
    else
        printf '%s\n%s\n' "$output" "$1: FAILED"
        exit 1
    fi
}

for test in tests/test_*.eigs; do
    run_eigs "$test"
done
run_eigs tests/fuzz_sessions.eigs 1 300
for test in tests/test_*.py; do
    if [ "$test" != tests/test_proofs.py ]; then
        echo "$test"
        python3 -m unittest discover -s tests -p "${test##*/}"
    fi
done
python3 tests/fuzz_dimacs.py

# --proof-bench takes longer than all of this and is a CI step of its own.
for mode in bench policy-bench random-bench parse-bench storage-bench; do
    "$eigs" minisat.eigs "--$mode" --size "${1:-1}"
done
"$eigs" minisat.eigs --corpus-bench
echo "run_smoke.sh: all passed"
