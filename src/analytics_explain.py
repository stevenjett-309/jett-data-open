"""Prepare locally, confirm once, then send only the reviewed clip and evidence."""
from __future__ import annotations

import base64
from contextlib import closing
import hashlib
import json
from pathlib import Path
import secrets
import sqlite3
import subprocess
import tempfile
import threading
import time

from src import analytics_keys as keys
from src.analytics_providers import PROVIDERS, explain
from src.analytics_store import validate, video_path
from src.sports import SPORTS
from src.video_generator import _find_binary

BASKETBALL = {"2分球出手", "3分球出手", "罚球", "罚球出手", "传球", "助攻", "失误",
              "抢断", "篮板", "盖帽", "犯规", "换人", "前场篮板", "后场篮板"}
OUTCOMES = {"进球", "命中", "未进", "不进", "不中", "未命中", "2分", "3分", "前场", "后场"}
LIFETIME = 300


def material(clip, context):
    """Export only allowlisted labels, pseudonyms and time-bounded reliable samples."""
    sport, start = clip["sport"], clip["start"]
    stop = clip.get("analysis", {}).get("stop")
    duration = round(stop["t"] if stop else clip["end"] - start, 6)
    if duration < 1:
        raise ValueError("有效画面不足 1 秒，请调整片段范围。")
    labels = BASKETBALL if sport == "basketball" else {r[1] for r in SPORTS[sport]["events"]}
    teams, people = {}, {}
    names = {p["id"]: p["name"] for p in context["players"]}

    def team(value):
        if value:
            return teams.setdefault(value, f"T{len(teams)+1}")

    def person(identity):
        if identity:
            return people.setdefault(identity, f"P{len(people)+1}")

    events, tracks = [], []
    for e in context["events"] if not context.get("usesDraft") else ():
        t = e.get("videoTime")
        if (e.get("videoId") != clip["videoId"] or t is None or e.get("verified", True) is not True or
                not start <= t < start + duration or e["type"] not in labels):
            continue
        event = dict(at=round(t-start, 6), action=e["type"], team=team(e.get("team")),
                     player=person(e.get("playerId")), related=person(e.get("objectId")))
        if e.get("info") in OUTCOMES:
            event["outcome"] = e["info"]
        if e.get("shot"):
            event["halfCourtShot"] = [e["shot"]["x"], e["shot"]["y"]]
        if e.get("location"):
            loc = e["location"]
            event["actorView"] = [loc["kind"], loc["x"], loc["y"]]
            event["fixtureSide"] = e.get("side")
        events.append(event)

    for tr in clip["tracks"]:
        if tr.get("review") == "pending":
            continue
        points, gap = [], True
        for p in tr["points"]:
            if p["t"] >= duration:
                break
            if p["visibility"] != "visible" or (p["source"] == "tracking" and
                    (tr.get("review") != "accepted" or p.get("score", 0) < .44)):
                gap = True
                continue
            gap = gap or bool(p.get("breakBefore"))
            if not gap and p["t"] - points[-1][0] < .5:
                continue
            points.append([round(p["t"], 6), round(p["x"], 4), round(p["y"], 4),
                           "人工" if p["source"] == "manual" else "复核", gap])
            gap = False
        if points:
            alias = "ball" if tr["kind"] == "ball" else person(tr["playerId"]) or f"U{len(tracks)+1}"
            tracks.append(dict(player=alias, team=team(tr["team"]), samples=points))
    orientation = {
        "basketball": "轨迹 X 为横向 0–100，Y 为纵向 0–200。投篮点使用半场 0–100 坐标，参考半场见 reference。",
        "football": "坐标 0–1，X 向右，Y 向下。射门起点为射门方朝右视角。场地轨迹中向右进攻的是对局 " +
                    ("A" if clip["side"] == "left" else "B") + " 方。",
        "volleyball": "坐标 0–1，X 向右，Y 向下。落点为击球方在下视角。场地轨迹下方为对局 " +
                      ("A" if clip["side"] == "left" else "B") + " 方。",
    }
    evidence = dict(sport=sport, duration=duration, events=events, tracks=tracks, orientation=orientation[sport],
                    coordinates=clip["coordinates"], reference=clip["side"],
                    sampleFields=["片段秒", "X", "Y", "来源", "区间开始"])
    if len(json.dumps(evidence, ensure_ascii=False).encode()) > 90000:
        raise ValueError("片段对应的记录过多，请缩短范围后再试。")
    aliases = {alias: names.get(pid, "未绑定") for pid, alias in people.items()}
    aliases.update({alias: context["teamNames"].get(k, k) for k, alias in teams.items()})
    return evidence, aliases


def encode(source, start, duration):
    """Re-encode precisely the requested interval. Drop audio, subtitles, chapters and tags."""
    try:
        bitrate = min(1000, int(43000/duration))
        with tempfile.TemporaryDirectory(prefix="jett-review-") as folder:
            out = Path(folder) / "clip.mp4"
            cmd = [str(_find_binary("ffmpeg")), "-nostdin", "-loglevel", "error", "-hide_banner",
                   "-ss", str(start), "-i", str(source), "-t", str(duration), "-map", "0:v:0",
                   "-an", "-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1",
                   "-vf", f"trim=duration={duration},fps=12,scale='min(960,iw)':'min(960,ih)':"
                          "force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1",
                   "-c:v", "libx264", "-preset", "veryfast", "-threads", "2", "-pix_fmt", "yuv420p",
                   "-crf", "24", "-maxrate", f"{bitrate}k", "-bufsize", f"{2*bitrate}k",
                   "-movflags", "+faststart", "-progress", "pipe:1", str(out)]
            process = subprocess.run(cmd, capture_output=True, check=True, timeout=120,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            total = max((int(line.split(b"=")[1]) for line in process.stdout.splitlines()
                         if line.startswith(b"frame=")), default=0)
            if abs(total/12-duration) > .2 or total < 1 or out.stat().st_size < 256:
                raise ValueError("未能完整截取原片，请检查片段起止时间和视频编码。")
            if out.stat().st_size > 6_900_000:
                raise ValueError("静音片段过大，请缩短范围后再试。")
            return out.read_bytes()
    except (subprocess.SubprocessError, OSError):
        raise ValueError("无法在本机截取视频，请检查 FFmpeg、录像编码与可用空间。") from None


def snapshot(library, data):
    if not library.project:
        raise ValueError("演示数据不可发送。")
    context = library.context()
    clip = validate(data, context)
    if clip["simulated"]:
        raise ValueError("请先切换到真实录像片段。")
    evidence, aliases = material(clip, context)
    # Include local identities in the fingerprint, never send them to a provider.
    body = [clip["videoId"], float(clip["start"]), evidence, aliases]
    fingerprint = hashlib.sha256(json.dumps(body, sort_keys=True, allow_nan=False).encode()).hexdigest()
    return clip, evidence, aliases, fingerprint, bool(context.get("usesDraft"))


def report(library, identity, *, save=None, delete=False):
    if not library.db.exists() and save is None:
        return None
    with closing(library.connect()) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS interpretations (
            scope TEXT, fingerprint TEXT, body TEXT, PRIMARY KEY(scope, fingerprint))""")
        params = (library.scope, identity)
        if delete:
            db.execute("DELETE FROM interpretations WHERE scope=? AND fingerprint=?", params)
        elif save is not None:
            db.execute("INSERT OR REPLACE INTO interpretations VALUES(?,?,?)",
                       (*params, json.dumps(save, ensure_ascii=False)))
        else:
            row = db.execute("SELECT body FROM interpretations WHERE scope=? AND fingerprint=?", params).fetchone()
            return json.loads(row[0]) if row else None


class Interpretations:
    """One active review at a time. A ticket is bound to bytes, model, match and expiry."""

    def __init__(self, state):
        self.state = state
        self.lock = threading.Lock()
        self.pending = None
        self.busy = False

    def _discard(self, token):
        with self.lock:
            if self.pending and self.pending["token"] == token:
                self.pending["timer"].cancel()
                self.pending = None

    def handle(self, library, action, payload):
        if action == "options":
            _, evidence, aliases, digest, draft = snapshot(library, payload.get("clip"))
            return dict(providers={k: p.public() for k, p in PROVIDERS.items()},
                        secure=keys.available(), aliases=aliases, draft=draft, evidence=evidence,
                        report=report(library, digest), digest=digest)
        if action == "delete":
            if payload.get("confirmed") is not True or not isinstance(payload.get("digest"), str):
                raise ValueError("请确认删除解读。")
            report(library, payload["digest"], delete=True)
            return {}
        provider = payload.get("provider")
        if not isinstance(provider, str) or provider not in PROVIDERS:
            raise ValueError("请选择服务商与可用地域。")
        if action == "forget":
            if payload.get("confirmed") is not True:
                raise ValueError("请确认删除密钥。")
            keys.remove(provider)
            return {}
        if action == "discard":
            self._discard(payload.get("token"))
            return {}
        if action not in ("prepare", "send"):
            raise ValueError("未知的战术解读操作。")
        with self.lock:
            if self.busy:
                raise ValueError("已有解读正在处理，请稍后再试。")
            self.busy = True
        try:
            if action == "prepare":
                return self._prepare(library, payload, provider)
            return self._send(library, payload, provider)
        finally:
            with self.lock:
                self.busy = False

    def _prepare(self, library, payload, provider):
        clip, evidence, aliases, digest, draft = snapshot(library, payload.get("clip"))
        source = video_path(self.state, str(library.project), clip["videoId"])
        video = encode(source, clip["start"], evidence["duration"])
        # videoId includes the file identity, size and modification time.
        video_path(self.state, str(library.project), clip["videoId"])
        encoded = base64.b64encode(video).decode("ascii")
        token = secrets.token_urlsafe(32)
        timer = threading.Timer(LIFETIME, self._discard, args=(token,))
        timer.daemon = True
        with self.lock:
            if self.pending:
                self.pending["timer"].cancel()
            self.pending = dict(token=token, scope=library.scope, provider=provider, evidence=evidence,
                                digest=digest, video=encoded, timer=timer, expires=time.monotonic()+LIFETIME)
            timer.start()
        return dict(token=token, video=encoded, bytes=len(video), evidence=evidence, aliases=aliases,
                    draft=draft, digest=digest, model=PROVIDERS[provider].model)

    def _send(self, library, payload, provider):
        if any(payload.get(field) is not True for field in ("upload", "billing", "region")):
            raise ValueError("请确认录像授权、地区可用性和可能产生的费用。")
        with self.lock:
            item = self.pending
            if (not item or item["scope"] != library.scope or item["provider"] != provider
                    or item["token"] != payload.get("token") or item["expires"] <= time.monotonic()):
                raise ValueError("本次预览已失效，请重新核对片段。")
            self.pending = None
            item["timer"].cancel()
        key = keys.load(provider) if payload.get("useSaved") is True else payload.get("key")
        if not isinstance(key, str) or not key:
            raise ValueError("没有可用的密钥，请填写此地域的 API Key。")
        if len(key) > 2048 or not key.isascii() or not key.isprintable() or " " in key:
            raise ValueError("密钥格式无效。")
        findings = explain(provider, key, item["video"], item["evidence"])
        result = dict(findings=findings, provider=provider, model=PROVIDERS[provider].model, created=int(time.time()))
        warnings = []
        if payload.get("remember") is True and payload.get("useSaved") is not True:
            try:
                keys.store(provider, key)
            except Exception:
                warnings.append("密钥未能写入系统凭据库。")
        try:
            report(library, item["digest"], save=result)
        except (OSError, sqlite3.Error):
            warnings.append("解读未能保存，请在关闭前留存结果。")
        return dict(report=result, warning="".join(warnings))

