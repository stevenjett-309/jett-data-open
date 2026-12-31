"""Install the optional local sports vision worker with JETT's Python 3.12.

Run explicitly with the same interpreter as desktop_app.py. The desktop service
never starts this installer. Use --check for a local check without downloading.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.analytics_vision import MODEL, RUNTIME_NAME, check_model, runtime_path, worker_config


REVISION = "48b10fa505aeb51fbd127fc60a5c660040e823b7"
SOURCE = f"https://github.com/opencv/opencv_zoo/raw/{REVISION}/models/object_detection_nanodet/"
CONTENTS = "https://api.github.com/repos/opencv/opencv_zoo/contents/models/object_detection_nanodet/"
DOCUMENTS = {
    "LICENSE": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    "README.md": "718e15301612de9735d478c573bf876aaa3551912b2c693bd9275a9d4a4d85d0",
}


def support_root():
    # Importing desktop_app would initialise its state and probe match folders.
    if os.environ.get("JETT_SUPPORT_ROOT"):
        return Path(os.environ["JETT_SUPPORT_ROOT"]).expanduser().resolve()
    if sys.platform == "darwin":
        return (Path.home() / "Library/Application Support/JETT篮球桌面软件").resolve()
    if os.name == "nt":
        return (Path(os.environ.get("LOCALAPPDATA", Path.home())) / "JETT篮球桌面软件").resolve()
    return (Path.home() / ".local/share/jett-basketball").resolve()


def wheels(cpu):
    windows_x64 = sys.platform == "win32" and platform.machine().lower() in ("amd64", "x86_64")
    engine = "onnxruntime-directml" if windows_x64 and not cpu else "onnxruntime"
    return [f"{engine}==1.24.4", "opencv-python-headless==4.13.0.92",
            "flatbuffers==25.12.19", "packaging==26.0", "protobuf==6.33.5",
            "sympy==1.14.0", "mpmath==1.3.0"]


def download(name, target):
    if sys.platform == "darwin":
        curl = "/usr/bin/curl"
    elif sys.platform == "win32":
        curl = str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/curl.exe")
    else:
        curl = "curl"
    command = [curl, "-q", "--fail", "--location", "--silent", "--show-error",
               "--proto", "=https", "--proto-redir", "=https", "--connect-timeout", "15"]
    # Some networks cannot reach raw.githubusercontent.com. The repository
    # contents API serves small text files at the same pinned revision.
    if name in DOCUMENTS:
        try:
            reply = subprocess.run([*command, "--max-time", "25", "--max-filesize", "100000",
                                    f"{CONTENTS}{name}?ref={REVISION}"],
                                   check=True, capture_output=True)
            document = json.loads(reply.stdout)
            if document["encoding"] == "base64":
                target.write_bytes(base64.b64decode(document["content"]))
                return  # install() checks the digest before using the file.
        except (subprocess.CalledProcessError, ValueError, KeyError, TypeError):
            pass
    subprocess.run([*command, "--retry", "2", "--max-time", "180",
                    "--output", str(target), SOURCE + name], check=True)


def verify_document(name, path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != DOCUMENTS[name]:
        raise ValueError(f"OpenCV Zoo 的 {name} 与固定版本不符。")


def check(root):
    check_model(root / MODEL)
    verify_document("LICENSE", root / "LICENSE")
    verify_document("README.md", root / "NanoDet.md")
    # Check imports in the actual worker environment, including existing NumPy.
    options = worker_config(root)
    options["args"] = [sys.executable, "-B", "-c", """
import os
from pathlib import Path
import cv2, onnxruntime as ort
local = Path(os.environ['PYTHONPATH']).resolve()
for module in (cv2, ort):
    if not Path(module.__file__).resolve().is_relative_to(local):
        raise SystemExit('未加载独立视觉组件。')
print('OpenCV', cv2.__version__, 'ONNX Runtime', ort.__version__, ort.get_available_providers())
"""]
    subprocess.run(**options, check=True)


def require_new_root(root):
    if root.exists() or root.is_symlink():
        raise FileExistsError(f"目标已存在，已保留原目录 {root}。可使用 --check 检查，或另设 JETT_VISION_ROOT。")


def install(root, cpu):
    require_new_root(root)
    root.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".jett-vision-", dir=root.parent) as temp:
        stage = Path(temp) / "analytics-runtime"
        stage.mkdir(mode=0o700)
        download("LICENSE", stage / "LICENSE")
        verify_document("LICENSE", stage / "LICENSE")
        download("README.md", stage / "NanoDet.md")
        verify_document("README.md", stage / "NanoDet.md")
        download(MODEL, stage / MODEL)
        check_model(stage / MODEL)
        subprocess.run([sys.executable, "-I", "-B", "-m", "pip", "--isolated",
                        "--disable-pip-version-check", "install", "--no-input", "--no-cache-dir",
                        "--only-binary=:all:", "--no-deps", "--no-compile",
                        "--index-url", "https://pypi.org/simple",
                        "--target", str(stage / RUNTIME_NAME), *wheels(cpu)], check=True)
        check(stage)
        require_new_root(root)
        stage.rename(root)


def main():
    parser = argparse.ArgumentParser(description="独立安装 JETT DATA 本地运动识别组件（Python 3.12）。")
    parser.add_argument("--check", action="store_true", help="只检查已有组件和模型，不联网。")
    parser.add_argument("--cpu", action="store_true", help="Windows x64 安装标准 ONNX Runtime。")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12):
        parser.error("请使用 JETT DATA 的 Python 3.12。")
    root = runtime_path(support_root())
    try:
        subprocess.run([sys.executable, "-I", "-B", "-c",
                        "import numpy; raise SystemExit(0 if int(numpy.__version__.split('.')[0]) >= 2 "
                        "else '请使用已有 NumPy 2 或以上的 JETT DATA Python 环境。')"], check=True)
        if args.check:
            check(root)
        else:
            install(root, args.cpu)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"视觉组件未就绪。{exc}\n")
    print(f"本地视觉组件已就绪。{root}")


if __name__ == "__main__":
    main()
