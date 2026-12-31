import json
import tempfile
import unittest
from pathlib import Path
from desktop_app import AppState

class HomeSummaryTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.state=AppState()
        self.state.data_root=self.root/'data';self.state.data_root.mkdir()
        self.state.support_root=self.root/'support';self.state.support_root.mkdir()
        self.state.registry_path=self.state.support_root/'projects.json'
        self.project=self.root/'match';self.project.mkdir()
    def write(self,name,value):
        p=self.project/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value,ensure_ascii=False))
    def snapshot(self):
        return {str(p.relative_to(self.project)):p.read_bytes() for p in self.project.rglob('*') if p.is_file()}
    def test_draft_counts_and_status_override_previous_completion_without_writes(self):
        self.write('project.json',{'name':'match','completed_at':'2026-10-01','match_metadata':{'systemType':'friendly'}})
        (self.project/'events.csv').write_text('Team,Player,Time,Event,Info,Object,Description\nA,A1,1 - 0:01,2分球出手,进球,,,\n')
        self.write('.jett/draft.json',{'events_csv':'Team,Player,Time,Event,Info,Object,Description\nA,A1,1 - 0:01,2分球出手,进球,,\nA,A1,1 - 0:02,篮板,后场,,\n','metadata':{'systemType':'pickup','matchDate':'2026-10-15'},'record_state':{'current_quarter':6}})
        before=self.snapshot();summary=self.state.project_summary(self.project)
        self.assertEqual(summary['event_count'],2);self.assertEqual(summary['recording_status'],'in_progress');self.assertEqual(summary['system_type'],'pickup');self.assertEqual(summary['match_date'],'2026-10-15');self.assertEqual(summary['current_quarter'],6)
        self.assertIsNone(self.state.current_project);self.assertEqual(before,self.snapshot());self.assertFalse(self.state.registry_path.exists())
    def test_saved_csv_is_not_assumed_to_be_completed(self):
        self.write('project.json',{'name':'match'})
        (self.project/'events.csv').write_bytes('Team,Player,Time,Event,Info,Object,Description\nA,球员,1 - 0:01,篮板,后场,,\n'.encode('gb18030'))
        self.write('match_config.json',{'game':{'recording_scope':'personal','date':'2026-10-15'}})
        summary=self.state.project_summary(self.project)
        self.assertEqual(summary['event_count'],1);self.assertEqual(summary['recording_status'],'saved');self.assertEqual(summary['system_type'],'personal')
    def test_explicit_completion_and_empty_match(self):
        self.write('project.json',{'completed_at':'2026-10-15'});self.assertEqual(self.state.project_summary(self.project)['recording_status'],'completed')
        self.write('project.json',{});summary=self.state.project_summary(self.project);self.assertEqual(summary['recording_status'],'ready');self.assertIsNone(summary['event_count'])
    def test_invalid_optional_documents_do_not_break_homepage(self):
        self.write('.jett/draft.json',[]);self.write('match_config.json',[]);self.write('project.json',{'match_metadata':[],'record_state':[]})
        summary=self.state.project_summary(self.project);self.assertEqual(summary['system_type'],'');self.assertIsNone(summary['event_count'])

    def test_scoreboard_uses_counting_rules_and_never_writes(self):
        self.write('project.json', {'name':'match'})
        (self.project/'events.csv').write_text('Team,Player,Time,Event,Info,Object,Description\nA,A1,1 - 0:01,2分球出手,进球,,\nB,B1,1 - 0:02,助攻,3分,B2,\nB,B2,1 - 0:03,3分球出手,不进,,\n')
        before=self.snapshot()
        summary=self.state.project_summary(self.project)
        self.assertEqual({row['team']:row['points'] for row in summary['scoreboard']}, {'A':2,'B':3})
        self.assertEqual(before,self.snapshot())
        self.assertIsNone(self.state.current_project)
        (self.project/'events.csv').write_text('Team,Player,Time,Event,Info,Object,Description\nA,A1,1 - 0:01,3分球出手,进球,,\n')
        self.assertEqual(self.state.project_summary(self.project)['scoreboard'], [{'team':'A','points':3}])

    def test_library_map_only_uses_located_makes_and_refreshes_with_score(self):
        self.write('project.json', {'name': 'match'})
        csv = self.project / 'events.csv'
        header = 'Team,Player,Time,Event,Info,Object,Description\n'
        csv.write_text(header +
                       'A,A1,1 - 0:01,2分球出手,进球,,投篮点：50，21\n'
                       'B,B1,1 - 0:03,3分球出手,不进,,投篮点：12，55\n'
                       'B,B1,1 - 0:04,助攻,3分,B2,投篮点：88，54\n'
                       'B,B1,1 - 0:05,2分球出手,进球,,\n')
        before = self.snapshot()
        for _ in range(2):
            summary = self.state.project_summary(self.project)
            teams = [item['team'] for item in summary['scoreboard']]
            self.assertCountEqual([(teams[i], x, y) for i, x, y in summary['court_marks']],
                                  [('A', 50, 21), ('B', 88, 54)])
        self.assertEqual(before, self.snapshot())
        self.assertIsNone(self.state.current_project)
        csv.write_text(header + 'A,A1,1 - 0:01,2分球出手,进球,,\n')
        self.assertEqual(self.state.project_summary(self.project)['court_marks'], [])

    def test_rotation_marks_follow_scoreboard_order_and_keep_coincident_points(self):
        self.write('match_config.json', {'match_mode': 'run'})
        teams = ['C', 'B', 'A', 'D', 'F', 'E']
        rows = [
            f'{team},{team}1,1 - 0:0{i},2分球出手,进球,,投篮点：{i + 10}，22'
            for i, team in enumerate(teams)
        ]
        rows.append('C,C1,1 - 0:07,2分球出手,进球,,投篮点：10，22')
        (self.project / 'events.csv').write_text(
            'Team,Player,Time,Event,Info,Object,Description\n' + '\n'.join(rows))
        before = self.snapshot()
        summary = self.state.project_summary(self.project)
        self.assertEqual(summary['system_type'], 'pickup')
        board = summary['scoreboard']
        self.assertEqual(len(board), 6)
        self.assertCountEqual(
            [(board[i]['team'], x, y) for i, x, y in summary['court_marks']],
            [(team, i + 10, 22) for i, team in enumerate(teams)] + [('C', 10, 22)],
        )
        self.assertEqual(before, self.snapshot())

    def test_legacy_shot_columns_keep_precision_and_skip_bad_coordinates_without_affecting_score(self):
        (self.project / 'events.csv').write_text(
            'Team,Player,Time,Event,Info,Object,Description,ShotX,ShotY\n'
            'A,A1,1 - 0:01,2分球出手,进球,,,0.48,0.62\n'
            'A,A1,1 - 0:02,2分球出手,命中,,,0.125%,87.625%\n'
            'A,A1,1 - 0:03,2分球出手,进球,,投篮点：0.012，99.985,,\n'
            'A,A1,1 - 0:04,2分球出手,进球,,,101,20\n'
            'A,A1,1 - 0:05,2分球出手,进球,,,NaN,30\n'
            'A,A1,1 - 0:06,2分球出手,进球,,,-1,10\n'
            'A,A1,1 - 0:07,2分球出手,不进,,,40,50\n')
        before = self.snapshot()
        summary = self.state.project_summary(self.project)
        self.assertEqual(summary['scoreboard'], [{'team': 'A', 'points': 12}])
        self.assertEqual(summary['court_marks'], [[0, 48, 62], [0, 0.125, 87.625], [0, 0.012, 99.985]])
        self.assertEqual(before, self.snapshot())

    def test_project_marks_do_not_leak_across_games_or_reuse_stale_draft_coordinates(self):
        header = 'Team,Player,Time,Event,Info,Object,Description\n'
        row = 'A,A1,1 - 0:01,2分球出手,进球,,投篮点：{}，25\n'
        other = self.root / 'other'
        other.mkdir()
        (other / 'events.csv').write_text(header + row.format(20))
        (self.project / 'events.csv').write_text(header + row.format(10))
        self.assertEqual(self.state.project_summary(self.project)['court_marks'], [[0, 10, 25]])
        for x in (30, 40, None):
            draft = header + (row.format(x) if x is not None else '')
            self.write('.jett/draft.json', {'events_csv': draft})
            before = self.snapshot()
            self.assertEqual(self.state.project_summary(other)['court_marks'], [[0, 20, 25]])
            self.assertEqual(self.state.project_summary(self.project)['court_marks'],
                             [[0, x, 25]] if x is not None else [])
            self.assertEqual(before, self.snapshot())
        self.assertIsNone(self.state.current_project)
        self.assertFalse(self.state.registry_path.exists())
