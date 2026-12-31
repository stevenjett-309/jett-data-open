from __future__ import annotations

from typing import Any

from src.stats_engine import StatsResult
from src.time_mapping import row_has_mapped_time, total_game_seconds
from src.utils import clean_text, is_run_mode


def validate_mapped_player_minutes(result: StatsResult, config: dict[str, Any]) -> list[str]:
    if is_run_mode(config) or (config.get("game", {}) or {}).get("recording_scope") == "personal":
        # A personal recording intentionally omits the rest of the five-player lineup.
        return []
    if result.raw_events.empty or not any(
        row_has_mapped_time(row) for _, row in result.raw_events.iterrows()
    ):
        return []

    total_seconds = total_game_seconds(config)
    if not total_seconds:
        return []

    expected = int(round(total_seconds * 5))
    errors: list[str] = []
    for team, group in result.player_stats.groupby("球队名", sort=False):
        actual = sum(_parse_minutes(value) for value in group["上场时间"])
        if actual <= 0:
            continue
        diff = abs(actual - expected)
        if diff > 10:
            errors.append(
                f"{team} 球员上场时间总和为 {_format_minutes(actual)}，"
                f"应为 {_format_minutes(expected)}，偏差 {diff} 秒，已禁止生成正式战报。"
            )
    return errors


def _parse_minutes(value: object) -> int:
    text = clean_text(value)
    if not text or ":" not in text:
        return 0
    minute, second = text.split(":", 1)
    try:
        return int(minute) * 60 + int(second)
    except ValueError:
        return 0


def _format_minutes(seconds: int) -> str:
    minute, second = divmod(max(0, int(seconds)), 60)
    return f"{minute}:{second:02d}"
