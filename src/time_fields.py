from __future__ import annotations

import re
from typing import Any

import pandas as pd

from src.utils import clean_text


PERIOD_ALIASES = ["period", "Period", "PERIOD", "节次", "节", "Quarter", "quarter", "Q", "q"]
GAME_CLOCK_ALIASES = [
    "game_clock",
    "GameClock",
    "Game Clock",
    "GAME_CLOCK",
    "比赛时间",
    "比赛时钟",
    "计时时间",
]
VIDEO_TIME_ALIASES = [
    "video_time",
    "VideoTime",
    "Video Time",
    "VIDEO_TIME",
    "视频时间",
    "素材时间",
    "录像时间",
]
LEGACY_TIME_ALIASES = ["Time", "time", "TIME"]

CANONICAL_PERIOD = "period"
CANONICAL_GAME_CLOCK = "game_clock"
CANONICAL_VIDEO_TIME = "video_time"
GAME_CLOCK_EXPLICIT = "_game_clock_is_explicit"
VIDEO_TIME_EXPLICIT = "_video_time_is_explicit"


def normalize_event_time_columns(events: pd.DataFrame) -> pd.DataFrame:
    """Add canonical period/game_clock/video_time columns without dropping legacy columns."""
    df = events.copy()
    period_col = _find_column(df, PERIOD_ALIASES)
    game_col = _find_column(df, GAME_CLOCK_ALIASES)
    video_col = _find_column(df, VIDEO_TIME_ALIASES)
    legacy_col = _find_column(df, LEGACY_TIME_ALIASES)

    if CANONICAL_GAME_CLOCK not in df.columns:
        source = game_col or legacy_col
        df[CANONICAL_GAME_CLOCK] = df[source] if source else ""
    if GAME_CLOCK_EXPLICIT in df.columns:
        df[GAME_CLOCK_EXPLICIT] = df[GAME_CLOCK_EXPLICIT].map(
            lambda value: "1" if clean_text(value) == "1" else "0"
        )
    else:
        df[GAME_CLOCK_EXPLICIT] = "1" if game_col else "0"

    if CANONICAL_VIDEO_TIME not in df.columns:
        source = video_col or legacy_col
        df[CANONICAL_VIDEO_TIME] = df[source] if source else ""
    if VIDEO_TIME_EXPLICIT in df.columns:
        df[VIDEO_TIME_EXPLICIT] = df[VIDEO_TIME_EXPLICIT].map(
            lambda value: "1" if clean_text(value) == "1" else "0"
        )
    else:
        df[VIDEO_TIME_EXPLICIT] = "1" if video_col else "0"

    if CANONICAL_PERIOD not in df.columns:
        if period_col:
            df[CANONICAL_PERIOD] = df[period_col].map(_clean_period)
        else:
            df[CANONICAL_PERIOD] = df.apply(_infer_period, axis=1)
    else:
        df[CANONICAL_PERIOD] = df[CANONICAL_PERIOD].map(_clean_period)

    if "Time" not in df.columns:
        # Keep old templates/tools readable, but core logic should use game_clock/video_time.
        df["Time"] = df[CANONICAL_GAME_CLOCK]

    return df


def has_any_time_column(columns: list[str] | pd.Index) -> bool:
    names = list(columns)
    return any(
        _find_column_name(names, aliases)
        for aliases in [GAME_CLOCK_ALIASES, VIDEO_TIME_ALIASES, LEGACY_TIME_ALIASES]
    )


def row_period(row: pd.Series | dict[str, Any]) -> int | None:
    value = _row_value(row, CANONICAL_PERIOD)
    period = _clean_period(value)
    if period:
        return int(period)
    parsed = parse_period_clock(row_game_clock(row))
    if parsed:
        return parsed[0]
    parsed = parse_period_clock(row_video_time(row))
    if parsed:
        return parsed[0]
    return None


def row_game_clock(row: pd.Series | dict[str, Any]) -> str:
    return clean_text(_row_value(row, CANONICAL_GAME_CLOCK) or _row_value(row, "Time"))


def row_video_time(row: pd.Series | dict[str, Any]) -> str:
    return clean_text(_row_value(row, CANONICAL_VIDEO_TIME) or _row_value(row, "Time"))


def row_has_explicit_video_time(row: pd.Series | dict[str, Any]) -> bool:
    return clean_text(_row_value(row, VIDEO_TIME_EXPLICIT)) == "1"


def row_has_explicit_game_clock(row: pd.Series | dict[str, Any]) -> bool:
    return clean_text(_row_value(row, GAME_CLOCK_EXPLICIT)) == "1"


def parse_period_clock(value: Any, period: int | str | None = None) -> tuple[int, int, int] | None:
    text = clean_text(value)
    if not text:
        return None

    period_match = re.search(r"(?:Q|第)?\s*(\d+)\s*(?:节|q)?\s*[-－]\s*(\d+)\s*:\s*(\d+)", text, re.I)
    if period_match:
        return int(period_match.group(1)), int(period_match.group(2)), int(period_match.group(3))

    q_match = re.search(r"(?:Q|第)\s*(\d+)\s*(?:节)?\s+(\d+)\s*:\s*(\d+)", text, re.I)
    if q_match:
        return int(q_match.group(1)), int(q_match.group(2)), int(q_match.group(3))

    period_value = _clean_period(period)
    plain_match = re.fullmatch(r"(\d+)\s*:\s*(\d+)", text)
    if plain_match and period_value:
        return int(period_value), int(plain_match.group(1)), int(plain_match.group(2))

    return None


def parse_video_timecode(value: Any) -> tuple[int | None, float] | None:
    text = clean_text(value)
    if not text:
        return None

    period_clock = parse_period_clock(text)
    if period_clock:
        period, minute, second = period_clock
        return period, minute * 60 + second

    parts = [part.strip() for part in text.split(":")]
    if len(parts) == 2 and all(part.isdigit() for part in parts):
        return None, int(parts[0]) * 60 + int(parts[1])
    if len(parts) == 3 and all(part.isdigit() for part in parts):
        return None, int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])

    return None


def _find_column(df: pd.DataFrame, aliases: list[str]) -> str | None:
    return _find_column_name(list(df.columns), aliases)


def _find_column_name(columns: list[str], aliases: list[str]) -> str | None:
    normalized = {_normalize_name(col): col for col in columns}
    for alias in aliases:
        found = normalized.get(_normalize_name(alias))
        if found:
            return found
    return None


def _normalize_name(value: Any) -> str:
    return re.sub(r"[\s_\\-]+", "", clean_text(value)).lower()


def _row_value(row: pd.Series | dict[str, Any], key: str) -> Any:
    if isinstance(row, pd.Series):
        return row.get(key, "")
    return row.get(key, "")


def _clean_period(value: Any) -> str:
    text = clean_text(value)
    match = re.search(r"\d+", text)
    return match.group(0) if match else ""


def _infer_period(row: pd.Series) -> str:
    parsed = parse_period_clock(row_game_clock(row))
    if parsed:
        return str(parsed[0])
    parsed = parse_period_clock(row_video_time(row))
    if parsed:
        return str(parsed[0])
    return ""
