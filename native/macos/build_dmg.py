"""Create and verify the downloadable Apple Silicon disk image from a fresh build."""
import hashlib
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time

here = Path(__file__).resolve().parent
base = here.parents[1]
output = base / "build/macOS"
version = plistlib.loads((here / "Info.plist").read_bytes())["CFBundleShortVersionString"]
dmg = output / f"JETT-DATA-{version}-macOS-AppleSilicon.dmg"
checksum = dmg.with_suffix(".dmg.sha256")
if dmg.exists() or checksum.exists():
    raise SystemExit("已有安装包或校验文件，请先另存。")
subprocess.run([sys.executable, str(here / "build_app.py")], check=True)
archive = output / f"JETT-DATA-{version}-macOS-AppleSilicon.zip"
with tempfile.TemporaryDirectory(prefix="jett-dmg-") as temp:
    image = Path(temp) / "image"
    image.mkdir()
    subprocess.run(["/usr/bin/ditto", "-x", "-k", archive, image], check=True)
    app = image / "JETT DATA.app"
    (image / "Applications").symlink_to("/Applications")
    shutil.copyfile(here / "安装说明.txt", image / "安装说明.txt")
    shutil.copyfile(base / "LICENSE", image / "LICENSE.txt")
    subprocess.run(["/usr/bin/xattr", "-cr", app], check=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", app], check=True)
    # Disk Arbitration can still be using a temporary device on hosted Macs.
    # Give each retry its own image. Only expose a verified, complete DMG.
    for attempt, fs in enumerate(("HFS+", "HFS+", "APFS", "APFS", "HFS+")):
        candidate = Path(temp) / f"install-{attempt}.dmg"
        if attempt:
            time.sleep(4 * attempt)
        try:
            subprocess.run(["hdiutil", "create", "-volname", "JETT DATA " + version,
                            "-fs", fs, "-srcfolder", image, "-format", "UDZO", candidate],
                           timeout=240, check=True)
            subprocess.run(["hdiutil", "verify", candidate], check=True)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            if attempt == 4:
                raise
            print("Retrying disk image creation", flush=True)
            continue
        shutil.move(candidate, dmg)
        break
checksum.write_text(hashlib.sha256(dmg.read_bytes()).hexdigest() + "  " + dmg.name + "\n")
print(dmg)
