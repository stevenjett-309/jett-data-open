from __future__ import annotations

from typing import Any

from src.utils import clean_text


DEFAULT_BRAND = {
    "name": "Jett",
    "primary_color": "#d07a3a",
    "theme": "dark",
}


def legacy_json_to_match_config(
    legacy: dict[str, Any],
    *,
    brand: dict[str, Any] | None = None,
    generate_images: bool = False,
    generate_video: bool = False,
) -> dict[str, Any]:
    """Convert old jus/jush style match metadata into JETT match_config.json."""
    periods = _positive_int(legacy.get("quarters"), default=4)
    total_minutes = _positive_float(legacy.get("total_time"), default=40.0)
    period_seconds = _period_duration_seconds(periods, total_minutes)
    video_format = _video_format(legacy.get("video_format"))

    game = {
        "type": _game_type(legacy.get("match_type")),
        "title": clean_text(legacy.get("title")),
        "match_name": clean_text(legacy.get("match_name")),
        "date": _date_from_match_name(legacy.get("match_name")),
        "time": "",
        "venue": clean_text(legacy.get("court")) or "Unknown Court",
        "clock_mode": "countup",
        "quarters": periods,
        "total_time": total_minutes,
        "stats_time_basis": "game_clock",
        "video_time_mode": "separate",
        "clock_source": {
            "stats": "period + game_clock",
            "video": "video_time",
        },
        "period_duration_seconds": {
            str(period): period_seconds for period in range(1, periods + 1)
        },
        "period_to_video": {
            str(period): f"{period}.{video_format}" for period in range(1, periods + 1)
        },
        "video_format": video_format,
    }
    manual_score = clean_text(legacy.get("scores"))
    if manual_score:
        game["manual_score"] = manual_score

    return {
        "brand": {**DEFAULT_BRAND, **(brand or {})},
        "game": game,
        "rules": {
            "steal_causes_turnover": True,
            "block_causes_turnover": False,
            "assist_counts_field_goal": True,
        },
        "validation": {
            "validate_player_minutes": True,
        },
        "output": {
            "generate_excel": True,
            "generate_images": generate_images,
            "generate_video": generate_video,
        },
        "legacy": {
            "source_format": "jushoop_match_json",
            "stats_dir": clean_text(legacy.get("stats_dir")),
            "bg": clean_text(legacy.get("bg")),
            "target_stats": [
                clean_text(item) for item in legacy.get("target_stats", []) if clean_text(item)
            ],
        },
    }


def _game_type(value: Any) -> str:
    text = clean_text(value)
    if text in {"友谊赛", "friendly", "friendly game"}:
        return "FRIENDLY GAME"
    return text.upper() if text else "FRIENDLY GAME"


def _date_from_match_name(value: Any) -> str:
    text = clean_text(value)
    if len(text) >= 8 and text[:8].isdigit():
        return f"{text[:4]}.{text[4:6]}.{text[6:8]}"
    return ""


def _period_duration_seconds(periods: int, total_minutes: float) -> int:
    if periods <= 0:
        periods = 4
    return max(1, int(round(total_minutes * 60 / periods)))


def _video_format(value: Any) -> str:
    text = clean_text(value).lower().lstrip(".")
    return text or "mp4"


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
