#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
sh build_scripts/architecture.sh
python -m pip check
python -m compileall -q main.py pack.py src tests
python -m unittest discover -s tests -v
