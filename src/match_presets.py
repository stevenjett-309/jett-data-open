"""Reusable pre-match conditions, deliberately excluding match identities and events."""
from __future__ import annotations
from typing import Any
import re

def conditions(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or value.get("systemType") not in {"personal", "friendly", "pickup"}:
        raise ValueError("请选择有效的记录方式。")
    result = {"systemType": value["systemType"], "durationSource":"video" if value.get("durationSource")=="video" else "configured"}
    for key, default, low, high in [("matchQuarters", 4, 1, 999), ("periodDurationMinutes", 10, 1, 1440),
                                   ("matchDurationMinutes", 40, 1, 10080), ("teamCount", 2, 2, 6)]:
        if result["durationSource"] == "video" and key in {"periodDurationMinutes","matchDurationMinutes"}:
            result[key] = None; continue
        number = value.get(key, default)
        if isinstance(number, bool):
            raise ValueError("模板中的节次、时长或队伍数量无效。")
        try:
            parsed = float(number)
        except (TypeError, ValueError):
            raise ValueError("模板中的节次、时长或队伍数量无效。") from None
        if not low <= parsed <= high or (key in {"matchQuarters", "teamCount"} and not parsed.is_integer()):
            raise ValueError("模板中的节次、时长或队伍数量无效。")
        result[key] = int(parsed) if parsed.is_integer() else parsed
    points = value.get("recordShotPoints", True)
    if not isinstance(points, bool):
        raise ValueError("投篮点位设置无效。")
    result["recordShotPoints"] = points
    if result["systemType"] != "pickup" and result["durationSource"] != "video":
        result["matchDurationMinutes"] = result["matchQuarters"] * result["periodDurationMinutes"]
    profiles = value.get("teamLogoProfiles", {})
    if not isinstance(profiles, dict) or set(profiles) - set("ABCDEF") or any(not isinstance(v, str) or not re.fullmatch(r"[0-9a-f]{32}", v) for v in profiles.values()):
        raise ValueError("模板队标引用无效。")
    if profiles: result["teamLogoProfiles"] = dict(profiles)
    return result

BUILTINS = [
    {"id": "builtin-personal", "name": "个人记录 · 4节 × 10分钟", "conditions": conditions({"systemType": "personal"})},
    {"id": "builtin-friendly", "name": "双队对抗 · 4节 × 10分钟", "conditions": conditions({"systemType": "friendly"})},
    {"id": "builtin-friendly-halves", "name": "双队对抗 · 2节 × 20分钟", "conditions": conditions({"systemType": "friendly", "matchQuarters": 2, "periodDurationMinutes": 20})},
    {"id": "builtin-pickup", "name": "多队轮转 · 2队 / 40分钟", "conditions": conditions({"systemType": "pickup"})},
]
