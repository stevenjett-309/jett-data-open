from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.time_fields import has_any_time_column, normalize_event_time_columns
from src.utils import clean_text
from src.event_schema import normalize_event_columns
from src.localization import normalize_event_value


REQUIRED_COLUMNS = [
    "Team",
    "Player",
    "Event",
    "Info",
    "Object",
]

OPTIONAL_COLUMNS = [
    "Description",
]


def load_events(path: Path) -> pd.DataFrame:
    try:
        df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    except UnicodeDecodeError:
        df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="gb18030")
    df.columns = normalize_event_columns([clean_text(col) for col in df.columns])

    missing = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing:
        raise ValueError(f"events.csv 缺少字段: {', '.join(missing)}")
    for col in OPTIONAL_COLUMNS:
        if col not in df.columns:
            df[col] = ""
    if not has_any_time_column(df.columns):
        raise ValueError("events.csv 缺少时间字段: 请提供 game_clock 或旧字段 Time。")

    df = df.copy()
    for col in df.columns:
        df[col] = df[col].map(clean_text)
        if col in {"Event", "Info", "Description"}:
            df[col] = df[col].map(lambda value: normalize_event_value(value, col))
    df = normalize_event_time_columns(df)

    # source_row_index 是 events.csv 内数据行的 1-based 序号，便于回查原始记录。
    df.insert(0, "source_row_index", range(1, len(df) + 1))
    return df
