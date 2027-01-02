#!/bin/bash
# Run by the signed launcher. Only the version-specific directory is published.
set -euo pipefail
umask 077
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
resources="$(cd "$(dirname "$0")/.." && pwd)"
target="$1"
[[ "$target" == "$JETT_SUPPORT_ROOT/runtime-offline-1.1.2" ]] || exit 2
expected="$(cat "$resources/runtime.sha256")"
[[ "$expected" =~ ^[0-9a-f]{64}$ ]] || exit 2
ready() {
  local dir="$1" path
  [[ ! -L "$dir" && -f "$dir/runtime-version" && "$(cat "$dir/runtime-version")" == "$expected" ]] || return 1
  for path in python/bin/python3 node/bin/node ffmpeg/bin/ffmpeg ffmpeg/bin/ffprobe; do
    [[ -x "$dir/$path" ]] || return 1
  done
  [[ -f "$dir/node/node_modules/playwright/cli.js" &&
     -d "$dir/analytics-runtime/py3.12-arm64/cv2" &&
     -d "$dir/analytics-runtime/py3.12-arm64/onnxruntime" &&
     -f "$dir/analytics-runtime/object_detection_nanodet_2022nov.onnx" ]] || return 1
  for path in "$dir"/playwright-browsers/chromium_headless_shell-*/*/{chrome-headless-shell,headless_shell}; do
    if [[ -x "$path" ]]; then return 0; fi
  done
  return 1
}
if ready "$target"; then exit 0; fi
mkdir -p "$JETT_SUPPORT_ROOT"
stage="$(mktemp -d "$JETT_SUPPORT_ROOT/.jett-offline.XXXXXXXX")"
trap 'rm -rf "$stage"' EXIT
echo '正在校验内置组件…'
actual="$(shasum -a 256 < "$resources/runtime.tar.gz")"
[[ "${actual%% *}" == "$expected" ]] || { echo '安装包校验失败。' >&2; exit 1; }
echo '正在展开本地录像识别、图表和视频工具…'
mkdir "$stage/runtime"
tar -xzf "$resources/runtime.tar.gz" -C "$stage/runtime"
printf '%s\n' "$expected" > "$stage/runtime/runtime-version"
ready "$stage/runtime"
# Preserve a damaged/incomplete copy. Never merge into a user's old runtime.
if ready "$target"; then exit 0; fi
if [[ -e "$target" || -L "$target" ]]; then
  mv "$target" "$target.backup-${stage##*.}"
fi
mv "$stage/runtime" "$target"
