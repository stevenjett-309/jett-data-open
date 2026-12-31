"""Bundled vector city marks; no data, layout, network or user-path dependency."""
import json
from functools import lru_cache
from pathlib import Path

ASSET_ROOT = Path(__file__).resolve().parents[1] / 'assets/cities'

@lru_cache(maxsize=1)
def catalog():
    return json.loads((ASSET_ROOT / 'catalog.json').read_text(encoding='utf-8'))

def validate(value):
    if not isinstance(value, str) or value not in {''} | {c['id'] for c in catalog()['cities']}:
        raise ValueError('请选择有效的图表城市，或选择不显示。')
    return value

def artwork(value):
    validate(value)
    if not value:
        return ''
    city = next(c for c in catalog()['cities'] if c['id'] == value)
    return (ASSET_ROOT / city['asset']).read_text(encoding='utf-8')
