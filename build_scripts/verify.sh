#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
python -m pip check
python -m compileall -q main.py pack.py src tests
python -m ruff check src tests main.py pack.py
python -m ruff format --check src main.py
python -m pyright
python -m unittest discover -s tests -v
