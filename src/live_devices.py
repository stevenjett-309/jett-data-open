"""List local inputs and build FFmpeg arguments for a user-selected camera."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import subprocess
import sys


@dataclass(frozen=True)
class _Device:
    key: str
    label: str
    selector: str


def _probe(binary: Path, args: list[str], timeout: int = 15) -> str:
    # Both backends print device lists on stderr and exit with a nonzero status.
    try:
        result = subprocess.run(
            [str(binary), "-nostdin", "-hide_banner", *args],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("读取采集设备超时，请检查系统权限和设备连接后重试。") from exc
    except OSError as exc:
        raise ValueError("无法启动 FFmpeg，请检查视频运行环境。") from exc
    return result.stderr


def _mac_inputs(log: str) -> dict[str, list[tuple[str, str]]]:
    groups = {"video": [], "audio": []}
    kind = None
    for line in log.splitlines():
        group = re.search(r"AVFoundation (video|audio) devices:", line)
        if group:
            kind = group[1]
            continue
        item = re.search(r"\[(\d+)\]\s+(.+)$", line)
        if kind and item:
            name = item[2].strip()
            if name and not re.match(r"Capture\s+screen\b", name, re.I):
                groups[kind].append((item[1], name))
    if not kind:
        raise ValueError("无法读取摄像头，请检查 FFmpeg 的 AVFoundation 支持及系统权限。")
    return groups


def _windows_inputs(log: str) -> dict[str, list[tuple[str, str]]]:
    groups = {"video": [], "audio": []}
    # DirectShow's alternative name uniquely identifies otherwise identical cards.
    kind = None
    for line in log.splitlines():
        item = re.search(r'"(.+)" \((video|audio)\)\s*$', line)
        if item:
            name, kind = item.groups()
            if ":" in name or re.search(r"screen[- ]capture|virtual[- ]desktop|屏幕捕获", name, re.I):
                kind = None
                continue
            groups[kind].append((name, name))
        elif kind:
            alternative = re.search(r'Alternative name "([^":]+)"', line)
            if alternative:
                groups[kind][-1] = (alternative[1], groups[kind][-1][1])
            kind = None
    if not any(groups.values()) and "Could not enumerate" not in log:
        raise ValueError("无法读取摄像头，请检查 FFmpeg 的 DirectShow 支持及系统权限。")
    return groups


def _inventory(binary: Path) -> dict[str, list[_Device]]:
    if sys.platform == "darwin":
        raw = _mac_inputs(_probe(binary, ["-f", "avfoundation", "-list_devices", "true", "-i", ""]))
    elif sys.platform == "win32":
        raw = _windows_inputs(_probe(binary, ["-f", "dshow", "-list_devices", "true", "-i", "dummy"]))
    else:
        raise ValueError("本地摄像头采集支持 macOS 和 Windows，请改用网络直播地址。")

    result = {"video": [], "audio": []}
    for kind, rows in raw.items():
        totals = Counter(name for _, name in rows)
        for number, (device, name) in enumerate(rows, 1):
            label = f"{name} ({number})" if totals[name] > 1 else name
            selector = device
            if sys.platform == "darwin":
                # A numeric AVFoundation index may become a display after unplugging
                # a camera. Use the exact name wherever FFmpeg's syntax permits it.
                if (":" not in name and not re.match(r"[+-]?\d|none|default", name)
                        and sum(other.startswith(name) for _, other in rows) == 1):
                    selector = name
            elif totals[name] > 1 and selector == name:
                # A duplicate DirectShow friendly name would always open the first card.
                continue
            identity = f"{sys.platform}\0{kind}\0{device}\0{name}\0{totals[name]}"
            key = hashlib.sha256(identity.encode()).hexdigest()[:24]
            result[kind].append(_Device(key, label, selector))
    return result


def devices(binary: Path) -> dict[str, list[dict[str, str]]]:
    """Enumerate without opening a capture session or selecting a microphone."""
    return {kind: [{"id": d.key, "name": d.label} for d in entries]
            for kind, entries in _inventory(binary).items()}


def _camera_mode(binary: Path, camera: str) -> list[str]:
    # AVFoundation reports supported modes when asked for an impossible size.
    # FFmpeg requires the range's maximum fps, e.g. 29.97 instead of 30.
    log = _probe(binary, ["-f", "avfoundation", "-video_size", "1x1", "-i", camera + ":none",
                          "-frames:v", "1", "-f", "null", "-"], timeout=60)
    modes = re.findall(r"(\d+)x(\d+)@\[\s*[\d.]+\s+([\d.]+)\s*\]fps", log)
    choices = []
    for width, height, fps in modes:
        w, h, rate = int(width), int(height), float(fps)
        if rate <= 0 or w <= 0 or h <= 0:
            continue
        size = max(w, h), min(w, h)
        rank = (rate < 23, size > (1920, 1080), abs(w * h - 1920 * 1080), abs(rate - 30))
        choices.append((rank, f"{w}x{h}", fps))
    if choices:
        _, size, rate = min(choices)
        return ["-video_size", size, "-framerate", rate]
    if any(s in log for s in ("Failed to create AV capture input", "Video device not found",
                               "Invalid device index", "can't add video input", "not authorized")):
        raise ValueError("无法使用摄像头，请检查设备连接、占用情况及系统的相机权限。")
    # Some external cards expose no format ranges. Let the driver select the size.
    return ["-framerate", "30"]


def camera_args(binary: Path, video_id: str, audio_id: str = "") -> list[str]:
    """Resolve current device IDs just before recording. Never accept raw input names."""
    available = _inventory(binary)
    video = next((d.selector for d in available["video"] if d.key == video_id), None)
    if not video:
        raise ValueError("摄像头或采集卡已变化，请刷新设备后重新选择。")
    audio = next((d.selector for d in available["audio"] if d.key == audio_id), None)
    if audio_id != "" and not audio:
        raise ValueError("音频设备已变化，请刷新后重新选择或关闭声音。")
    if sys.platform == "win32":
        source = "video=" + video + (":audio=" + audio if audio else "")
        return ["-f", "dshow", "-rtbufsize", "128M", "-i", source]

    mode = _camera_mode(binary, video)
    if video.isdecimal() or (audio and audio.isdecimal()):
        # A permissions prompt may have left time for devices to be unplugged.
        if _inventory(binary) != available:
            raise ValueError("采集设备已变化，请刷新设备后重新选择。")
    return ["-f", "avfoundation", *mode, "-pixel_format", "nv12", "-i", video + ":" + (audio or "none")]
