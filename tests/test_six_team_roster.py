import unittest

import pandas as pd

from desktop_app import _project_team_names
from src.project_roster import normalize_project_roster
from src.stats_engine import compute_stats


class SixTeamRosterTest(unittest.TestCase):
    def test_duplicate_player_is_retained_in_each_team_and_scored_separately(self):
        names = {key: f"自定义{key}队" for key in "ABCDEF"}
        roster = {key: [{"name": "1#共同球员"}] for key in names}
        project = {"team_names": names, "roster_snapshot": roster}
        players = normalize_project_roster(project, {"match_mode": "run"})
        self.assertEqual(len(players), 6)
        rows = [
            {"Team": names[key], "Player": "1#共同球员", "Time": f"1 - 0 : {i+1}",
             "Event": "2分球出手", "Info": "进球", "Object": "", "Description": "投篮点:20,30",
             "source_row_index": i+1}
            for i, key in enumerate(names)
        ]
        result = compute_stats(pd.DataFrame(rows), {"match_mode": "run", "game": {"total_time": 40}}, roster_players=players)
        self.assertEqual(len(result.player_stats), 6)
        self.assertEqual(set(result.team_stats["球队名"]), set(names.values()))
        self.assertTrue(all(result.player_stats["得分"] == 2))

    def test_metadata_names_include_e_f_in_save_and_roster_restore(self):
        metadata = {f"team{key}Name": f"测试{key}队" for key in "ABCDEF"}
        roster = {key: [{"name": "1#球员"}] for key in "ABCDEF"}
        names = _project_team_names(metadata, {}, roster)
        self.assertEqual(names["E"], "测试E队")
        self.assertEqual(names["F"], "测试F队")
        restored = normalize_project_roster({"match_metadata": metadata, "roster_snapshot": roster}, {})
        self.assertEqual({p["team"] for p in restored}, set(names.values()))
