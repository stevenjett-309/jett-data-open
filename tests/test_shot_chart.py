from __future__ import annotations

import unittest

import pandas as pd

from src.image_generator import _player_shots, _team_shots


class ShotChartTest(unittest.TestCase):
    def test_coordinates_can_be_read_from_description(self) -> None:
        events = pd.DataFrame(
            [
                {
                    "Team": "Team A",
                    "Player": "球员A",
                    "Time": "1 - 0 : 49",
                    "Event": "2分球出手",
                    "Info": "不进",
                    "Object": "",
                    "Description": "投篮点:56.5,38.1",
                }
            ]
        )

        player_shots = _player_shots(
            {"球队名": "Team A", "球员名": "球员A"}, events
        )
        team_shots = _team_shots("Team A", events)

        self.assertEqual(len(player_shots), 1)
        self.assertEqual(player_shots[0]["x"], 56.5)
        self.assertEqual(player_shots[0]["y"], 38.1)
        self.assertFalse(player_shots[0]["made"])
        self.assertEqual(len(team_shots), 1)

    def test_explicit_shot_columns_remain_supported(self) -> None:
        events = pd.DataFrame(
            [
                {
                    "Team": "Team B",
                    "Player": "球员B",
                    "Time": "1 - 1 : 40",
                    "Event": "3分球出手",
                    "Info": "进球",
                    "Object": "",
                    "Description": "",
                    "ShotX": "0.48",
                    "ShotY": "0.62",
                }
            ]
        )

        shots = _team_shots("Team B", events)

        self.assertEqual(len(shots), 1)
        self.assertEqual(shots[0]["x"], 48.0)
        self.assertEqual(shots[0]["y"], 62.0)
        self.assertTrue(shots[0]["made"])


if __name__ == "__main__":
    unittest.main()
