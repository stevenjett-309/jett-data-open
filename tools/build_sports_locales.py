"""Regenerate the browser sports catalog from the shared offline JSON source."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def main():
    catalog = json.loads((ROOT / 'assets/sports-locales.json').read_text(encoding='utf-8'))
    languages = set(json.loads((ROOT / 'assets/languages.json').read_text(encoding='utf-8')))
    for key, values in catalog.items():
        if set(values) != languages or any(not isinstance(v, str) or not v.strip() for v in values.values()):
            raise ValueError('Incomplete sports phrase: ' + key)
        for value in values.values():
            if re.findall(r'\{[^}]+\}', value) != re.findall(r'\{[^}]+\}', key):
                raise ValueError('Placeholders differ: ' + key)
    (ROOT / 'assets/sports-locales.js').write_text(
        'Object.assign(window.JETT_LOCALES, ' + json.dumps(catalog, ensure_ascii=False) + ');\n', encoding='utf-8')
    print(f'{len(catalog)} sports phrases, {len(languages)} languages')

if __name__ == '__main__':
    main()
