from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pandas as pd

from src.stats_engine import StatsResult
from src.utils import clean_text


TEAM_ALIASES = ["Team", "球队", "球队名", "team"]
PLAYER_ALIASES = ["Player", "球员", "球员名", "player"]
MINUTES_ALIASES = ["MIN", "上场时间", "minutes", "playing_time", "出场时间"]


def config_has_player_minutes(config: dict[str, Any]) -> bool:
    return bool(_minutes_from_config(config))


def apply_player_minutes_from_config(result: StatsResult, config: dict[str, Any]) -> StatsResult:
    minutes_by_player = _minutes_from_config(config)
    if not minutes_by_player:
        return result
    return _apply_minutes_map(result, minutes_by_player, "match_config.json")


def apply_player_minutes_override(result: StatsResult, path: Path) -> StatsResult:
    """Override player minutes from an official box-score style CSV."""
    override = pd.read_csv(path)
    team_col = _find_column(override, TEAM_ALIASES)
    player_col = _find_column(override, PLAYER_ALIASES)
    minutes_col = _find_column(override, MINUTES_ALIASES)
    if not team_col or not player_col or not minutes_col:
        raise ValueError(
            "player_minutes.csv 必须包含球队、球员和上场时间列，例如: Team,Player,MIN"
        )

    minutes_by_player: dict[tuple[str, str], str] = {}
    for _, row in override.iterrows():
        team = clean_text(row.get(team_col, ""))
        player = clean_text(row.get(player_col, ""))
        minutes = _normalize_minutes(row.get(minutes_col, ""))
        if team and player and minutes:
            minutes_by_player[(team, player)] = minutes

    return _apply_minutes_map(result, minutes_by_player, path.name)


def _apply_minutes_map(
    result: StatsResult, minutes_by_player: dict[tuple[str, str], str], source_name: str
) -> StatsResult:
    if result.player_stats.empty or not minutes_by_player:
        return result

    stats = result.player_stats.copy()
    matched: set[tuple[str, str]] = set()
    for idx, row in stats.iterrows():
        key = (clean_text(row.get("球队名", "")), clean_text(row.get("球员名", "")))
        minutes = minutes_by_player.get(key)
        if minutes:
            stats.at[idx, "上场时间"] = minutes
            matched.add(key)

    unmatched = sorted(minutes_by_player.keys() - matched)
    if unmatched:
        examples = "、".join(f"{team}/{player}" for team, player in unmatched[:5])
        result.warnings.append(
            {
                "source_row_index": 0,
                "level": "warning",
                "message": f"{source_name} 中有上场时间球员未匹配到统计表: {examples}",
            }
        )

    result.player_stats = stats
    result.warnings.append(
        {
            "source_row_index": 0,
            "level": "info",
            "message": f"已使用 {source_name} 覆盖球员上场时间，共匹配 {len(matched)} 人。",
        }
    )
    return result


def _minutes_from_config(config: dict[str, Any]) -> dict[tuple[str, str], str]:
    source = config.get("player_minutes")
    if not source:
        source = (config.get("game", {}) or {}).get("player_minutes")

    minutes_by_player: dict[tuple[str, str], str] = {}
    if isinstance(source, list):
        for item in source:
            if not isinstance(item, dict):
                continue
            team = clean_text(
                item.get("team")
                or item.get("Team")
                or item.get("球队")
                or item.get("球队名")
            )
            player = clean_text(
                item.get("player")
                or item.get("Player")
                or item.get("球员")
                or item.get("球员名")
            )
            minutes = _normalize_minutes(
                item.get("min")
                or item.get("MIN")
                or item.get("minutes")
                or item.get("上场时间")
            )
            if team and player and minutes:
                minutes_by_player[(team, player)] = minutes
    elif isinstance(source, dict):
        for team, players in source.items():
            team_name = clean_text(team)
            if isinstance(players, dict):
                for player, minutes in players.items():
                    player_name = clean_text(player)
                    normalized = _normalize_minutes(minutes)
                    if team_name and player_name and normalized:
                        minutes_by_player[(team_name, player_name)] = normalized
            elif isinstance(players, list):
                for item in players:
                    if not isinstance(item, dict):
                        continue
                    player_name = clean_text(
                        item.get("player")
                        or item.get("Player")
                        or item.get("球员")
                        or item.get("球员名")
                    )
                    normalized = _normalize_minutes(
                        item.get("min")
                        or item.get("MIN")
                        or item.get("minutes")
                        or item.get("上场时间")
                    )
                    if team_name and player_name and normalized:
                        minutes_by_player[(team_name, player_name)] = normalized

    return minutes_by_player


def _find_column(df: pd.DataFrame, aliases: list[str]) -> str | None:
    normalized = {_normalize_name(col): col for col in df.columns}
    for alias in aliases:
        found = normalized.get(_normalize_name(alias))
        if found:
            return found
    return None


def _normalize_name(value: Any) -> str:
    return re.sub(r"[\s_\-]+", "", clean_text(value)).lower()


def _normalize_minutes(value: Any) -> str:
    text = clean_text(value).replace("：", ":")
    match = re.fullmatch(r"(\d+)\s*:\s*(\d{1,2})", text)
    if match:
        return f"{int(match.group(1))}:{int(match.group(2)):02d}"
    return text
