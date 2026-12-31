from __future__ import annotations
import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import pandas as pd
from src.data_audit import audit_frame,commit,undo,recover,inspect,version
from src.stats_engine import compute_stats
from src.event_schema import EVENT_COLUMNS

CONFIG={'match_mode':'game','game':{'quarters':1,'total_time':20,'clock_mode':'countup'}}
def sample(explicit=False,late=1):
    rows=[]
    for team in ['A','B']:
        for n in range(1,6):rows.append([team,'','1 - 0 : 00','换人','',team+str(n),''])
    rows.extend([['A','A1',f'1 - 10 : {30+late}','换人','','A6',''],['A','A6','1 - 10 : 30','2分球出手','进球','','投篮点:40,20']])
    frame=pd.DataFrame(rows,columns=EVENT_COLUMNS)
    if explicit:frame['period']='1';frame['game_clock']=frame.Time.map(lambda s:s.split('-')[1].replace(' ',''))
    frame['source_row_index']=range(1,len(frame)+1)
    return frame

class DataAuditTest(unittest.TestCase):
    def test_stats_do_not_accept_record_order_as_chronology(self):
        with self.assertRaisesRegex(ValueError,'不在场'):compute_stats(sample(True),CONFIG)
    def test_fractional_mapping_does_not_collapse_event_order(self):
        frame=sample();frame.loc[len(frame)]=['','','1 - 1000 : 00','计时结束','','','',len(frame)+1]
        with self.assertRaisesRegex(ValueError,'不在场'):compute_stats(frame,CONFIG)
    def test_late_paired_substitution_repaired_and_stats_agree(self):
        fixed,report=audit_frame(sample(True),CONFIG)
        self.assertFalse(report['issues']);self.assertTrue(any(c['inferred'] for c in report['changes']))
        self.assertEqual(fixed.iloc[10]['game_clock'],'10:30');self.assertEqual(fixed.iloc[11]['Time'],'1 - 10 : 30')
        result=compute_stats(fixed,CONFIG);self.assertEqual(result.player_stats.set_index('球员名').loc['A6','得分'],2)
        again,r=audit_frame(fixed,CONFIG);self.assertEqual(r['changes'],[]);self.assertEqual(fixed[EVENT_COLUMNS].values.tolist(),again[EVENT_COLUMNS].values.tolist())
    def test_legacy_video_clock_late_repair(self):
        fixed,r=audit_frame(sample(),CONFIG);self.assertFalse(r['issues']);self.assertEqual(fixed.iloc[10].Time,'1 - 10 : 30')
    def test_reverse_input_order_preserves_tie_intent(self):
        frame=sample(True);frame=frame.loc[list(range(10))+[11,10]].reset_index(drop=True)
        fixed,r=audit_frame(frame,CONFIG);self.assertFalse(r['issues']);self.assertEqual(fixed.iloc[10].Event,'换人');compute_stats(fixed,CONFIG)
    def test_long_delay_never_guessed(self):
        fixed,r=audit_frame(sample(late=5),CONFIG);self.assertTrue(r['issues']);self.assertEqual(r['changes'],[])
    def test_intervening_outgoing_event_prevents_repair(self):
        frame=sample();frame.loc[len(frame)]=['A','A1','1 - 10 : 30','篮板','后场','','',len(frame)+1]
        fixed,r=audit_frame(frame,CONFIG);self.assertTrue(r['issues']);self.assertEqual(r['changes'],[])
    def test_disabled_rule(self):
        config=copy.deepcopy(CONFIG);config['audit']={'late_sub_seconds':0};self.assertFalse(audit_frame(sample(),config)[1]['passed'])
    def test_pickup_does_not_require_five_or_invent_sub(self):
        frame=sample();fixed,r=audit_frame(frame,{'match_mode':'run'});self.assertTrue(r['passed']);self.assertEqual(r['changes'],[])
    def test_scan_does_not_mutate_original(self):
        frame=sample();fixed,r=audit_frame(frame,CONFIG,repair=False);self.assertEqual(frame.values.tolist(),fixed.values.tolist());self.assertTrue(r['issues'])
    def test_ambiguous_duplicate_scoring_not_deleted(self):
        frame=sample();frame.loc[len(frame)]=frame.iloc[-1];fixed,r=audit_frame(frame,CONFIG);self.assertEqual(len(frame),len(fixed));self.assertIn('duplicate_score',[i['code'] for i in r['issues']])
    def test_invalid_result_and_location(self):
        frame=sample();frame.at[11,'Info']='未知';frame.at[11,'Description']='投篮点:101,20';r=audit_frame(frame,{'match_mode':'run'})[1];self.assertIn('shot_result',[i['code'] for i in r['issues']]);self.assertIn('shot_position',[i['code'] for i in r['issues']])
    def test_countdown_incoming_precedes_smaller_clock(self):
        frame=sample(True);config=copy.deepcopy(CONFIG);config['game']['clock_mode']='countdown';fixed,r=audit_frame(frame,config);self.assertEqual(r['changes'],[]);self.assertNotIn('inactive_player',[i['code'] for i in r['issues']])
    def test_config_conflict_detected(self):
        config=copy.deepcopy(CONFIG);config['game']['period_duration_seconds']={'1':600};self.assertIn('config',[i['code'] for i in audit_frame(sample(),config)[1]['issues']])
    def test_atomic_rollback_and_undo(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'events.csv').write_text('old');(root/'events.json').write_text('[]')
            batch=commit(root,{'events.csv':'new','events.json':'[1]'},[]);undo(root,batch['id']);self.assertEqual((root/'events.csv').read_text(),'old')
            import src.data_audit as module
            original=module._write;calls=[]
            def fail_once(path,raw):
                if path.name=='events.json' and not calls:calls.append(1);raise OSError('disk full')
                return original(path,raw)
            with patch.object(module,'_write',side_effect=fail_once),self.assertRaises(OSError):commit(root,{'events.csv':'bad','events.json':'bad'},[])
            self.assertEqual((root/'events.csv').read_text(),'old');self.assertFalse((root/'.jett/audit/pending.json').exists())
    def test_stale_undo_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'events.csv').write_text('old');b=commit(root,{'events.csv':'new'},[]);(root/'events.csv').write_text('user edit')
            with self.assertRaisesRegex(ValueError,'新的编辑'):undo(root,b['id'])
    def test_undo_new_file_restores_absence(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);b=commit(root,{'events.csv':'new'},[]);undo(root,b['id']);self.assertFalse((root/'events.csv').exists())

class AuditServiceTest(unittest.TestCase):
    def make_state(self, directory):
        import desktop_app,time
        state=desktop_app.AppState();state.data_root=Path(directory)/'matches';state.support_root=Path(directory)/'support';state.registry_path=state.support_root/'projects.json';state.data_root.mkdir();state.support_root.mkdir()
        state.audit_dependency_cache=(time.monotonic(),{'python':{'ok':True},'python_packages':{'ok':True},**{k:{'ok':True} for k in ['node','playwright','chromium','ffmpeg','ffprobe']}})
        state.create_project('审查验收');project=state.current_project;frame=sample();frame.loc[len(frame)]=['','','1 - 20 : 00','计时结束','','','',len(frame)+1]
        rows=frame[EVENT_COLUMNS].values.tolist()
        from src.audit_service import csv_text
        state.sync({'project':str(project),'game_id':'audit','events_csv':csv_text(rows,'zh'),'match_config':copy.deepcopy(CONFIG),'metadata':{},'roster':{}})
        return state,project
    def test_service_auto_undo_idempotence_and_stale_autosave(self):
        with tempfile.TemporaryDirectory() as directory:
            state,project=self.make_state(directory);before=state.project_content();result=state.audit();self.assertEqual(result['events'][10][2],'1 - 10 : 30')
            batch=result['audit']['history'][0];self.assertTrue(batch['changes'])
            with self.assertRaisesRegex(ValueError,'旧草稿'):
                state.sync({'project':str(project),'events_csv':before['events_csv'],'match_config':before['match_config']})
            # Non-data autosaves update metadata but must not make undo unusable.
            after=state.project_content();state.sync({'project':str(project),'audit_revision':result['project']['audit_revision'],'events_csv':after['events_csv'],'match_config':after['match_config'],'metadata':{},'roster':{}})
            reverted=state.audit({'action':'undo','batch_id':batch['id']});self.assertEqual(reverted['events'][10][2],'1 - 10 : 31')
            again=state.audit();self.assertEqual(again['events'],reverted['events']);self.assertEqual(len(again['audit']['history']),2)
            repaired=state.audit({'force':True});self.assertEqual(repaired['events'][10][2],'1 - 10 : 30')
    def test_stale_requested_version_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            state,project=self.make_state(directory)
            with self.assertRaisesRegex(ValueError,'新编辑'):state.audit({'version':'stale'})
    def test_missing_video_blocks_video_not_counting_stats(self):
        with tempfile.TemporaryDirectory() as directory:
            state,project=self.make_state(directory);result=state.audit();self.assertFalse(result['audit']['delivery']['video']);self.assertTrue(result['audit']['delivery']['statistics'])
    def test_roster_edit_prevents_undo(self):
        with tempfile.TemporaryDirectory() as directory:
            state,project=self.make_state(directory);result=state.audit();content=state.project_content();state.sync({'project':str(project),'audit_revision':result['project']['audit_revision'],'events_csv':content['events_csv'],'match_config':content['match_config'],'metadata':{},'roster':{'A':[{'name':'new','displayName':'new','number':''}]}})
            with self.assertRaisesRegex(ValueError,'新.*编辑'):state.audit({'action':'undo','batch_id':result['audit']['history'][0]['id']})
    def test_delivery_version_ignores_cosmetic_sync_but_tracks_new_events(self):
        import desktop_app
        from src.audit_service import csv_text
        with tempfile.TemporaryDirectory() as directory:
            state,project=self.make_state(directory);result=state.audit();content=state.project_content();doc=content['project_json'];doc['result_data_version']=version(content['events'],content['match_config']);desktop_app._atomic_write_json(desktop_app._project_metadata(project),doc)
            payload={'project':str(project),'audit_revision':result['project']['audit_revision'],'events_csv':content['events_csv'],'match_config':content['match_config']}
            state.sync(copy.deepcopy(payload));self.assertFalse(state.project_content()['project_json']['results_stale'])
            rows=copy.deepcopy(content['events']);rows[-2][4]='不进';payload['events_csv']=csv_text(rows,'zh');state.sync(payload);self.assertTrue(state.project_content()['project_json']['results_stale'])
    def test_generation_version_reads_its_own_project_and_latest_draft(self):
        import desktop_app
        from src.audit_service import csv_text
        with tempfile.TemporaryDirectory() as directory:
            state,project=self.make_state(directory);content=state.project_content();original=version(content['events'],content['match_config']);self.assertEqual(state._project_data_version(project),original)
            rows=copy.deepcopy(content['events']);rows[-2][4]='不进';(project/'.jett').mkdir(exist_ok=True);(project/'.jett/draft.json').write_text(json.dumps({'events_csv':csv_text(rows,'zh'),'match_config':content['match_config']}));state.current_project=None
            self.assertEqual(state._project_data_version(project),version(rows,content['match_config']));self.assertNotEqual(state._project_data_version(project),original)
    def test_recovery_marks_interrupted_history_as_rolled_back(self):
        import base64
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'events.csv').write_text('original');batch=commit(root,{'events.csv':'changed'},[])
            pending=root/'.jett/audit/pending.json';pending.write_text(json.dumps({'id':batch['id'],'before':{'events.csv':base64.b64encode(b'original').decode()}}));recover(root)
            self.assertEqual((root/'events.csv').read_text(),'original');from src.data_audit import history
            self.assertTrue(history(root)[0]['rolled_back']);self.assertEqual(history(root)[0]['undone_by'],'recovered')
