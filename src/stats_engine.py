from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from src.time_fields import (
    normalize_event_time_columns,
    parse_period_clock,
    row_game_clock,
    row_has_explicit_game_clock,
    row_period,
)
from src.time_mapping import (
    MAPPED_GAME_CLOCK,
    apply_standardized_time_mapping,
    configured_period_lengths,
    row_has_mapped_time,
    row_mapped_absolute_seconds,
    total_game_seconds,
    validate_time_config,
)
from src.utils import UNKNOWN_TEAM, clean_text, is_run_mode, match_mode, ratio


BASE_PLAYER_COLUMNS = [
    "球员名",
    "球队名",
    "上场时间",
    "得分",
    "篮板",
    "前板",
    "后板",
    "助攻",
    "抢断",
    "被抢断",
    "盖帽",
    "被盖帽",
    "失误",
    "犯规",
    "2分命中",
    "2分出手",
    "3分命中",
    "3分出手",
    "罚球命中",
    "罚球出手",
]

DERIVED_PLAYER_COLUMNS = [
    "上场秒",
    "投篮命中",
    "投篮出手",
    "投篮命中率",
    "三分命中率",
    "罚球命中率",
    "正负值",
    "效率值",
    "EFF",
    "MVP Score",
    "MVP资格",
    "综合评分",
    "本场标签",
]

PLAYER_COLUMNS = BASE_PLAYER_COLUMNS + DERIVED_PLAYER_COLUMNS

TEAM_COLUMNS = [
    "球队名",
    "得分",
    "篮板",
    "前板",
    "后板",
    "助攻",
    "抢断",
    "被抢断",
    "盖帽",
    "被盖帽",
    "失误",
    "犯规",
    "2分命中",
    "2分出手",
    "3分命中",
    "3分出手",
    "罚球命中",
    "罚球出手",
    "投篮命中",
    "投篮出手",
    "投篮命中率",
    "三分命中率",
    "罚球命中率",
]

COUNTING_FIELDS = [
    "得分",
    "篮板",
    "前板",
    "后板",
    "助攻",
    "抢断",
    "被抢断",
    "盖帽",
    "被盖帽",
    "失误",
    "犯规",
    "2分命中",
    "2分出手",
    "3分命中",
    "3分出手",
    "罚球命中",
    "罚球出手",
]

SHOT_VALUES = {"2分球出手": 2, "3分球出手": 3, "罚球出手": 1, "罚球": 1}
SCORING_EVENTS = set(SHOT_VALUES) | {"助攻"}
MADE_INFOS = {"进球", "命中"}
MISSED_INFOS = {"未进", "不进", "不中", "未命中"}


def event_points(row: pd.Series) -> int:
    """Points credited to a scorer, independent of assisted attempt tracking."""
    event = clean_text(row.get("Event"))
    info = clean_text(row.get("Info"))
    if event == "助攻" and clean_text(row.get("Object")):
        return {"2分": 2, "3分": 3}.get(info, 0)
    if info in MADE_INFOS and clean_text(row.get("Player")):
        return SHOT_VALUES.get(event, 0)
    return 0


@dataclass
class StatsResult:
    player_stats: pd.DataFrame
    team_stats: pd.DataFrame
    overview: pd.DataFrame
    raw_events: pd.DataFrame
    warnings: list[dict[str, Any]] = field(default_factory=list)
    match_mode: str = "game"


def _empty_player(player: str, team: str) -> dict[str, Any]:
    row: dict[str, Any] = {"球员名": player, "球队名": team}
    for field_name in COUNTING_FIELDS:
        row[field_name] = 0
    row["上场时间"] = ""
    return row


def _rules(config: dict[str, Any]) -> dict[str, Any]:
    rules = config.get("rules", {}) or {}
    return {
        "steal_causes_turnover": bool(rules.get("steal_causes_turnover", True)),
        "block_causes_turnover": bool(rules.get("block_causes_turnover", False)),
        # 助攻行代表一次完成得分回合；默认同步给得分人记一次命中和出手，
        # 这样球员得分、投篮命中和球队比分在同一份 events.csv 下自洽。
        "assist_counts_field_goal": bool(rules.get("assist_counts_field_goal", True)),
    }


def _ordered_unique(values: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        if value and value not in seen:
            ordered.append(value)
            seen.add(value)
    return ordered


def _build_player_team_map(
    events: pd.DataFrame, warnings: list[dict[str, Any]]
) -> tuple[dict[str, str], list[str]]:
    player_team: dict[str, str] = {}
    team_order = _ordered_unique(events["Team"].tolist())

    for _, row in events.iterrows():
        player = clean_text(row["Player"])
        team = clean_text(row["Team"])
        if not player or not team:
            continue
        existing = player_team.get(player)
        if existing and existing != team:
            warnings.append(
                {
                    "source_row_index": int(row["source_row_index"]),
                    "level": "warning",
                    "message": f"球员 {player} 同时出现在 {existing} 和 {team}，后续关联球员归属可能需要人工确认。",
                }
            )
            continue
        player_team[player] = team

    return player_team, team_order


def _resolve_related_team(
    player: str,
    event_team: str,
    relation: str,
    player_team: dict[str, str],
    team_order: list[str],
    source_row_index: int,
    warnings: list[dict[str, Any]],
) -> str:
    if not player:
        return UNKNOWN_TEAM
    if relation == "same_team":
        mapped_team = player_team.get(player)
        if mapped_team and event_team and mapped_team != event_team:
            warnings.append(
                {
                    "source_row_index": source_row_index,
                    "level": "warning",
                    "message": f"助攻得分人 {player} 按规则归入 {event_team}，但历史记录中也出现于 {mapped_team}，请确认是否同名。",
                }
            )
        return event_team or UNKNOWN_TEAM
    if player in player_team:
        mapped_team = player_team[player]
        if relation == "opponent" and event_team and mapped_team == event_team:
            warnings.append(
                {
                    "source_row_index": source_row_index,
                    "level": "warning",
                    "message": f"关联球员 {player} 被识别为 {event_team}，但 {relation} 关系通常应为对手，请确认 Object 是否填写正确。",
                }
            )
        return mapped_team
    if relation == "opponent" and len(team_order) == 2 and event_team in team_order:
        return team_order[1] if team_order[0] == event_team else team_order[0]

    warnings.append(
        {
            "source_row_index": source_row_index,
            "level": "warning",
            "message": f"无法从 events.csv 自动判断关联球员 {player} 的球队，已归入 {UNKNOWN_TEAM}。",
        }
    )
    return UNKNOWN_TEAM


def _add_warning(
    warnings: list[dict[str, Any]], source_row_index: int, message: str
) -> None:
    warnings.append(
        {
            "source_row_index": source_row_index,
            "level": "warning",
            "message": message,
        }
    )


def _detect_possible_duplicate_scoring(
    events: pd.DataFrame, warnings: list[dict[str, Any]]
) -> None:
    made_shots = set()
    assists = []

    for _, row in events.iterrows():
        event = clean_text(row["Event"])
        info = clean_text(row["Info"])
        team = clean_text(row["Team"])
        player = clean_text(row["Player"])
        game_time = row_game_clock(row)
        source = int(row["source_row_index"])

        if event in {"2分球出手", "3分球出手"} and info in MADE_INFOS:
            points = "2分" if event == "2分球出手" else "3分"
            made_shots.add((team, player, game_time, points))
        elif event == "助攻" and info in {"2分", "3分"}:
            assists.append((team, clean_text(row["Object"]), game_time, info, source))

    for team, scorer, game_time, points, source in assists:
        if scorer and (team, scorer, game_time, points) in made_shots:
            _add_warning(
                warnings,
                source,
                f"同一时间存在 {scorer} 的{points}进球和助攻得分记录，请确认是否重复记分。",
            )


def compute_stats(
    events: pd.DataFrame,
    config: dict[str, Any],
    *,
    roster_players: list[dict[str, Any]] | None = None,
) -> StatsResult:
    run_mode = is_run_mode(config)
    if not run_mode:
        time_config_errors = validate_time_config(config)
        if time_config_errors:
            raise ValueError("\n".join(time_config_errors))

    events = normalize_event_time_columns(events)
    if not run_mode:
        events = apply_standardized_time_mapping(events, config)
    warnings: list[dict[str, Any]] = []
    config_rules = _rules(config)
    player_team, team_order = _build_player_team_map(events, warnings)
    _detect_possible_duplicate_scoring(events, warnings)
    from src.game_clock import enabled as official_clock, verified_intervals
    clock_review = verified_intervals(events, config) if official_clock(config) else None
    if clock_review is not None:
        playing_time, plus_minus = clock_review['minutes'], clock_review['plus_minus']
        for issue in clock_review['issues']:
            _add_warning(warnings, issue['event_index'] + 1, issue['message'])
    elif _can_compute_playing_time(events, config, warnings):
        playing_time, plus_minus = _compute_lineup_advanced_stats(
            events,
            config,
            player_team,
            team_order,
            warnings,
        )
    else:
        playing_time, plus_minus = {}, {}

    players: dict[tuple[str, str], dict[str, Any]] = {}

    def get_player(player: str, team: str) -> dict[str, Any] | None:
        player = clean_text(player)
        team = clean_text(team) or UNKNOWN_TEAM
        if not player:
            return None
        key = (team, player)
        if key not in players:
            players[key] = _empty_player(player, team)
        return players[key]

    roster_team_order: list[str] = []
    for roster_player in roster_players or []:
        if not isinstance(roster_player, dict):
            continue
        roster_team = clean_text(roster_player.get("team"))
        roster_name = clean_text(roster_player.get("name"))
        if not roster_team or not roster_name:
            continue
        get_player(roster_name, roster_team)
        roster_team_order.append(roster_team)
    team_order = _ordered_unique(team_order + roster_team_order)

    def add_made_field_goal(player_row: dict[str, Any], points: int) -> None:
        if points == 2:
            player_row["2分命中"] += 1
            player_row["2分出手"] += 1
        elif points == 3:
            player_row["3分命中"] += 1
            player_row["3分出手"] += 1

    for _, row in events.iterrows():
        source = int(row["source_row_index"])
        team = clean_text(row["Team"])
        player = clean_text(row["Player"])
        event = clean_text(row["Event"])
        info = clean_text(row["Info"])
        obj = clean_text(row["Object"])

        player_row = get_player(player, team)
        if player and player_row is None:
            _add_warning(warnings, source, f"第 {source} 行缺少主球员，事件未统计。")
            continue

        if event == "2分球出手":
            if player_row is None:
                _add_warning(warnings, source, "2分球出手缺少 Player，事件未统计。")
                continue
            player_row["2分出手"] += 1
            if info in MADE_INFOS:
                player_row["得分"] += 2
                player_row["2分命中"] += 1
            elif info not in MISSED_INFOS:
                _add_warning(warnings, source, f"2分球出手 Info 应为 进球/未进/不进，当前为 {info or '空'}。")

        elif event == "3分球出手":
            if player_row is None:
                _add_warning(warnings, source, "3分球出手缺少 Player，事件未统计。")
                continue
            player_row["3分出手"] += 1
            if info in MADE_INFOS:
                player_row["得分"] += 3
                player_row["3分命中"] += 1
            elif info not in MISSED_INFOS:
                _add_warning(warnings, source, f"3分球出手 Info 应为 进球/未进/不进，当前为 {info or '空'}。")

        elif event in {"罚球出手", "罚球"}:
            if player_row is None:
                _add_warning(warnings, source, "罚球出手缺少 Player，事件未统计。")
                continue
            player_row["罚球出手"] += 1
            if info in MADE_INFOS:
                player_row["得分"] += 1
                player_row["罚球命中"] += 1
            elif info not in MISSED_INFOS:
                _add_warning(warnings, source, f"罚球出手 Info 应为 进球/未进/不进，当前为 {info or '空'}。")

        elif event == "篮板":
            if player_row:
                player_row["篮板"] += 1
                if info.startswith("前"):
                    player_row["前板"] += 1
                elif info.startswith("后"):
                    player_row["后板"] += 1

        elif event == "助攻":
            if player_row is None:
                _add_warning(warnings, source, "助攻缺少 Player，助攻人未统计。")
            else:
                player_row["助攻"] += 1

            if not obj:
                if (config.get("game") or {}).get("recording_scope") != "personal":
                    _add_warning(warnings, source, "助攻缺少 Object，得分人未统计。")
                continue
            scorer_team = _resolve_related_team(
                obj, team, "same_team", player_team, team_order, source, warnings
            )
            scorer_row = get_player(obj, scorer_team)
            if scorer_row is None:
                continue
            if info == "2分":
                scorer_row["得分"] += 2
                if config_rules["assist_counts_field_goal"]:
                    add_made_field_goal(scorer_row, 2)
            elif info == "3分":
                scorer_row["得分"] += 3
                if config_rules["assist_counts_field_goal"]:
                    add_made_field_goal(scorer_row, 3)
            else:
                _add_warning(warnings, source, f"助攻 Info 应为 2分/3分，当前为 {info or '空'}。")

        elif event == "抢断":
            if player_row:
                player_row["抢断"] += 1
            if obj:
                victim_team = _resolve_related_team(
                    obj, team, "opponent", player_team, team_order, source, warnings
                )
                victim_row = get_player(obj, victim_team)
                if victim_row:
                    victim_row["被抢断"] += 1
                    if config_rules["steal_causes_turnover"]:
                        victim_row["失误"] += 1
            else:
                _add_warning(warnings, source, "抢断缺少 Object，被抢断人未统计。")

        elif event == "盖帽":
            if player_row:
                player_row["盖帽"] += 1
            if obj:
                blocked_team = _resolve_related_team(
                    obj, team, "opponent", player_team, team_order, source, warnings
                )
                blocked_row = get_player(obj, blocked_team)
                if blocked_row:
                    blocked_row["被盖帽"] += 1
                    if config_rules["block_causes_turnover"]:
                        blocked_row["失误"] += 1
            else:
                _add_warning(warnings, source, "盖帽缺少 Object，被盖帽人未统计。")

        elif event == "失误":
            if player_row:
                player_row["失误"] += 1

        elif event == "犯规":
            if player_row:
                player_row["犯规"] += 1

        elif event == "换人":
            if obj:
                get_player(obj, team)
            elif player:
                get_player(player, team)
            else:
                _add_warning(warnings, source, "换人缺少 Player/Object，球员未加入名单。")

        elif event in {"计时开始", "计时结束", "highlight"}:
            pass

        elif event:
            _add_warning(warnings, source, f"暂未识别的 Event: {event}，该行未进入统计。")

    player_stats = _finalize_player_stats(players, playing_time, plus_minus, config, clock_review)
    team_stats = _build_team_stats(player_stats, team_order)
    player_stats = _assign_tags(player_stats)
    overview = _build_overview(player_stats, team_stats)

    return StatsResult(
        player_stats=player_stats,
        team_stats=team_stats,
        overview=overview,
        raw_events=events.copy(),
        warnings=warnings,
        match_mode=match_mode(config),
    )


def _event_absolute_times(events: pd.DataFrame, config: dict[str, Any]) -> dict[int, int]:
    mapped_times = {
        int(idx): int(round(mapped))
        for idx, row in events.iterrows()
        if (mapped := row_mapped_absolute_seconds(row)) is not None
    }
    if mapped_times:
        return mapped_times

    game = config.get("game", {}) or {}
    clock_mode = clean_text(game.get("clock_mode", "countup")).lower()
    period_lengths = configured_period_lengths(config)
    parsed_by_index: dict[int, tuple[int, int]] = {}
    period_ends: dict[int, int] = defaultdict(int)
    for idx, row in events.iterrows():
        parsed = parse_period_clock(row_game_clock(row), row_period(row))
        if parsed is None:
            continue
        period, minute, second = parsed
        clock_seconds = minute * 60 + second
        if clock_mode == "countdown":
            period_len = int(round(period_lengths.get(period, 600)))
            elapsed = max(0, period_len - clock_seconds)
            period_ends[period] = max(period_ends[period], period_len)
        else:
            elapsed = clock_seconds
            configured_len = int(round(period_lengths.get(period, 0) or 0))
            period_ends[period] = max(period_ends[period], configured_len, elapsed)
        parsed_by_index[int(idx)] = (period, elapsed)

    offsets: dict[int, int] = {}
    cursor = 0
    for period in sorted(period_ends):
        offsets[period] = cursor
        cursor += period_ends[period]

    return {
        idx: offsets[period] + seconds
        for idx, (period, seconds) in parsed_by_index.items()
    }


def _compute_lineup_advanced_stats(
    events: pd.DataFrame,
    config: dict[str, Any],
    player_team: dict[str, str],
    team_order: list[str],
    warnings: list[dict[str, Any]],
) -> tuple[dict[tuple[str, str], int], dict[tuple[str, str], int]]:
    absolute_times = _event_absolute_times(events, config)
    if not absolute_times:
        return {}, {}

    game_end = _game_end_seconds(config, absolute_times)
    active: dict[str, set[str]] = defaultdict(set)
    last_seen: dict[str, int] = {}
    seconds_by_player: dict[tuple[str, str], int] = defaultdict(int)
    plus_minus: dict[tuple[str, str], int] = defaultdict(int)
    validation_errors: list[str] = []
    strict = _should_enforce_lineup_validation(events, config, team_order)
    game_teams = [team for team in team_order if team and team != UNKNOWN_TEAM]

    def add_error(row: pd.Series, team: str, player: str, message: str) -> None:
        validation_errors.append(f"{_event_context(row, team, player)}：{message}")

    def accrue(team: str, now: int) -> None:
        if not team:
            return
        previous = last_seen.get(team, now)
        delta = max(0, now - previous)
        if delta:
            for active_player in active[team]:
                seconds_by_player[(team, active_player)] += delta
        last_seen[team] = now

    def validate_active(row: pd.Series, team: str, player: str, role: str) -> None:
        if not strict or not team or not player:
            return
        if player not in active.get(team, set()):
            add_error(row, team, player, f"{role}不在场，却发生了该球员数据事件")

    def validate_scoring_lineups(row: pd.Series, scoring_team: str) -> None:
        if not strict:
            return
        if len(game_teams) != 2 or scoring_team not in game_teams:
            add_error(row, scoring_team, "", "得分事件无法识别双方球队，不能计算正负值")
            return
        for lineup_team in game_teams:
            count = len(active.get(lineup_team, set()))
            if count != 5:
                add_error(
                    row,
                    lineup_team,
                    "",
                    f"得分事件发生时场上人数为 {count} 人，不是 5 人",
                )

    def opponent_team(team: str) -> str:
        opponents = [candidate for candidate in game_teams if candidate != team]
        return opponents[0] if len(opponents) == 1 else ""

    from src.data_audit import _clock
    for idx in sorted(events.index, key=lambda i: (row_mapped_absolute_seconds(events.loc[i]) if row_mapped_absolute_seconds(events.loc[i]) is not None else absolute_times.get(int(i), float("inf")), _clock(events.loc[i], config) or (float("inf"),float("inf")), int(events.loc[i].get("source_row_index", i + 1)))):
        row = events.loc[idx]
        now = absolute_times.get(int(idx))
        if now is None:
            continue

        team = clean_text(row["Team"])
        player = clean_text(row["Player"])
        event = clean_text(row["Event"])
        obj = clean_text(row["Object"])
        if not team:
            continue

        if event != "换人" and team not in last_seen:
            last_seen[team] = now

        if event == "换人":
            accrue(team, now)
            outgoing = player
            incoming = obj

            if incoming:
                if outgoing:
                    if strict and outgoing not in active.get(team, set()):
                        add_error(row, team, outgoing, "未在场却被换下")
                    active[team].discard(outgoing)
                    seconds_by_player.setdefault((team, outgoing), 0)
                    plus_minus.setdefault((team, outgoing), 0)
                if strict and incoming in active.get(team, set()):
                    add_error(row, team, incoming, "未下场直接再次上场")
                active[team].add(incoming)
                seconds_by_player.setdefault((team, incoming), 0)
                plus_minus.setdefault((team, incoming), 0)
            elif outgoing:
                # 兼容旧表：开场首发可写成 Player=球员、Object 为空。
                if strict and outgoing in active.get(team, set()):
                    add_error(row, team, outgoing, "未下场直接再次上场")
                active[team].add(outgoing)
                seconds_by_player.setdefault((team, outgoing), 0)
                plus_minus.setdefault((team, outgoing), 0)
            continue

        _validate_event_players_on_court(
            row,
            active,
            player_team,
            team_order,
            warnings,
            validate_active,
        )

        points = event_points(row)
        if points <= 0:
            continue

        validate_scoring_lineups(row, team)
        scoring_teams = game_teams if strict and len(game_teams) == 2 else list(active.keys())
        for active_team in scoring_teams:
            delta = points if active_team == team else -points
            for active_player in active.get(active_team, set()):
                plus_minus[(active_team, active_player)] += delta

    for team in list(active):
        accrue(team, game_end)

    if validation_errors:
        raise ValueError(
            "高级数据校验失败，未生成正负值、EFF 和 MVP Score：\n"
            + "\n".join(validation_errors[:30])
        )

    return dict(seconds_by_player), dict(plus_minus)


def _should_enforce_lineup_validation(
    events: pd.DataFrame, config: dict[str, Any], team_order: list[str]
) -> bool:
    validation = config.get("validation", {}) or {}
    if not bool(validation.get("validate_player_minutes", True)):
        return False
    has_substitutions = any(
        clean_text(row.get("Event", "")) == "换人" for _, row in events.iterrows()
    )
    team_count = len([team for team in team_order if team and team != UNKNOWN_TEAM])
    return has_substitutions and team_count >= 2


def _validate_event_players_on_court(
    row: pd.Series,
    active: dict[str, set[str]],
    player_team: dict[str, str],
    team_order: list[str],
    warnings: list[dict[str, Any]],
    validate_active,
) -> None:
    team = clean_text(row["Team"])
    player = clean_text(row["Player"])
    event = clean_text(row["Event"])
    obj = clean_text(row["Object"])
    source = int(row.get("source_row_index", 0) or 0)

    if event in {
        *SHOT_VALUES,
        "篮板",
        "助攻",
        "抢断",
        "盖帽",
        "失误",
        "犯规",
    }:
        validate_active(row, team, player, "主球员")

    if event == "助攻" and obj:
        validate_active(row, team, obj, "助攻得分球员")
    elif event in {"抢断", "盖帽"} and obj:
        related_team = _resolve_related_team(
            obj,
            team,
            "opponent",
            player_team,
            team_order,
            source,
            warnings,
        )
        validate_active(row, related_team, obj, "关联球员")
    elif event == "犯规" and obj:
        related_team = _resolve_related_team(
            obj,
            team,
            "opponent",
            player_team,
            team_order,
            source,
            warnings,
        )
        validate_active(row, related_team, obj, "被犯规球员")


def _game_end_seconds(config: dict[str, Any], absolute_times: dict[int, int]) -> int:
    natural_end = max(absolute_times.values()) if absolute_times else 0
    configured_total = total_game_seconds(config)
    if configured_total is None:
        return natural_end
    return max(natural_end, int(round(configured_total)))


def _event_context(row: pd.Series, team: str, player: str) -> str:
    source = int(row.get("source_row_index", 0) or 0)
    period = row_period(row)
    clock = clean_text(row.get(MAPPED_GAME_CLOCK, "")) or row_game_clock(row) or "-"
    period_text = f"Q{period}" if period is not None else "Q-"
    return (
        f"第 {source} 行 / {period_text} {clock} / "
        f"球队 {team or '-'} / 球员 {player or '-'}"
    )


def _compute_playing_time(
    events: pd.DataFrame, config: dict[str, Any]
) -> dict[tuple[str, str], int]:
    if events.empty:
        return {}

    absolute_times = _event_absolute_times(events, config)
    if not absolute_times:
        return {}

    game_end = max(absolute_times.values())
    active: dict[str, set[str]] = defaultdict(set)
    last_seen: dict[str, int] = {}
    seconds_by_player: dict[tuple[str, str], int] = defaultdict(int)

    def accrue(team: str, now: int) -> None:
        if not team:
            return
        previous = last_seen.get(team, now)
        delta = max(0, now - previous)
        if delta:
            for active_player in active[team]:
                seconds_by_player[(team, active_player)] += delta
        last_seen[team] = now

    for idx, row in events.iterrows():
        now = absolute_times.get(int(idx))
        if now is None:
            continue
        team = clean_text(row["Team"])
        if not team:
            continue

        event = clean_text(row["Event"])
        if event != "换人":
            if team not in last_seen:
                last_seen[team] = now
            continue

        accrue(team, now)
        outgoing = clean_text(row["Player"])
        incoming = clean_text(row["Object"])
        if outgoing and outgoing in active[team]:
            active[team].remove(outgoing)
        if incoming:
            active[team].add(incoming)
            seconds_by_player.setdefault((team, incoming), 0)
        elif outgoing:
            active[team].add(outgoing)
            seconds_by_player.setdefault((team, outgoing), 0)

    for team in list(active):
        accrue(team, game_end)

    return dict(seconds_by_player)


def _can_compute_playing_time(
    events: pd.DataFrame, config: dict[str, Any], warnings: list[dict[str, Any]]
) -> bool:
    if is_run_mode(config):
        return False
    validation = config.get("validation", {}) or {}
    validate_player_minutes = bool(validation.get("validate_player_minutes", True))
    substitution_rows = [
        row
        for _, row in events.iterrows()
        if clean_text(row.get("Event", "")) == "换人"
    ]
    if not substitution_rows:
        return False
    if not validate_player_minutes:
        return True

    bad_rows = [
        row
        for row in substitution_rows
        if row_period(row) is None
        or (
            not row_has_mapped_time(row)
            and (not row_game_clock(row) or not row_has_explicit_game_clock(row))
        )
    ]
    if not bad_rows:
        return True

    source = int(clean_text(bad_rows[0].get("source_row_index", "0")) or 0)
    _add_warning(
        warnings,
        source,
        "换人事件缺少显式 period + game_clock，且未生成标准化映射时间，已停止自动计算上场时间。",
    )
    return False


def _compute_plus_minus(
    events: pd.DataFrame,
) -> dict[tuple[str, str], int]:
    absolute_times = _event_absolute_times(events, {})
    if not absolute_times:
        return {}

    active: dict[str, set[str]] = defaultdict(set)
    plus_minus: dict[tuple[str, str], int] = defaultdict(int)

    for idx, row in events.iterrows():
        if int(idx) not in absolute_times:
            continue
        team = clean_text(row["Team"])
        event = clean_text(row["Event"])
        if not team:
            continue

        if event == "换人":
            outgoing = clean_text(row["Player"])
            incoming = clean_text(row["Object"])
            if outgoing and outgoing in active[team]:
                active[team].remove(outgoing)
            if incoming:
                active[team].add(incoming)
                plus_minus.setdefault((team, incoming), 0)
            elif outgoing:
                active[team].add(outgoing)
                plus_minus.setdefault((team, outgoing), 0)
            continue

        points = event_points(row)
        if points <= 0:
            continue

        for active_team, active_players in active.items():
            delta = points if active_team == team else -points
            for active_player in active_players:
                plus_minus[(active_team, active_player)] += delta

    return dict(plus_minus)


def _format_minutes(seconds: int) -> str:
    seconds = max(0, int(round(seconds)))
    minutes, remainder = divmod(seconds, 60)
    return f"{minutes}:{remainder:02d}"


def _finalize_player_stats(
    players: dict[tuple[str, str], dict[str, Any]],
    playing_time: dict[tuple[str, str], int] | None = None,
    plus_minus: dict[tuple[str, str], int] | None = None,
    config: dict[str, Any] | None = None,
    clock_review: dict[str, Any] | None = None,
) -> pd.DataFrame:
    playing_time = playing_time or {}
    plus_minus = plus_minus or {}
    config = config or {}
    run_mode = is_run_mode(config)
    run_total_seconds = _run_mode_total_seconds(config) if run_mode else 0
    team_scores = {
        team: sum(int(player.get("得分", 0)) for player in players.values() if clean_text(player.get("球队名")) == team)
        for team in {clean_text(player.get("球队名")) for player in players.values()}
    }
    winning_teams = _winning_teams(team_scores)
    mvp_threshold_seconds = 0.0 if run_mode else _mvp_minutes_threshold_seconds(config, playing_time)
    rows = []
    for row in players.values():
        row = row.copy()
        key = (clean_text(row["球队名"]), clean_text(row["球员名"]))
        seconds = run_total_seconds if run_mode else playing_time.get(key, 0)
        plus = 0 if run_mode else plus_minus.get(key, 0)
        row["上场时间"] = _format_minutes(seconds) if seconds > 0 else ""
        row["上场秒"] = int(round(seconds))
        row["正负值"] = "" if run_mode else plus
        if clock_review is not None:
            if clock_review['ready']:
                row['上场时间'] = _format_minutes(seconds)
            else:
                row['上场时间'] = '待核实'; row['上场秒'] = None
            if not clock_review['plus_minus_ready']:row['正负值'] = None
        row["投篮命中"] = row["2分命中"] + row["3分命中"]
        row["投篮出手"] = row["2分出手"] + row["3分出手"]
        row["投篮命中率"] = ratio(row["投篮命中"], row["投篮出手"])
        row["三分命中率"] = ratio(row["3分命中"], row["3分出手"])
        row["罚球命中率"] = ratio(row["罚球命中"], row["罚球出手"])
        eff = _eff_score(row)
        mvp_score = _mvp_score(
            row,
            plus,
            win_bonus=0 if run_mode else (2 if clean_text(row["球队名"]) in winning_teams else 0),
        )
        row["效率值"] = eff
        row["EFF"] = eff
        row["MVP Score"] = mvp_score
        row["MVP资格"] = "Y" if seconds >= mvp_threshold_seconds else "N"
        # 旧模板兼容字段：当前等同于 MVP Score / JETT Rating。
        row["综合评分"] = mvp_score
        row["本场标签"] = ""
        rows.append(row)

    if not rows:
        return pd.DataFrame(columns=PLAYER_COLUMNS)

    df = pd.DataFrame(rows)
    df = df[PLAYER_COLUMNS]
    return df.sort_values(
        by=["得分", "MVP Score", "篮板", "助攻", "球员名"],
        ascending=[False, False, False, False, True],
    ).reset_index(drop=True)


def _eff_score(row: dict[str, Any]) -> int:
    return int(
        round(
            row["得分"]
            + row["篮板"]
            + row["助攻"]
            + row["抢断"]
            + row["盖帽"]
            - (row["投篮出手"] - row["投篮命中"])
            - (row["罚球出手"] - row["罚球命中"])
            - row["失误"]
        )
    )


def _mvp_score(row: dict[str, Any], plus_minus: int, win_bonus: float) -> float:
    base_score = (
        row["得分"]
        + 0.4 * row["投篮命中"]
        - 0.7 * row["投篮出手"]
        - 0.4 * (row["罚球出手"] - row["罚球命中"])
        + 0.7 * row["前板"]
        + 0.3 * row["后板"]
        + row["抢断"]
        + 0.7 * row["助攻"]
        + 0.7 * row["盖帽"]
        - 0.4 * row["犯规"]
        - row["失误"]
    )
    return round(base_score + _clamp(plus_minus, -12, 12) * 0.35 + win_bonus, 1)


def _clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, value))


def _winning_teams(team_scores: dict[str, int]) -> set[str]:
    if not team_scores:
        return set()
    max_score = max(team_scores.values())
    winners = {team for team, score_value in team_scores.items() if score_value == max_score}
    return winners if len(winners) == 1 else set()


def _run_mode_total_seconds(config: dict[str, Any]) -> int:
    from src.time_mapping import uses_video_duration
    if uses_video_duration(config): return int(round(total_game_seconds(config) or 0))
    game = config.get("game", {}) or {}
    total_minutes = _positive_float(
        game.get("total_time") or config.get("total_time"),
        default=0.0,
    )
    return max(0, int(round(total_minutes * 60)))


def _mvp_minutes_threshold_seconds(
    config: dict[str, Any], playing_time: dict[tuple[str, str], int]
) -> float:
    game = config.get("game", {}) or {}
    total_minutes = _positive_float(game.get("total_time") or config.get("total_time"), default=0.0)
    if total_minutes > 0:
        return total_minutes * 60 * 0.25

    period_count = _positive_int(
        game.get("quarters") or game.get("period_count") or config.get("quarters") or config.get("period_count"),
        default=0,
    )
    regular_period_seconds = _positive_float(
        game.get("regular_period_duration_seconds")
        or config.get("regular_period_duration_seconds"),
        default=0.0,
    )
    if period_count > 0 and regular_period_seconds > 0:
        return period_count * regular_period_seconds * 0.25

    configured_total = total_game_seconds(config)
    if configured_total:
        return configured_total * 0.25

    return max(0, max(playing_time.values(), default=0) * 0.25)


def _positive_float(value: Any, *, default: float = 0.0) -> float:
    try:
        number = float(clean_text(value))
    except (TypeError, ValueError):
        return default
    return number if number > 0 else default


def _positive_int(value: Any, *, default: int = 0) -> int:
    try:
        number = int(float(clean_text(value)))
    except (TypeError, ValueError):
        return default
    return number if number > 0 else default


def _build_team_stats(player_stats: pd.DataFrame, team_order: list[str]) -> pd.DataFrame:
    if player_stats.empty:
        return pd.DataFrame(columns=TEAM_COLUMNS)

    rows = []
    for team, group in player_stats.groupby("球队名", sort=False):
        row: dict[str, Any] = {"球队名": team}
        for field_name in COUNTING_FIELDS:
            row[field_name] = int(group[field_name].sum())
        row["投篮命中"] = row["2分命中"] + row["3分命中"]
        row["投篮出手"] = row["2分出手"] + row["3分出手"]
        row["投篮命中率"] = ratio(row["投篮命中"], row["投篮出手"])
        row["三分命中率"] = ratio(row["3分命中"], row["3分出手"])
        row["罚球命中率"] = ratio(row["罚球命中"], row["罚球出手"])
        rows.append(row)

    order = {team: idx for idx, team in enumerate(team_order)}
    df = pd.DataFrame(rows)[TEAM_COLUMNS]
    df["_order"] = df["球队名"].map(lambda team: order.get(team, 999))
    df = df.sort_values(by=["_order", "得分"], ascending=[True, False])
    return df.drop(columns=["_order"]).reset_index(drop=True)


def _assign_tags(player_stats: pd.DataFrame) -> pd.DataFrame:
    if player_stats.empty:
        return player_stats

    df = player_stats.copy()
    no_technical_stats = df[COUNTING_FIELDS].sum(axis=1) == 0
    df.loc[no_technical_stats, "MVP资格"] = "N"
    winning_teams = _winning_teams(
        {team: int(group["得分"].sum()) for team, group in df.groupby("球队名", sort=False)}
    )
    mvp_candidates = df[df["MVP资格"] == "Y"].copy()
    mvp_index: int | None = None
    if not mvp_candidates.empty:
        ranked = mvp_candidates.assign(
            _winner=mvp_candidates["球队名"].map(lambda team: 1 if team in winning_teams else 0),
            _less_seconds=mvp_candidates["上场秒"].map(lambda seconds: -int(seconds)),
        ).sort_values(
            by=["MVP Score", "_winner", "效率值", "正负值", "得分", "_less_seconds", "球员名"],
            ascending=[False, False, False, False, False, False, True],
        )
        mvp_index = int(ranked.index[0])
    max_values = {
        "MVP Score": df["MVP Score"].max(),
        "效率值": df["效率值"].max(),
        "得分": df["得分"].max(),
        "篮板": df["篮板"].max(),
        "助攻": df["助攻"].max(),
        "抢断": df["抢断"].max(),
        "盖帽": df["盖帽"].max(),
        "3分命中": df["3分命中"].max(),
    }

    tags_by_index: dict[int, list[str]] = defaultdict(list)
    for idx, row in df.iterrows():
        if mvp_index is not None and idx == mvp_index:
            tags_by_index[idx].append("MVP")
        if max_values["得分"] >= 8 and row["得分"] == max_values["得分"]:
            tags_by_index[idx].append("得分王")
        if max_values["助攻"] >= 3 and row["助攻"] == max_values["助攻"]:
            tags_by_index[idx].append("组织核心")
        if max_values["篮板"] >= 6 and row["篮板"] == max_values["篮板"]:
            tags_by_index[idx].append("篮板机器")
        if max_values["抢断"] >= 2 and row["抢断"] == max_values["抢断"]:
            tags_by_index[idx].append("防守尖兵")
        if max_values["盖帽"] >= 2 and row["盖帽"] == max_values["盖帽"]:
            tags_by_index[idx].append("护框核心")
        if max_values["3分命中"] >= 3 and row["3分命中"] == max_values["3分命中"]:
            tags_by_index[idx].append("外线射手")
        if row["抢断"] + row["盖帽"] >= 3:
            tags_by_index[idx].append("防守尖兵")
        if row["助攻"] >= 2 and row["失误"] <= 1:
            tags_by_index[idx].append("稳健控场")
        if row["得分"] >= 8 and row["投篮出手"] > 0 and row["投篮命中率"] >= 0.5:
            tags_by_index[idx].append("高效得分手")

    df["本场标签"] = [
        "暂无技术统计"
        if bool(no_technical_stats.loc[idx])
        else ("、".join(dict.fromkeys(tags_by_index.get(idx, [])).keys()) or "稳定贡献")
        for idx in df.index
    ]
    return df[PLAYER_COLUMNS]


def _leader(df: pd.DataFrame, column: str, suffix: str = "") -> str:
    if df.empty or column not in df.columns:
        return ""
    max_value = df[column].max()
    if max_value <= 0:
        return ""
    names = df.loc[df[column] == max_value, "球员名"].tolist()
    if column == "MVP Score":
        value = f"{float(max_value):.1f}"
    elif isinstance(max_value, float) and not max_value.is_integer():
        value = f"{max_value:.2f}"
    else:
        value = str(int(max_value))
    return f"{'、'.join(names)} ({value}{suffix})"


def _score_line(team_stats: pd.DataFrame) -> str:
    if team_stats.empty:
        return ""
    if len(team_stats) == 2:
        a = team_stats.iloc[0]
        b = team_stats.iloc[1]
        return f"{a['球队名']} {int(a['得分'])} - {int(b['得分'])} {b['球队名']}"
    return " / ".join(
        f"{row['球队名']} {int(row['得分'])}" for _, row in team_stats.iterrows()
    )


def _build_overview(player_stats: pd.DataFrame, team_stats: pd.DataFrame) -> pd.DataFrame:
    team_names = "、".join(team_stats["球队名"].tolist()) if not team_stats.empty else ""
    data = [
        ("参与队伍", team_names),
        ("最终比分", _score_line(team_stats)),
        ("MVP", _leader(player_stats[player_stats["MVP资格"] == "Y"], "MVP Score")),
        ("效率王", _leader(player_stats, "效率值")),
        ("得分王", _leader(player_stats, "得分")),
        ("篮板王", _leader(player_stats, "篮板")),
        ("助攻王", _leader(player_stats, "助攻")),
        ("抢断王", _leader(player_stats, "抢断")),
        ("盖帽王", _leader(player_stats, "盖帽")),
    ]
    return pd.DataFrame(data, columns=["项目", "结果"])
