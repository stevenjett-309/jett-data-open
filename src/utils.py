from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


UNKNOWN_TEAM = "未知球队"


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    if text.lower() == "nan":
        return ""
    return re.sub(r"\s+", " ", text).strip()


def read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def safe_filename(name: str) -> str:
    cleaned = clean_text(name) or "未命名"
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", cleaned)
    cleaned = re.sub(r"\s+", "_", cleaned)
    return cleaned[:120]


def ratio(numerator: float, denominator: float) -> float:
    if denominator == 0:
        return 0.0
    return numerator / denominator


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def match_mode(config: dict[str, Any]) -> str:
    game = config.get("game", {}) or {}
    rules = config.get("rules", {}) or {}
    return (
        clean_text(config.get("match_mode"))
        or clean_text(game.get("match_mode"))
        or clean_text(rules.get("match_mode"))
        or clean_text(config.get("report_type"))
        or clean_text(game.get("report_type"))
        or "game"
    ).lower()


def is_run_mode(config: dict[str, Any]) -> bool:
    return match_mode(config) in {"run", "pickup", "multi_team", "multi-team", "ball_run", "open_run"}
