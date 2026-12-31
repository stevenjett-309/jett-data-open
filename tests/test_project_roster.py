from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.project_roster import load_project_roster, normalize_project_roster
from src.stats_engine import COUNTING_FIELDS, compute_stats


def _events(rows: list[dict[str, str]]) -> pd.DataFrame:
    frame = pd.DataFrame(rows)
    frame.insert(0, "source_row_index", range(1, len(frame) + 1))
    return frame


class ProjectRosterTest(unittest.TestCase):
    def test_roster_adds_zero_event_players_without_duplicating_event_player(self) -> None:
        project = {
            "team_names": {"A": "红队", "B": "蓝队"},
            "roster_snapshot": {
                "A": [
                    {"name": "1#张三", "number": "1", "displayName": "张三"},
                    {"name": "1#张三", "number": "1", "displayName": "张三"},
                ],
                "B": [{"name": "2#李四", "number": "2", "displayName": "李四"}],
            },
        }
        config = {"match_mode": "run", "game": {"total_time": 70}}
        roster = normalize_project_roster(project, config)
        events = _events(
            [
                {
                    "Team": "红队",
                    "Player": "1#张三",
                    "Time": "1 - 0 : 10",
                    "Event": "失误",
                    "Info": "违例",
                    "Object": "",
                    "Description": "",
                },
                {
                    "Team": "蓝队",
                    "Player": "9#名单外",
                    "Time": "1 - 0 : 20",
                    "Event": "篮板",
                    "Info": "后场",
                    "Object": "",
                    "Description": "",
                },
            ]
        )

        result = compute_stats(events, config, roster_players=roster)
        players = result.player_stats.set_index(["球队名", "球员名"])

        self.assertEqual(len(roster), 2)
        self.assertEqual(len(players), 3)
        self.assertEqual(players.loc[("红队", "1#张三"), "失误"], 1)
        self.assertIn(("蓝队", "9#名单外"), players.index)
        zero_player = players.loc[("蓝队", "2#李四")]
        self.assertTrue(all(int(zero_player[field]) == 0 for field in COUNTING_FIELDS))
        self.assertEqual(zero_player["上场时间"], "70:00")
        self.assertEqual(zero_player["正负值"], "")
        self.assertEqual(zero_player["MVP资格"], "N")
        self.assertEqual(zero_player["本场标签"], "暂无技术统计")
        self.assertEqual(set(result.team_stats["球队名"]), {"红队", "蓝队"})

    def test_game_mode_zero_event_roster_player_keeps_minutes_empty(self) -> None:
        events = _events(
            [
                {
                    "Team": "红队",
                    "Player": "1#张三",
                    "Time": "1 - 0 : 10",
                    "Event": "失误",
                    "Info": "违例",
                    "Object": "",
                    "Description": "",
                }
            ]
        )
        config = {
            "game": {
                "clock_mode": "countup",
                "quarters": 1,
                "period_duration_seconds": {"1": 600},
            },
            "validation": {"validate_player_minutes": False},
        }
        roster = [{"team": "红队", "name": "2#李四"}]

        result = compute_stats(events, config, roster_players=roster)
        zero_player = result.player_stats.set_index("球员名").loc["2#李四"]

        self.assertEqual(zero_player["上场时间"], "")
        self.assertEqual(zero_player["MVP资格"], "N")
        self.assertEqual(zero_player["本场标签"], "暂无技术统计")

    def test_invalid_project_json_is_non_blocking(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            match_dir = Path(temporary)
            (match_dir / "project.json").write_text("{broken", encoding="utf-8")

            roster, warnings = load_project_roster(match_dir, {})

        self.assertEqual(roster, [])
        self.assertEqual(len(warnings), 1)
        self.assertIn("继续使用 events.csv", warnings[0])


if __name__ == "__main__":
    unittest.main()
