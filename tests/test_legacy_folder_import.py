import hashlib,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from desktop_app import AppState
class LegacyFolderImportTest(unittest.TestCase):
 def setUp(self):
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
  env=patch.dict(os.environ,{'JETT_DATA_ROOT':str(self.root/'library'),'JETT_SUPPORT_ROOT':str(self.root/'support')});env.start();self.addCleanup(env.stop);self.state=AppState()
  self.folder=self.root/'export';self.folder.mkdir();self.csv=self.folder/'0823_op.csv';self.csv.write_text('Team,Player,Time,Event,Info,Object,Description\n红队,张三,1 - 0 : 10,2分球出手,进球,,\n蓝队,李四,1 - 0 : 20,篮板,后场,,\n')
  self.config=self.folder/'match_config_副本.json';self.config.write_text(json.dumps({'game':{'match_name':'旧比赛','team_a_name':'红队','team_b_name':'蓝队','quarters':4,'total_time':40,'video_time_mode':'separate','period_to_video':{'1':'1.mp4'}}}))
  (self.folder/'1.mp4').write_bytes(b'video')
 def snapshot(self):return {str(p.relative_to(self.folder)):hashlib.sha256(p.read_bytes()).hexdigest() for p in self.folder.rglob('*') if p.is_file()}
 def test_custom_names_imported_without_changing_sources(self):
  before=self.snapshot();s=self.state.activate(self.folder);p=Path(s['path']);self.assertNotEqual(p,self.folder);self.assertEqual(s['recording_status'],'completed');self.assertEqual(s['event_count'],2);self.assertEqual((p/'videos/1.mp4').is_symlink(),os.name!='nt');self.assertEqual(self.state.video_path('videos/1.mp4',str(p)).read_bytes(),b'video');self.assertEqual(json.loads((p/'match_config.json').read_text())['game']['period_to_video']['1'],'videos/1.mp4');self.assertEqual((p/'imported'/self.csv.name).read_bytes(),self.csv.read_bytes());self.assertEqual(self.snapshot(),before);self.assertEqual(self.state.project_content()['events'][0][1],'张三')
 def test_reopen_reuses_project_and_does_not_reset_edits(self):
  first=self.state.activate(self.folder);p=Path(first['path']);data=json.loads((p/'project.json').read_text());data['name']='已改比赛名';(p/'project.json').write_text(json.dumps(data));self.assertEqual(self.state.activate(self.folder)['path'],first['path']);self.assertEqual(self.state.project_summary()['name'],'已改比赛名')
 def test_multiple_candidates_rejected_before_writing(self):
  (self.folder/'second.csv').write_bytes(self.csv.read_bytes());before=self.snapshot()
  with self.assertRaisesRegex(ValueError,'多个事件 CSV'):self.state.activate(self.folder)
  self.assertEqual(before,self.snapshot());self.assertFalse(list(self.state.data_root.iterdir()))
 def test_multiple_configurations_rejected(self):
  (self.folder/'another.json').write_bytes(self.config.read_bytes())
  with self.assertRaisesRegex(ValueError,'多个比赛 JSON'):self.state.activate(self.folder)
 def test_standard_filename_takes_precedence(self):
  (self.folder/'events.csv').write_bytes(self.csv.read_bytes());(self.folder/'match_config.json').write_bytes(self.config.read_bytes());s=self.state.activate(self.folder);self.assertEqual(s['event_count'],2)
 def test_without_videos_can_still_open_data(self):
  (self.folder/'1.mp4').unlink();s=self.state.activate(self.folder);self.assertEqual(s['event_count'],2);self.assertEqual(s['videos'],[])
 def test_video_folder_entry_imports_existing_events(self):
  s=self.state.select_match_folder(self.folder);self.assertEqual(s['event_count'],2);self.assertEqual(s['name'],'旧比赛')
 def test_renamed_folder_reconnects_to_same_match(self):
  s=self.state.activate(self.folder);new=self.folder.with_name('renamed');self.folder.rename(new);second=self.state.activate(new);self.assertEqual(s['path'],second['path']);self.assertEqual(Path(second['videos'][0]['source_path']),(new/'1.mp4').resolve())
 def test_unrelated_folder_has_explanation(self):
  self.csv.unlink();self.config.unlink()
  with self.assertRaisesRegex(ValueError,'未找到可读取'):self.state.activate(self.folder)

 def test_invalid_canonical_config_does_not_use_another_config(self):
  (self.folder/'match_config.json').write_text('{}')
  with self.assertRaisesRegex(ValueError,'match_config.json 无法读取'):self.state.activate(self.folder)
 def test_failed_import_removes_only_new_project(self):
  prior=self.state.create_project('保留比赛');before=self.snapshot()
  with patch.object(self.state,'import_video_paths',side_effect=ValueError('模拟录像失败')):
   with self.assertRaisesRegex(ValueError,'模拟录像失败'):self.state.activate(self.folder)
  self.assertEqual(str(self.state.current_project),prior['path']);self.assertTrue(Path(prior['path']).is_dir());self.assertEqual(self.snapshot(),before);self.assertEqual(len(list(self.state.data_root.iterdir())),1)
