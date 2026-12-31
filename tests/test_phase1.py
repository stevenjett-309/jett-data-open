from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from src.load_events import load_events
from src.stats_engine import compute_stats
from src.time_mapping import (
    configured_period_lengths,
    period_video_end_seconds,
    validate_time_config,
)
from src.utils import read_json


ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "matches" / "demo_phase1"


class Phase1StatsTest(unittest.TestCase):
    def test_description_column_is_optional(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.csv"
            path.write_text(
                "Team,Player,Time,Event,Info,Object\n"
                "Team A,球员A,1 - 0 : 10,2分球出手,进球,\n",
                encoding="utf-8",
            )

            events = load_events(path)

            self.assertIn("Description", events.columns)
            self.assertEqual(events.loc[0, "Description"], "")

    def test_demo_match_core_stats_are_exact(self) -> None:
        events = load_events(DEMO / "events.csv")
        config = read_json(DEMO / "match_config.json")
        result = compute_stats(events, config)

        players = result.player_stats.set_index("球员名")
        teams = result.team_stats.set_index("球队名")

        self.assertEqual(players.loc["KK", "得分"], 4)
        self.assertEqual(players.loc["KK", "2分命中"], 2)
        self.assertEqual(players.loc["KK", "2分出手"], 2)
        self.assertEqual(players.loc["KK", "3分出手"], 1)
        self.assertEqual(players.loc["KK", "被盖帽"], 1)
        self.assertEqual(players.loc["KK", "失误"], 0)

        self.assertEqual(players.loc["陈伟", "助攻"], 1)
        self.assertEqual(players.loc["陈伟", "抢断"], 1)
        self.assertEqual(players.loc["陈伟", "犯规"], 1)

        self.assertEqual(players.loc["李雷", "被抢断"], 1)
        self.assertEqual(players.loc["李雷", "失误"], 2)

        self.assertEqual(players.loc["王强", "得分"], 6)
        self.assertEqual(players.loc["王强", "3分命中"], 2)
        self.assertEqual(players.loc["王强", "3分出手"], 2)
        self.assertEqual(players.loc["王强", "盖帽"], 1)

        self.assertEqual(players.loc["赵敏", "助攻"], 1)
        self.assertEqual(teams.loc["森林狼", "得分"], 4)
        self.assertEqual(teams.loc["掘金", "得分"], 7)

    def test_block_can_optionally_count_as_turnover(self) -> None:
        events = load_events(DEMO / "events.csv")
        config = read_json(DEMO / "match_config.json")
        config["rules"]["block_causes_turnover"] = True
        result = compute_stats(events, config)
        players = result.player_stats.set_index("球员名")
        self.assertEqual(players.loc["KK", "被盖帽"], 1)
        self.assertEqual(players.loc["KK", "失误"], 1)

    def test_steal_turnover_switch(self) -> None:
        events = load_events(DEMO / "events.csv")
        config = read_json(DEMO / "match_config.json")
        config["rules"]["steal_causes_turnover"] = False
        result = compute_stats(events, config)
        players = result.player_stats.set_index("球员名")
        self.assertEqual(players.loc["李雷", "被抢断"], 1)
        self.assertEqual(players.loc["李雷", "失误"], 1)

    def test_assist_without_separate_shot_keeps_shooting_stats_consistent(self) -> None:
        events = pd.DataFrame(
            [
                {
                    "source_row_index": 1,
                    "Team": "森林狼",
                    "Player": "陈伟",
                    "Time": "1 - 1 : 00",
                    "Event": "助攻",
                    "Info": "3分",
                    "Object": "KK",
                    "Description": "",
                }
            ]
        )
        config = {"rules": {"assist_counts_field_goal": True}}
        result = compute_stats(events, config)
        players = result.player_stats.set_index("球员名")
        self.assertEqual(players.loc["陈伟", "助攻"], 1)
        self.assertEqual(players.loc["KK", "得分"], 3)
        self.assertEqual(players.loc["KK", "3分命中"], 1)
        self.assertEqual(players.loc["KK", "3分出手"], 1)

    def test_related_player_team_inference_follows_event_relationship(self) -> None:
        events = pd.DataFrame(
            [
                {
                    "source_row_index": 1,
                    "Team": "森林狼",
                    "Player": "陈伟",
                    "Time": "1 - 1 : 00",
                    "Event": "抢断",
                    "Info": "",
                    "Object": "未登记球员",
                    "Description": "",
                },
                {
                    "source_row_index": 2,
                    "Team": "掘金",
                    "Player": "王强",
                    "Time": "1 - 0 : 50",
                    "Event": "篮板",
                    "Info": "",
                    "Object": "",
                    "Description": "",
                },
            ]
        )
        result = compute_stats(events, {"rules": {"steal_causes_turnover": True}})
        players = result.player_stats.set_index(["球队名", "球员名"])
        self.assertEqual(players.loc[("掘金", "未登记球员"), "被抢断"], 1)
        self.assertEqual(players.loc[("掘金", "未登记球员"), "失误"], 1)

    def test_rebounds_are_split_into_offensive_and_defensive(self) -> None:
        events = pd.DataFrame(
            [
                {
                    "source_row_index": 1,
                    "Team": "A队",
                    "Player": "球员A",
                    "Time": "1 - 1 : 00",
                    "Event": "篮板",
                    "Info": "前场",
                    "Object": "",
                    "Description": "",
                },
                {
                    "source_row_index": 2,
                    "Team": "A队",
                    "Player": "球员A",
                    "Time": "1 - 1 : 20",
                    "Event": "篮板",
                    "Info": "后场",
                    "Object": "",
                    "Description": "",
                },
            ]
        )
        result = compute_stats(events, {})
        player = result.player_stats.set_index("球员名").loc["球员A"]
        team = result.team_stats.set_index("球队名").loc["A队"]
        self.assertEqual(player["篮板"], 2)
        self.assertEqual(player["前板"], 1)
        self.assertEqual(player["后板"], 1)
        self.assertEqual(team["前板"], 1)
        self.assertEqual(team["后板"], 1)

    def test_playing_time_is_derived_from_substitution_events(self) -> None:
        events = pd.DataFrame(
            [
                {
                    "source_row_index": 1,
                    "Team": "森林狼",
                    "Player": "",
                    "period": "1",
                    "game_clock": "0:00",
                    "Event": "换人",
                    "Info": "",
                    "Object": "首发A",
                    "Description": "",
                },
                {
                    "source_row_index": 2,
                    "Team": "森林狼",
                    "Player": "",
                    "period": "1",
                    "game_clock": "0:00",
                    "Event": "换人",
                    "Info": "",
                    "Object": "首发B",
                    "Description": "",
                },
                {
                    "source_row_index": 3,
                    "Team": "森林狼",
                    "Player": "首发A",
                    "period": "1",
                    "game_clock": "5:00",
                    "Event": "换人",
                    "Info": "",
                    "Object": "替补C",
                    "Description": "",
                },
                {
                    "source_row_index": 4,
                    "Team": "森林狼",
                    "Player": "首发B",
                    "period": "1",
                    "game_clock": "10:00",
                    "Event": "篮板",
                    "Info": "",
                    "Object": "",
                    "Description": "",
                },
            ]
        )
        result = compute_stats(events, {})
        players = result.player_stats.set_index("球员名")
        self.assertEqual(players.loc["首发A", "上场时间"], "5:00")
        self.assertEqual(players.loc["首发B", "上场时间"], "10:00")
        self.assertEqual(players.loc["替补C", "上场时间"], "5:00")

    def test_legacy_time_does_not_drive_player_minutes(self) -> None:
        events = pd.DataFrame(
            [
                {
                    "source_row_index": 1,
                    "Team": "森林狼",
                    "Player": "",
                    "Time": "1 - 0 : 00",
                    "Event": "换人",
                    "Info": "",
                    "Object": "首发A",
                    "Description": "",
                },
                {
                    "source_row_index": 2,
                    "Team": "森林狼",
                    "Player": "首发A",
                    "Time": "1 - 5 : 00",
                    "Event": "换人",
                    "Info": "",
                    "Object": "替补C",
                    "Description": "",
                },
                {
                    "source_row_index": 3,
                    "Team": "森林狼",
                    "Player": "替补C",
                    "Time": "1 - 10 : 00",
                    "Event": "篮板",
                    "Info": "",
                    "Object": "",
                    "Description": "",
                },
            ]
        )
        result = compute_stats(events, {})
        players = result.player_stats.set_index("球员名")
        self.assertEqual(players.loc["首发A", "上场时间"], "")
        self.assertEqual(players.loc["替补C", "上场时间"], "")
        self.assertTrue(any("显式 period + game_clock" in w["message"] for w in result.warnings))

    def test_player_minutes_use_game_clock_not_video_time(self) -> None:
        events = pd.DataFrame(
            [
                {
                    "source_row_index": 1,
                    "Team": "森林狼",
                    "Player": "",
                    "period": "1",
                    "game_clock": "0:00",
                    "video_time": "0:30",
                    "Event": "换人",
                    "Info": "",
                    "Object": "首发A",
                    "Description": "",
                },
                {
                    "source_row_index": 2,
                    "Team": "森林狼",
                    "Player": "首发A",
                    "period": "1",
                    "game_clock": "5:00",
                    "video_time": "25:00",
                    "Event": "换人",
                    "Info": "",
                    "Object": "替补C",
                    "Description": "",
                },
                {
                    "source_row_index": 3,
                    "Team": "森林狼",
                    "Player": "替补C",
                    "period": "1",
                    "game_clock": "10:00",
                    "video_time": "48:00",
                    "Event": "篮板",
                    "Info": "",
                    "Object": "",
                    "Description": "",
                },
            ]
        )
        result = compute_stats(events, {"game": {"clock_mode": "countup"}})
        players = result.player_stats.set_index("球员名")
        self.assertEqual(players.loc["首发A", "上场时间"], "5:00")
        self.assertEqual(players.loc["替补C", "上场时间"], "5:00")

    def test_standardized_time_mapping_uses_legacy_time_for_minutes(self) -> None:
        rows = []
        for index, player in enumerate(["A1", "A2", "A3", "A4", "A5"], start=1):
            rows.append(
                {
                    "source_row_index": index,
                    "Team": "A队",
                    "Player": "",
                    "Time": "1 - 0 : 00",
                    "Event": "换人",
                    "Info": "",
                    "Object": player,
                    "Description": "",
                }
            )
        rows.extend(
            [
                {
                    "source_row_index": 6,
                    "Team": "A队",
                    "Player": "A1",
                    "Time": "1 - 10 : 00",
                    "Event": "换人",
                    "Info": "",
                    "Object": "A6",
                    "Description": "",
                },
                {
                    "source_row_index": 7,
                    "Team": "A队",
                    "Player": "",
                    "Time": "1 - 20 : 00",
                    "Event": "计时结束",
                    "Info": "",
                    "Object": "",
                    "Description": "",
                },
            ]
        )
        result = compute_stats(
            pd.DataFrame(rows),
            {"game": {"quarters": 1, "total_time": 10, "stats_time_basis": "standardized"}},
        )
        players = result.player_stats.set_index("球员名")
        self.assertEqual(players.loc["A1", "上场时间"], "5:00")
        self.assertEqual(players.loc["A6", "上场时间"], "5:00")
        self.assertEqual(players.loc["A2", "上场时间"], "10:00")

    def test_standardized_mapping_does_not_treat_last_stat_as_period_end(self) -> None:
        events = pd.DataFrame(
            [
                {
                    "Team": "A队",
                    "Player": "A1",
                    "Time": "1 - 8 : 00",
                    "Event": "篮板",
                    "Info": "",
                    "Object": "",
                    "Description": "",
                }
            ]
        )
        self.assertEqual(period_video_end_seconds(events), {})

        events.loc[1] = {
            "Team": "",
            "Player": "",
            "Time": "1 - 10 : 00",
            "Event": "计时结束",
            "Info": "600",
            "Object": "1",
            "Description": "",
        }
        self.assertEqual(period_video_end_seconds(events), {1: 600.0})

    def test_total_time_and_quarters_define_rule_period_length(self) -> None:
        config = {
            "game": {
                "quarters": 4,
                "total_time": 48,
                "period_duration_seconds": {"1": 720, "2": 720, "3": 720, "4": 720},
            }
        }

        self.assertEqual(validate_time_config(config), [])
        self.assertEqual(configured_period_lengths(config), {1: 720, 2: 720, 3: 720, 4: 720})

    def test_conflicting_total_time_and_period_durations_are_rejected(self) -> None:
        config = {
            "game": {
                "quarters": 4,
                "total_time": 48,
                "period_duration_seconds": {"1": 600, "2": 600, "3": 600, "4": 600},
            }
        }

        self.assertEqual(validate_time_config(config), ["赛制配置冲突：总时长与各节时长不一致"])
        with self.assertRaisesRegex(ValueError, "赛制配置冲突"):
            compute_stats(pd.DataFrame([]), config)


if __name__ == "__main__":
    unittest.main()
