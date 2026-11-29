#!/usr/bin/env sh
# Launch Clawd in the background on Linux (creates a local venv on first run).
set -e
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install -q -r requirements.txt
fi
# Detach so Clawd keeps running in the background after this shell exits.
log="${XDG_CACHE_HOME:-$HOME/.cache}/clawd.log"
mkdir -p "$(dirname "$log")"
nohup .venv/bin/python -m clawd_pet "$@" >>"$log" 2>&1 &
