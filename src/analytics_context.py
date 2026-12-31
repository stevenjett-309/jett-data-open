"""Read-only bridge from saved match projects to the tactical board.

The caller checks project access. Never activate a project, recover a transaction,
run an audit or touch a summary cache here. Times are in the *source file*.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
from collections import Counter
from pathlib import Path

import pandas as pd

from src import game_clock
from src.event_schema import EVENT_COLUMNS, normalize_event_columns
from src.image_generator import _shot_coordinates
from src.localization import normalize_event_value
from src.media_paths import references, resolve_media
from src.project_roster import _project_team_names, normalize_project_roster
from src import sports_store
from src.time_fields import (
    parse_period_clock, row_has_explicit_video_time, row_period,
)
from src.time_mapping import apply_standardized_time_mapping
from src.utils import clean_text
from src.video_generator import (
    VIDEO_EXTENSIONS, _event_second_for_row, _uses_absolute_video_time, _uses_elapsed_clock,
)


def _json(path: Path) -> dict:
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} 格式无效。")
    return value


def _metadata(project):
    hidden = project / ".jett/project.json"
    return _json(hidden if hidden.exists() else project / "project.json")


def _id(prefix, *parts):
    raw = json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return prefix + hashlib.sha256(raw).hexdigest()[:32]


def _video_sources(project, doc):
    # Mirror the recorder's folder and managed-project inventories. No looking
    # outside that inventory to resolve paths embedded in an event/config.
    if doc.get("storage_mode") == "folder":
        files = set()
        for root, dirs, names in os.walk(project, followlinks=False):
            dirs[:] = [d for d in dirs if not d.startswith(".")
                       and d not in {"output", "生成结果", "JETT生成结果", "logs"}]
            files.update(Path(root) / n for n in names if not n.startswith("."))
    else:
        files = {p for root in (project, project / "videos") if root.is_dir()
                 for p in root.iterdir()}
        files.update(project / name for name in references(project, doc))
    videos = []
    for path in sorted(files):
        if path.suffix.lower() not in VIDEO_EXTENSIONS:
            continue
        rel = path.relative_to(project).as_posix()
        source = resolve_media(project, path)
        try:
            if not source.is_file() or source.resolve().suffix.lower() not in VIDEO_EXTENSIONS:
                continue
            stat = source.stat()
        except (OSError, RuntimeError):
            continue
        # Cheap invalidation for a replaced or modified file without reading
        # multi-gigabyte recordings on each range request.
        identity = _id("v", rel, stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)
        videos.append({"id": identity, "name": rel, "path": rel})
    return videos


def video_sources(project: Path) -> list[dict]:
    """Return available source files, with project-relative POSIX aliases."""
    return _video_sources(project, _metadata(project))


def _rows(project, draft):
    text = draft.get("events_csv")
    if text is None:
        path = project / "events.csv"
        if not path.is_file():
            return []
        data = path.read_bytes()
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("gb18030")
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    reader.fieldnames = normalize_event_columns(reader.fieldnames or [])
    # Keep extra columns such as ShotX/ShotY and VideoTime on legacy imports.
    return [{k: normalize_event_value(v or "", k) for k, v in r.items() if k is not None}
            for r in reader if any(str(v or "").strip() for v in r.values())]


def _roster(doc, config, rows):
    names = _project_team_names(doc, config)
    teams = {clean_text(row.get("Team")) for row in rows}
    snapshot = doc.get("roster_snapshot") or {}
    players = {}

    def add(team, name, number="", saved_id=""):
        if team and name and (team, name) not in players:
            players[team, name] = dict(id=saved_id or _id("p", team, name),
                                       team=team, name=name, number=number)

    # Some older rosters have no IDs, or reuse jersey numbers as IDs on both
    # teams. Never collapse two players into a single binding in that case.
    saved = {(names[k], clean_text(e.get("name"))): clean_text(e.get("id") or e.get("player_id"))
             for k in names if isinstance(snapshot.get(k), list)
             for e in snapshot[k] if isinstance(e, dict)}
    counts = Counter(saved.values())
    for item in normalize_project_roster(doc, config):
        team, name = item["team"], item["name"]
        key = next(k for k in names if names[k] == team)
        saved_id = saved.get((team, name))
        if team not in teams and key in teams:
            team = key
        add(team, name, item["number"], saved_id if counts[saved_id] == 1 else "")

    for row in rows:
        team = clean_text(row.get("Team"))
        add(team, clean_text(row.get("Player")))
        if row.get("Event") in {"换人", "助攻", "传球"}:
            add(team, clean_text(row.get("Object")))
    return {k: v for k, v in names.items() if k in ("A", "B") or snapshot.get(k)
            or k in teams or v in teams}, players


def _find_video(videos, name):
    if not name:
        return None
    name = str(name).replace("\\", "/").removeprefix("./")
    if name in videos:
        return videos[name]
    matches = [v for path, v in videos.items() if Path(path).name == name]
    return matches[0] if len(matches) == 1 else None


def _legacy_seconds(row, config, absolute, force_elapsed, anchors):
    """Use highlight timing, plus the older recorder's per-start anchor logic."""
    game = config.get("game") or {}
    period = row_period(row)
    key = str(period)
    event = row["Event"]
    if event == "计时开始":
        anchors[key] = game_clock.number(row["Info"])
    if row_has_explicit_video_time(row):
        text = clean_text(row.get("video_time"))
        numeric = game_clock.number(text)
        if numeric is not None:
            return numeric
        # The existing timecode parser accepts whole seconds. Preserve the
        # fractional part without treating an empty VideoTime as game time.
        match = re.fullmatch(r"(.+:\s*\d+)(\.\d+)?", text)
        if not match:
            return None
        row = row.copy()
        row["video_time"] = match[1]
        seconds = _event_second_for_row(row, config, absolute=absolute)
        return seconds + float(match[2] or 0) if seconds is not None else None
    if game.get("video_time_mode") == "explicit":
        return None
    if game.get("video_time_mode") == "separate" or (key in anchors and game.get("clock_mode") != "countdown"):
        if event in {"计时开始", "计时结束"}:
            return game_clock.number(row["Info"])
        parsed = parse_period_clock(row["Time"], period)
        anchor = anchors.get(key, 0)
        if parsed is None or parsed[0] != period or anchor is None:
            return None
        return anchor + parsed[1] * 60 + parsed[2]
    return _event_second_for_row(row, config, absolute=absolute, force_elapsed_clock=force_elapsed)


def _events(project, doc, config, rows, videos, players):
    if not rows:
        return []
    arrays = [[row.get(k, "") for k in EVENT_COLUMNS] for row in rows]
    targets = game_clock.legacy_video_targets(project, arrays, config, doc)
    config = game_clock.reconcile_bindings(config, arrays, targets)
    game = config.setdefault("game", {})
    official = game_clock.enabled(config)
    if official:
        game["stats_time_basis"] = "video_estimated"
    frame = pd.DataFrame(rows).fillna("")
    for key in EVENT_COLUMNS:
        if key not in frame:
            frame[key] = ""
    frame["source_row_index"] = range(1, len(frame) + 1)
    frame = apply_standardized_time_mapping(frame, config)
    state = doc.get("record_state") or {}
    files = state.get("period_to_video") or game.get("period_to_video") or {}
    starts = state.get("period_video_start_seconds") or game.get("period_video_start_seconds") or {}
    anchors = {str(k): game_clock.number(v) for k, v in starts.items()}
    by_path = {v["path"]: v for v in videos}
    absolute = {}
    elapsed = not official and _uses_elapsed_clock(frame, config)
    result = []
    for i, row in frame.iterrows():
        period = row_period(row)
        binding = game_clock.binding(row, config) if official else None
        if official:
            # A stale row or a missing segment must not inherit another clip.
            coordinate = game_clock.video_coordinate(row, config)
            video = _find_video(by_path, coordinate[0]) if coordinate else None
            seconds = coordinate[1] if coordinate else None
        else:
            name = row.get("video_file") or row.get("VideoFile") or files.get(str(period))
            video = _find_video(by_path, name)
            key = (period, name)
            if video and key not in absolute:
                source = resolve_media(project, project / video["path"])
                absolute[key] = _uses_absolute_video_time(project, row, source, config)
            seconds = _legacy_seconds(row, config, absolute.get(key, False), elapsed, anchors)
        if not video or game_clock.number(seconds) is None:
            video = seconds = None
        team, player, other = (clean_text(row[k]) for k in ("Team", "Player", "Object"))
        x, y = _shot_coordinates(row)
        clock = clean_text(row.get("mapped_game_clock")) or clean_text(row.get("game_clock"))
        result.append({
            "id": clean_text((binding or {}).get("id")) or _id("e", i, arrays[i]),
            "team": team, "player": player, "type": row["Event"],
            "info": row["Info"], "object": other, "description": row["Description"],
            "playerId": players.get((team, player), {}).get("id"),
            "objectId": players.get((team, other), {}).get("id"),
            "period": period, "clock": clock,
            "verified": not official or (binding or {}).get("verified") is True,
            "videoId": video["id"] if video else None, "videoTime": seconds,
            "shot": {"x": x, "y": y} if x is not None and y is not None else None,
        })
    return result


def _sport_events(data, config, videos, players, warnings):
    """Use the same source path and time as the sports recorder and highlights."""
    from src.sports import SPORTS
    from src.sports_spatial import validate_location

    sport = config["sport"]
    labels = {code: name for code, name, _ in SPORTS[sport]["events"]}
    by_path = {v["path"]: v for v in videos}
    rotation = config.get("recording_mode") == "rotation"
    fixtures = {}
    for game in data.get("games", []):
        # Do not reuse the active fixture to interpret historical events.
        key = game.get("id")
        if key:
            fixtures[key] = game if key not in fixtures else None

    events = []
    unknown = invalid = 0
    for row in data["events"]:
        if row.get("deleted"):
            continue
        team = row["side"]
        fixture = fixtures.get(row.get("game_id")) if rotation else None
        sides = (fixture or {}).get("sides", []) if rotation else ["A", "B"]
        # The global team key stays on each player. Only the local side changes
        # when a rotation fixture switches the order of participating teams.
        side = None
        if (isinstance(sides, list) and len(sides) == 2 and sides[0] != sides[1]
                and team in sides and all(s in config["teams"] for s in sides)):
            side = "AB"[sides.index(team)]
        else:
            unknown += 1
        name = row.get("player") or ""
        other = row.get("related") or ""
        video = by_path.get(row.get("video"))
        seconds = game_clock.number(row.get("video_time"))
        if not video or seconds is None:
            video = seconds = None
        clock = game_clock.number(row.get("clock"))
        try:
            location = validate_location(row.get("location"), sport, row["code"])
        except ValueError:
            invalid += 1
            location = None
        events.append({
            "id": row["id"], "team": team, "side": side,
            "fixture": (fixture or {}).get("label", ""), "fixtureId": row.get("game_id"),
            "player": name, "object": other, "playerId": players.get((team, name), {}).get("id"),
            "objectId": players.get((team, other), {}).get("id"),
            "type": labels.get(row["code"], row["code"]), "info": "", "description": row.get("note", ""),
            "period": row.get("period"), "clock": "" if clock is None else "%02d:%02d" % divmod(int(clock), 60),
            "videoId": video["id"] if video else None, "videoTime": seconds,
            "shot": None, "location": location,
        })
    if unknown:
        warnings.append(f"{unknown} 条事件无法确定对局方位，已隐藏对应点位。")
    if invalid:
        warnings.append(f"{invalid} 条事件的场地点位无效，已跳过点位。")
    return events


def _sport_context(project, doc, videos, warnings):
    from src.sports import validate_config

    data = sports_store.load(project)
    config = validate_config(data["config"])
    sport = config["sport"]
    if sport not in ("football", "volleyball"):
        raise ValueError("当前战术复盘支持篮球、足球和排球。")
    names = {key: team["name"] for key, team in config["teams"].items()}
    players = {(key, name): dict(id=_id("p", sport, key, name), name=name, number="", team=key)
               for key, team in config["teams"].items() for name in team["players"]}
    events = _sport_events(data, config, videos, players, warnings)
    return dict(sport=sport, name=doc.get("name") or config["name"], players=list(players.values()),
                teamNames=names, events=events, recordingMode=config.get("recording_mode", "match"))


def _basketball_context(project, doc, videos):
    sport = doc.get("sport") or (doc.get("match_metadata") or {}).get("sport") or "basketball"
    if sport != "basketball":
        raise ValueError("非篮球比赛缺少运动记录文件，无法读取。")
    draft = _json(project / ".jett/draft.json")
    for field, key in (("roster", "roster_snapshot"), ("metadata", "match_metadata"),
                       ("record_state", "record_state")):
        if isinstance(draft.get(field), dict):
            doc[key] = draft[field]
    config = draft["match_config"] if "match_config" in draft else _json(project / "match_config.json")
    rows = _rows(project, draft)
    names, players = _roster(doc, config, rows)
    events = _events(project, doc, config, rows, videos, players)
    return dict(sport="basketball", name=doc.get("name") or project.name, players=list(players.values()),
                teamNames=names, events=events,
                usesDraft=any(draft.get(k) is not None for k in ("events_csv", "match_config", "record_state")))


def build_context(project: Path) -> dict:
    """Read a saved snapshot. No project selection or writes, including for drafts."""
    doc = _metadata(project)
    videos = _video_sources(project, doc)
    warnings = []
    if sports_store.supported(project):
        context = _sport_context(project, doc, videos, warnings)
    else:
        context = _basketball_context(project, doc, videos)
    missing = sum(e["videoTime"] is None for e in context["events"])
    if not videos:
        warnings.append("未找到可用的原始录像。")
    elif missing:
        warnings.append(f"{missing} 条事件缺少有效的录像关联或时间，无法跳转。")
    return dict(**context, videos=videos, warnings=warnings)
