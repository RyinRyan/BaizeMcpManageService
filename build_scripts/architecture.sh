#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
python -m unittest discover -s tests/architecture -v
python -m ruff check src tests main.py pack.py
python -m ruff format --check src main.py pack.py tests/architecture
python -m pyright
