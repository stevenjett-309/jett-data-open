#!/bin/bash

set -eu
ROOT="$(cd "$(dirname "$0")" && pwd)"

if [ "$(uname -s)" = "Darwin" ]; then
  DEFAULT_SUPPORT="${HOME}/Library/Application Support/JETT篮球桌面软件"
else
  DEFAULT_SUPPORT="${HOME}/.local/share/jett-basketball"
fi
SUPPORT_ROOT="${JETT_SUPPORT_ROOT:-$DEFAULT_SUPPORT}"
RUNTIME_ROOT="$SUPPORT_ROOT/runtime"
RUNTIME_PYTHON="$RUNTIME_ROOT/python/bin/python3"
LAUNCH_LOG="$SUPPORT_ROOT/launch.log"

if [ ! -x "$RUNTIME_PYTHON" ] || \
  ! "$RUNTIME_PYTHON" -c 'import pandas, openpyxl, imageio_ffmpeg' >/dev/null 2>&1; then
  if [ "${JETT_SKIP_AUTO_INSTALL:-0}" = "1" ]; then
    echo "JETT 运行环境尚未安装。请先双击“安装JETT运行环境.command”。"
    exit 1
  fi
  "$ROOT/安装JETT运行环境.command" --no-pause
fi

export JETT_SUPPORT_ROOT="$SUPPORT_ROOT"
export JETT_NODE_MODULES="$RUNTIME_ROOT/node/node_modules"
export PLAYWRIGHT_BROWSERS_PATH="$RUNTIME_ROOT/playwright-browsers"
if [ -f "$RUNTIME_ROOT/node.path" ] && [ -x "$(head -n 1 "$RUNTIME_ROOT/node.path")" ]; then
  JETT_NODE="$(head -n 1 "$RUNTIME_ROOT/node.path")"
  export JETT_NODE
elif command -v node >/dev/null 2>&1; then
  JETT_NODE="$(command -v node)"
  export JETT_NODE
fi

mkdir -p "$SUPPORT_ROOT"
echo "" >> "$LAUNCH_LOG"
echo "JETT 启动时间：$(date '+%Y-%m-%d %H:%M:%S')" >> "$LAUNCH_LOG"
set +e
"$RUNTIME_PYTHON" "$ROOT/desktop_app.py" --open "$@" 2>&1 | tee -a "$LAUNCH_LOG"
STATUS=${PIPESTATUS[0]}
set -e
if [ "$STATUS" -ne 0 ]; then
  echo ""
  echo "JETT 启动失败，完整日志：$LAUNCH_LOG"
  if [ -t 0 ]; then
    read -r -p "按回车关闭窗口…" _
  fi
fi
exit "$STATUS"
