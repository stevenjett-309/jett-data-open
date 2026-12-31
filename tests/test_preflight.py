from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from src.preflight import run_preflight


def _events(rows: list[dict[str, str]]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    df.insert(0, "source_row_index", range(1, len(df) + 1))
    return df


class PreflightTest(unittest.TestCase):
    def test_timer_control_events_do_not_trigger_missing_team_warning(self) -> None:
        events = _events(
            [
                {
                    "Team": "",
                    "Player": "",
                    "Time": "2 - 0 : 0",
                    "Event": "计时开始",
                    "Info": "0",
                    "Object": "2",
                    "Description": "",
                },
                {
                    "Team": "A队",
                    "Player": "球员A",
                    "Time": "2 - 0 : 3",
                    "Event": "2分球出手",
                    "Info": "进球",
                    "Object": "",
                    "Description": "",
                },
                {
                    "Team": "",
                    "Player": "",
                    "Time": "2 - 0 : 3",
                    "Event": "计时结束",
                    "Info": "3",
                    "Object": "",
                    "Description": "",
                },
            ]
        )

        report = run_preflight(
            Path("."),
            events,
            {"match_mode": "run", "game": {"total_time": 10}},
            check_video=False,
        )

        self.assertTrue(report.ok)
        self.assertEqual(report.warnings, [])

    def test_empty_events_stop_before_generation(self) -> None:
        events = _events([])

        report = run_preflight(Path("."), events, {}, check_video=False)

        self.assertFalse(report.ok)
        self.assertIn("events.csv 没有任何事件。", report.errors)

    def test_video_event_without_source_video_is_error(self) -> None:
        with TemporaryDirectory() as tmp:
            events = _events(
                [
                    {
                        "Team": "A队",
                        "Player": "球员A",
                        "Time": "1 - 0 : 58",
                        "Event": "2分球出手",
                        "Info": "进球",
                        "Object": "",
                        "Description": "",
                    }
                ]
            )
            config = {"game": {"period_to_video": {"1": "1.mp4"}}}

            report = run_preflight(Path(tmp), events, config, check_video=True)

            self.assertFalse(report.ok)
            self.assertIn("找不到对应视频", report.errors[0])

    def test_substitution_requires_period_and_game_clock(self) -> None:
        events = _events(
            [
                {
                    "Team": "A队",
                    "Player": "",
                    "period": "",
                    "game_clock": "",
                    "video_time": "12:00",
                    "Event": "换人",
                    "Info": "",
                    "Object": "球员A",
                    "Description": "",
                }
            ]
        )

        report = run_preflight(Path("."), events, {}, check_video=False)

        self.assertFalse(report.ok)
        self.assertIn("换人事件必须填写 period + game_clock", report.errors[0])

    def test_legacy_time_substitution_requires_explicit_game_clock(self) -> None:
        events = _events(
            [
                {
                    "Team": "A队",
                    "Player": "",
                    "Time": "1 - 0 : 00",
                    "Event": "换人",
                    "Info": "",
                    "Object": "球员A",
                    "Description": "",
                }
            ]
        )

        report = run_preflight(Path("."), events, {}, check_video=False)

        self.assertFalse(report.ok)
        self.assertIn("换人事件必须填写 period + game_clock", report.errors[0])

    def test_minutes_override_allows_legacy_time_substitution(self) -> None:
        with TemporaryDirectory() as tmp:
            Path(tmp, "player_minutes.csv").write_text(
                "Team,Player,MIN\nA队,球员A,10:00\n", encoding="utf-8"
            )
            events = _events(
                [
                    {
                        "Team": "A队",
                        "Player": "",
                        "Time": "1 - 0 : 00",
                        "Event": "换人",
                        "Info": "",
                        "Object": "球员A",
                        "Description": "",
                    }
                ]
            )

            report = run_preflight(Path(tmp), events, {}, check_video=False)

            self.assertTrue(report.ok)
            self.assertIn("官方上场时间覆盖", report.warnings[-1])

    def test_standardized_mapping_allows_legacy_time_substitution(self) -> None:
        events = _events(
            [
                {
                    "Team": "A队",
                    "Player": "",
                    "Time": "1 - 0 : 00",
                    "Event": "换人",
                    "Info": "",
                    "Object": "球员A",
                    "Description": "",
                },
                {
                    "Team": "A队",
                    "Player": "球员A",
                    "Time": "1 - 20 : 00",
                    "Event": "计时结束",
                    "Info": "",
                    "Object": "",
                    "Description": "",
                },
            ]
        )
        config = {"game": {"quarters": 1, "total_time": 10, "stats_time_basis": "standardized"}}

        report = run_preflight(Path("."), events, config, check_video=False)

        self.assertTrue(report.ok)

    def test_conflicting_rule_time_config_stops_preflight(self) -> None:
        events = _events(
            [
                {
                    "Team": "A队",
                    "Player": "",
                    "Time": "1 - 0 : 00",
                    "Event": "换人",
                    "Info": "",
                    "Object": "球员A",
                    "Description": "",
                }
            ]
        )
        config = {
            "game": {
                "quarters": 4,
                "total_time": 48,
                "period_duration_seconds": {"1": 600, "2": 600, "3": 600, "4": 600},
            }
        }

        report = run_preflight(Path("."), events, config, check_video=False)

        self.assertFalse(report.ok)
        self.assertEqual(report.errors, ["赛制配置冲突：总时长与各节时长不一致"])


if __name__ == "__main__":
    unittest.main()
