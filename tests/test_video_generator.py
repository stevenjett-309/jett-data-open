from __future__ import annotations

import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

import pandas as pd

from src.video_generator import (
    ClipEvent,
    _build_clip_groups,
    _clip_events,
    _event_category,
    _positive_players,
    _positive_player_pairs,
    _source_video_for_row,
)


def _row(index: int, event: str, time: str = "1 - 9 : 59", info: str = "") -> pd.Series:
    return pd.Series(
        {
            "source_row_index": index,
            "Team": "A",
            "Player": f"P{index}",
            "Time": time,
            "Event": event,
            "Info": info,
            "Object": "",
            "Description": "",
        }
    )


class VideoGeneratorTest(unittest.TestCase):
    def test_event_category_matches_requested_clip_types(self) -> None:
        for event in ["2分球出手", "3分球出手", "罚球出手"]:
            self.assertEqual(_event_category(_row(1, event, info="进球")), "highlight")
            self.assertEqual(_event_category(_row(1, event, info="命中")), "highlight")
            self.assertEqual(_event_category(_row(1, event, info="不进")), "")
            self.assertEqual(_event_category(_row(1, event, info="未进")), "")
            self.assertEqual(_event_category(_row(1, event, info="不中")), "")
            self.assertEqual(_event_category(_row(1, event)), "")
        for event in ["助攻", "盖帽", "抢断"]:
            self.assertEqual(_event_category(_row(1, event)), "highlight")
        for event in ["失误", "犯规"]:
            self.assertEqual(_event_category(_row(1, event)), "turnover_foul")
        self.assertEqual(_event_category(_row(1, "篮板")), "")

    def test_events_within_six_seconds_merge_into_one_clip(self) -> None:
        source = Path("q1.mp4")
        events = [
            ClipEvent(_row(1, "2分球出手"), source, 10.0, "highlight"),
            ClipEvent(_row(2, "抢断"), source, 14.0, "highlight"),
            ClipEvent(_row(3, "助攻"), source, 19.0, "highlight"),
            ClipEvent(_row(4, "盖帽"), source, 25.0, "highlight"),
        ]

        groups = _build_clip_groups(
            events, continuous_window=6.0, pre_roll=5.0, post_roll=2.5
        )

        self.assertEqual(len(groups), 1)
        self.assertEqual([int(event.row["source_row_index"]) for event in groups[0].events], [1, 2, 3, 4])
        self.assertEqual(groups[0].computed_start, 5.0)
        self.assertEqual(groups[0].computed_end, 27.5)

    def test_solo_made_field_goal_gets_extra_pre_roll(self) -> None:
        source = Path("q1.mp4")
        made = _row(1, "2分球出手", info="进球")
        groups = _build_clip_groups(
            [ClipEvent(made, source, 20.0, "highlight")],
            continuous_window=5.0,
            pre_roll=3.0,
            post_roll=2.0,
            solo_score_pre_roll_extra=3.0,
        )

        self.assertEqual(groups[0].computed_start, 14.0)
        self.assertEqual(groups[0].computed_end, 22.0)

    def test_rebound_before_score_is_merged_as_context(self) -> None:
        with TemporaryDirectory() as tmp:
            match_dir = Path(tmp)
            (match_dir / "1.mp4").touch()
            rebound = _row(1, "篮板", time="1 - 0 : 10")
            rebound["Player"] = "篮板手"
            score = _row(2, "2分球出手", time="1 - 0 : 13", info="进球")
            score["Player"] = "得分手"
            events = pd.DataFrame([rebound, score])
            config = {
                "game": {
                    "clock_mode": "countup",
                    "period_to_video": {"1": "1.mp4"},
                },
                "video": {"continuous_window_seconds": 5},
            }

            clips = _clip_events(match_dir, events, config)
            groups = _build_clip_groups(
                clips,
                continuous_window=5.0,
                pre_roll=3.0,
                post_roll=2.0,
                solo_score_pre_roll_extra=3.0,
            )

        self.assertEqual(len(groups), 1)
        self.assertEqual([int(event.row["source_row_index"]) for event in groups[0].events], [1, 2])
        self.assertEqual(groups[0].computed_start, 4.0)
        self.assertEqual(groups[0].computed_end, 15.0)
        self.assertIn(("A", "篮板手"), _positive_player_pairs(groups[0].events[0].row))

    def test_same_team_steal_or_block_before_score_forces_full_possession(self) -> None:
        for event_name in ["抢断", "盖帽"]:
            with self.subTest(event=event_name), TemporaryDirectory() as tmp:
                match_dir = Path(tmp)
                (match_dir / "1.mp4").touch()
                defense = _row(1, event_name, time="1 - 0 : 10")
                defense["Player"] = "防守球员"
                score = _row(2, "2分球出手", time="1 - 0 : 20", info="进球")
                score["Player"] = "得分球员"
                events = pd.DataFrame([defense, score])
                config = {
                    "game": {
                        "clock_mode": "countup",
                        "period_to_video": {"1": "1.mp4"},
                    },
                }

                clips = _clip_events(match_dir, events, config)
                groups = _build_clip_groups(
                    clips,
                    continuous_window=6.0,
                    pre_roll=5.0,
                    post_roll=2.5,
                )

                self.assertEqual(len(groups), 1)
                self.assertEqual(
                    [int(event.row["source_row_index"]) for event in groups[0].events],
                    [1, 2],
                )
                self.assertEqual(groups[0].computed_start, 2.0)
                self.assertEqual(groups[0].computed_end, 22.5)

    def test_opponent_score_is_not_forced_into_defensive_possession(self) -> None:
        with TemporaryDirectory() as tmp:
            match_dir = Path(tmp)
            (match_dir / "1.mp4").touch()
            steal = _row(1, "抢断", time="1 - 0 : 10")
            score = _row(2, "2分球出手", time="1 - 0 : 20", info="进球")
            score["Team"] = "B"
            events = pd.DataFrame([steal, score])
            config = {
                "game": {
                    "clock_mode": "countup",
                    "period_to_video": {"1": "1.mp4"},
                },
            }

            clips = _clip_events(match_dir, events, config)
            groups = _build_clip_groups(
                clips,
                continuous_window=6.0,
                pre_roll=5.0,
                post_roll=2.5,
            )

        self.assertEqual(len(groups), 2)

    def test_player_highlight_ownership_uses_positive_events(self) -> None:
        assist = _row(1, "助攻", info="3分")
        assist["Player"] = "传球人"
        assist["Object"] = "得分人"
        self.assertEqual(_positive_players(assist), {"传球人", "得分人"})

        steal = _row(2, "抢断")
        steal["Player"] = "防守人"
        steal["Object"] = "被抢断人"
        self.assertEqual(_positive_players(steal), {"防守人"})

        same_name = _row(3, "3分球出手", info="进球")
        same_name["Team"] = "B队"
        same_name["Player"] = "同名"
        self.assertEqual(_positive_player_pairs(same_name), {("B队", "同名")})

        missed = _row(4, "3分球出手", info="不进")
        missed["Team"] = "B队"
        missed["Player"] = "同名"
        self.assertEqual(_positive_player_pairs(missed), set())

    def test_configured_mp4_can_resolve_existing_mov(self) -> None:
        with TemporaryDirectory() as tmp:
            match_dir = Path(tmp)
            videos = match_dir / "videos"
            videos.mkdir()
            source = videos / "1.mov"
            source.touch()
            row = _row(1, "2分球出手", time="1 - 0 : 15")
            config = {"game": {"period_to_video": {"1": "1.mp4"}}}
            self.assertEqual(_source_video_for_row(match_dir, row, config), source)

    def test_period_video_auto_detects_extension_without_mapping(self) -> None:
        with TemporaryDirectory() as tmp:
            match_dir = Path(tmp)
            videos = match_dir / "videos"
            videos.mkdir()
            (videos / "1.mp4").touch()
            source = videos / "2.mov"
            source.touch()
            row = _row(1, "2分球出手", time="2 - 0 : 15")
            self.assertEqual(_source_video_for_row(match_dir, row, {}), source)

    def test_root_period_video_auto_detects_without_mapping(self) -> None:
        with TemporaryDirectory() as tmp:
            match_dir = Path(tmp)
            (match_dir / "1.mov").touch()
            source = match_dir / "2.mov"
            source.touch()
            row = _row(1, "2分球出手", time="2 - 0 : 15")
            self.assertEqual(_source_video_for_row(match_dir, row, {}), source)

    def test_separate_period_videos_use_period_local_elapsed_time(self) -> None:
        with TemporaryDirectory() as tmp:
            match_dir = Path(tmp)
            (match_dir / "1.mp4").touch()
            (match_dir / "2.mp4").touch()
            events = pd.DataFrame(
                [
                    _row(1, "2分球出手", time="1 - 10 : 4", info="进球"),
                    _row(2, "2分球出手", time="1 - 0 : 58", info="进球"),
                    _row(3, "助攻", time="2 - 7 : 58"),
                ]
            )
            config = {
                "game": {
                    "clock_mode": "countdown",
                    "period_duration_seconds": {"1": 600, "2": 600},
                    "period_to_video": {"1": "1.mp4", "2": "2.mp4"},
                }
            }

            clips = _clip_events(match_dir, events, config)

            self.assertEqual([clip.computed_second for clip in clips], [604, 58, 478])

    def test_default_clock_mode_is_countup_for_video_clips(self) -> None:
        with TemporaryDirectory() as tmp:
            match_dir = Path(tmp)
            (match_dir / "1.mp4").touch()
            events = pd.DataFrame([_row(1, "2分球出手", time="1 - 10 : 04", info="进球")])
            config = {"game": {"period_duration_seconds": {"1": 600}}}

            clips = _clip_events(match_dir, events, config)

            self.assertEqual(clips[0].computed_second, 604)

    def test_shared_full_game_video_uses_absolute_elapsed_time(self) -> None:
        with TemporaryDirectory() as tmp:
            match_dir = Path(tmp)
            (match_dir / "full.mp4").touch()
            events = pd.DataFrame([_row(1, "助攻", time="2 - 7 : 58")])
            config = {
                "game": {
                    "clock_mode": "countup",
                    "period_duration_seconds": {"1": 600, "2": 600},
                    "period_to_video": {"1": "full.mp4", "2": "full.mp4"},
                }
            }

            clips = _clip_events(match_dir, events, config)

            self.assertEqual(clips[0].computed_second, 1078)

    def test_shared_video_uses_recorded_period_start_offset(self) -> None:
        with TemporaryDirectory() as tmp:
            match_dir = Path(tmp)
            (match_dir / "full.mp4").touch()
            events = pd.DataFrame([_row(1, "助攻", time="2 - 0 : 03")])
            config = {
                "game": {
                    "clock_mode": "countup",
                    "period_duration_seconds": {"1": 600, "2": 600},
                    "period_to_video": {"1": "full.mp4", "2": "full.mp4"},
                    "period_video_start_seconds": {"1": 2, "2": 17},
                }
            }

            clips = _clip_events(match_dir, events, config)

            self.assertEqual(clips[0].computed_second, 20)

    def test_explicit_video_time_is_used_for_clip_location(self) -> None:
        with TemporaryDirectory() as tmp:
            match_dir = Path(tmp)
            (match_dir / "1.mp4").touch()
            events = pd.DataFrame(
                [
                    {
                        "source_row_index": 1,
                        "Team": "A",
                        "Player": "P1",
                        "period": "1",
                        "game_clock": "1:30",
                        "video_time": "12:34",
                        "Event": "2分球出手",
                        "Info": "进球",
                        "Object": "",
                        "Description": "",
                    }
                ]
            )
            config = {
                "game": {
                    "clock_mode": "countup",
                    "stats_time_basis": "game_clock",
                    "video_time_mode": "separate",
                    "period_to_video": {"1": "1.mp4"},
                }
            }

            clips = _clip_events(match_dir, events, config)

            self.assertEqual(clips[0].computed_second, 754)


if __name__ == "__main__":
    unittest.main()
