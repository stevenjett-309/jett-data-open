"""Private JSON-lines worker. Only the desktop server supplies paths."""
from __future__ import annotations

from collections import defaultdict
import json
import math
import os
from pathlib import Path
import secrets
import sys
import time

from src import analytics_football_sampling as football
from src.analytics_geometry import CameraGuard, SPORT_DIMENSIONS, calibrate, project
from src.analytics_store import BALL_HZ, BALL_METHODS, MAX_BALL_SAMPLES
from src.analytics_tracking import Tracker
from src.analytics_vision import PRESETS, check_model

CACHE_LIMIT = 192 * 1024**2
BALL_REVISION = 2  # Reuse raw player/model detections when only association changes.
PLAYER_HIGH = .44


def emit(**data):
    print(json.dumps(data, separators=(",", ":"), allow_nan=False), flush=True)


def sample_frames(source, start, end, preset, *, ball=False, sport=None):
    """Use decoded video PTS, not frame index or the wall clock, including for VFR."""
    import cv2
    size, hz = PRESETS[preset]
    burst = ball and football.enabled(sport,preset)
    if ball:
        hz = football.BURST_HZ if burst else BALL_HZ[preset]
        # On a wide pitch the ball can be only five pixels at 720p.
        # Keep that detail for the sparse ball pass even on a low preset.
        if sport=="football":
            size = max(size,1280)
    stream = cv2.VideoCapture(str(source), cv2.CAP_FFMPEG)
    try:
        if not stream.isOpened():
            raise ValueError("本地解码器无法打开这段录像，请检查编码和原片路径。")
        if start and not stream.set(cv2.CAP_PROP_POS_MSEC, start*1000):
            raise ValueError("无法定位片段起点，请检查录像索引。")
        goal = 0.
        last = previous = pending = None
        while stream.grab():
            raw = stream.get(cv2.CAP_PROP_POS_MSEC) / 1000
            if not math.isfinite(raw) or (previous is not None and raw <= previous):
                raise ValueError("原片时间戳无效或不连续，已停止识别。")
            previous = raw
            if raw >= end-.00001:
                break
            elapsed = raw-start
            stamp = round(max(0,elapsed),3)
            # Resolve a shared millisecond with the last frame on *every*
            # clock, even if only one rate has a boundary between the two
            # PTS. Otherwise the person mask can describe a different frame.
            if pending is not None and round(pending[0],3)!=stamp:
                yield pending
                pending = None
            if pending is None and elapsed+.0005 < goal:
                continue
            goal = (math.floor((elapsed+.0005)*hz)+1)/hz
            if (last is None and raw-start > .25) or (last is not None and raw-last > .65):
                raise ValueError("片段中存在时间断点，请缩小范围后重新校准。")
            ok, frame = stream.retrieve()
            if not ok or frame is None:
                raise ValueError("无法读取原片帧，已停止识别。")
            h, w = frame.shape[:2]
            if max(h,w)>size:
                scale = size / max(h,w)
                frame = cv2.resize(frame, (round(w*scale), round(h*scale)), interpolation=cv2.INTER_AREA)
            # Low football still has a 6 Hz selection step. Rounding before
            # it can shift a sample off the detector clock by a full frame.
            pending = (max(0,elapsed) if burst else stamp), frame
            last = raw
        if pending is not None:
            yield pending
        if last is None or end-last > max(.5, 1.5/hz):
            raise ValueError("片段超出有效录像范围，或原片未完整解码。")
    finally:
        stream.release()


def detections(spec, frames, detector, progress):
    guard = CameraGuard()
    samples = []
    stopped = None
    duration = spec["end"]-spec["start"]
    for t, image in frames:
        reason = guard.update(image)
        if reason:
            stopped = {"t": t, "reason": reason}
            break
        boxes = detector.detect(image)
        samples.append({"t": t, "player": boxes["player"], "ball": boxes["ball"]})
        limit = .72 if spec.get("ball") else .94
        progress(progress=min(limit, (t+.01)/duration*limit),
                 message=f'检测中 · {t:.1f} / {duration:.1f} 秒')
    if not samples:
        raise ValueError("未读到可分析的画面，请检查片段和机位。")
    return {"samples": samples, "stop": stopped, "provider": detector.provider}


def read_cache(path, duration=120):
    try:
        if path.stat().st_size > CACHE_LIMIT:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data["provider"],str) or not 0 < len(data["samples"]) <= 1300:
            return None
        previous = -1
        for row in data["samples"]:
            if not (0 <= row["t"] <= duration+.001 and previous < row["t"]):
                return None
            previous = row["t"]
            for key in ("player","ball"):
                if not isinstance(row[key],list) or len(row[key])>96:
                    return None
                for item in row[key]:
                    l,t,r,b = item["box"]
                    if not (0<=l<r<=1 and 0<=t<b<=1 and 0<=item["score"]<=1):
                        return None
                    if "tone" in item and (key != "ball" or not isinstance(item["tone"],list)
                            or len(item["tone"]) != 3
                            or not all(type(channel) is int and 0<=channel<=255 for channel in item["tone"])):
                        return None
        stop = data["stop"]
        if stop is not None and not (previous < stop["t"] <= duration+.001 and isinstance(stop["reason"],str)):
            return None
        if "ballBurstHz" in data and ("ballFrames" not in data or
                type(data["ballBurstHz"]) is not int or data["ballBurstHz"]!=football.BURST_HZ):
            return None
        if "ballFrames" in data:
            frames = data["ballFrames"]
            if not isinstance(frames,list) or not 0 < len(frames) <= MAX_BALL_SAMPLES:
                return None
            previous = -1
            for frame in frames:
                if not (previous < frame["t"] <= duration+.001 and frame["t"] >= 0):
                    return None
                previous = frame["t"]
                if stop and previous >= stop["t"]:
                    return None
                if "box" not in frame:
                    if set(frame) != {"t"}:
                        return None
                    continue
                l,t,r,b = frame["box"]
                if (not (0<=l<r<=1 and 0<=t<b<=1 and 0<=frame["score"]<=1)
                        or frame["method"] not in BALL_METHODS
                        or not isinstance(frame["trackId"],str)
                        or not frame["trackId"].startswith("B")
                        or not frame["trackId"][1:].isdigit()):
                    return None
        return data
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return None


def save_cache(path, data):
    # No images, names, calibration, user decisions or roster bindings on disk here.
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix("."+secrets.token_hex(5)+".tmp")
    try:
        tmp.write_text(json.dumps(data, separators=(",", ":"), allow_nan=False), encoding="utf-8")
        tmp.replace(path)
        size = 0
        for p in sorted(path.parent.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True):
            size += p.stat().st_size
            if size > CACHE_LIMIT:
                p.unlink(missing_ok=True)
        for old in path.parent.glob("*.tmp"):
            if time.time()-old.stat().st_mtime > 3600:
                old.unlink(missing_ok=True)
    finally:
        tmp.unlink(missing_ok=True)


def _reliable_ball(rows, times):
    """Require corroboration within a single ball ID, never connect separate sightings."""
    keep = {}
    for index, row in rows.items():
        previous = rows.get(index-1)
        if (not previous or previous["trackId"] != row["trackId"]
                or times[index]-times[index-1] > .40):
            continue
        if index-1 not in keep:
            keep[index-1] = dict(previous, breakBefore=True) if keep else previous
        keep[index] = row
    return keep


def _check_ground(rows, times, sport):
    """Reject isolated impossible jumps, keeping the original box available for review."""
    width, height = SPORT_DIMENSIONS[sport]
    if sport == "basketball":
        width, height = width/100, height/200

    def plausible(i, j):
        a, b = rows[i], rows[j]
        metres = math.hypot((b["x"]-a["x"])*width, (b["y"]-a["y"])*height)
        return metres <= 12*(times[j]-times[i]) + .05

    # Use both neighbours. A persistent change may be a new identity, so
    # do not discard a whole run or invent a replacement between samples.
    unknown = []
    for i, row in rows.items():
        if ("x" in row and "x" in rows.get(i-1, {}) and "x" in rows.get(i+1, {})
                and not plausible(i-1, i) and not plausible(i, i+1) and plausible(i-1, i+1)):
            unknown.append(i)
    for i in unknown:
        for k in ("x", "y", "visibility", "confidence"):
            rows[i].pop(k)
    # Only recover an actual, isolated detection bracketed by strong matches
    # of this ID. A straight line is used to reject outliers, never as output.
    for i, row in rows.items():
        measured = row.pop("_measured", None)
        if measured is None:
            continue
        left, right = rows.get(i-1, {}), rows.get(i+1, {})
        if any("x" not in p or p["score"] < .5 for p in (left,right)):
            continue
        dt, after = times[i]-times[i-1], times[i+1]-times[i]
        if max(dt, after) > .21:
            continue
        x, y = measured
        dx, dy = (right["x"]-left["x"])*width, (right["y"]-left["y"])*height
        u, v = (x-left["x"])*width, (y-left["y"])*height
        fraction = dt/(dt+after)
        if (math.hypot(u,v) <= 12*dt+.05 and math.hypot(dx-u,dy-v) <= 12*after+.05
                and math.hypot(u-dx*fraction,v-dy*fraction) <= .30):
            row.update(x=x,y=y,confidence="candidate",visibility="visible")
    for i, row in rows.items():
        if "x" in row and "x" in rows.get(i-1, {}) and not plausible(i-1, i):
            row["breakBefore"] = True


def _individual_people(boxes):
    """A wider view may enclose two distant people in one tall third box.

    Ordinary overlap suppression cannot catch this because each smaller box
    covers only a fraction of the enclosing one. Require two distinct strong
    observations at different heights before dropping a composite.
    """
    strong = [p["box"] for p in boxes if p["score"] >= PLAYER_HIGH]
    if len(strong) < 2:
        return boxes

    def composite(box):
        left, top, right, bottom = box
        height = bottom - top
        centers = []
        for l, t, r, b in strong:
            if b - t > .68 * height or r <= left or l >= right or b <= top or t >= bottom:
                continue
            area = (min(right, r) - max(left, l)) * (min(bottom, b) - max(top, t))
            if area >= .8 * (r-l) * (b-t):
                centers.append((t+b)/2)
        return len(centers) >= 2 and max(centers) - min(centers) > .3 * height

    return [p for p in boxes if not composite(p["box"])]


def trajectory_samples(spec, raw, matrix):
    """Keep missing observations explicit. Never output a filter prediction."""
    sport = spec.get("sport", "basketball")
    decimals = 3 if sport == "basketball" else 6
    trackers = {"player": Tracker(high=PLAYER_HIGH)}
    if spec["ball"] and "ballFrames" not in raw:
        trackers["ball"] = Tracker(kind="ball")
    tracks = defaultdict(dict)
    times = []
    for row in raw["samples"]:
        t = row["t"]
        times.append(t)
        for kind, tracker in trackers.items():
            boxes = row[kind]
            if kind == "player" and sport in ("football", "volleyball"):
                boxes = _individual_people(boxes)
            for item in tracker.update(t, boxes):
                a, b, c, d = item["box"]
                is_ball = kind == "ball"
                # A 2D ball detection does not establish height or ground contact.
                # On wide shots a cropped foreground spectator can otherwise
                # project inside the pitch. Keep the box, with no ground point.
                truncated = d >= (.999 if sport == "basketball" else .99)
                check = item.get("checkNeighbors", False)
                xy = None if is_ball or (item["uncertain"] and not check) or truncated else project(matrix, (a+c)*.5, d, sport)
                key = "ball" if is_ball else item["id"]
                if is_ball and item["uncertain"]:
                    continue
                p = dict(box=[round(float(n), 6) for n in item["box"]],
                         score=round(float(item["score"]), 5), trackId=item["id"])
                if check and xy is not None:
                    p["_measured"] = (round(xy[0], decimals), round(xy[1], decimals))
                elif xy is not None:
                    p.update(x=round(xy[0], decimals), y=round(xy[1], decimals),
                             confidence="candidate", visibility="visible")
                tracks[key][len(times)-1] = p
    result = []
    for identity, rows in tracks.items():
        ball = identity == "ball"
        if ball:
            rows = _reliable_ball(rows, times)
        else:
            _check_ground(rows, times, sport)
        visible = sum("x" in r for r in rows.values())
        if not ball and visible < 2:
            continue
        if ball and len(rows)<2:
            continue
        points = []
        for index in range(min(rows), max(rows)+1):
            t = times[index]
            point = dict(t=t, videoTime=round(spec["start"]+t, 6), source="tracking",
                         confidence="unknown", visibility="missing", x=None, y=None)
            point.update(rows.get(index, {}))
            points.append(point)
        result.append(dict(id=identity, kind="ball" if ball else "player", team=None, playerId=None,
                           label="球" if ball else identity, review="pending", points=points))
    if spec["ball"] and "ballFrames" in raw:
        observations = raw["ballFrames"]
        hits = [i for i,p in enumerate(observations) if "box" in p]
        if len(hits)>=2:
            points = []
            # Keep the first empty sample after a burst. The viewer can
            # then clear the last box at the actual time it disappeared.
            tail = 2 if raw.get("ballBurstHz") else 1
            for frame in observations[hits[0]:hits[-1]+tail]:
                point = dict(t=frame["t"], videoTime=round(spec["start"]+frame["t"],6),
                             source="tracking", x=None, y=None, visibility="missing", confidence="unknown")
                if "box" in frame:
                    point.update({key:frame[key] for key in ("box","score","trackId","method")})
                    if frame.get("breakBefore"):
                        point["breakBefore"] = True
                points.append(point)
            result.append(dict(id="ball", kind="ball", team=None, playerId=None, label="球",
                               review="pending", points=points))
    if len(result)>256:
        raise ValueError("候选轨迹过多，请缩短片段或检查机位。")
    return result


def signature(path):
    s = path.stat()
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns


def analyse(spec, progress=emit):
    import cv2
    cv2.setNumThreads(2)
    sport = spec.get("sport", "basketball")
    projection = calibrate(spec["pairs"], sport)
    source, cache = Path(spec["source"]), Path(spec["cache"])
    before = signature(source)
    raw = read_cache(cache, spec["end"]-spec["start"])
    hit = raw is not None
    burst = football.enabled(sport,spec["preset"])
    # Refresh only ball observations, and only on an explicit ball request.
    need_ball = spec["ball"] and (not hit or "ballFrames" not in raw or
                                raw.get("ballRevision")!=BALL_REVISION or
                                (burst and raw.get("ballBurstHz")!=football.BURST_HZ))
    if not hit:
        from src.analytics_detector import Detector
        model = Path(spec["model"])
        check_model(model)
        progress(progress=.005, message="正在加载本地检测模型…")
        detector = Detector(model, preset=spec["preset"], device=spec["device"], sport=sport)
        frames = sample_frames(source, spec["start"], spec["end"], spec["preset"])
        try:
            raw = detections(spec, frames, detector, progress)
        finally:
            frames.close()
    if need_ball:
        from src.analytics_ball import observe
        preset = spec["preset"]
        duration = spec["end"]-spec["start"]
        frames = sample_frames(source, spec["start"], spec["end"], preset, ball=True, sport=sport)
        def ball_progress(t):
            progress(progress=.73+.21*t/duration, message=f'追踪球 · {t:.1f} / {duration:.1f} 秒')
        try:
            observations, stop = observe(frames, raw, sport, preset, ball_progress)
        finally:
            frames.close()
        # A cut between the lower-rate player samples also ends the player run.
        if stop:
            raw["samples"] = [row for row in raw["samples"] if row["t"] < stop["t"]]
        raw.update(ballFrames=observations, ballRevision=BALL_REVISION, stop=stop)
        if burst:
            raw["ballBurstHz"] = football.BURST_HZ
    if signature(source) != before:
        raise ValueError("原片正在变化，请待录像结束后重试。")
    if not hit or need_ball:
        try:
            save_cache(cache, raw)
        except OSError:
            pass  # A read-only cache must not discard a completed analysis.
    progress(progress=.96, message="正在关联临时编号与场地位置…")
    tracks = trajectory_samples(spec, raw, projection["matrix"])
    result = dict(tracks=tracks, stop=raw["stop"], provider=raw["provider"], cached=hit and not need_ball,
                  samples=len(raw["samples"]), preset=spec["preset"], device=spec["device"],
                  ball=spec["ball"], errorM=projection["errorM"])
    if spec["ball"]:
        result.update(ballHz=BALL_HZ[spec["preset"]], ballSamples=len(raw["ballFrames"]))
        if burst:
            result["ballBurstHz"] = football.BURST_HZ
    return result


def main():
    try:
        spec = json.loads(sys.stdin.readline())
        if spec["mode"]=="calibrate":
            emit(calibration=calibrate(spec["pairs"], spec.get("sport", "basketball")))
        else:
            emit(result=analyse(spec))
    except ImportError:
        emit(error="缺少本地视觉组件，请先运行 tools/setup_analytics.py。")
    except Exception as exc:
        emit(error=str(exc)[:300] or "无法分析该片段。")


if __name__ == "__main__":
    main()

