"""Local, isolated analysis jobs. The HTTP process never imports native CV libraries."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import platform
import secrets
import subprocess
import sys
import threading
import time

from src.analytics_store import MAX_DURATION, _number, _text, video_path
from src.analytics_geometry import SPORT_DIMENSIONS, _landmarks

MODEL = "object_detection_nanodet_2022nov.onnx"
MODEL_HASH = "4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186"
PRESETS = {"low": (640, 3), "medium": (960, 6), "high": (1440, 10)}
BASE = Path(__file__).resolve().parents[1]
RUNTIME_NAME = f"py{sys.version_info.major}.{sys.version_info.minor}-{platform.machine().lower()}"


def runtime_path(support_root):
    override = os.environ.get("JETT_VISION_ROOT")
    return Path(override).expanduser().resolve() if override else support_root / "analytics-runtime"


def check_model(path):
    if not path.is_file():
        raise ValueError("尚未安装本地识别模型，请先运行 tools/setup_analytics.py。")
    if path.stat().st_size != 3800954 or hashlib.sha256(path.read_bytes()).hexdigest() != MODEL_HASH:
        raise ValueError("本地模型与已核验版本不符，已停止识别。")


def worker_config(runtime):
    env = os.environ.copy()
    env.update(PYTHONUTF8="1", PYTHONNOUSERSITE="1", PYTHONPATH=str(runtime / RUNTIME_NAME),
               OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="2", VECLIB_MAXIMUM_THREADS="2")
    return dict(args=[sys.executable, "-B", "-u", "-m", "src.analytics_worker"],
                env=env, cwd=BASE, text=True, encoding="utf-8",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _context(library, request):
    if not library.project:
        raise ValueError("请选择已关联录像的比赛。")
    context = library.context()
    if context["sport"] not in SPORT_DIMENSIONS or request.get("sport",context["sport"]) != context["sport"]:
        raise ValueError("运动项目与当前比赛不一致，请重新选择比赛。")
    return context


def prepare(library, request):
    context = _context(library, request)
    video_id = _text(request.get("videoId"))
    if not any(x["id"] == video_id for x in context["videos"]):
        raise ValueError("原始录像已变更，请重新选择片段。")
    start = _number(request.get("start"), 0, 10**7)
    end = _number(request.get("end"), start+.1, start+MAX_DURATION+.000001)
    pairs = _landmarks(request.get("pairs"), context["sport"])
    preset, device = request.get("preset", "medium"), request.get("device", "auto")
    if preset not in tuple(PRESETS) or device not in ("auto", "cpu"):
        raise ValueError("请选择有效性能档和计算设备。")
    return dict(sport=context["sport"], videoId=video_id, start=start, end=end, pairs=pairs, preset=preset,
                device=device, ball=request.get("ball") is True)


def cache_key(config):
    # Both modes share raw detections. Enabling ball tracking can add a
    # second sampling clock, without roster IDs, court positions or edits.
    identity = [config["videoId"], float(config["start"]), float(config["end"]),
                config["preset"], config["device"]]
    identity.extend([MODEL_HASH, PRESETS[config["preset"]], config.get("sport","basketball"), "nanodet-ball-v7"])
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


class VisionJobs:
    """Allow a single native process, with cancellation and bounded in-memory results."""

    def __init__(self, state):
        self.state = state
        self.lock = threading.RLock()
        self.runtime = runtime_path(state.support_root)
        self.active = None
        self.jobs = {}

    def handle(self, library, action, request):
        if action == "calibrate":
            sport = _context(library, request)["sport"]
            body = json.dumps({"mode": "calibrate", "sport": sport,
                               "pairs": _landmarks(request.get("pairs"), sport)})
            try:
                p = subprocess.run(**worker_config(self.runtime), input=body, capture_output=True, timeout=45)
                result = json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {}
            except (ValueError, subprocess.TimeoutExpired) as exc:
                raise ValueError("本地校准未完成，请检查视觉组件。") from exc
            if "calibration" not in result:
                raise ValueError(result.get("error") or "本地校准失败。")
            return result["calibration"]
        if action == "start":
            config = prepare(library, request)
            check_model(self.runtime / MODEL)
            path = video_path(self.state, str(library.project), config["videoId"])
            return self.start(library.scope, config, path)
        if action not in ("status", "cancel"):
            raise ValueError("未知识别操作。")
        with self.lock:
            identity = _text(request.get("job"))
            entry = self.jobs.get(identity)
            if not entry or entry["scope"] != library.scope:
                raise ValueError("任务已失效，请重新开始。")
            if action == "cancel" and entry["status"] == "running":
                self._cancel(entry)
            return self.public(entry)

    @staticmethod
    def public(entry):
        return {k: v for k, v in entry.items() if k not in ("scope", "proc")}

    def start(self, scope, config, path):
        with self.lock:
            if self.active and self.active["status"] == "running":
                raise ValueError("已有片段正在识别，请等它结束或先取消。")
            while len(self.jobs) >= 3:
                del self.jobs[next(iter(self.jobs))]
            key = secrets.token_hex(16)
            entry = dict(job=key, scope=scope, status="running", progress=0, eta=None,
                         message="正在打开录像…")
            self.jobs[key] = self.active = entry
            cache = self.state.support_root / "analytics-v1" / "cache" / scope / (cache_key(config)+".json")
            spec = dict(config, mode="analyse", source=str(path), model=str(self.runtime / MODEL),
                        cache=str(cache))
            threading.Thread(target=self._watch, args=(entry, spec), daemon=True).start()
            return self.public(entry)

    def _watch(self, entry, spec):
        started = time.monotonic()
        proc = None
        try:
            with self.lock:
                if entry["status"] != "running":
                    return
                proc = subprocess.Popen(**worker_config(self.runtime), stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                entry["proc"] = proc
            proc.stdin.write(json.dumps(spec)+"\n")
            proc.stdin.close()
            result = None
            for line in proc.stdout:
                if not line.startswith("{"):
                    continue
                data = json.loads(line)
                with self.lock:
                    if entry["status"] != "running":
                        break
                    if "error" in data:
                        raise ValueError(data["error"])
                    if "result" in data:
                        result = data["result"]
                    elif "progress" in data:
                        fraction = data["progress"]
                        elapsed = time.monotonic()-started
                        eta = round(elapsed*(1-fraction)/fraction) if fraction > .02 else None
                        entry.update(progress=fraction, message=data["message"], eta=eta)
            code = proc.wait(timeout=15)
            with self.lock:
                if entry["status"] != "running":
                    return
                if code or result is None:
                    raise ValueError("视觉进程退出，请检查组件或改用 CPU 重试。")
                entry.update(status="done", progress=1, result=result, eta=0,
                             message="任务完成", seconds=round(time.monotonic()-started, 3))
        except Exception as exc:
            with self.lock:
                if entry["status"] == "running":
                    entry.update(status="error", message=str(exc) or "本地识别失败。")
        finally:
            if proc is not None:
                if proc.poll() is None:
                    proc.kill()
                proc.wait()
                proc.stdin.close()
                proc.stdout.close()
            with self.lock:
                entry.pop("proc", None)

    def _cancel(self, entry):
        entry.update(status="cancelled", message="已取消", eta=None)
        if entry.get("proc") and entry["proc"].poll() is None:
            entry["proc"].kill()

    def close(self):
        with self.lock:
            if self.active and self.active["status"] == "running":
                self._cancel(self.active)

