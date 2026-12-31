"""Capture one local or network source to a seekable, growing MP4.

FFmpeg writes a keyframe every second. Only complete fragments are published
to the player. The disk file and the live player use the same media timeline.
"""
from __future__ import annotations

import os
import platform
import queue
import secrets
import shutil
import subprocess
import threading
import time
from contextlib import suppress
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit


RESERVE = 256 * 1024 * 1024
FPS = 30


def binary():
    from src.video_generator import _binary_works, _find_binary, _imageio_ffmpeg_exe
    # Prefer the native runtime encoder over a translated Intel executable.
    if platform.system() == "Darwin" and platform.machine() == "arm64" and not os.getenv("JETT_FFMPEG"):
        path = Path(_imageio_ffmpeg_exe())
        if path.is_file() and _binary_works(path)[0]:
            return path
    return _find_binary("ffmpeg")


def inputs(executable, payload):
    if payload.get("kind") == "camera":
        from src.live_devices import camera_args
        return camera_args(executable, payload.get("video", ""), payload.get("audio", ""))
    if payload.get("kind") != "network":
        raise ValueError("请选择摄像头或直播地址。")
    address = str(payload.get("url") or "").strip()
    try:
        parts = urlsplit(address)
        valid = (parts.scheme in {"rtsp", "rtmp", "rtmps", "http", "https"}
                 and parts.hostname and parts.port != 0 and len(address) <= 4096
                 and not any(c.isspace() or ord(c) < 32 for c in address))
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("请输入 RTSP、RTMP 或 HTTP(S) 直播流地址。")
    # Do not allow a remote playlist to reference local files.
    args = ["-protocol_whitelist", "http,https,rtmp,rtmps,rtp,rtsp,tcp,tls,udp,crypto",
            "-timeout" if parts.scheme == "rtsp" else "-rw_timeout", "12000000", "-analyzeduration", "1500000", "-probesize", "3000000"]
    if parts.scheme == "rtsp":
        args += ["-rtsp_transport", "tcp"]
    if parts.scheme in ("http", "https"):
        args += ["-re"]
    return [*args, "-i", address]


def command(executable, source):
    return [str(executable), "-hide_banner", "-loglevel", "error", *source,
            "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1",
            "-vf", "scale=w='min(1920,iw)':h='min(1080,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1",
            "-r", str(FPS), "-fps_mode", "cfr", "-c:v", "libx264", "-preset", "veryfast",
            "-tune", "zerolatency", "-pix_fmt", "yuv420p", "-profile:v", "main", "-level:v", "4.1",
            "-g", str(FPS), "-keyint_min", str(FPS), "-sc_threshold", "0",
            "-crf", "21", "-maxrate", "10M", "-bufsize", "10M",
            "-c:a", "aac", "-ac", "2", "-ar", "48000", "-b:a", "128k",
            "-f", "mp4", "-movflags", "+frag_keyframe+empty_moov+default_base_moof",
            "-flush_packets", "1", "pipe:1"]


def fragments(stream):
    """Read our encoder's ftyp+moov, moof+mdat pairs and optional final index."""
    buffered = b""
    while True:
        header = stream.read(8)
        if not header:
            if buffered:
                raise ValueError("录像片段不完整。")
            return
        size = int.from_bytes(header[:4], "big")
        if len(header) != 8 or not 8 <= size <= 32 * 1024 * 1024:
            raise ValueError("录像片段不完整。")
        box = header + stream.read(size - 8)
        if len(box) != size:
            raise ValueError("录像写入中断。")
        kind = box[4:8]
        if kind in (b"ftyp", b"moof") and not buffered:
            buffered = box
        elif kind in (b"moov", b"mdat"):
            if buffered[4:8] != (b"ftyp" if kind == b"moov" else b"moof"):
                raise ValueError("录像片段缺少索引。")
            yield kind, buffered + box
            buffered = b""
        elif kind == b"mfra" and not buffered:
            yield kind, box
        else:
            raise ValueError("录像格式不受支持。")


class LiveCapture:
    def __init__(self, project: Path, executable, source, camera=False, *, upload=False):
        self.project = project
        self.session = secrets.token_hex(12)
        folder = project / "videos"
        if folder.is_symlink() or folder.resolve().parent != project.resolve():
            raise ValueError("请在比赛项目内保存现场录像。")
        folder.mkdir(exist_ok=True)
        if shutil.disk_usage(folder).free < RESERVE:
            raise ValueError("磁盘剩余空间不足，请先清理空间。")
        self.file = folder / ("现场_" + datetime.now().strftime("%Y%m%d_%H%M%S_") + self.session[:6] + ".mp4")
        self.relative = self.file.relative_to(project).as_posix()
        self.lock = threading.Lock()
        self.stop_requested = threading.Event()
        self.done = threading.Event()
        self.ranges = []
        self.size = 0
        self.duration = 0.0
        self.mime = ""
        self.error = ""
        self.camera = camera
        self.incoming = queue.Queue(maxsize=4) if upload else None
        self.last = time.monotonic()
        # The address may contain credentials. Never persist the command or raw stderr.
        self.process = subprocess.Popen(command(executable, source), stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if upload:
            threading.Thread(target=self._feed, daemon=True, name="jett-phone-input").start()
        threading.Thread(target=self._save, daemon=True, name="jett-recorder").start()
        threading.Thread(target=self._watch, daemon=True, name="jett-live-monitor").start()

    @property
    def active(self):
        return not self.done.is_set()

    def _feed(self):
        # Only this thread writes to the media pipe. Closing after draining the
        # bounded queue lets FFmpeg finalize the last, possibly short, fragment.
        try:
            while self.active:
                try:
                    block = self.incoming.get(timeout=.1)
                except queue.Empty:
                    if self.stop_requested.is_set():
                        break
                    continue
                self.process.stdin.write(block)
                self.process.stdin.flush()
        except (OSError, ValueError):
            pass
        finally:
            with suppress(OSError, ValueError):
                self.process.stdin.close()

    def _save(self):
        proc = self.process
        created = False
        try:
            with self.file.open("xb") as output:
                created = True
                for kind, block in fragments(proc.stdout):
                    if kind == b"moov":
                        avc = block.find(b"avcC")
                        if avc < 0:
                            raise ValueError("未收到可播放的视频。")
                        codecs = "avc1." + block[avc + 5:avc + 8].hex()
                        if b"mp4a" in block:
                            codecs += ",mp4a.40.2"
                        self.mime = 'video/mp4; codecs="' + codecs + '"'
                    elif kind == b"mdat":
                        # Video is mapped first. Only the final GOP can be shorter.
                        trun = block.index(b"trun")
                        frames = int.from_bytes(block[trun + 8:trun + 12], "big")
                        if shutil.disk_usage(self.file.parent).free < RESERVE:
                            raise ValueError("磁盘剩余空间不足，录像已停止。")
                    offset = output.tell()
                    output.write(block)
                    output.flush()
                    with self.lock:
                        self.size = output.tell()
                        if kind != b"mfra":
                            self.ranges.append((offset, len(block)))
                        if kind == b"mdat":
                            self.duration += frames / FPS
                            self.last = time.monotonic()
                os.fsync(output.fileno())
            code = proc.wait(timeout=3)
            if not self.stop_requested.is_set() and not self.error:
                if self.duration:
                    self.error = "视频信号中断，录像已停止。" if code else "视频源已结束。"
                elif self.camera:
                    self.error = "摄像头无法启动，请检查系统权限、连接和设备占用。"
                elif self.incoming is not None:
                    self.error = "无法读取手机画面，请使用最新版 Safari 或 Chrome 重新连接。"
                else:
                    self.error = "未收到画面，请检查网络和直播流地址。"
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            if not self.error:
                self.error = str(exc) if isinstance(exc, ValueError) else "录像写入失败，请检查磁盘空间与写入权限。"
        finally:
            try:
                if proc.poll() is None:
                    proc.kill()
                proc.wait()
                # If FFmpeg exits just as the monitor sends "q", close() retries
                # the buffered write and can raise BrokenPipeError a second time.
                for pipe in (proc.stdout, proc.stdin):
                    with suppress(OSError):
                        pipe.close()
                if created and not self.duration:
                    with self.lock:
                        self.ranges.clear()
                        self.size = 0
                        self.mime = ""
                    try:
                        self.file.unlink(missing_ok=True)
                    except OSError:
                        self.error = "无法清理空录像，请检查磁盘权限。"
            finally:
                self.done.set()

    def _watch(self):
        while not self.done.wait(.5):
            if self.stop_requested.is_set():
                break
            timeout = 36 if self.incoming is not None else (20 if self.duration else 35)
            if time.monotonic() - self.last > timeout:
                self.error = "长时间未收到视频信号，请检查设备或网络后重新连接。"
                self.stop_requested.set()
                break
        if self.done.is_set():
            return
        if self.incoming is None:
            with suppress(OSError, ValueError):
                self.process.stdin.write(b"q\n")
                self.process.stdin.flush()
        if not self.done.wait(4 if self.incoming is not None else 2):
            self.process.terminate()
            if not self.done.wait(2):
                self.process.kill()

    def stop(self):
        self.stop_requested.set()
        if not self.done.wait(7):
            raise ValueError("录像仍在收尾，请稍候再试。")
        return self.status()

    def status(self):
        with self.lock:
            return {"session": self.session, "project": str(self.project), "name": self.relative,
                    "active": self.active, "count": max(0, len(self.ranges)-1),
                    "duration": self.duration, "bytes": self.size, "mime": self.mime, "error": self.error}

    def fragment(self, index):
        with self.lock:
            if not 0 <= index < len(self.ranges):
                raise ValueError("录像片段尚未写入。")
            offset, length = self.ranges[index]
        with self.file.open("rb") as source:
            source.seek(offset)
            data = source.read(length)
            if len(data) != length:
                raise ValueError("无法读取已保存的录像片段。")
            return data
