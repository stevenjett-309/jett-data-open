import copy
import csv
import io
import json
import tempfile
import unittest
import uuid
from pathlib import Path
from src.sports import SPORTS, analyze, validate_config, validate_event
from src import sports_store as store, sports_outputs as outputs
from tests.test_sports import config


def conditions(sport, mode='rotation', **rules):
    c = config(sport, **rules)
    c['recording_mode'] = mode
    if mode == 'personal':
        c['teams']['A']['players'] = ['同名']
        c['teams']['B'] = {'name':'对手（未记录）','players':[]}
    elif mode == 'rotation':
        c['teams']['C'] = {'name':'C队','players':['同名']}
    return validate_config(c)


class SportModesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.videos = ['videos/continuous.mp4']

    def create(self, sport='football', mode='rotation', **rules):
        c = conditions(sport, mode, **rules)
        store.create(self.root, c)
        return c

    def mutate(self, action, **kw):
        d = store.load(self.root)
        return store.mutate(self.root,dict(action=action,revision=d['revision'],request_id=uuid.uuid4().hex,**kw),self.videos)

    def add(self, side='A', code='goal', player='同名', **extra):
        return self.mutate('add',event=dict(side=side,code=code,player=player,video='',video_time=0,period=1,clock=None,**extra))

    def test_personal_in_all_five_sports_never_invents_complete_match(self):
        for sport in SPORTS:
            with self.subTest(sport=sport):
                c = conditions(sport,'personal')
                code = 'goal' if sport == 'football' else 'point'
                es = [dict(id=str(i),side='A',code=code,player='同名',period=1) for i in range(40)]
                a = analyze(c,es)
                self.assertTrue(a['personal']);self.assertFalse(a['finished'])
                self.assertEqual(a['completed_sets'],[]);self.assertEqual(a['display_score'][0],40)
                self.assertEqual(a['players'][0]['stats']['goals' if sport=='football' else 'points'],40)

    def test_personal_identity_and_missing_target_are_rejected(self):
        c = self.create(mode='personal')
        before = (self.root/store.STATE_FILE).read_bytes()
        for e in [dict(side='B',player='',code='goal'),dict(side='A',player='',code='goal')]:
            with self.assertRaises(ValueError):self.mutate('add',event=e)
        self.assertEqual((self.root/store.STATE_FILE).read_bytes(),before)
        c['teams']['A']['players']=[]
        with self.assertRaises(ValueError):validate_config(c)

    def test_personal_delete_and_restore_only_changes_target_stats(self):
        self.create('volleyball','personal');d=self.add(code='block');event=d['events'][0]['id']
        self.mutate('delete',id=event);self.assertEqual(store.response(store.load(self.root))['analysis']['event_count'],0)
        self.mutate('restore',id=event);a=store.response(store.load(self.root))['analysis']
        self.assertEqual(a['players'][0]['stats']['block'],1);self.assertFalse(a['finished'])

    def test_rotation_count_format_and_names_validated(self):
        c=conditions('badminton');c['teams']['C']['players']=['甲','乙'];c['format']='doubles'
        self.assertEqual(validate_config(c)['format'],'doubles')
        c['teams']['C']['players'].append('丙')
        with self.assertRaises(ValueError):validate_config(c)
        c=conditions('football');c['teams'].pop('C')
        with self.assertRaises(ValueError):validate_config(c)

    def test_independent_games_stable_same_name_players_and_own_goal(self):
        self.create();d=self.add();first=d['active_game']
        self.mutate('new_game',sides=['B','C']);d=self.add('B','own_goal')
        response=store.response(d);self.assertEqual(response['analysis']['display_score'],[0,1])
        self.assertEqual(response['games'][0]['display_score'],[1,0])
        self.assertEqual([t['stats'].get('goals',0) for t in response['session_analysis']['teams']],[1,0,1])
        people=response['session_analysis']['players'];self.assertEqual(next(p for p in people if p['side']=='A' and p['name']=='同名')['stats']['goals'],1)
        self.assertEqual(next(p for p in people if p['side']=='B' and p['name']=='同名')['stats']['own_goal'],1)
        self.assertEqual(response['active_sides'],['B','C']);self.assertTrue(response['games'][0]['closed'])

    def test_rotation_game_reset_in_every_sport(self):
        for sport in SPORTS:
            with self.subTest(sport=sport),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);d=store.create(root,conditions(sport));code='goal' if sport=='football' else 'point'
                for action,extra in [('add',{'event':dict(side='A',code=code,player='同名')}),('new_game',{'sides':['C','A']})]:
                    d=store.mutate(root,dict(action=action,revision=d['revision'],request_id=uuid.uuid4().hex,**extra))
                value=store.response(d);self.assertEqual(value['analysis']['score'],[0,0]);self.assertEqual(value['session_analysis']['event_count'],1)

    def test_inactive_team_or_wrong_game_edit_is_rejected_atomically(self):
        self.create();d=self.add();identity=d['events'][0]['id']
        self.mutate('new_game',sides=['B','C']);before=(self.root/store.STATE_FILE).read_bytes()
        with self.assertRaises(ValueError):self.add('A')
        with self.assertRaises(ValueError):self.mutate('delete',id=identity)
        with self.assertRaises(ValueError):self.mutate('new_game',sides=['B','B'])
        self.assertEqual((self.root/store.STATE_FILE).read_bytes(),before)

    def test_historical_game_reopen_delete_restore_rebuilds_aggregate(self):
        self.create();d=self.add();first=d['active_game'];identity=d['events'][0]['id'];self.mutate('new_game',sides=['B','C']);self.add('C')
        self.mutate('select_game',game_id=first);self.mutate('reopen');d=self.mutate('delete',id=identity)
        self.assertEqual(store.response(d)['session_analysis']['event_count'],1)
        d=self.mutate('restore',id=identity);self.assertEqual(store.response(d)['session_analysis']['event_count'],2)
        self.assertEqual(store.response(d)['games'][1]['display_score'],[0,1])

    def test_video_and_anchor_are_scoped_to_game_not_just_file(self):
        self.create();video=self.videos[0]
        self.mutate('anchor',anchor=dict(video=video,period=1,video_time=100,clock=600))
        event=dict(side='A',code='goal',player='同名',video=video,video_time=120,period=1,clock=None)
        self.mutate('add',event=event)
        self.mutate('new_game',sides=['C','A'],anchor=dict(video=video,video_time=200))
        event.update(side='C',video_time=230);d=self.mutate('add',event=event)
        self.assertEqual([e['clock'] for e in d['events']],[620,30]);self.assertEqual([e['video_time'] for e in d['events']],[120,230])

    def test_retry_new_game_does_not_duplicate_fixture(self):
        self.create();d=store.load(self.root);p=dict(action='new_game',sides=['B','C'],revision=d['revision'],request_id=uuid.uuid4().hex)
        store.mutate(self.root,p);store.mutate(self.root,p)
        self.assertEqual(len(store.load(self.root)['games']),2)

    def test_early_closed_rally_game_does_not_get_false_win_or_draw(self):
        self.create('tabletennis',best_of=1);self.add(code='point');d=self.mutate('close');a=store.response(d)['session_analysis']
        self.assertEqual([r['played'] for r in a['standings']],[0,0,0]);self.assertFalse(a['fixtures'][0]['result_counted'])

    def test_standings_count_completed_games_and_rebuild_after_delete(self):
        self.create('volleyball',best_of=1,target=2,deciding_target=2)
        self.add(code='point');d=self.add(code='point');identity=d['events'][-1]['id'];d=self.mutate('close')
        self.assertEqual(store.response(d)['session_analysis']['standings'][0]['wins'],1)
        d=self.mutate('delete',id=identity)
        self.assertEqual(store.response(d)['session_analysis']['standings'][0]['played'],0)

    def test_switching_fixture_does_not_invalidate_reports(self):
        self.create();d=self.mutate('new_game',sides=['B','C']);outputs.publish(self.root,d,[]);revision=d['data_revision']
        d=self.mutate('select_game',game_id=d['games'][0]['id']);self.assertEqual(d['data_revision'],revision)
        self.assertFalse(outputs.listing(self.root,d['data_revision'])['stale'])

    def test_csv_json_include_fixture_and_all_creation_conditions(self):
        c=self.create('badminton',best_of=1,target=5,deciding_target=5,cap=0);self.add(code='point');self.mutate('new_game',sides=['C','A']);d=self.add('C',code='point')
        files=store.files(self.root,d);rows=list(csv.DictReader(io.StringIO(files['events.csv'])))
        self.assertNotEqual(rows[0]['GameID'],rows[1]['GameID']);self.assertIn('C队',rows[1]['Fixture'])
        self.assertEqual(json.loads(files['match_config.json']),json.loads(files['creation_config.json']))
        self.assertEqual(json.loads(files['match_config.json']),c);self.assertEqual(len(json.loads(files['events.json'])['games']),2)

    def test_legacy_documents_read_without_migration_writes(self):
        c=config('badminton');store.create(self.root,c);before=(self.root/store.STATE_FILE).read_bytes();value=store.response(store.load(self.root))
        self.assertEqual(value['config'],c);self.assertEqual((self.root/store.STATE_FILE).read_bytes(),before)


if __name__=='__main__':unittest.main()
