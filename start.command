#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
export PATH="$PWD/runtime:$PWD/.venv/bin:/opt/homebrew/bin:$PATH"
if [ ! -x .venv/bin/python ]; then
  echo "请先运行 bash setup.command 安装运行环境。"
  exit 1
fi
runtime_root="$(.venv/bin/python -c 'import sys; print(sys.base_prefix)')"
for version in 9.0 8.6; do
  if [ -f "$runtime_root/lib/tcl$version/init.tcl" ]; then
    export TCL_LIBRARY="$runtime_root/lib/tcl$version"
  fi
  if [ -f "$runtime_root/lib/tk$version/tk.tcl" ]; then
    export TK_LIBRARY="$runtime_root/lib/tk$version"
  fi
done
exec .venv/bin/python -B -X utf8 studio.py "$@"
