import copy,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import desktop_app
from test_automatic_minutes import automatic_fixture
from src.game_clock import verified_intervals,video_coordinate
from src.time_mapping import configured_period_lengths
from src.stats_engine import compute_stats
from src.match_presets import conditions

class UnknownDurationTests(unittest.TestCase):
 def test_footage_duration_not_old_or_default_rule_duration(self):
  for layout in ['whole','quarters','parts']:
   frame,cfg=automatic_fixture(layout,2);before=frame.values.tolist();clips=[video_coordinate(r,cfg) for _,r in frame.iterrows()]
   cfg['game']['duration_source']='video'
   self.assertEqual(configured_period_lengths(cfg),{1:1200,2:1200})
   result=verified_intervals(frame,cfg);self.assertTrue(result['ready'],result['issues'])
   self.assertEqual(result['minutes']['A','A1'],1200)
   self.assertEqual(sum(v for (t,n),v in result['minutes'].items() if t=='A'),12000)
   self.assertEqual(clips,[video_coordinate(r,cfg) for _,r in frame.iterrows()]);self.assertEqual(before,frame.values.tolist())
 def test_missing_duration_automatically_uses_footage(self):
  frame,cfg=automatic_fixture();cfg['game'].pop('total_time')
  self.assertEqual(configured_period_lengths(cfg),{1:1200})
  self.assertEqual(verified_intervals(frame,cfg)['minutes']['A','A1'],600)
 def test_known_duration_unchanged(self):
  frame,cfg=automatic_fixture();cfg['game']['duration_source']='configured'
  self.assertEqual(verified_intervals(frame,cfg)['minutes']['A','A1'],300)
 def test_unknown_run_keeps_video_total_instead_of_40_minutes(self):
  frame,cfg=automatic_fixture();cfg={'match_mode':'run','game':{'duration_source':'video','total_time':None,'recorded_period_seconds':{'1':1200}}}
  frame.insert(0,'source_row_index',range(1,len(frame)+1));stats=compute_stats(frame,cfg).player_stats
  self.assertTrue((stats['上场秒']==1200).all())
 def test_legacy_regular_or_scalar_lengths_are_still_known(self):
  for game in [{'quarters':4,'regular_period_duration_seconds':720},{'quarters':4,'period_duration_seconds':720}]:
   self.assertEqual(configured_period_lengths({'game':game}),{1:720,2:720,3:720,4:720})
 def test_unknown_duration_template_survives_round_trip(self):
  c=conditions({'systemType':'friendly','durationSource':'video','periodDurationMinutes':None,'matchDurationMinutes':None})
  self.assertEqual(c,conditions(c));self.assertIsNone(c['matchDurationMinutes']);self.assertEqual(c['durationSource'],'video')

class MatchFilesTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
  self.env=patch.dict(os.environ,{'JETT_DATA_ROOT':str(self.root/'data'),'JETT_SUPPORT_ROOT':str(self.root/'support')});self.env.start();self.addCleanup(self.env.stop)
  self.state=desktop_app.AppState();self.project=Path(self.state.create_project('文件核对')['path'])
  self.config={'game':{'match_name':'文件核对','quarters':4,'total_time':40,'custom_condition':{'venue_rules':['test']},'record_shot_points':False},'rules':{'steal_causes_turnover':False,'extension':{'all':True}},'output':{'custom_export':True},'brand':{'primary_color':'#112233'}}
  self.payload={'project':str(self.project),'game_id':'id','events_csv':'Team,Player,Time,Event,Info,Object,Description\nA,P,1 - 0:01,2分球出手,进球,,\n','match_config':self.config,'metadata':{'systemType':'friendly','recordShotPoints':False,'teamCount':2}}
 def test_partial_saves_preserve_nested_creation_conditions_and_files(self):
  self.state.sync(self.payload);before=copy.deepcopy(self.config)
  self.state.sync(dict(self.payload,match_config={'game':{'match_name':'文件核对'}}))
  files=self.state.project_files(str(self.project));config=json.loads(files['json']['text'])
  self.assertEqual(config['game']['custom_condition'],before['game']['custom_condition']);self.assertEqual(config['rules'],before['rules']);self.assertEqual(config['brand'],before['brand'])
  self.assertEqual(files['conditions']['origin'],'creation');self.assertEqual(files['conditions']['missing'],[]);self.assertEqual(files['conditions']['changes'],[])
  self.assertIn('A,P',files['csv']['text']);self.assertEqual(Path(files['json']['path']),self.project/'match_config.json')
 def test_changes_are_visible_without_mutating_original_snapshot(self):
  self.state.sync(self.payload);self.state.sync(dict(self.payload,match_config={'game':{'total_time':48}}))
  files=self.state.project_files();self.assertEqual(files['initial_config']['game']['total_time'],40)
  self.assertIn({'field':'game.total_time','initial':40,'current':48},files['conditions']['changes'])
 def test_legacy_no_snapshot_does_not_claim_original_creation_verified(self):
  (self.project/'match_config.json').write_text(json.dumps(self.config));self.assertEqual(self.state.project_files()['conditions']['origin'],'unavailable')
  self.state.sync(self.payload);self.assertEqual(self.state.project_files()['conditions']['origin'],'existing')
 def test_different_project_cannot_read_or_open_current_files(self):
  with self.assertRaises(ValueError):self.state.project_files('/other')
  with self.assertRaises(ValueError):self.state.open_path('project','/other')
 def test_export_uses_current_complete_file_and_preserves_existing_file(self):
  self.state.sync(self.payload);destination=self.root/'exports';destination.mkdir();old=destination/'match_config.json';old.write_text('do not replace')
  result=self.state.export_match_file({'project':str(self.project),'kind':'json'},destination)
  self.assertNotEqual(Path(result['path']),old);self.assertEqual(old.read_text(),'do not replace')
  self.assertEqual(json.loads(Path(result['path']).read_text())['rules'],self.config['rules'])
  csv=self.state.export_match_file({'project':str(self.project),'kind':'csv'},destination)
  self.assertEqual(Path(csv['path']).read_text(encoding='utf-8-sig'),self.payload['events_csv'])
 def test_read_only_files_does_not_modify_events_or_config(self):
  self.state.sync(self.payload);before={p.name:p.read_bytes() for p in self.project.iterdir() if p.suffix in {'.csv','.json'}}
  self.state.project_files();after={p.name:p.read_bytes() for p in self.project.iterdir() if p.suffix in {'.csv','.json'}}
  self.assertEqual(before,after)

if __name__=='__main__':unittest.main()
