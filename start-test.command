#!/bin/sh
set -eu
cd -- "$(dirname -- "$0")"
if [ ! -x ".venv/bin/python" ]; then
  echo "Missing reviewed Python environment. Follow README.md first."
  exit 1
fi
exec ".venv/bin/python" "scripts/start_local.py" "$@"
