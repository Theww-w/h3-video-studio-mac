#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
app_dir="${1:-$PWD/小顽意.app}"
icon_work="$(mktemp -d)"
trap 'rm -rf "$icon_work"' EXIT
mkdir -p "$app_dir/Contents/MacOS" "$app_dir/Contents/Resources" "$icon_work/App.iconset"
swiftc MacAppLauncher.swift -o "$app_dir/Contents/MacOS/H3Studio"
for size in 16 32 128 256 512; do
  for scale in 1 2; do
    suffix=""
    if [ "$scale" -eq 2 ]; then suffix="@2x"; fi
    pixels=$((size * scale))
    sips -z "$pixels" "$pixels" app-icon.png --out "$icon_work/App.iconset/icon_${size}x${size}${suffix}.png" >/dev/null
  done
done
iconutil -c icns "$icon_work/App.iconset" -o "$app_dir/Contents/Resources/H3.icns"
/usr/libexec/PlistBuddy -c "Clear dict" "$app_dir/Contents/Info.plist" >/dev/null 2>&1 || true
for pair in "CFBundleName:小顽意" "CFBundleDisplayName:小顽意" "CFBundleIdentifier:local.h3studio.mac" "CFBundleVersion:2" "CFBundleShortVersionString:1.1" "CFBundleExecutable:H3Studio" "CFBundleIconFile:H3" "CFBundlePackageType:APPL"; do
  name="${pair%%:*}"
  value="${pair#*:}"
  /usr/libexec/PlistBuddy -c "Add :$name string $value" "$app_dir/Contents/Info.plist"
done
codesign --force --sign - "$app_dir" >/dev/null 2>&1
touch "$app_dir"
echo "已生成 $app_dir"
