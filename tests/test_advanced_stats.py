from __future__ import annotations

import unittest

import pandas as pd

from src.stats_engine import compute_stats


def _starter_rows(team: str, players: list[str], start_index: int) -> list[dict[str, str]]:
    return [
        {
            "source_row_index": str(start_index + index),
            "Team": team,
            "Player": "",
            "period": "1",
            "game_clock": "0:00",
            "Event": "换人",
            "Info": "",
            "Object": player,
            "Description": "",
        }
        for index, player in enumerate(players)
    ]


class AdvancedStatsTest(unittest.TestCase):
    def test_plus_minus_eff_and_mvp_score_use_lineups(self) -> None:
        rows = []
        rows.extend(_starter_rows("A队", ["A1", "A2", "A3", "A4", "A5"], 1))
        rows.extend(_starter_rows("B队", ["B1", "B2", "B3", "B4", "B5"], 6))
        rows.extend(
            [
                {
                    "source_row_index": "11",
                    "Team": "A队",
                    "Player": "A1",
                    "period": "1",
                    "game_clock": "1:00",
                    "Event": "2分球出手",
                    "Info": "进球",
                    "Object": "",
                    "Description": "",
                },
                {
                    "source_row_index": "12",
                    "Team": "B队",
                    "Player": "B1",
                    "period": "1",
                    "game_clock": "2:00",
                    "Event": "3分球出手",
                    "Info": "进球",
                    "Object": "",
                    "Description": "",
                },
                {
                    "source_row_index": "13",
                    "Team": "A队",
                    "Player": "A1",
                    "period": "1",
                    "game_clock": "5:00",
                    "Event": "换人",
                    "Info": "",
                    "Object": "A6",
                    "Description": "",
                },
                {
                    "source_row_index": "14",
                    "Team": "A队",
                    "Player": "A6",
                    "period": "1",
                    "game_clock": "6:00",
                    "Event": "2分球出手",
                    "Info": "进球",
                    "Object": "",
                    "Description": "",
                },
            ]
        )

        result = compute_stats(
            pd.DataFrame(rows),
            {"game": {"quarters": 1, "total_time": 10, "clock_mode": "countup"}},
        )

        players = result.player_stats.set_index("球员名")
        self.assertEqual(players.loc["A1", "上场时间"], "5:00")
        self.assertEqual(players.loc["A6", "上场时间"], "5:00")
        self.assertEqual(players.loc["A2", "上场时间"], "10:00")
        self.assertEqual(players.loc["A1", "正负值"], -1)
        self.assertEqual(players.loc["A2", "正负值"], 1)
        self.assertEqual(players.loc["A6", "正负值"], 2)
        self.assertEqual(players.loc["B1", "正负值"], -1)
        self.assertEqual(players.loc["B1", "效率值"], 3)
        self.assertEqual(players.loc["B1", "EFF"], 3)
        self.assertAlmostEqual(players.loc["A6", "MVP Score"], 4.4)
        self.assertIn("MVP", players.loc["A6", "本场标签"])

    def test_scoring_event_requires_five_players_each_side(self) -> None:
        rows = []
        rows.extend(_starter_rows("A队", ["A1", "A2", "A3", "A4", "A5"], 1))
        rows.extend(_starter_rows("B队", ["B1", "B2", "B3", "B4"], 6))
        rows.append(
            {
                "source_row_index": "10",
                "Team": "A队",
                "Player": "A1",
                "period": "1",
                "game_clock": "1:00",
                "Event": "2分球出手",
                "Info": "进球",
                "Object": "",
                "Description": "",
            }
        )

        with self.assertRaisesRegex(ValueError, "场上人数为 4 人，不是 5 人"):
            compute_stats(
                pd.DataFrame(rows),
                {"game": {"quarters": 1, "total_time": 10, "clock_mode": "countup"}},
            )


if __name__ == "__main__":
    unittest.main()
