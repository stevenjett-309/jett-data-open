"""Independent clip and trajectory storage. Never activate or write a match."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import secrets
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from src.media_paths import resolve_media
from src.sports_spatial import location_spec

DEMO_VIDEO = "basketball-demo-v1"
COURTS = {"basketball": ("basketball-half-percent-v1", 100, 200)}
# Volleyball events may mark out-of-bounds landings, but a player trajectory
# on either board uses the playing surface itself (0 to 1 on both axes).
COURTS.update({sport: (location_spec(sport)["coordinate_system"], 1, 1)
               for sport in ("football", "volleyball")})
MAX_DURATION = 120
MAX_POINTS = 100000
BALL_HZ = {"low": 6, "medium": 12, "high": 30}
BALL_METHODS = ("model","motion","hybrid","appearance","stationary","partial")
MAX_BALL_SAMPLES = MAX_DURATION * max(BALL_HZ.values()) + 100


def project_path(state, value):
    if value == "demo":
        return None
    if not isinstance(value, str) or not value:
        raise ValueError("请选择比赛。")
    path = Path(value)
    if path.is_absolute() and path.is_dir() and not path.is_symlink():
        path = path.resolve()
        if path.parent == state.data_root.resolve() or any(
            Path(item).expanduser().resolve() == path for item in state.registry()["projects"]
        ):
            return path
    raise ValueError("请从比赛库中重新选择比赛。")


def video_path(state, project, video_id):
    from src.analytics_context import video_sources
    root = project_path(state, project)
    if root:
        for source in video_sources(root):
            if source["id"] == video_id:
                return resolve_media(root, root / source["path"])
    raise ValueError("录像缺失或已更换，请重新选择。")


def _number(value, lower, upper):
    if type(value) not in (int, float) or not lower <= value <= upper or not math.isfinite(value):
        raise ValueError("轨迹时间或场地坐标超出范围。")
    return value


def _text(value, length=256):
    if not isinstance(value, str) or not value.strip() or len(value) > length or not value.isprintable():
        raise ValueError("轨迹标识或名称无效。")
    return value


def _ball_image_center(box):
    # The detector stores each edge to six decimal places. Only image-space
    # coordinates follow from these edges, even after a candidate is accepted.
    left, top, right, bottom = box
    return round((left + right) / 2, 7), round((top + bottom) / 2, 7)


def validate(data, context):
    if (not isinstance(data, dict) or type(data.get("schemaVersion")) is not int
            or data["schemaVersion"] != 1 or data.get("sport") != context["sport"]
            or context["sport"] not in COURTS):
        raise ValueError("不支持的轨迹版本或运动。")
    space, width, length = COURTS[context["sport"]]
    video_id = _text(data.get("videoId"))
    video = next((v for v in context["videos"] if v["id"] == video_id), None)
    if not video:
        raise ValueError("录像缺失或已更换，无法关联原轨迹。")
    start = _number(data.get("start"), 0, 10**7)
    end = _number(data.get("end"), start + .001, start + MAX_DURATION + 1e-6)
    simulated = data.get("simulated")
    side = data.get("side")
    field_sport = context["sport"] != "basketball"
    if field_sport and simulated:
        raise ValueError("篮球演示不能用于其他运动。")
    if (type(simulated) is not bool or side not in ("left", "right")
            or data.get("coordinates") != space
            or (video_id == DEMO_VIDEO and (not simulated or end > 12))):
        raise ValueError("片段来源或坐标系无效。")
    players = {p["id"]: p for p in context["players"]}
    tracks = data.get("tracks")
    if not isinstance(tracks, list) or len(tracks) > 256:
        raise ValueError("轨迹列表无效。")
    extension = {}
    if data.get("calibration") is not None:
        from src.analytics_geometry import _landmarks
        if simulated:
            raise ValueError("模拟数据不能与实测校准混用。")
        extension["calibration"] = _landmarks(data["calibration"], context["sport"])
    stop_at = None
    if data.get("analysis") is not None:
        info = data["analysis"]
        if ("calibration" not in extension or not isinstance(info, dict)
                or info.get("preset") not in ("low","medium","high")
                or info.get("device") not in ("auto","cpu")):
            raise ValueError("分析来源无效。")
        stop = info.get("stop")
        if stop is not None:
            if not isinstance(stop, dict):
                raise ValueError("停止位置无效。")
            stop_at = _number(stop.get("t"), 0, end-start+1e-6)
            stop = dict(t=stop_at, reason=_text(stop.get("reason")))
        extension["analysis"] = dict(preset=info["preset"], device=info["device"],
            provider=_text(info.get("provider")), samples=_number(info.get("samples"), 1, 2000),
            ball=info.get("ball") is True, stop=stop)
        # Older recordings share the player sampling clock and omit these fields.
        if "ballHz" in info or "ballSamples" in info or "ballBurstHz" in info:
            if not extension["analysis"]["ball"]:
                raise ValueError("未启用球追踪，不能保存球采样信息。")
            if "ballHz" in info:
                # Keep the actual sampling clock of previously saved high-preset runs.
                hz = info["ballHz"]
                legacy_high = info["preset"] == "high" and hz == 20
                if type(hz) is not int or (hz != BALL_HZ[info["preset"]] and not legacy_high):
                    raise ValueError("球采样频率与识别档位不匹配。")
                extension["analysis"]["ballHz"] = hz
            if "ballBurstHz" in info:
                burst = info["ballBurstHz"]
                if (context["sport"] != "football" or info["preset"] != "low"
                        or info.get("ballHz") != BALL_HZ["low"] or "ballSamples" not in info
                        or type(burst) is not int or burst != BALL_HZ["high"]):
                    raise ValueError("足球低档的短时球采样信息无效。")
                extension["analysis"]["ballBurstHz"] = burst
            if "ballSamples" in info:
                fast = info.get("ballHz") == BALL_HZ["high"] or "ballBurstHz" in info
                max_samples = MAX_BALL_SAMPLES if fast else 2500
                if type(info["ballSamples"]) is not int or not 1 <= info["ballSamples"] <= max_samples:
                    raise ValueError("球采样帧数无效。")
                extension["analysis"]["ballSamples"] = info["ballSamples"]
    ids, bound, items = set(), set(), []
    count = balls = 0
    for track in tracks:
        if not isinstance(track, dict) or track.get("kind") not in ("player", "ball"):
            raise ValueError("轨迹类型无效。")
        identity = _text(track.get("id"))
        kind = track["kind"]
        player = track.get("playerId")
        team = track.get("team")
        if identity in ids:
            raise ValueError("临时 ID 重复。")
        ids.add(identity)
        if team is not None:
            _text(team)
            if field_sport and team not in context["teamNames"]:
                raise ValueError("所选队伍不在比赛名单中。")
        if kind == "ball":
            balls += 1
            if balls > 1 or player is not None or team is not None:
                raise ValueError("球的位置须独立记录。")
        if player is not None:
            _text(player)
            if simulated or player in bound or player not in players or players[player]["team"] != team:
                raise ValueError("球员与球队不匹配、重复绑定或名单已变更。")
            bound.add(player)
        points = track.get("points")
        if not isinstance(points, list) or count + len(points) > MAX_POINTS:
            raise ValueError("片段点位过多，请缩短片段。")
        count += len(points)
        samples, last = [], -1
        for point in points:
            if not isinstance(point, dict):
                raise ValueError("轨迹点无效。")
            t = _number(point.get("t"), 0, end - start + 1e-6)
            if t <= last:
                raise ValueError("同一轨迹的时间必须递增。")
            last = t
            visibility = point.get("visibility")
            source = point.get("source")
            confidence = point.get("confidence")
            if source not in ("manual", "simulation", "tracking") or (source == "simulation" and not simulated):
                raise ValueError("无效的点位来源。")
            automatic = source == "tracking"
            if automatic and ("analysis" not in extension or (stop_at is not None and t>=stop_at)):
                raise ValueError("追踪点缺少校准或越过了镜头边界。")
            if automatic and kind == "ball" and not extension["analysis"]["ball"]:
                raise ValueError("未启用球追踪，不能保存自动球框。")
            extra = {}
            if point.get("breakBefore") is True:
                extra["breakBefore"] = True
            if automatic and (point.get("box") is not None or visibility=="visible"):
                box = point.get("box")
                if (not isinstance(box, list) or len(box)!=4 or
                        not all(_number(c,0,1)>=0 for c in box) or box[0]>=box[2] or box[1]>=box[3]):
                    raise ValueError("检测框无效。")
                extra.update(box=box, score=_number(point.get("score"),0,1),
                             trackId=_text(point.get("trackId")))
                # A partial box encloses just the visible patch, never a measured ball centre.
                if kind == "ball" and point.get("method") != "partial":
                    extra["imageU"], extra["imageV"] = _ball_image_center(box)
            if automatic and "method" in point:
                if (kind != "ball" or "box" not in extra
                        or point["method"] not in BALL_METHODS):
                    raise ValueError("球框检测方式无效。")
                extra["method"] = point["method"]
            x, y = point.get("x"), point.get("y")
            if visibility == "visible":
                if automatic and kind=="ball":
                    raise ValueError("画面中的球框不能直接推算场地位置。")
                _number(x, 0, width)
                _number(y, 0, length)
                if confidence != ("simulated" if simulated else "candidate" if automatic else "confirmed"):
                    raise ValueError("点位可信状态不匹配。")
            elif visibility != "missing" or x is not None or y is not None or confidence != "unknown":
                raise ValueError("缺失点的 X 和 Y 坐标必须为空。")
            samples.append(dict(t=t, videoTime=round(start+t, 6), x=x, y=y, visibility=visibility,
                                source=source, confidence=confidence, **extra))
        item = dict(id=identity, kind=kind, playerId=player, team=team,
                    label=_text(track.get("label"), 64), points=samples)
        if any(p["source"]=="tracking" for p in samples):
            if track.get("review") not in ("pending","accepted"):
                raise ValueError("请保留候选轨迹的审核状态。")
            item["review"] = track["review"]
        items.append(item)
    return dict(schemaVersion=1, sport=context["sport"], coordinates=space, videoId=video_id,
                videoName=video["name"], start=start, end=end, simulated=simulated, side=side,
                playhead=_number(data.get("playhead", 0), 0, end-start+1e-6), tracks=items, **extension)


def to_csv(clip):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["sport", "coordinates", "side", "videoId", "videoName", "start", "end", "simulated",
                     "trackId", "kind", "playerId", "team", "label", "videoTime", "clipTime",
                     "x", "y", "visibility", "confidence", "source", "review", "detectorTrackId",
                     "score","boxLeft","boxTop","boxRight","boxBottom","breakBefore",
                     "imageU","imageV","method"])
    def cell(value):
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value
    for track in clip["tracks"]:
        for p in track["points"]:
            ball_box = track["kind"] == "ball" and p["source"] == "tracking" and p.get("box")
            center = (_ball_image_center(ball_box) if ball_box and p.get("method") != "partial"
                      else (None, None))
            writer.writerow(list(map(cell, [
                clip["sport"], clip["coordinates"], clip["side"], clip["videoId"], clip["videoName"],
                clip["start"], clip["end"], clip["simulated"], track["id"], track["kind"],
                track["playerId"], track["team"], track["label"], p["videoTime"], p["t"],
                p["x"], p["y"], p["visibility"], p["confidence"], p["source"],
                track.get("review"),p.get("trackId"),p.get("score"),*p.get("box",[None]*4),
                p.get("breakBefore",False), *center, p.get("method") if ball_box else None,
            ])))
    return "\ufeff" + stream.getvalue()


class Library:
    def __init__(self, state, project):
        self.project = project_path(state, project)
        self.scope = hashlib.sha256(str(self.project or "demo").encode()).hexdigest()
        self.db = state.support_root / "analytics-v1" / "clips.sqlite3"

    def context(self):
        if not self.project:
            return dict(sport="basketball", name="篮球演示", players=[], teamNames={"A":"蓝队","B":"橙队"},
                        videos=[dict(id=DEMO_VIDEO, name="模拟片段")], events=[], warnings=[])
        from src.analytics_context import build_context
        return build_context(self.project)

    def connect(self):
        self.db.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.db)
        con.row_factory = sqlite3.Row
        con.execute("""CREATE TABLE IF NOT EXISTS clips(
            scope TEXT, id TEXT, revision INTEGER, updated INTEGER, videoId TEXT,
            start REAL, end REAL, simulated INTEGER, body TEXT, PRIMARY KEY(scope, id))""")
        return con

    def list(self):
        if not self.db.exists():
            return []
        with closing(self.connect()) as db:
            return [dict(r) for r in db.execute(
                "SELECT id,revision,videoId,start,end,simulated FROM clips WHERE scope=? ORDER BY updated DESC",
                (self.scope,))]

    def load(self, identity):
        with closing(self.connect()) as db:
            row = db.execute("SELECT body FROM clips WHERE scope=? AND id=?",
                             (self.scope, _text(identity))).fetchone()
        if not row:
            raise ValueError("找不到已保存的片段。")
        return json.loads(row[0])

    def save(self, data):
        clip = validate(data, self.context())
        revision = data.get("revision", 0)
        if type(revision) is not int or not 0 <= revision < 2**31:
            raise ValueError("存档版本无效。")
        identity = _text(data.get("id")) if revision else secrets.token_hex(12)
        clip.update(id=identity, revision=revision + 1)
        values = (time.time_ns(), json.dumps(clip, ensure_ascii=False), self.scope, identity,
                  clip["videoId"], clip["start"], clip["end"], clip["simulated"])
        with closing(self.connect()) as db, db:
            if revision:
                cursor = db.execute("""UPDATE clips SET updated=?,body=?,revision=revision+1
                    WHERE scope=? AND id=? AND videoId=? AND start=? AND end=? AND simulated=? AND revision=?""",
                                    (*values, revision))
                if not cursor.rowcount:
                    raise ValueError("片段已变更，请另存为新片段或重新打开。")
            else:
                db.execute("""INSERT INTO clips(updated,body,scope,id,videoId,start,end,simulated,revision)
                              VALUES(?,?,?,?,?,?,?,?,1)""", values)
        return clip

    def request(self, action, payload, choose, write):
        if action == "context":
            return dict(**self.context(), clips=self.list())
        if action == "load":
            return self.load(payload.get("id"))
        if action == "save":
            clip = self.save(payload.get("clip"))
            return dict(id=clip["id"], revision=clip["revision"], clips=self.list())
        if action == "export" and payload.get("format") in ("csv", "json"):
            clip = validate(payload.get("clip"), self.context())
            fmt = payload["format"]
            destination = choose("选择轨迹导出位置")
            if destination is None:
                return dict(cancelled=True)
            prefix = "模拟轨迹" if clip["simulated"] else "本地追踪" if clip.get("analysis") else "人工轨迹"
            path = destination / f"JETT_{prefix}_{secrets.token_hex(5)}.{fmt}"
            write(path, to_csv(clip) if fmt == "csv" else json.dumps(clip, ensure_ascii=False, indent=2))
            return dict(path=str(path))
        raise ValueError("不支持的分析操作。")
