#!/bin/bash
# Build-time downloads only. Never copy an installed user's application support.
set -euo pipefail
[[ "$(uname -s)" == Darwin && "$(uname -m)" == arm64 ]] || { echo "Build on Apple Silicon" >&2; exit 1; }
dest="$1"
base="$(cd "$(dirname "$0")/../.." && pwd)"
tmp="$(mktemp -d "${TMPDIR:-/tmp}/jett-runtime.XXXXXXXX")"
trap 'rm -rf "$tmp"' EXIT
unset PYTHONHOME PYTHONPATH __PYVENV_LAUNCHER__ PYTHONPYCACHEPREFIX NODE_PATH NODE_OPTIONS \
  PLAYWRIGHT_CHROMIUM_EXECUTABLE IMAGEIO_FFMPEG_EXE PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 COPYFILE_DISABLE=1
export JETT_SUPPORT_ROOT="$tmp/support" JETT_DATA_ROOT="$tmp/empty"
runtime="$tmp/runtime"
export JETT_VISION_ROOT="$runtime/analytics-runtime"
export PLAYWRIGHT_BROWSERS_PATH="$runtime/playwright-browsers"
RUNTIME_ROOT="$tmp/download"
mkdir -p "$RUNTIME_ROOT" "$runtime/ffmpeg/bin" "$PLAYWRIGHT_BROWSERS_PATH"
source "$base/tools/bootstrap_macos.sh"
pybin="$(jett_bootstrap python)"
nodebin="$(jett_bootstrap node)"
mv "$(dirname "$pybin")" "$runtime/python"
mv "$(dirname "$nodebin")" "$runtime/node"
export PATH="$runtime/python/bin:$runtime/node/bin:/usr/bin:/bin:/usr/sbin:/sbin"
python="$runtime/python/bin/python3"
node="$runtime/node/bin/node"
"$python" -I -B -m pip --isolated --disable-pip-version-check install --no-input \
  --no-compile --no-cache-dir --only-binary=:all: -r "$base/requirements.txt" numpy==2.5.1
"$python" -I -B "$base/tools/setup_analytics.py"
# Use the same native FFmpeg as the existing Mac live capture code.
"$python" -I -B - "$runtime" <<'PY'
import imageio_ffmpeg, os, sys
from pathlib import Path
root = Path(sys.argv[1]).resolve()
ffmpeg = Path(imageio_ffmpeg.get_ffmpeg_exe()).resolve()
assert ffmpeg.is_relative_to(root / 'python')
dest = root / 'ffmpeg/bin/ffmpeg'
dest.symlink_to(os.path.relpath(ffmpeg, dest.parent))
PY
/usr/bin/curl -q -fsSL --proto '=https' --proto-redir '=https' --retry 3 --connect-timeout 20 \
  --max-time 480 'https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1/ffprobe-darwin-arm64.gz' \
  -o "$tmp/ffprobe.gz"
gzip -dc "$tmp/ffprobe.gz" > "$runtime/ffmpeg/bin/ffprobe"
(cd "$runtime/ffmpeg/bin" && echo 'bb2db6f5d8cef919da12fbf592119a987202a8c060a886f3cab091f9cab90b64  ffprobe' | shasum -a 256 -c -)
chmod 755 "$runtime/ffmpeg/bin/ffprobe"
for exe in "$python" "$node" "$runtime"/ffmpeg/bin/ff*; do
  /usr/bin/lipo "$exe" -verify_arch arm64
done
"$runtime/ffmpeg/bin/ffprobe" -version
"$runtime/ffmpeg/bin/ffmpeg" -version
cp "$base/package.json" "$runtime/node/"
cd "$runtime/node"
"$node" lib/node_modules/npm/bin/npm-cli.js install --omit=dev --ignore-scripts --no-audit --no-fund
"$node" node_modules/playwright/cli.js install --only-shell chromium
# Discard build-machine browser registration and npm tooling, not their runtime dependencies.
rm -rf "$PLAYWRIGHT_BROWSERS_PATH/.links" lib/node_modules bin/npm bin/npx bin/corepack
cd "$runtime"
find . -name __pycache__ -type d -prune -exec rm -rf '{}' +
# Scripts created by pip have build-specific shebangs. The app uses python -m.
find python/bin -mindepth 1 ! -name 'python3.12' ! -name 'python' ! -name 'python3' -delete
rm -rf analytics-runtime/py3.12-arm64/bin
"$python" -I -B - <<'PY'
import importlib.metadata, json
from pathlib import Path
root = Path.cwd().resolve()
for f in root.rglob('*'):
    if f.is_symlink() and (f.readlink().is_absolute() or not f.resolve(strict=True).is_relative_to(root)):
        raise RuntimeError(f'Non-portable link {f}')
v = root / 'analytics-runtime/py3.12-arm64'
packages = [*importlib.metadata.distributions(), *importlib.metadata.distributions(path=[str(v)])]
Path('packages.json').write_text(json.dumps({p.name:p.version for p in packages}, indent=2, sort_keys=True))
PY
"$python" -I -B "$base/tools/setup_analytics.py" --check
/usr/bin/tar -cf - . | gzip -1 > "$dest/runtime.tar.gz"
shasum -a 256 < "$dest/runtime.tar.gz" | cut -d ' ' -f 1 > "$dest/runtime.sha256"
