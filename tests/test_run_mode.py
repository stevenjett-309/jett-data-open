from __future__ import annotations

import unittest
from pathlib import Path

import pandas as pd

from src.preflight import run_preflight
from src.stats_engine import compute_stats


def _events(rows: list[dict[str, str]]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    df.insert(0, "source_row_index", range(1, len(df) + 1))
    return df


class RunModeTest(unittest.TestCase):
    def test_run_mode_uses_configured_total_time_for_all_players(self) -> None:
        events = _events(
            [
                {
                    "Team": "红队",
                    "Player": "A1",
                    "Time": "1 - 0 : 10",
                    "Event": "2分球出手",
                    "Info": "进球",
                    "Object": "",
                    "Description": "",
                },
                {
                    "Team": "蓝队",
                    "Player": "B1",
                    "Time": "1 - 0 : 20",
                    "Event": "3分球出手",
                    "Info": "进球",
                    "Object": "",
                    "Description": "",
                },
                {
                    "Team": "白队",
                    "Player": "C2",
                    "Time": "1 - 0 : 30",
                    "Event": "助攻",
                    "Info": "2分",
                    "Object": "C1",
                    "Description": "",
                },
                {
                    "Team": "红队",
                    "Player": "A2",
                    "Time": "1 - 0 : 40",
                    "Event": "篮板",
                    "Info": "前场篮板",
                    "Object": "",
                    "Description": "",
                },
            ]
        )
        config = {
            "match_mode": "run",
            "game": {
                "quarters": 4,
                "total_time": 48,
                "period_duration_seconds": {"1": 600, "2": 600, "3": 600, "4": 600},
            },
        }

        result = compute_stats(events, config)

        self.assertEqual(result.match_mode, "run")
        teams = result.team_stats.set_index("球队名")
        self.assertEqual(set(teams.index), {"红队", "蓝队", "白队"})
        self.assertEqual(teams.loc["红队", "得分"], 2)
        self.assertEqual(teams.loc["蓝队", "得分"], 3)
        self.assertEqual(teams.loc["白队", "得分"], 2)

        players = result.player_stats.set_index(["球队名", "球员名"])
        self.assertEqual(players.loc[("红队", "A1"), "上场时间"], "48:00")
        self.assertEqual(players.loc[("蓝队", "B1"), "上场时间"], "48:00")
        self.assertEqual(players.loc[("白队", "C1"), "上场时间"], "48:00")
        self.assertEqual(players.loc[("红队", "A1"), "正负值"], "")
        self.assertEqual(players.loc[("红队", "A1"), "MVP资格"], "Y")
        self.assertEqual(players.loc[("白队", "C1"), "2分命中"], 1)
        self.assertEqual(players.loc[("白队", "C2"), "助攻"], 1)

    def test_run_mode_without_total_time_keeps_minutes_empty(self) -> None:
        events = _events(
            [
                {
                    "Team": "红队",
                    "Player": "A1",
                    "Time": "1 - 0 : 10",
                    "Event": "2分球出手",
                    "Info": "进球",
                    "Object": "",
                    "Description": "",
                }
            ]
        )

        result = compute_stats(events, {"match_mode": "run", "game": {}})

        player = result.player_stats.iloc[0]
        self.assertEqual(player["上场时间"], "")

    def test_timer_control_events_do_not_create_statistics_warnings(self) -> None:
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
                    "Team": "红队",
                    "Player": "A1",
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

        result = compute_stats(
            events,
            {"match_mode": "run", "game": {"total_time": 10}},
        )

        self.assertEqual(result.warnings, [])
        self.assertEqual(result.player_stats.iloc[0]["得分"], 2)

    def test_run_mode_preflight_allows_substitution_without_game_clock(self) -> None:
        events = _events(
            [
                {
                    "Team": "红队",
                    "Player": "",
                    "Time": "1 - 0 : 00",
                    "Event": "换人",
                    "Info": "",
                    "Object": "A1",
                    "Description": "",
                }
            ]
        )
        config = {
            "match_mode": "run",
            "game": {
                "quarters": 4,
                "total_time": 48,
                "period_duration_seconds": {"1": 600, "2": 600, "3": 600, "4": 600},
            },
        }

        report = run_preflight(Path("."), events, config, check_video=False)

        self.assertTrue(report.ok)


if __name__ == "__main__":
    unittest.main()
