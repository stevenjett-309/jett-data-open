from __future__ import annotations
from src.localization import EVENT_FIELDS

# File labels may be Chinese; processing uses the existing canonical keys.
EVENT_COLUMNS = ["Team", "Player", "Time", "Event", "Info", "Object", "Description"]
COLUMN_ALIASES = {
    "球队": "Team", "队伍": "Team",
    "球员": "Player", "时间": "Time",
    "事件": "Event", "事件详情": "Info", "事件信息": "Info",
    "关联球员": "Object", "对象球员": "Object",
    "投篮点位": "Description", "说明": "Description",
}
for labels in EVENT_FIELDS.values():
    COLUMN_ALIASES.update(zip(labels, EVENT_COLUMNS))


def normalize_event_columns(columns: list[str]) -> list[str]:
    result = []
    for column in columns:
        label = str(column).lstrip("\ufeff").strip()
        canonical = COLUMN_ALIASES.get(label, label)
        if canonical in result:
            raise ValueError(f"CSV 表头有重复字段: {canonical}")
        result.append(canonical)
    return result
