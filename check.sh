#!/bin/sh
set -eu
cd "$(dirname "$0")"
python3 audit.py
python3 -m unittest discover -s tests -p test_playroom.py
mkdir -p runs/check
python3 jamlin.py doctor
python3 core/instrument.py build > runs/check/engines.json
BRAIN_NATIVE_TEST=1 python3 -m unittest discover -s tests -v
python3 core/instrument.py selftest > runs/check/native.json
python3 core/coverage.py runs/check/native.json
python3 core/instrument.py baseline-test > runs/check/baseline.json
python3 core/optional/producer/test_producer.py "$PWD/core"
sh core/upstream/tests/run.sh
python3 jamlin.py play examples/start.json runs/check/starter --render
