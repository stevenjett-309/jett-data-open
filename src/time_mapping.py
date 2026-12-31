from __future__ import annotations

from typing import Any

import pandas as pd

from src.time_fields import (
    normalize_event_time_columns,
    parse_video_timecode,
    row_has_explicit_game_clock,
    row_period,
    row_video_time,
)
from src.utils import clean_text


MAPPED_PERIOD_SECONDS = "mapped_period_seconds"
MAPPED_ABSOLUTE_SECONDS = "mapped_absolute_seconds"
MAPPED_GAME_CLOCK = "mapped_game_clock"
PERIOD_VIDEO_END_SECONDS = "period_video_end_seconds"
TIME_MAPPING_MODE = "_time_mapping_mode"
TIME_CONFIG_CONFLICT_MESSAGE = "赛制配置冲突：总时长与各节时长不一致"

PERIOD_END_EVENTS = {"计时结束", "period_end", "period end", "节结束", "本节结束"}


def apply_standardized_time_mapping(
    events: pd.DataFrame, config: dict[str, Any]
) -> pd.DataFrame:
    """Map legacy per-period video time into regulation game time without changing CSV fields."""
    from src.game_clock import enabled, apply_bindings
    if enabled(config):
        return apply_bindings(events, config)
    df = normalize_event_time_columns(events)
    period_lengths = configured_period_lengths(config)
    if not period_lengths or not _should_map_time(df, config):
        return df

    video_ends = period_video_end_seconds(df)
    if not video_ends:
        return df

    offsets: dict[int, float] = {}
    cursor = 0.0
    for period in sorted(period_lengths):
        offsets[period] = cursor
        cursor += period_lengths[period]

    mapped_period_values: list[str] = []
    mapped_absolute_values: list[str] = []
    mapped_clock_values: list[str] = []
    video_end_values: list[str] = []
    mode_values: list[str] = []

    clock_mode = clean_text((config.get("game", {}) or {}).get("clock_mode", "countup")).lower()
    for _, row in df.iterrows():
        parsed = _row_video_seconds(row)
        if not parsed:
            mapped_period_values.append("")
            mapped_absolute_values.append("")
            mapped_clock_values.append("")
            video_end_values.append("")
            mode_values.append("")
            continue

        period, video_seconds = parsed
        period_len = period_lengths.get(period)
        video_end = video_ends.get(period)
        if not period_len or not video_end:
            mapped_period_values.append("")
            mapped_absolute_values.append("")
            mapped_clock_values.append("")
            video_end_values.append("")
            mode_values.append("")
            continue

        mapped_period = max(0.0, min(video_seconds / video_end * period_len, period_len))
        mapped_absolute = offsets.get(period, 0.0) + mapped_period
        display_seconds = period_len - mapped_period if clock_mode == "countdown" else mapped_period

        mapped_period_values.append(_seconds_text(mapped_period))
        mapped_absolute_values.append(_seconds_text(mapped_absolute))
        mapped_clock_values.append(_clock_text(period, display_seconds))
        video_end_values.append(_seconds_text(video_end))
        mode_values.append("standardized")

    df[MAPPED_PERIOD_SECONDS] = mapped_period_values
    df[MAPPED_ABSOLUTE_SECONDS] = mapped_absolute_values
    df[MAPPED_GAME_CLOCK] = mapped_clock_values
    df[PERIOD_VIDEO_END_SECONDS] = video_end_values
    df[TIME_MAPPING_MODE] = mode_values
    return df


def uses_video_duration(config: dict[str, Any]) -> bool:
    game = config.get("game", {}) or {}
    if game.get("duration_source") == "video": return True
    if game.get("duration_source") == "configured": return False
    return not (_positive_float(_first_value(game, config, "total_time"), default=0.0)
                or _explicit_period_lengths(config, period_count=_positive_int(_first_value(game, config, "quarters", "period_count"),default=0)))


def configured_period_lengths(config: dict[str, Any]) -> dict[int, float]:
    game = config.get("game", {}) or {}
    if uses_video_duration(config):
        from src.game_clock import enabled, video_interval_plan
        if enabled(config): return {p:v['length'] for p,v in video_interval_plan(config)[0].items()}
        return {int(p):float(v) for p,v in (game.get('recorded_period_seconds') or {}).items()
                if str(p).isdigit() and _positive_float(v,default=0)>0}
    period_count = _positive_int(
        _first_value(game, config, "quarters", "period_count"), default=0
    )
    total_minutes = _positive_float(_first_value(game, config, "total_time"), default=0.0)
    explicit_lengths = _explicit_period_lengths(config, period_count=period_count)

    if period_count <= 0:
        if explicit_lengths:
            period_count = max(explicit_lengths)

    if period_count <= 0:
        return {}

    # total_time + quarters is the source of truth for rule-time stats. A legacy
    # period_duration_seconds field is still accepted, but only after consistency
    # validation in validate_time_config().
    if total_minutes > 0:
        period_seconds = total_minutes * 60 / period_count
        return {period: period_seconds for period in range(1, period_count + 1)}

    if explicit_lengths:
        return explicit_lengths

    return {}


def validate_time_config(config: dict[str, Any]) -> list[str]:
    if uses_video_duration(config): return []
    game = config.get("game", {}) or {}
    period_count = _positive_int(
        _first_value(game, config, "quarters", "period_count"), default=0
    )
    total_minutes = _positive_float(_first_value(game, config, "total_time"), default=0.0)
    if period_count <= 0 or total_minutes <= 0:
        return []

    expected_total = total_minutes * 60
    explicit_lengths = _explicit_period_lengths(config, period_count=period_count)
    if not explicit_lengths:
        return []

    actual_total = sum(explicit_lengths.values())
    if abs(actual_total - expected_total) > 1:
        return [TIME_CONFIG_CONFLICT_MESSAGE]
    return []


def total_game_seconds(config: dict[str, Any]) -> float | None:
    lengths = configured_period_lengths(config)
    if not lengths:
        return None
    return sum(lengths[period] for period in sorted(lengths))


def period_video_end_seconds(events: pd.DataFrame) -> dict[int, float]:
    df = normalize_event_time_columns(events)
    period_end: dict[int, float] = {}

    for _, row in df.iterrows():
        parsed = _row_video_seconds(row)
        if not parsed:
            continue
        period, seconds = parsed
        event = clean_text(row.get("Event", ""))
        if event in PERIOD_END_EVENTS or event.lower() in PERIOD_END_EVENTS:
            period_end[period] = max(period_end.get(period, 0.0), seconds)

    return {
        period: seconds
        for period, seconds in period_end.items()
        if seconds > 0
    }


def row_mapped_absolute_seconds(row: pd.Series | dict[str, Any]) -> float | None:
    value = row.get(MAPPED_ABSOLUTE_SECONDS, "") if isinstance(row, dict) else row.get(MAPPED_ABSOLUTE_SECONDS, "")
    try:
        text = clean_text(value)
        return float(text) if text else None
    except (TypeError, ValueError):
        return None


def row_has_mapped_time(row: pd.Series | dict[str, Any]) -> bool:
    return row_mapped_absolute_seconds(row) is not None


def _should_map_time(events: pd.DataFrame, config: dict[str, Any]) -> bool:
    game = config.get("game", {}) or {}
    basis = clean_text(game.get("stats_time_basis", "") or config.get("stats_time_basis", "")).lower()
    mode = clean_text(game.get("time_mapping", "") or config.get("time_mapping", "")).lower()
    if basis in {"mapped", "standardized", "standardized_video_time", "video_time_mapped"}:
        return True
    if mode in {"standardized", "standardized_video_time", "video_time_mapped"}:
        return True
    has_rule_time = any(
        _first_value(game, config, key) not in (None, "")
        for key in ["quarters", "total_time", "period_count", "regular_period_duration_seconds"]
    )
    if not has_rule_time:
        return False
    return not any(row_has_explicit_game_clock(row) for _, row in events.iterrows())


def _row_video_seconds(row: pd.Series) -> tuple[int, float] | None:
    parsed = parse_video_timecode(row_video_time(row))
    if not parsed:
        return None
    period, seconds = parsed
    if period is None:
        period = row_period(row)
    if period is None:
        return None
    return int(period), float(seconds)


def _clock_text(period: int, seconds: float) -> str:
    seconds_int = max(0, int(round(seconds)))
    minutes, remainder = divmod(seconds_int, 60)
    return f"{period} - {minutes}:{remainder:02d}"


def _seconds_text(seconds: float) -> str:
    return str(int(round(seconds)))


def _first_value(game: dict[str, Any], config: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in game:
            return game.get(key)
        if key in config:
            return config.get(key)
    return None


def _explicit_period_lengths(config: dict[str, Any], *, period_count: int = 0) -> dict[int, float]:
    game = config.get("game", {}) or {}
    period_lengths = _first_value(game, config, "period_duration_seconds")
    parsed = _parse_period_duration_seconds(period_lengths, period_count=period_count)
    if parsed:
        return parsed

    regular_period_seconds = _positive_float(
        _first_value(game, config, "regular_period_duration_seconds"), default=0.0
    )
    if regular_period_seconds > 0 and period_count > 0:
        return {period: regular_period_seconds for period in range(1, period_count + 1)}

    return {}


def _parse_period_duration_seconds(value: Any, *, period_count: int = 0) -> dict[int, float]:
    if isinstance(value, dict):
        parsed: dict[int, float] = {}
        for period, seconds in value.items():
            period_num = _positive_int(period, default=0)
            period_seconds = _positive_float(seconds, default=0.0)
            if period_num > 0 and period_seconds > 0:
                parsed[period_num] = period_seconds
        return parsed

    if isinstance(value, (list, tuple)):
        parsed = {}
        for index, seconds in enumerate(value, start=1):
            period_seconds = _positive_float(seconds, default=0.0)
            if period_seconds > 0:
                parsed[index] = period_seconds
        return parsed

    period_seconds = _positive_float(value, default=0.0)
    if period_seconds > 0 and period_count > 0:
        return {period: period_seconds for period in range(1, period_count + 1)}

    return {}


def _positive_int(value: Any, *, default: int) -> int:
    try:
        parsed = int(float(str(value)))
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default


def _positive_float(value: Any, *, default: float) -> float:
    try:
        parsed = float(str(value))
    except (TypeError, ValueError):
        return default
    return parsed if parsed > 0 else default
