#!/bin/sh
# Start the service from the repository root; logs go to ../applog/terminal.log.
set -eu
cd "$(dirname "$0")"
mkdir -p ../applog
exec python3 -u main.py >>../applog/terminal.log 2>&1
