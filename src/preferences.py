from __future__ import annotations

import re
import json
from pathlib import Path
from typing import Any
from src.localization import LANGUAGES

BINDINGS = {
    "clear": "Escape", "previous": "Tab", "confirm": "Enter",
    **{f"event{i}": f"Digit{i % 10}" for i in range(1, 11)},
    "highlight": "Minus",
    **{f"left{i + 1}": "Key" + key for i, key in enumerate("QWASD")},
    **{f"right{i + 1}": "Key" + key for i, key in enumerate("IOJKL")},
    **{f"pickup_left{i + 1}": "Key" + key for i, key in enumerate("QWEASD")},
    **{f"pickup_right{i + 1}": "Key" + key for i, key in enumerate("UIOJKL")},
    "play": "Space", "forward": "ArrowRight", "rewind": "ArrowLeft",
}
KEY_PATTERN = re.compile(r"Key[A-Z]|Digit[0-9]|Arrow(?:Left|Right|Up|Down)|Escape|Space|Tab|Enter|Backspace|Delete|Minus|Equal|BracketLeft|BracketRight|Semicolon|Quote|Comma|Period|Slash")
PLAYER_DEFAULTS = {"rotation": 0, "aspect": "auto", "width": 100, "max_height": 720,
                   "custom_width": 16, "custom_height": 9, "fit": "contain", "roster_layout": "inside"}
VISUAL_CATALOG = json.loads((Path(__file__).resolve().parents[1] / "assets/visual-catalog.json").read_text())
STYLE_IDS = {s['id'] for s in VISUAL_CATALOG['styles']}
CHART_KINDS = tuple(VISUAL_CATALOG['kinds'])
APPEARANCE_DEFAULTS = {"preset": "default", "accent": "#0f766e", "background": "#f5f7fa", "surface": "#ffffff"}


def validate_appearance(value: Any) -> dict[str, str]:
    if not isinstance(value, dict):
        raise ValueError("页面配色设置无效。")
    result = {**APPEARANCE_DEFAULTS, **value}
    if result['preset'] not in {'default', 'blue', 'purple', 'mono', 'custom'}:
        raise ValueError("页面配色方案无效。")
    for key in ('accent', 'background', 'surface'):
        if not isinstance(result[key], str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', result[key]):
            raise ValueError("页面颜色须为有效的六位颜色值。")
        result[key] = result[key].lower()
    return {key: result[key] for key in APPEARANCE_DEFAULTS}


def validate_charts(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("图表风格设置无效。")
    style = value.get('style', 'classic')
    supplied = value.get('overrides', {})
    if style not in STYLE_IDS or not isinstance(supplied, dict) or set(supplied) - set(CHART_KINDS):
        raise ValueError("图表风格无效。")
    overrides = {key: supplied.get(key, 'inherit') for key in CHART_KINDS}
    if any(v not in STYLE_IDS | {'inherit'} for v in overrides.values()):
        raise ValueError("图表风格无效。")
    from src.report_city import validate as validate_city
    return {'style': style, 'overrides': overrides, 'city': validate_city(value.get('city', ''))}


def validate_player(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("播放器设置无效。")
    player = {**PLAYER_DEFAULTS, **value}
    if player["rotation"] not in (0, 90, 180, 270):
        raise ValueError("播放器旋转角度无效。")
    if player["aspect"] not in ("auto", "custom", "16:9", "4:3", "2.35:1", "2:1", "1.85:1", "9:16", "3:4", "1:1"):
        raise ValueError("播放器比例无效。")
    if player["fit"] not in ("contain", "cover", "fill"):
        raise ValueError("播放器显示方式无效。")
    if player["roster_layout"] not in ("inside", "outside"):
        raise ValueError("球员按钮布局无效。")
    for name, low, high in [("width", 40, 100), ("max_height", 240, 1200),
                            ("custom_width", .1, 100), ("custom_height", .1, 100)]:
        try:
            number = float(player[name])
        except (ValueError, TypeError):
            raise ValueError("播放器大小无效。") from None
        if not low <= number <= high:
            raise ValueError("播放器大小无效。")
        player[name] = number
    return {key: player[key] for key in PLAYER_DEFAULTS}


def validate_settings(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("设置必须是有效对象。")
    lang = value.get("language", "zh")
    theme = value.get("theme", "light")
    if lang not in LANGUAGES:
        raise ValueError("不支持的语言。")
    if theme not in {"light", "dark", "system"}:
        raise ValueError("不支持的外观模式。")
    scale = float(value.get("font_scale", 1))
    if not 0.85 <= scale <= 1.30:
        raise ValueError("字体大小需在 85% 到 130% 之间。")
    supplied = value.get("bindings", {})
    if not isinstance(supplied, dict) or set(supplied) - set(BINDINGS):
        raise ValueError("快捷键设置包含无效操作。")
    bindings = {**BINDINGS, **supplied}
    for code in bindings.values():
        if not isinstance(code, str) or (code and not KEY_PATTERN.fullmatch(code)):
            raise ValueError("快捷键设置包含无效按键。")
    normal = {key for key in BINDINGS if key.startswith(("left", "right"))}
    pickup = {key for key in BINDINGS if key.startswith("pickup_")}
    common = set(BINDINGS) - normal - pickup
    # Existing profiles retain their media/event bindings when a new default
    # would collide. Only absent pickup defaults are left unbound in that case.
    common_codes = {bindings[key] for key in common if bindings[key]}
    for key in pickup - set(supplied):
        if bindings[key] in common_codes:
            bindings[key] = ""
    for scope in (common | normal, common | pickup):
        active = [bindings[key] for key in scope if bindings[key]]
        if len(active) != len(set(active)):
            raise ValueError("快捷键不能重复，请修改冲突的绑定。")
    return {"language": lang, "theme": theme, "font_scale": scale, "bindings": bindings,
            "player": validate_player(value.get("player", {})),
            "appearance": validate_appearance(value.get("appearance", {})),
            "charts": validate_charts(value.get("charts", {}))}
