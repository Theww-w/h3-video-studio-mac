#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if [ "$(uname -m)" != arm64 ]; then
  echo "请用原生 Apple 芯片终端运行（arm64）。"
  exit 1
fi
brew=/opt/homebrew/bin/brew
if [ ! -x "$brew" ]; then
  echo "请先按 https://brew.sh/ 的说明安装 Apple 芯片版 Homebrew，再运行此脚本。"
  exit 1
fi
export PATH="/opt/homebrew/bin:$PATH"
"$brew" install python@3.12 python-tk@3.12 ffmpeg yt-dlp
/opt/homebrew/bin/python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: numpy==1.26.4 Pillow==11.3.0 opencv-python-headless==4.11.0.86 onnxruntime==1.22.1
.venv/bin/python -B -c 'import platform, tkinter, cv2, PIL, onnxruntime; assert platform.machine() == "arm64"; print("依赖检查通过")'
ffmpeg -hide_banner -encoders 2>/dev/null | grep libx264
echo "安装完成。执行 bash start.command 启动。"
