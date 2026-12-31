from __future__ import annotations

import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from desktop_app import AppState
from src.event_schema import EVENT_COLUMNS, normalize_event_columns
from src.load_events import load_events
from src.stats_engine import compute_stats
from src.utils import read_json


ROOT = Path(__file__).resolve().parents[1]
CHINESE_COLUMNS = ["球队", "球员", "时间", "事件", "事件详情", "关联球员", "投篮点位"]


class ChineseEventsTest(unittest.TestCase):
    def test_chinese_csv_produces_identical_stats_to_legacy_csv(self) -> None:
        match = ROOT / "matches" / "demo_phase1"
        original = load_events(match / "events.csv")
        config = read_json(match / "match_config.json")
        raw = pd.read_csv(match / "events.csv", dtype=str, keep_default_na=False)
        raw.rename(columns=dict(zip(EVENT_COLUMNS, CHINESE_COLUMNS)), inplace=True)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.csv"
            raw.to_csv(path, index=False, encoding="utf-8-sig")
            translated = load_events(path)
        before = compute_stats(original, config)
        after = compute_stats(translated, config)
        pd.testing.assert_frame_equal(before.player_stats, after.player_stats)
        pd.testing.assert_frame_equal(before.team_stats, after.team_stats)

    def test_chinese_sync_restores_quotes_newlines_and_team_identity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = AppState()
            state.data_root = Path(tmp) / "matches"
            state.support_root = Path(tmp) / "support"
            state.registry_path = state.support_root / "projects.json"
            state.create_project("中文事件验收")
            row = ["Team A", '球员,"一"', "1 - 0 : 10", "2分球出手", "进球", "", "投篮点:36,42\n备注"]
            stream = io.StringIO()
            writer = csv.writer(stream)
            writer.writerow(CHINESE_COLUMNS)
            writer.writerow(row)
            state.sync({"events_csv": stream.getvalue(), "match_config": {"game": {"team_a_name": "Team A"}}})
            restored = state.project_content()
            self.assertEqual(restored["events"], [row])
            self.assertEqual(restored["events_json"][0]["Team"], "Team A")
            self.assertEqual(restored["match_config"]["game"]["team_a_name"], "Team A")
            self.assertEqual(load_events(state.current_project / "events.csv").loc[0, "Player"], row[1])

    def test_duplicate_language_columns_are_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "重复字段"):
            normalize_event_columns(["球队", "Team", "球员"])
