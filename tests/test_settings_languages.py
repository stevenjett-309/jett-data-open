from __future__ import annotations

import csv
import io
import tempfile
import unittest
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

from desktop_app import AppState
from src.event_schema import EVENT_COLUMNS
from src.load_events import load_events
from src.localization import LANGUAGES, EVENT_FIELDS, EVENT_VALUES, localize_event_value, normalize_event_value, translate
from src.preferences import BINDINGS
from src.report_exporter import export_phase1_reports
from src.stats_engine import compute_stats
from src.utils import read_json

ROOT = Path(__file__).resolve().parents[1]


class SettingsLanguagesTest(unittest.TestCase):
    def test_event_and_highlight_values_round_trip_in_all_languages(self) -> None:
        for lang in sorted(LANGUAGES):
            for value in EVENT_VALUES:
                for field in ("Event", "Info", "Description"):
                    with self.subTest(lang=lang, field=field, value=value):
                        localized = localize_event_value(value, field, lang)
                        self.assertEqual(normalize_event_value(localized, field), value)

    def state(self, root: Path) -> AppState:
        state = AppState()
        state.data_root = root / "matches"
        state.support_root = root / "support"
        state.registry_path = state.support_root / "projects.json"
        return state

    def test_preferences_persist_and_conflicts_do_not_overwrite_saved_values(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = self.state(root)
            saved = state.update_settings({"language": "ja", "theme": "dark", "font_scale": 1.2, "bindings": {"confirm": "KeyX"}})
            self.assertEqual(self.state(root).settings(), saved)
            settings_path = state.support_root / "settings.json"
            before = settings_path.read_bytes()
            with self.assertRaisesRegex(ValueError, "重复"):
                state.update_settings({"bindings": {"confirm": "KeyQ"}})
            self.assertEqual(settings_path.read_bytes(), before)

    def test_csv_languages_have_identical_stats_and_can_resume(self) -> None:
        match = ROOT / "matches/demo_phase1"
        original = load_events(match / "events.csv")
        config = read_json(match / "match_config.json")
        expected = compute_stats(original, config)
        for lang in sorted(LANGUAGES):
            with self.subTest(lang=lang), tempfile.TemporaryDirectory() as tmp:
                state = self.state(Path(tmp))
                state.update_settings({"language": lang})
                state.create_project("名字保持中文")
                buffer = io.StringIO()
                writer = csv.writer(buffer)
                writer.writerow(EVENT_FIELDS[lang])
                for _, row in original.iterrows():
                    writer.writerow([localize_event_value(str(row.get(field, "")), field, lang) for field in EVENT_COLUMNS])
                state.sync({"events_csv": buffer.getvalue(), "match_config": config})
                saved_json = read_json(state.current_project / "events.json")
                self.assertEqual(list(saved_json[0]), EVENT_FIELDS[lang])
                self.assertEqual(saved_json[0][EVENT_FIELDS[lang][3]], localize_event_value(original.iloc[0]["Event"], "Event", lang))
                restored = state.project_content()
                self.assertEqual(restored["events"][0][3], original.iloc[0]["Event"])
                actual = compute_stats(load_events(state.current_project / "events.csv"), config)
                pd.testing.assert_frame_equal(expected.player_stats, actual.player_stats)
                pd.testing.assert_frame_equal(expected.team_stats, actual.team_stats)
                self.assertEqual(restored["match_config"]["output"]["language"], lang)

    def test_workbook_languages_preserve_numbers_and_identity(self) -> None:
        match = ROOT / "matches/demo_phase1"
        result = compute_stats(load_events(match / "events.csv"), read_json(match / "match_config.json"))
        for lang in sorted(LANGUAGES):
            with self.subTest(lang=lang), tempfile.TemporaryDirectory() as tmp:
                directory = export_phase1_reports(Path(tmp), result, lang)
                book = load_workbook(directory / "全场总数据表.xlsx", read_only=True, data_only=True)
                players = book[translate("所有球员数据", lang)]
                headers = [cell.value for cell in next(players.iter_rows())]
                points = headers.index(translate("得分", lang))
                name = headers.index(translate("球员名", lang))
                actual = {row[name]: row[points] for row in players.iter_rows(min_row=2, values_only=True)}
                expected = dict(zip(result.player_stats["球员名"], result.player_stats["得分"]))
                self.assertEqual(actual, expected)
                raw = book[translate("原始事件明细", lang)]
                labels = [cell.value for cell in next(raw.iter_rows())]
                self.assertIn(EVENT_FIELDS[lang][3], labels)
                book.close()
