"""Optional roster labels, separate from identity, lineups and event locations."""
import json
from functools import lru_cache
from pathlib import Path

@lru_cache(maxsize=1)
def catalog():
    return json.loads((Path(__file__).resolve().parents[1] / 'assets/player-positions.json').read_text())

def label(sport, value):
    return dict(catalog()[sport]['options']).get(value, str(value or ''))

def validate(sport, positions, names):
    if not isinstance(positions, dict):
        raise ValueError('球员位置设置无效。')
    allowed = dict(catalog()[sport]['options'])
    result = {}
    for name, value in positions.items():
        if name not in names or not isinstance(value, str) or (value and value not in allowed):
            raise ValueError('球员位置不在本运动的可选范围内。')
        if value:
            result[name] = value
    return result
