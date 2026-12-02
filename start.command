#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
export PATH="/opt/homebrew/bin:$PATH"
if [ ! -x .venv/bin/python ]; then
  echo "请先执行 bash setup.command"
  exit 1
fi
exec .venv/bin/python -B -X utf8 studio.py "$@"
