"""Optional manual court observations and metrics for non-basketball sports.

Coordinates refer to the actual playing surface, not the padded drawing.  Each
event is viewed from its actor's perspective: football attacks to the right;
net/racket sports put the actor at the bottom.  A point is one observation, never
an inferred ball trajectory or automatic player tracking.
"""
from __future__ import annotations

from collections import Counter
import copy
import math


FOOTBALL_SHOTS = {"goal", "penalty_goal", "shot_on", "shot_off", "shot_blocked"}
ERRORS = {"error", "double_fault", "unforced_error", "forced_error"}
POSITIVE = {
    "football": {"goal", "penalty_goal"},
    "volleyball": {"point", "attack", "block", "ace"},
    "badminton": {"point", "smash", "net", "ace"},
    "tabletennis": {"point", "attack", "ace"},
    "tennis": {"point", "winner", "ace"},
}


def location_spec(sport, code=None):
    """Describe eligible events and their spatial meaning for both clients."""
    if sport == "football":
        events = {key: {"kind": "origin", "label": "射门起点"} for key in sorted(FOOTBALL_SHOTS)}
        result = {"title": "射门起点图", "orientation": "分析视角：每队进攻统一朝右；非录像中的实际方向", "min": 0, "max": 1,
                  "coordinate_system": "actor-perspective-v1", "court": "football", "events": events}
    else:
        labels = {"volleyball": "回合落点", "badminton": "回合结束落点", "tabletennis": "回合结束落点", "tennis": "回合结束落点"}
        if sport not in labels:
            return None
        codes = POSITIVE[sport] | (ERRORS if sport == "tennis" else {"error"})
        if sport == "volleyball":
            codes |= {"attack_attempt"}
        events = {key: {"kind": "landing", "label": labels[sport]} for key in sorted(codes)}
        if sport == "volleyball":
            events["dig"] = {"kind": "position", "label": "救球发生位置"}
        result = {"title": labels[sport] + "图", "orientation": "分析视角：每次击球方在下；比赛换边后仍按此视角标点", "min": -0.15, "max": 1.15,
                  "coordinate_system": "actor-perspective-v1", "court": sport, "events": events}
    if code is None:
        return copy.deepcopy(result)
    event = result["events"].get(code)
    return {**event, "min": result["min"], "max": result["max"]} if event else None


def validate_location(value, sport, code):
    """Reject invalid manual coordinates; null explicitly clears a location."""
    if value is None:
        return None
    spec = location_spec(sport, code)
    if not spec or not isinstance(value, dict):
        raise ValueError("该事件不支持点位记录。")
    if set(value) - {"x", "y", "kind"}:
        raise ValueError("点位字段无效。")
    if value.get("kind", spec["kind"]) != spec["kind"]:
        raise ValueError("点位含义与事件不一致，请重新选择。")
    result = {"kind": spec["kind"]}
    for axis in ("x", "y"):
        raw = value.get(axis)
        if isinstance(raw, bool):
            raise ValueError("点位坐标无效。")
        try:
            number = float(raw)
        except (TypeError, ValueError, OverflowError):
            raise ValueError("点位坐标无效。") from None
        if not math.isfinite(number) or not spec["min"] <= number <= spec["max"]:
            raise ValueError("点位超出可记录范围。")
        result[axis] = round(number, 6)
    return result


def outcome(sport, code):
    if code in POSITIVE[sport]:
        return "score"
    if code in ERRORS:
        return "error"
    return "miss" if code in FOOTBALL_SHOTS or code == "attack_attempt" else "action"


def ratio(key, label, numerator, denominator, description):
    return {"key": key, "label": label, "value": round(100*numerator/denominator, 1) if denominator else None,
            "unit": "%", "numerator": numerator, "denominator": denominator, "description": description}


def count_metric(key, label, value, description):
    return {"key": key, "label": label, "value": value, "unit": "次", "description": description}


def observed_metrics(sport, counts, opponent=None):
    """Only calculate denominators actually present in manual event records."""
    positive = sum(counts[c] for c in POSITIVE[sport])
    errors = sum(counts[c] for c in ERRORS)
    metrics = []
    if sport == "football":
        shots = sum(counts[c] for c in FOOTBALL_SHOTS)
        goals = counts["goal"] + counts["penalty_goal"]
        metrics = [
            ratio("shot_accuracy", "射正率", goals+counts["shot_on"], shots, "已记录射正（含进球）÷已记录射门；乌龙球不计本方射门。"),
            ratio("shot_conversion", "射门转化率", goals, shots, "本方进球及点球进球÷已记录射门；决胜点球单独记录。"),
            count_metric("defensive_actions", "抢断＋拦截", counts["tackle"]+counts["interception"], "已记录抢断与拦截之和，不代表全部防守行为。"),
            count_metric("card_events", "出牌次数", counts["yellow"]+counts["red"], "黄牌与红牌事件总数，不代表不同受牌人数。"),
        ]
    elif sport == "volleyball":
        metrics = [
            ratio("attack_success", "已记录扣球得分率", counts["attack"], counts["attack"]+counts["attack_attempt"], "扣球得分÷（扣球得分＋扣球未得分）；未分类失误不擅自归作扣球失误。"),
            ratio("direct_point_share", "攻拦发得分占比", counts["attack"]+counts["block"]+counts["ace"], positive, "扣球、拦网及发球得分÷本方主动得分事件。"),
        ]
    elif sport == "badminton":
        metrics = [
            ratio("finishing_share", "杀球／网前得分占比", counts["smash"]+counts["net"], positive, "杀球与网前得分÷本方主动得分事件。"),
            ratio("ace_share", "发球得分占比", counts["ace"], positive, "发球得分÷本方主动得分事件；不是一发成功率。"),
        ]
    elif sport == "tabletennis":
        metrics = [
            ratio("attack_share", "进攻得分占比", counts["attack"], positive, "进攻得分÷本方主动得分事件。"),
            ratio("ace_share", "发球得分占比", counts["ace"], positive, "发球得分÷本方主动得分事件；不推断未记录的发接发回合。"),
        ]
    elif sport == "tennis":
        metrics = [
            ratio("winner_share", "制胜／ACE占比", counts["winner"]+counts["ace"], positive, "制胜分与ACE÷本方主动得分事件。"),
            ratio("unforced_error_share", "非受迫失误占比", counts["unforced_error"], errors, "非受迫失误÷本方全部失误（含双误、受迫失误）。"),
        ]
    if sport != "football" and opponent is not None:
        opponent_errors = sum(opponent[c] for c in ERRORS)
        opponent_positive = sum(opponent[c] for c in POSITIVE[sport])
        metrics += [
            count_metric("opponent_error_points", "对方失误送分", opponent_errors, "对方已记录失误为本方送分；不归给本方某名球员。"),
            ratio("error_concession_share", "失误失分占比", errors, opponent_positive+errors, "本方失误÷对方全部已记录得分（含本方失误送分）。"),
        ]
    return metrics


def zone_for(sport, x, y):
    if not 0 <= x <= 1 or not 0 <= y <= 1:
        return "out", "界外"
    if sport == "football":
        depth = min(int(x*3), 2)
        lane = min(int(y*3), 2)
        return f"{depth}-{lane}", ("后场", "中场", "前场")[depth]+("左路", "中路", "右路")[lane]
    # Three lanes and six depth bands keep both halves of a net/table separate.
    depth = min(int(y*6), 5)
    lane = min(int(x*3), 2)
    half = "对方" if depth < 3 else "本方"
    area = ("后场", "中场", "前场", "前场", "中场", "后场")[depth]
    return f"{depth}-{lane}", half+area+("左", "中", "右")[lane]


def analyze_spatial(config, events):
    sport = config["sport"]
    spec = location_spec(sport)
    if not spec:
        return None
    active = [e for e in events if not e.get("deleted")]
    counts = {side: Counter() for side in config["teams"]}
    people = {(side, name): Counter() for side, team in config["teams"].items() for name in team["players"]}
    locations = []
    zones = {}
    eligible = 0
    for event in active:
        side, code = event["side"], event["code"]
        if side not in counts:
            continue
        counts[side][code] += 1
        if event.get("player"):
            people.setdefault((side, event["player"]), Counter())[code] += 1
        if not location_spec(sport, code):
            continue
        eligible += 1
        if not event.get("location"):
            continue
        try:
            point = validate_location(event["location"], sport, code)
        except ValueError:
            # A malformed old observation is omitted, never repaired by guessing.
            continue
        mark = {key: event.get(key) for key in ("id", "side", "player", "code", "period", "video", "video_time", "game_id")}
        mark.update(point, outcome=outcome(sport, code))
        locations.append(mark)
        key, label = zone_for(sport, point["x"], point["y"])
        row = zones.setdefault((side, key), {"side": side, "id": key, "label": label, "count": 0, "score": 0, "error": 0, "miss": 0, "action": 0})
        row["count"] += 1
        row[mark["outcome"]] += 1
    personal = config.get("recording_mode") == "personal"
    rotation = config.get("recording_mode") == "rotation"
    fixture_sides = config.get("_spatial_fixture_sides", {})
    games_by_side = {side: set() for side in config["teams"]}
    for event in active:
        if event.get("game_id") and event["side"] in games_by_side:
            games_by_side[event["side"]].add(event["game_id"])
    teams = []
    for side, team in config["teams"].items():
        if personal and side != "A":
            continue
        opponents = [e for e in active if e["side"] != side and (not rotation or e.get("game_id") in games_by_side[side])]
        # In an aggregate rotation, use only opponent events from fixtures in
        # which this side actually participated. Caller can provide fixture IDs
        # even for games where a side had no events (see sport_modes bridge).
        if fixture_sides:
            opponents = [e for e in active if e["side"] != side and side in fixture_sides.get(e.get("game_id"), ())]
        opposing_counts = Counter(e["code"] for e in opponents) if not personal else None
        team_locations = [p for p in locations if p["side"] == side]
        team_eligible = sum(bool(location_spec(sport, e["code"])) for e in active if e["side"] == side)
        teams.append({"side": side, "name": team["name"], "metrics": observed_metrics(sport, counts[side], opposing_counts),
                      "coverage": {"eligible": team_eligible, "located": len(team_locations), "missing": team_eligible-len(team_locations)}})
    players = [{"side": side, "name": name, "team": config["teams"][side]["name"], "metrics": observed_metrics(sport, values)}
               for (side, name), values in people.items() if not personal or side == "A"]
    return {"spec": spec, "coverage": {"eligible": eligible, "located": len(locations), "missing": eligible-len(locations), "ratio": round(100*len(locations)/eligible, 1) if eligible else None},
            "locations": locations, "zones": list(zones.values()), "teams": teams, "players": players}
