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
RUN_LOG="$SUPPORT_ROOT/direct-run.log"

if [ ! -x "$RUNTIME_PYTHON" ] || \
  ! "$RUNTIME_PYTHON" -c 'import pandas, openpyxl, imageio_ffmpeg' >/dev/null 2>&1; then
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

MATCH_DIR="${1:-}"
if [ -z "$MATCH_DIR" ]; then
  MATCH_DIR="$(osascript -e 'POSIX path of (choose folder with prompt "选择一个比赛项目文件夹")' 2>/dev/null || true)"
fi

if [ -z "$MATCH_DIR" ]; then
  echo "没有选择比赛项目文件夹。"
  read -r -p "按回车关闭窗口…" _
  exit 1
fi

shift 2>/dev/null || true
mkdir -p "$SUPPORT_ROOT"
echo "" >> "$RUN_LOG"
echo "JETT 一键出数据时间：$(date '+%Y-%m-%d %H:%M:%S')" >> "$RUN_LOG"
set +e
"$RUNTIME_PYTHON" "$ROOT/main.py" --match "$MATCH_DIR" --images --video "$@" 2>&1 | tee -a "$RUN_LOG"
STATUS=${PIPESTATUS[0]}
set -e
if [ "$STATUS" -ne 0 ]; then
  echo ""
  echo "出数据失败，完整日志：$RUN_LOG"
  if [ -t 0 ]; then
    read -r -p "按回车关闭窗口…" _
  fi
fi
exit "$STATUS"
