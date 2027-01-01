"""Run the installed vision worker with a generated clip and no developer packages."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


def infer(spec, runtime):
    from src.analytics_vision import worker_config
    result = subprocess.run(**worker_config(runtime), input=json.dumps(spec) + "\n",
                            capture_output=True, timeout=120, check=True)
    messages = [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
    if not messages or "result" not in messages[-1]:
        raise RuntimeError(messages[-1] if messages else result.stderr[-1500:])
    return messages[-1]["result"]


def verify(runtime, ffmpeg, directory):
    from src.analytics_vision import MODEL, MODEL_HASH, check_model
    model = runtime / MODEL
    check_model(model)
    clip = directory / "离线测试 01.mp4"
    frames = bytearray()
    for i in range(48):
        frame = bytearray((48, 100, 85)) * (480 * 270)
        for y in range(-6, 7):
            radius = int((36 - y*y)**.5)
            start = 3*((130+y)*480+45+8*i-radius)
            pixels = bytes((255, 134, 34)) * (2*radius+1)
            frame[start:start+len(pixels)] = pixels
        frames.extend(frame)
    subprocess.run([str(ffmpeg), "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                    "-s", "480x270", "-r", "24", "-i", "pipe:0", "-c:v", "libx264",
                    "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(clip)],
                   input=frames, check=True, timeout=60)
    digest = hashlib.sha256(clip.read_bytes()).digest()
    checks = {"model": MODEL_HASH, "inference": []}
    for sport, preset, device in [("basketball", "high", "cpu"), ("football", "low", "cpu"),
                                  ("volleyball", "medium", "cpu"), ("basketball", "low", "auto")]:
        width, height = (100, 200) if sport == "basketball" else (1, 1)
        pairs = [dict(u=u, v=v, x=u*width, y=v*height) for u in (0, 1) for v in (0, 1)]
        spec = dict(mode="analyse", source=str(clip), start=0., end=2., model=str(model),
                    cache=str(directory / f"{sport}-{device}.json"), sport=sport, pairs=pairs,
                    preset=preset, device=device, ball=True)
        first = infer(spec, runtime)
        assert not first["cached"] and first["samples"] > 0 and first["ballSamples"] > 0, first
        if device == "cpu":
            assert first["provider"] == "CPUExecutionProvider", first["provider"]
        elif sys.platform == "win32":
            assert first["provider"] in ("CPUExecutionProvider", "DmlExecutionProvider")
        measured = [p for t in first["tracks"] if t["kind"] == "ball" for p in t["points"] if p.get("box")]
        assert len(measured) >= 4, (sport, first["samples"], first["ballSamples"], len(measured))
        again = infer(spec, runtime)
        assert again["cached"] and first["tracks"] == again["tracks"]
        checks["inference"].append(dict(sport=sport, device=device, provider=first["provider"],
                                        preset=preset, frames=first["samples"], measured=len(measured)))
    assert hashlib.sha256(clip.read_bytes()).digest() == digest
    checks["original_unchanged"] = True
    return checks


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.bundle:
        root = args.bundle.resolve() / "runtime"
        runtime = root / "analytics-runtime"
        ffmpeg = root / "ffmpeg/bin/ffmpeg.exe"
        assert Path(sys.executable).resolve() == root / "python/python.exe"
        os.environ["JETT_VISION_ROOT"] = str(runtime)
        os.environ.pop("PYTHONPATH", None)
        import cv2
        import onnxruntime as ort
        from src.analytics_vision import RUNTIME_NAME
        for module in (cv2, ort):
            assert Path(module.__file__).resolve().is_relative_to(runtime / RUNTIME_NAME)
        assert {"CPUExecutionProvider", "DmlExecutionProvider"} <= set(ort.get_available_providers())
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        runtime = Path(os.environ["JETT_VISION_ROOT"])
        ffmpeg = os.environ.get("JETT_FFMPEG", "ffmpeg")
    with TemporaryDirectory(prefix="jett-vision-") as tmp:
        results = verify(runtime, ffmpeg, Path(tmp))
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results))


if __name__ == "__main__":
    main()
