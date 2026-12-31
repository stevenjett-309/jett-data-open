#!/bin/bash
# Sourced by the installer only on Apple Silicon, macOS 14+.
# Pin the publisher's release digest before unpacking into private storage.
jett_bootstrap() (
  set -eu
  umask 077
  case "$1" in
    python)
      # astral-sh/python-build-standalone, 20261215, aarch64-apple-darwin install_only_stripped
      name=cpython-3.12.16-20261215
      url=https://api.github.com/repos/astral-sh/python-build-standalone/releases/assets/887275365
      sha=608715a9847420a9928bdf8d2fb8138b85fdd688880a5f957c25513160597255
      ;;
    node)
      name=node-v22.24.0-darwin-arm64
      url="https://nodejs.org/dist/v22.24.0/$name.tar.gz"
      sha=3c50870c74752340f1413be9b5005f1b1d71dbbe8e1a890a9425568614a75b5b
      ;;
    *) exit 1 ;;
  esac
  dest="$RUNTIME_ROOT/$name"
  if [ ! -d "$dest" ]; then
    echo "正在下载 ${name}…" >&2
    scratch="$(/usr/bin/mktemp -d "$RUNTIME_ROOT/.bootstrap.XXXXXXXX")" || exit 1
    trap '/bin/rm -rf "$scratch"' EXIT
    /usr/bin/curl -q -fsSL --proto '=https' --proto-redir '=https' \
      --retry 2 --connect-timeout 15 --max-time 600 -H 'Accept: application/octet-stream' \
      "$url" -o "$scratch/runtime.tgz" || exit 1
    actual="$(/usr/bin/shasum -a 256 < "$scratch/runtime.tgz")" || exit 1
    if [ "${actual%% *}" != "$sha" ]; then
      echo "$name 校验失败，已停止安装。" >&2
      exit 1
    fi
    /bin/mkdir "$scratch/unpacked" || exit 1
    /usr/bin/tar -xzf "$scratch/runtime.tgz" --strip-components 1 -C "$scratch/unpacked" || exit 1
    /bin/mv "$scratch/unpacked" "$dest" || exit 1
  fi
  printf '%s\n' "$dest/bin"
)
