#!/usr/bin/env bash
# The recorded outputs, byte for byte (test_corpus.py). run_smoke.sh includes
# them. This file is here because tools/consumer_acceptance.sh of EigenScript
# runs it by name.
exec python3 "$(dirname "$0")/test_corpus.py" Recorded
