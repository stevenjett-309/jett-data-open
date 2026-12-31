from __future__ import annotations
import unittest
import tempfile
from pathlib import Path
from desktop_app import AppState
from src.match_preview import build_preview
from src.preferences import validate_settings

class MatchPreviewTest(unittest.TestCase):
    def test_shots_ordinals_misses_assists_and_timeline_agree_with_stats(self):
        rows=[['A','p','1 - 0 : 10','2分球出手','进球','','投篮点:20,30'],
              ['A','p','1 - 0 : 20','3分球出手','不进','','投篮点:30,40'],
              ['A','helper','1 - 0 : 30','助攻','3分','p','投篮点:40,50'],
              ['B','q','1 - 0 : 25','罚球出手','进球','','']]
        preview=build_preview(rows,{'match_mode':'run'}, {})
        self.assertEqual(preview['totals'],{'A':5,'B':1})
        p=[shot for shot in preview['shots'] if shot['player']=='p']
        self.assertEqual([shot['ordinal'] for shot in p],[1,2,3])
        self.assertEqual([shot['made'] for shot in p],[True,False,True])
        self.assertEqual(p[-1]['assister'],'helper')
        self.assertEqual(preview['timeline'][-1]['scores'], preview['totals'])
        idx=preview['players']['columns'].index('投篮出手')
        names=preview['players']['columns'].index('球员名')
        self.assertEqual(next(row[idx] for row in preview['players']['rows'] if row[names]=='p'),3)

    def test_cross_team_assist_timeline_matches_stat_engine(self):
        rows=[['A','scorer','1 - 0 : 05','篮板','后场','',''],['B','helper','1 - 0 : 10','助攻','2分','scorer','']]
        p=build_preview(rows,{'match_mode':'run'}, {})
        self.assertEqual(p['totals'],{'A':0,'B':2});self.assertEqual(p['shots'][0]['team'],'B')
    def test_disabled_assist_attempt_keeps_score_in_timeline(self):
        rows=[['A','helper','1 - 0 : 10','助攻','2分','scorer','']]
        p=build_preview(rows,{'match_mode':'run','rules':{'assist_counts_field_goal':False}}, {})
        self.assertEqual(p['totals']['A'],2);self.assertEqual(p['shots'],[])
    def test_incomplete_game_never_fabricates_advanced_metrics(self):
        rows=[['A','p','1 - 0 : 10','2分球出手','进球','','']]
        preview=build_preview(rows,{'match_mode':'game','game':{'quarters':1,'total_time':10}}, {})
        self.assertEqual(preview['totals'], {'A':2})
        # No explicit clock/end marker means minutes are unavailable or incomplete.
        self.assertTrue(preview['advanced_error'])
        col=preview['players']['columns'].index('正负值')
        self.assertIsNone(preview['players']['rows'][0][col])

    def test_preview_does_not_change_match_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            state=AppState();state.data_root=Path(tmp)/"matches";state.support_root=Path(tmp)/"support";state.registry_path=state.support_root/"projects.json"
            project=Path(state.create_project("ReadOnly")["path"])
            state.sync({"events_csv":"Team,Player,Time,Event,Info,Object,Description\nA,p,1 - 0 : 10,2分球出手,进球,,投篮点:20;30\n", "match_config":{"match_mode":"run"}})
            before={str(p.relative_to(project)):p.read_bytes() for p in project.rglob("*") if p.is_file()}
            preview=state.preview()
            after={str(p.relative_to(project)):p.read_bytes() for p in project.rglob("*") if p.is_file()}
            self.assertEqual(before,after)
            self.assertEqual(preview["totals"],{"A":2})

    def test_player_preferences_defaults_and_validation(self):
        old=validate_settings({'language':'zh'})
        self.assertEqual(old['player']['rotation'],0)
        changed=validate_settings({'player':{'rotation':90,'aspect':'9:16','width':70,'max_height':600}})
        self.assertEqual(changed['player']['width'],70)
        for p in [{'rotation':42},{'aspect':'0:0'},{'width':0},{'max_height':float('nan')},{'custom_height':0}]:
            with self.subTest(p=p),self.assertRaises(ValueError):validate_settings({'player':p})

if __name__=='__main__':unittest.main()
