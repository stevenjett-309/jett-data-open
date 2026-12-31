from __future__ import annotations

import unittest

import pandas as pd

from src.image_generator import _score_timeline
from src.stats_engine import compute_stats


def _events(rows: list[dict[str, str]]) -> pd.DataFrame:
    normalized = []
    for index, row in enumerate(rows, start=1):
        normalized.append(
            {
                "source_row_index": index,
                "Team": row["Team"],
                "Player": row.get("Player", "P"),
                "period": row["period"],
                "game_clock": row["game_clock"],
                "Event": row.get("Event", "2分球出手"),
                "Info": row.get("Info", "进球"),
                "Object": row.get("Object", ""),
                "Description": "",
            }
        )
    return pd.DataFrame(normalized)


class ScoreTimelineTest(unittest.TestCase):
    def test_normal_four_period_timeline_uses_rule_time(self) -> None:
        config = {"game": {"quarters": 4, "total_time": 40, "clock_mode": "countup"}}
        result = compute_stats(
            _events(
                [
                    {"Team": "A05", "Player": "A1", "period": "1", "game_clock": "0:10"},
                    {"Team": "惊喜之王", "Player": "B1", "period": "1", "game_clock": "0:20", "Event": "3分球出手"},
                    {"Team": "A05", "Player": "A2", "period": "2", "game_clock": "1:00"},
                    {"Team": "A05", "Player": "A3", "period": "3", "game_clock": "2:00", "Event": "3分球出手"},
                    {"Team": "惊喜之王", "Player": "B2", "period": "4", "game_clock": "8:00"},
                ]
            ),
            config,
        )
        timeline = _score_timeline(result, config)

        self.assertEqual(len(timeline["periods"]), 4)
        self.assertEqual(timeline["total_seconds"], 2400)
        self.assertEqual(timeline["final_scores"], {"A05": 7, "惊喜之王": 5})
        self.assertEqual(timeline["max_margin"]["margin"], 4)
        self.assertEqual(timeline["lead_change_count"], 2)
        self.assertEqual(timeline["points"][3]["absolute_seconds"], 660)

    def test_overtime_period_is_supported(self) -> None:
        config = {
            "game": {
                "clock_mode": "countup",
                "period_duration_seconds": {"1": 600, "2": 600, "3": 600, "4": 600, "5": 300},
            }
        }
        result = compute_stats(
            _events(
                [
                    {"Team": "A05", "Player": "A1", "period": "1", "game_clock": "1:00"},
                    {"Team": "惊喜之王", "Player": "B1", "period": "4", "game_clock": "9:30"},
                    {"Team": "惊喜之王", "Player": "B2", "period": "5", "game_clock": "1:00", "Event": "3分球出手"},
                    {"Team": "A05", "Player": "A2", "period": "5", "game_clock": "2:00", "Event": "3分球出手"},
                    {"Team": "A05", "Player": "A3", "period": "5", "game_clock": "3:00"},
                ]
            ),
            config,
        )
        timeline = _score_timeline(result, config)

        self.assertEqual(timeline["periods"][-1]["label"], "OT")
        self.assertEqual(timeline["total_seconds"], 2700)
        self.assertEqual(timeline["final_scores"], {"A05": 7, "惊喜之王": 5})
        self.assertEqual(timeline["lead_change_count"], 2)

    def test_five_period_custom_game_is_supported(self) -> None:
        config = {
            "game": {
                "clock_mode": "countup",
                "period_duration_seconds": {"1": 480, "2": 480, "3": 480, "4": 480, "5": 480},
            }
        }
        result = compute_stats(
            _events(
                [
                    {"Team": "蓝队", "Player": "A1", "period": "1", "game_clock": "1:00"},
                    {"Team": "白队", "Player": "B1", "period": "2", "game_clock": "2:00"},
                    {"Team": "蓝队", "Player": "A2", "period": "5", "game_clock": "7:30", "Event": "3分球出手"},
                ]
            ),
            config,
        )
        timeline = _score_timeline(result, config)

        self.assertEqual(len(timeline["periods"]), 5)
        self.assertEqual(timeline["periods"][-1]["label"], "OT")
        self.assertEqual(timeline["total_seconds"], 2400)
        self.assertEqual(timeline["points"][-1]["label"], "OT 07:30")


if __name__ == "__main__":
    unittest.main()
