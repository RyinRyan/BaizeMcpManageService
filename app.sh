#!/bin/sh
# Start the service from the repository root. The run log is written by the service itself to
# server.log_dir (default ./applog/logs/baize-mcp-manage.log); this redirect only keeps the raw
# stdout and stderr, such as startup errors raised before logging is configured.
set -eu
cd "$(dirname "$0")"
mkdir -p ../applog
exec python3 -u main.py >>../applog/terminal.log 2>&1
