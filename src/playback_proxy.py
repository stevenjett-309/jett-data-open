"""Disposable playback cache. Original media and export timing stay unchanged."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import threading

from src.video_generator import _find_binary


class PlaybackProxyManager:
    BASIS = 3.0
    VERSION = "speed3-720p60-v1"

    def __init__(self, root: Path):
        self.root = root
        self.lock = threading.RLock()
        self.queue = threading.Semaphore(1)
        self.jobs: dict[str, dict] = {}
        self.processes: set[subprocess.Popen] = set()
        self.stopped = False

    def paths(self, source: Path):
        source = source.resolve()
        stat = source.stat()
        signature = f"{self.VERSION}:{source}:{stat.st_size}:{stat.st_mtime_ns}"
        key = hashlib.sha256(signature.encode()).hexdigest()
        return key, self.root / f"{key}.mp4", self.root / f"{key}.json"

    def status(self, source: Path, start=False):
        key, target, metadata = self.paths(source)
        with self.lock:
            if target.is_file() and metadata.is_file():
                try:
                    data = json.loads(metadata.read_text())
                    return {"status": "ready", "basis": self.BASIS, "duration": data["duration"], "progress": 100}
                except (OSError, ValueError, KeyError):
                    pass
            job = self.jobs.get(key)
            if job and (job["status"] == "ready" or (start and job["status"] == "failed")):
                self.jobs.pop(key,None)
                job = None
            if job is None and start and not self.stopped:
                job = {"status": "preparing", "progress": 0}
                self.jobs[key] = job
                threading.Thread(target=self._build, args=(source.resolve(),key,target,metadata), daemon=True).start()
            return dict(job or {"status": "idle", "progress": 0})

    def ready_path(self, source: Path):
        if self.status(source)["status"] != "ready":
            raise ValueError("流畅播放副本尚未准备完成。")
        return self.paths(source)[1]

    def _build(self, source, key, target, metadata):
        temporary = target.with_suffix(".partial.mp4")
        try:
            with self.queue:
                if self.stopped:
                    return
                self.root.mkdir(parents=True,exist_ok=True)
                probe = subprocess.run([str(_find_binary("ffprobe")),"-v","error","-show_entries","format=duration","-of","json",str(source)], capture_output=True,text=True,check=True)
                duration = float(json.loads(probe.stdout)["format"]["duration"])
                if duration <= 0:
                    raise ValueError("视频时长无效。")
                ffmpeg = str(_find_binary("ffmpeg"))
                # Native WebKit degrades rates above 2x to sparse frames. A 3x
                # viewing copy lets 2.1–5x use decoder rates 0.7–1.67x instead.
                filters = "scale=w='min(1280,iw)':h='min(720,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,setpts=(PTS-STARTPTS)/3,fps=60"
                base = [ffmpeg,"-v","error","-y","-i",str(source),"-map","0:v:0","-map","0:a:0?","-vf",filters,"-af","asetpts=PTS-STARTPTS,atempo=2,atempo=1.5"]
                codecs = [["-c:v","libx264","-preset","veryfast","-crf","25","-threads","2"]]
                if sys.platform == "darwin":
                    codecs.insert(0,["-c:v","h264_videotoolbox","-b:v","4M","-allow_sw","1"])
                error = ""
                for codec in codecs:
                    if self.stopped:
                        return
                    cmd = base+codec+["-g","60","-bf","0","-pix_fmt","yuv420p","-c:a","aac","-b:a","96k","-movflags","+faststart","-progress","pipe:1","-nostats",str(temporary)]
                    log = target.with_suffix(".log")
                    with log.open("w") as stderr:
                        with self.lock:
                            if self.stopped:
                                return
                            process = subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=stderr,text=True)
                            self.processes.add(process)
                        try:
                            for line in process.stdout:
                                if line.startswith("out_time_us="):
                                    try:
                                        progress = min(99,int(float(line.split("=",1)[1])/1e6*self.BASIS/duration*100))
                                        with self.lock:
                                            self.jobs[key]["progress"] = max(0,progress)
                                    except ValueError:
                                        pass
                            code = process.wait()
                        finally:
                            with self.lock:
                                self.processes.discard(process)
                    if code == 0 and temporary.is_file():
                        os.replace(temporary,target)
                        metadata.write_text(json.dumps({"duration":duration,"basis":self.BASIS}))
                        with self.lock:
                            self.jobs[key] = {"status":"ready","progress":100,"duration":duration,"basis":self.BASIS}
                        log.unlink(missing_ok=True)
                        return
                    error = log.read_text()[-1500:]
                raise RuntimeError(error or "无法准备流畅播放副本。")
        except Exception as exc:
            with self.lock:
                self.jobs[key] = {"status":"failed","progress":0,"message":str(exc)}
        finally:
            temporary.unlink(missing_ok=True)

    def close(self):
        with self.lock:
            self.stopped = True
            processes = list(self.processes)
        for process in processes:
            try:
                process.terminate()
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
            except ProcessLookupError:
                pass
