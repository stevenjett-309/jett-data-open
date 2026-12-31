#!/bin/bash

set -eu

ROOT="$(cd "$(dirname "$0")" && pwd)"
NO_PAUSE=0
SKIP_BROWSER=0
for argument in "$@"; do
  case "$argument" in
    --no-pause) NO_PAUSE=1 ;;
    --skip-browser) SKIP_BROWSER=1 ;;
  esac
done

if [ "$(uname -s)" = "Darwin" ]; then
  DEFAULT_SUPPORT="${HOME}/Library/Application Support/JETT篮球桌面软件"
else
  DEFAULT_SUPPORT="${HOME}/.local/share/jett-basketball"
fi
SUPPORT_ROOT="${JETT_SUPPORT_ROOT:-$DEFAULT_SUPPORT}"
RUNTIME_ROOT="$SUPPORT_ROOT/runtime"
PYTHON_RUNTIME="$RUNTIME_ROOT/python"
NODE_RUNTIME="$RUNTIME_ROOT/node"
BROWSER_RUNTIME="$RUNTIME_ROOT/playwright-browsers"
INSTALL_LOG="$SUPPORT_ROOT/install.log"

mkdir -p "$SUPPORT_ROOT" "$RUNTIME_ROOT"
exec > >(tee -a "$INSTALL_LOG") 2>&1

pause_if_needed() {
  if [ "$NO_PAUSE" -eq 0 ] && [ -t 0 ]; then
    read -r -p "按回车关闭窗口…" _
  fi
}

fail() {
  echo ""
  echo "安装失败：$1"
  echo "完整日志：$INSTALL_LOG"
  pause_if_needed
  exit 1
}

echo ""
echo "JETT 运行环境安装"
echo "运行环境目录：$RUNTIME_ROOT"
echo ""

AUTO_MAC=0
if [ "$(uname -s)" = Darwin ] && [ "$(uname -m)" = arm64 ] &&
   [ "$(/usr/bin/sw_vers -productVersion | cut -d. -f1)" -ge 14 ]; then
  AUTO_MAC=1
  source "$ROOT/tools/bootstrap_macos.sh"
fi

find_bootstrap_python() {
  local candidate=""
  local system_machine
  system_machine="$(uname -m)"
  for candidate in \
    "${JETT_BOOTSTRAP_PYTHON:-}" \
    "$(command -v python3 2>/dev/null || true)" \
    "/Library/Frameworks/Python.framework/Versions/Current/bin/python3" \
    "/opt/homebrew/bin/python3" \
    "/usr/local/bin/python3" \
    "${HOME}/.local/bin/python3"; do
    [ -n "$candidate" ] && [ -x "$candidate" ] || continue
    if [ "$AUTO_MAC" -eq 1 ]; then
      # The system stub can trigger an Xcode installation prompt.
      [ "$candidate" != /usr/bin/python3 ] || continue
      "$candidate" -c 'import sys; raise SystemExit(sys.version_info[:2] != (3, 12))' >/dev/null 2>&1 || continue
    fi
    "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' \
      >/dev/null 2>&1 || continue
    if [ "$(uname -s)" = "Darwin" ] && [ "$system_machine" = "arm64" ]; then
      [ "$("$candidate" -c 'import platform; print(platform.machine())' 2>/dev/null)" = "arm64" ] \
        || continue
    fi
    printf '%s\n' "$candidate"
    return 0
  done
  return 1
}

if [ "$AUTO_MAC" -eq 1 ] && [ -x "$PYTHON_RUNTIME/bin/python3" ]; then
  BOOTSTRAP_PYTHON="$PYTHON_RUNTIME/bin/python3"
else
  BOOTSTRAP_PYTHON="$(find_bootstrap_python || true)"
  if [ -z "$BOOTSTRAP_PYTHON" ] && [ "$AUTO_MAC" -eq 1 ]; then
    PY_BIN="$(jett_bootstrap python)" || fail "无法安装 Python 3.12，请检查网络后重试。"
    BOOTSTRAP_PYTHON="$PY_BIN/python3"
  fi
fi
if [ -z "$BOOTSTRAP_PYTHON" ]; then
  fail "没有找到可用的原生 Python 3.10 或更新版本。"
fi
echo "基础 Python：$BOOTSTRAP_PYTHON"

if [ ! -x "$PYTHON_RUNTIME/bin/python3" ]; then
  echo "正在创建独立 Python 运行环境…"
  "$BOOTSTRAP_PYTHON" -m venv "$PYTHON_RUNTIME" || fail "无法创建 Python 运行环境。"
fi

RUNTIME_PYTHON="$PYTHON_RUNTIME/bin/python3"
echo "正在安装 Python 组件…"
"$RUNTIME_PYTHON" -m pip install --disable-pip-version-check --upgrade pip \
  || fail "无法更新 Python 安装工具，请检查网络。"
"$RUNTIME_PYTHON" -m pip install --disable-pip-version-check -r "$ROOT/requirements.txt" \
  || fail "无法安装 Python 组件，请检查网络。"
if ! "$RUNTIME_PYTHON" -c 'import pandas, openpyxl, imageio_ffmpeg'; then
  fail "Python 组件安装后仍无法载入。"
fi

if [ "$SKIP_BROWSER" -eq 0 ]; then
  find_node() {
    local candidate=""
    local system_machine
    system_machine="$(uname -m)"
    for candidate in \
      "${JETT_NODE:-}" \
      "$(command -v node 2>/dev/null || true)" \
      "${HOME}/.local/bin/node" \
      "/opt/homebrew/bin/node" \
      "/usr/local/bin/node"; do
      [ -n "$candidate" ] && [ -x "$candidate" ] || continue
      "$candidate" --version >/dev/null 2>&1 || continue
      if [ "$AUTO_MAC" -eq 1 ]; then
        "$candidate" -e 'process.exit(Number(process.versions.node.split(".")[0]) < 18 ? 1 : 0)' >/dev/null 2>&1 || continue
      fi
      if [ "$(uname -s)" = "Darwin" ] && [ "$system_machine" = "arm64" ]; then
        [ "$("$candidate" -p 'process.arch' 2>/dev/null)" = "arm64" ] || continue
      fi
      printf '%s\n' "$candidate"
      return 0
    done
    return 1
  }

  find_npm() {
    local node_binary="$1"
    local node_directory="$2"
    local candidate=""
    for candidate in \
      "$(command -v npm 2>/dev/null || true)" \
      "$node_directory/npm" \
      "${HOME}/.local/bin/npm" \
      "/opt/homebrew/bin/npm" \
      "/usr/local/bin/npm"; do
      [ -n "$candidate" ] && [ -x "$candidate" ] || continue
      "$node_binary" "$candidate" --version >/dev/null 2>&1 || continue
      printf '%s\n' "$candidate"
      return 0
    done
    return 1
  }

  NODE_BIN="$(find_node || true)"
  NPM_BIN="$(find_npm "${NODE_BIN:-/missing}" "$(dirname "${NODE_BIN:-/missing}")" || true)"
  if [ "$AUTO_MAC" -eq 1 ] && { [ -z "$NODE_BIN" ] || [ -z "$NPM_BIN" ]; }; then
    NODE_DIR="$(jett_bootstrap node)" || fail "无法安装 Node.js，请检查网络后重试。"
    NODE_BIN="$NODE_DIR/node"
    NPM_BIN="$NODE_DIR/npm"
    export PATH="$NODE_DIR:$PATH"
  fi
  if [ -n "$NODE_BIN" ] && [ -n "$NPM_BIN" ]; then
    echo "Node.js：$NODE_BIN"
    echo "npm：$NPM_BIN"
    echo "正在安装图片生成组件…"
    mkdir -p "$NODE_RUNTIME" "$BROWSER_RUNTIME"
    "$NODE_BIN" "$NPM_BIN" install \
      --prefix "$NODE_RUNTIME" \
      --no-audit \
      --no-fund \
      --save-exact \
      "playwright@1.61.1" \
      || fail "无法安装 Playwright，请检查 Node.js/npm 和网络。"
    PLAYWRIGHT_BROWSERS_PATH="$BROWSER_RUNTIME" \
      "$NODE_BIN" "$NODE_RUNTIME/node_modules/playwright/cli.js" install chromium \
      || fail "无法下载 Chromium，请检查网络和磁盘空间。"
    printf '%s\n' "$NODE_BIN" > "$RUNTIME_ROOT/node.path"
    if ! NODE_PATH="$NODE_RUNTIME/node_modules" \
      PLAYWRIGHT_BROWSERS_PATH="$BROWSER_RUNTIME" \
      "$NODE_BIN" -e \
      'const { chromium } = require("playwright"); (async () => { const browser = await chromium.launch({ headless: true }); await browser.close(); })().catch(error => { console.error(error); process.exit(1); });'; then
      fail "Chromium 安装后无法启动。"
    fi
  else
    fail "没有找到 Node.js/npm，无法安装图片生成组件。"
  fi
fi

FFMPEG_PATH="$("$RUNTIME_PYTHON" -c 'import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())')"
if "$FFMPEG_PATH" -version >/dev/null 2>&1; then
  echo "视频引擎可用：$FFMPEG_PATH"
else
  fail "FFmpeg 安装后无法启动。"
fi
printf '%s\n' "1.0.0" > "$RUNTIME_ROOT/runtime-version"

echo ""
echo "JETT 运行环境安装完成。"
echo "安装日志：$INSTALL_LOG"
pause_if_needed
