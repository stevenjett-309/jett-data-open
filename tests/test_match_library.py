import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import pandas as pd
import desktop_app
from src.video_generator import _source_video_for_row, _clip_events, _build_clip_groups

class MatchLibraryTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        env = patch.dict(os.environ, JETT_DATA_ROOT=str(self.root/'library'), JETT_SUPPORT_ROOT=str(self.root/'support'))
        env.start(); self.addCleanup(env.stop)
        self.state = desktop_app.AppState()
        self.folder = self.root/'raw'/'arbitrary folder'
        self.folder.mkdir(parents=True)
        (self.folder/'1.mp4').write_bytes(b'original media')

    def select(self):
        return self.state.select_match_folder(self.folder)

    def test_source_folder_untouched_and_name_is_independent(self):
        before = {str(p.relative_to(self.folder)):p.read_bytes() for p in self.folder.rglob('*') if p.is_file()}
        selected = self.select(); project = Path(selected['path'])
        self.assertNotEqual(project, self.folder)
        self.assertEqual(selected['name'], '未命名比赛')
        name = selected['videos'][0]['relative_path']
        self.assertEqual((project/name).is_symlink(), os.name != 'nt')
        self.assertEqual(self.state.video_path(name,str(project)).read_bytes(),b'original media')
        self.state.sync({'project':str(project),'game_id':'unique','events_csv':desktop_app.CSV_HEADER+'A,P,1 - 0:01,2分球出手,进球,,\n',
                         'metadata':{'matchName':'Sunday game'},'match_config':{'match_mode':'run','game':{'match_name':'Sunday game','period_to_video':{'1':name}}}})
        self.assertEqual(self.state.project_summary()['name'],'Sunday game')
        self.assertEqual(self.state.project_content()['match_config']['game']['match_name'],'Sunday game')
        self.assertTrue((project/'match_config.json').is_file())
        self.assertEqual(before, {str(p.relative_to(self.folder)):p.read_bytes() for p in self.folder.rglob('*') if p.is_file()})

    def test_folder_selection_recovers_binding_and_rename_keeps_match_identity(self):
        first = self.select()
        self.assertEqual(self.select()['project_id'], first['project_id'])
        renamed = self.folder.with_name('renamed independently'); self.folder.rename(renamed)
        restored = self.state.select_match_folder(renamed)
        self.assertEqual(restored['project_id'],first['project_id'])
        self.assertEqual(self.state.video_path(restored['videos'][0]['relative_path'],restored['path']).read_bytes(),b'original media')

    def test_same_folder_can_supply_distinct_new_matches(self):
        first = self.select(); second = self.state.select_match_folder(self.folder,new_match=True)
        self.assertNotEqual(first['project_id'],second['project_id'])

    def test_same_basename_folders_do_not_share_data(self):
        first = self.select(); other = self.root/'other'/'arbitrary folder'; other.mkdir(parents=True)
        (other/'1.mp4').write_bytes(b'different match')
        self.assertNotEqual(first['project_id'],self.state.select_match_folder(other)['project_id'])

    def test_changed_same_name_media_rejected_without_overwriting_links(self):
        self.select(); (self.folder/'1.mp4').write_bytes(b'replaced media')
        with self.assertRaisesRegex(ValueError,'内容不一致'): self.select()

    def test_templates_persist_only_reusable_conditions(self):
        values={'systemType':'pickup','teamCount':6,'matchDurationMinutes':95,'recordShotPoints':False,
                'matchName':'DO NOT COPY','events':[1],'roster':{'A':['private']},'video_folder':'private'}
        result=self.state.update_match_template({'name':'Weekend','conditions':values})
        custom=[t for t in result if not t['builtin']][0]
        self.assertNotIn('matchName',custom['conditions']); self.assertNotIn('events',custom['conditions']);self.assertNotIn('roster',custom['conditions'])
        reloaded=desktop_app.AppState().match_templates()
        self.assertIn(custom,reloaded)
        changed=self.state.update_match_template({'id':custom['id'],'name':'Updated','conditions':dict(values,teamCount=4)})
        self.assertEqual(next(t for t in changed if t['id']==custom['id'])['conditions']['teamCount'],4)
        self.assertFalse(any(t['id']==custom['id'] for t in self.state.update_match_template({'action':'delete','id':custom['id']})))

    def test_builtin_and_invalid_template_cannot_be_overwritten(self):
        with self.assertRaises(ValueError):self.state.update_match_template({'id':'builtin-personal','name':'bad','conditions':{'systemType':'personal'}})
        with self.assertRaises(ValueError):self.state.update_match_template({'name':'bad','conditions':{'systemType':'pickup','teamCount':7}})

    def test_strict_mapping_never_falls_back_or_changes_extension(self):
        selected=self.select(); project=Path(selected['path']); row=pd.Series({'Time':'1 - 0:01'})
        cfg={'game':{'period_to_video':{'1':'missing.mov'}},'video':{'strict_period_mapping':True}}
        self.assertIsNone(_source_video_for_row(project,row,cfg))
        cfg['game']['period_to_video']['1']='videos/1.mov'
        self.assertIsNone(_source_video_for_row(project,row,cfg))

    def test_generation_refuses_replaced_media_and_unassigned_period_before_worker(self):
        selected=self.select();project=Path(selected['path']);name=selected['videos'][0]['relative_path']
        self.state.sync({'events_csv':desktop_app.CSV_HEADER+'A,P,1 - 0:01,2分球出手,进球,,\n',
                         'match_config':{'match_mode':'run','game':{'period_to_video':{'1':name}}}})
        self.state.dependency_status=lambda:{'python':{'ok':True},'python_packages':{'items':{}},
                                           **{k:{'ok':True}for k in ['node','playwright','chromium','ffmpeg','ffprobe']}}
        self.state.audit=lambda:{'audit':{'delivery':dict.fromkeys(['statistics','advanced','images','video'],True),'version':'frozen'}}
        (self.folder/'1.mp4').write_bytes(b'replaced media')
        with patch.object(desktop_app.threading,'Thread') as worker:
            with self.assertRaisesRegex(ValueError,'内容已改变'):
                self.state.start_generation({'video':True})
            worker.assert_not_called()
        (self.folder/'1.mp4').write_bytes(b'original media')
        config=json.loads((project/'match_config.json').read_text());config['game']['period_to_video']={}
        (project/'match_config.json').write_text(json.dumps(config))
        with self.assertRaisesRegex(ValueError,'每个有记录的节次'):
            self.state.start_generation({'video':True})

    def test_cross_period_highlights_follow_period_not_local_seconds(self):
        selected=self.select();project=Path(selected['path']); (project/'videos/2.mp4').write_bytes(b'period 2')
        events=pd.DataFrame([{'source_row_index':1,'Time':'1 - 0:12','Event':'2分球出手','Info':'进球'},
                             {'source_row_index':2,'Time':'2 - 0:08','Event':'2分球出手','Info':'进球'}])
        cfg={'game':{'period_to_video':{'1':'videos/1.mp4','2':'videos/2.mp4'},'video_time_mode':'per_period'}}
        groups=_build_clip_groups(_clip_events(project,events,cfg),2,2,1)
        self.assertEqual([int(g.events[0].row['source_row_index'])for g in groups],[1,2])
