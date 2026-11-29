#!/usr/bin/env sh
# Launch Clawd on Linux (creates a local venv on first run).
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install -q -r requirements.txt
fi
exec .venv/bin/python -m clawd_pet "$@"
