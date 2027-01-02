"""Verify the actual Mac disk image in private, disposable install locations."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import tempfile
import time
from urllib.request import ProxyHandler, build_opener

HERE = Path(__file__).resolve().parent
NO_NETWORK = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"]


def copy_app(dmg, root):
    mount = root / "volume"
    mount.mkdir()
    app = root / "JETT DATA.app"
    subprocess.run(["hdiutil", "verify", dmg], check=True)
    subprocess.run(["hdiutil", "attach", "-readonly", "-nobrowse", "-noautoopen",
                    "-mountpoint", mount, dmg], check=True)
    try:
        if os.readlink(mount / "Applications") != "/Applications":
            raise RuntimeError("Wrong Applications link")
        subprocess.run(["/usr/bin/ditto", mount / app.name, app], check=True)
    finally:
        for attempt in range(5):
            if subprocess.run(["hdiutil", "detach", mount]).returncode == 0:
                break
            time.sleep(2)
        else:
            raise RuntimeError("Failed to unmount the temporary QA disk")
    subprocess.run(["codesign", "--verify", "--strict", "--deep", "--verbose=2", app], check=True)
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    if info["CFBundleShortVersionString"] != "1.1.2":
        raise RuntimeError("Unexpected application version")
    return app / "Contents/Resources/JETTApp"


def check_service(app, runtime, env):
    # --port 0 gives us a new socket, never a user's running JETT service.
    log = Path(env["HOME"]) / "test-server.log"
    with log.open("wb") as output, subprocess.Popen(
        [runtime / "python/bin/python3", "-Bu", app / "desktop_app.py", "--port", "0"],
        env=env, cwd=app, stdout=output, stderr=subprocess.STDOUT,
    ) as server:
        try:
            deadline = time.monotonic() + 90
            while server.poll() is None and time.monotonic() < deadline:
                match = re.search(r"http://127\.0\.0\.1:[1-9]\d*/", log.read_text(encoding="utf-8"))
                if match:
                    break
                time.sleep(0.2)
            else:
                raise RuntimeError(log.read_text(encoding="utf-8"))
            client = build_opener(ProxyHandler({}))
            with client.open(match.group() + "api/health", timeout=10) as response:
                health = json.load(response)
                if not health.get("ok") or health.get("app") != "JETT篮球桌面软件":
                    raise RuntimeError("Health check failed")
            with client.open(match.group() + "api/bootstrap", timeout=45) as response:
                state = json.load(response)
                if Path(state["data_root"]) != Path(env["JETT_DATA_ROOT"]):
                    raise RuntimeError("Unexpected data directory")
                for name, component in state["dependencies"].items():
                    if not component["ok"] or ("path" in component and
                            runtime not in Path(component["path"]).resolve().parents):
                        raise RuntimeError(f"Missing or external component: {name} {component}")
        finally:
            server.terminate()
            try:
                server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                server.kill()
                raise


def check_install(app, home, upgrade):
    support = home / "Application Support/JETT篮球桌面软件"
    matches = home / "比赛 数据"
    runtime = support / "runtime-offline-1.1.2"
    home.mkdir()
    env = dict(HOME=str(home), TMPDIR=str(home), PATH="/usr/bin:/bin:/usr/sbin:/sbin",
               LANG="en_US.UTF-8", PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1",
               JETT_SUPPORT_ROOT=str(support), JETT_DATA_ROOT=str(matches))
    sentinels = {}
    if upgrade:
        sentinels = {
            support / "runtime/node.path": b"/nonexistent/old/node\n",
            support / "runtime/runtime-version": b"1.0.0\n",
            support / "analytics-runtime/LICENSE": b"old worker",
            support / "settings.json": b'{"language":"en"}',
            support / "projects.json": b'{"projects":[]}',
            matches / "旧比赛/events.csv": b"Event,Team\n",
            matches / "旧比赛/videos/clip.mp4": b"original media sentinel",
        }
        for path, data in sentinels.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    for _ in range(2 if upgrade else 1):
        subprocess.run([*NO_NETWORK, "/bin/bash", app / "install_offline.sh", runtime],
                       check=True, cwd=app, env=env, timeout=300)
    ffmpeg = str(runtime / "ffmpeg/bin/ffmpeg")
    modules = str(runtime / "node/node_modules")
    env.update(JETT_VISION_ROOT=str(runtime / "analytics-runtime"), JETT_FFMPEG=ffmpeg,
               IMAGEIO_FFMPEG_EXE=ffmpeg, JETT_FFPROBE=str(runtime / "ffmpeg/bin/ffprobe"),
               JETT_NODE=str(runtime / "node/bin/node"), JETT_NODE_MODULES=modules, NODE_PATH=modules,
               PLAYWRIGHT_BROWSERS_PATH=str(runtime / "playwright-browsers"), JETT_OFFLINE_BUNDLE="1")
    env["PATH"] = os.pathsep.join([str(runtime / rel) for rel in ("python/bin", "node/bin", "ffmpeg/bin")] + [env["PATH"]])
    check_service(app, runtime, env)
    for path, data in sentinels.items():
        if path.read_bytes() != data:
            raise RuntimeError(f"Upgrade changed {path.name}")
    print(f"{home.name}: offline installation, health and packaged dependencies OK", flush=True)
    if not upgrade:
        return
    # Relocate the cross-platform probes so their source-tree import fallback
    # cannot mask missing modules in the signed app.
    probes = home / "qa/probes"
    probes.mkdir(parents=True)
    env["PYTHONPATH"] = str(app)
    python = runtime / "python/bin/python3"
    for name, flag, output in [("verify_vision.py", "--output", "vision.json"),
                               ("verify_bundle.py", "--workdir", "reports")]:
        script = shutil.copyfile(HERE.parent / "windows" / name, probes / name)
        # Deny external networking to the inference worker and all its children.
        prefix = NO_NETWORK if name == "verify_vision.py" else []
        subprocess.run([*prefix, python, "-B", script, flag, home / output],
                       check=True, cwd=app, env=env, timeout=600)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dmg", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="jett-dmg-qa-", dir="/private/tmp") as tmp:
        root = Path(tmp).resolve()
        app = copy_app(args.dmg.resolve(strict=True), root)
        check_install(app, root / "全新 安装", upgrade=False)
        check_install(app, root / "旧版 升级", upgrade=True)
        subprocess.run(["codesign", "--verify", "--strict", "--deep", root / "JETT DATA.app"], check=True)


if __name__ == "__main__":
    main()
