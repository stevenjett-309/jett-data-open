from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

CATALOG = json.loads((Path(__file__).resolve().parents[1] / "assets" / "locales.json").read_text(encoding="utf-8"))
CATALOG.update(json.loads((Path(__file__).resolve().parents[1] / "assets/sports-locales.json").read_text(encoding="utf-8")))
LANGUAGE_CONFIG = json.loads((Path(__file__).resolve().parents[1] / "assets" / "languages.json").read_text(encoding="utf-8"))
LANGUAGES = set(LANGUAGE_CONFIG)
PATTERN = re.compile("|".join(re.escape(key) for key in sorted(CATALOG, key=len, reverse=True) if len(key) >= 2))
EVENT_FIELDS = {code: value["event_fields"] for code, value in LANGUAGE_CONFIG.items()}
SHOT_PREFIXES = {code: value["shot_prefix"] for code, value in LANGUAGE_CONFIG.items()}
EVENT_VALUES = [
    "2分球出手", "3分球出手", "罚球出手", "罚球", "助攻", "抢断", "失误", "盖帽", "篮板", "犯规", "换人", "计时开始", "计时结束",
    "进球", "不进", "前场", "后场", "2分", "3分", "五大囧", "普普通通", "有点小帅", "精彩绝伦", "出界", "违例",
    "被犯规", "投篮犯规", "技术犯规", "进攻犯规", "违体犯规进攻", "违体犯规防守", "普通犯规未犯满", "普通犯规犯满", "球进加罚",
]
VALUE_ALIASES = {label: key for key in EVENT_VALUES for label in CATALOG.get(key, {}).values()}


def language(config: dict[str, Any] | None = None) -> str:
    value = os.environ.get("JETT_OUTPUT_LANGUAGE") or (config or {}).get("output", {}).get("language") or "zh"
    return value if value in LANGUAGES else "zh"


def translate(value: Any, lang: str = "zh") -> Any:
    if not isinstance(value, str):
        return value
    if value in CATALOG:
        return CATALOG[value].get(lang, value)
    def replacement(match):
        key = match.group()
        # English source labels must not replace syllables inside sport names.
        if key.isascii() and re.search(r'[A-Za-z0-9_]', key):
            before = value[match.start()-1:match.start()] if match.start() else ''
            after = value[match.end():match.end()+1]
            if re.fullmatch(r'[A-Za-z0-9_]', before) or re.fullmatch(r'[A-Za-z0-9_]', after):
                return key
        return CATALOG[key].get(lang, key)
    return PATTERN.sub(replacement, value)


def normalize_event_value(value: str, field: str) -> str:
    if field in {"Event", "Info", "Description"} and value in VALUE_ALIASES:
        return VALUE_ALIASES[value]
    if field == "Description":
        for prefix in SHOT_PREFIXES.values():
            for colon in (":", "："):
                if value.startswith(prefix + colon):
                    return "投篮点:" + value[len(prefix) + 1:]
        return value
    return value


def localize_event_value(value: str, field: str, lang: str) -> str:
    canonical = normalize_event_value(value, field)
    if field in {"Event", "Info"} or (field == "Description" and canonical in EVENT_VALUES):
        return CATALOG.get(canonical, {}).get(lang, canonical)
    if field == "Description":
        return re.sub(r"^投篮点[:：]", SHOT_PREFIXES.get(lang, SHOT_PREFIXES["zh"]) + ":", canonical)
    return value


def localize_frame(frame, lang: str):
    """Translate presentation labels while preserving names and numeric values."""
    localized = frame.copy()
    identity_columns = {"Team", "Player", "Object", "球队名", "球员名", "得分王", "篮板王", "助攻王", "抢断王", "盖帽王", "胜方", "参与队伍", "比赛名称", "比赛地点"}
    for column in localized.columns:
        if column in identity_columns:
            continue
        if column in {"Event", "Info", "Description"}:
            localized[column] = localized[column].map(lambda value: localize_event_value(str(value), column, lang))
        else:
            localized[column] = localized[column].map(lambda value: translate(value, lang))
    headers = dict(zip(EVENT_FIELDS["en"], EVENT_FIELDS[lang]))
    localized.columns = [headers.get(column, translate(column, lang)) for column in localized.columns]
    return localized
