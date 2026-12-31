"""Sport scoring and persistence checks, using synthetic matches only."""
import copy
import json
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from src.sports import SPORTS, analyze, validate_config, validate_event
from src import sports_store as store
from src import sports_outputs as outputs
import desktop_app


def config(sport='football', **rules):
    return validate_config({'sport':sport,'name':'专项验证','teams':{
        'A':{'name':'A队','players':['同名','甲'] if sport in {'football','volleyball'} else ['同名']},
        'B':{'name':'B队','players':['同名','乙'] if sport in {'football','volleyball'} else ['同名']}},'rules':rules})


def events(sides, code='point', **extra):
    return [dict(id=str(i),side=s,code=code,player='',related='',video='',video_time=0,period=1,clock=0,note='',**extra) for i,s in enumerate(sides)]


class ScoringTest(unittest.TestCase):
    def test_football_own_goals_shots_and_shootout_separate(self):
        c=config(); es=events('AAABBA', 'goal')
        es[1]['code']='penalty_goal';es[2]['code']='own_goal';es[3]['code']='shot_on';es[4]['code']='shootout_goal';es[5]['code']='shootout_miss'
        a=analyze(c,es)
        self.assertEqual(a['display_score'],[2,1]);self.assertEqual(a['shootout'],[0,1]);self.assertEqual(a['shootout_attempts'],[1,1])
        self.assertEqual(a['teams'][0]['stats']['shots'],2);self.assertEqual(a['teams'][1]['stats']['goals'],1)

    def test_names_isolated_by_team(self):
        es=events('AB','goal')
        for e in es:e['player']='同名'
        a=analyze(config(),es)
        self.assertEqual([p['stats'].get('goals') for p in a['players'][:2]],[1,1])
        self.assertEqual([p['side'] for p in a['players'][:2]],['A','B'])

    def test_volleyball_deuce_no_cap_and_deciding_set(self):
        c=config('volleyball',best_of=3,target=2,deciding_target=1)
        a=analyze(c,events('ABABAA'+'BB'+'AA'))
        self.assertEqual([s['score'] for s in a['completed_sets']],[[4,2],[0,2],[2,0]])
        self.assertEqual(a['sets'],[2,1]);self.assertTrue(a['finished'])

    def test_badminton_cap30_and_error_attribution(self):
        c=config('badminton',best_of=1);es=events('AB'*29+'A')
        a=analyze(c,es)
        self.assertEqual(a['completed_sets'][0]['score'],[30,29])
        e=events('A','error')[0];e['player']='同名';a=analyze(c,[e])
        self.assertEqual(a['points'],[0,1]);self.assertEqual(a['teams'][1]['stats']['points'],1)
        self.assertEqual(a['players'][0]['stats'].get('points',0),0)

    def test_badminton_optional15_cap21(self):
        c=config('badminton',best_of=1,target=15,deciding_target=15,cap=21)
        self.assertEqual(analyze(c,events('AB'*20+'B'))['completed_sets'][0]['score'],[20,21])

    def test_tabletennis_deuce(self):
        c=config('tabletennis',best_of=1);a=analyze(c,events('AB'*10+'ABA'))
        self.assertFalse(a['finished']);self.assertEqual(a['points'],[12,11])
        self.assertTrue(analyze(c,events('AB'*10+'ABAA'))['finished'])

    def test_tennis_deuce_advantage_and_no_ad(self):
        c=config('tennis');a=analyze(c,events('AAABBBA'))
        self.assertEqual(a['point_labels'],['AD','40']);self.assertEqual(a['games'],[0,0])
        a=analyze(c,events('AAABBBAB'));self.assertEqual(a['point_labels'],['40','40'])
        a=analyze(config('tennis',no_ad=True),events('AAABBBA'));self.assertEqual(a['games'],[1,0])

    def test_tennis_tiebreak_set_and_match(self):
        # Six games each, then a 9:7 tiebreak.
        es=events(('AAAA'+'BBBB')*6+'AB'*7+'AA')
        a=analyze(config('tennis',best_of=1),es)
        self.assertEqual(a['sets'],[1,0]);self.assertEqual(a['completed_sets'][0],{'score':[7,6],'tiebreak':[9,7]});self.assertTrue(a['finished'])

    def test_tennis_deciding_match_tiebreak(self):
        a=analyze(config('tennis',match_tiebreak=True),events('A'*24+'B'*24+'AB'*9+'BB'))
        self.assertEqual(a['sets'],[1,2]);self.assertEqual(a['completed_sets'][-1]['tiebreak'],[9,11]);self.assertEqual(a['winner'],'B')

    def test_completed_match_cannot_silently_drop_scores(self):
        with self.assertRaises(ValueError):analyze(config('tabletennis',best_of=1),events('A'*12))

    def test_deleted_point_is_not_counted(self):
        es=events('AA','goal');es[0]['deleted']=True
        self.assertEqual(analyze(config(),es)['score'],[1,0])

    def test_invalid_rules_roster_video_and_nonfinite_times(self):
        for value in [float('nan'),float('inf'),-1,True]:
            with self.subTest(value=value),self.assertRaises(ValueError):validate_event({**events('A','goal')[0],'video_time':value},config())
        with self.assertRaises(ValueError):config('tabletennis',best_of=4)
        with self.assertRaises(ValueError):validate_event({**events('A','goal')[0],'video':'../private.mov'},config(),['videos/1.mov'])
        with self.assertRaises(ValueError):validate_event({**events('A','substitution')[0],'player':'甲','related':'甲'},config())
        c=config('badminton');c['teams']['A']['players']=['甲','乙']
        with self.assertRaises(ValueError):validate_config(c)


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name);store.create(self.root,config())

    def mutate(self,action,**values):
        return store.mutate(self.root,dict(request_id=uuid.uuid4().hex,revision=store.load(self.root)['revision'],action=action,**values),['videos/continuous.mov','videos/part2.mov'])

    def test_round_trip_conditions_and_all_files(self):
        data=store.load(self.root);self.assertEqual(data['config'],data['creation_config'])
        views=store.files(self.root,data);self.assertEqual(set(views),{'events.csv','events.json','match_config.json','creation_config.json'})
        self.assertEqual(json.loads(views['match_config.json']),config())

    def test_request_retry_idempotent_and_stale_edit_rejected(self):
        payload=dict(request_id=uuid.uuid4().hex,revision=0,action='add',event=events('A','goal')[0])
        store.mutate(self.root,payload);store.mutate(self.root,payload)
        self.assertEqual(store.load(self.root)['revision'],1)
        with self.assertRaises(ValueError):store.mutate(self.root,{**payload,'request_id':uuid.uuid4().hex})
        self.assertEqual(len(store.load(self.root)['events']),1)

    def test_delete_restore_edit_and_file_projections(self):
        d=self.mutate('add',event=events('A','goal')[0]);identity=d['events'][0]['id']
        self.mutate('delete',id=identity);self.assertEqual(store.response(store.load(self.root))['analysis']['score'],[0,0])
        d=self.mutate('restore',id=identity);self.assertEqual(store.response(d)['analysis']['score'],[1,0])
        d=self.mutate('edit',id=identity,event=events('B','goal')[0]);self.assertEqual(store.response(d)['analysis']['score'],[0,1])
        self.assertEqual(json.loads((self.root/'events.json').read_text())['events'],d['events'])

    def test_video_clock_anchors_are_per_half_and_per_file(self):
        self.mutate('anchor',anchor={'video':'videos/continuous.mov','period':2,'video_time':2400,'clock':0})
        e=events('A','goal')[0];e.update(video='videos/continuous.mov',video_time=2460,clock=None,period=2)
        d=self.mutate('add',event=e);self.assertEqual(d['events'][0]['clock'],60)
        e.update(video='videos/part2.mov',video_time=30)
        d=self.mutate('add',event=e);self.assertEqual(d['events'][1]['clock'],30)
        self.assertEqual(d['events'][0]['video_time'],2460)

    def test_backfill_insert_keeps_order_and_replays_periods(self):
        other=self.root/'rally';store.create(other,config('volleyball',best_of=3,target=2,deciding_target=2))
        def add(side,before=None):
            return store.mutate(other,dict(action='add',request_id=uuid.uuid4().hex,revision=store.load(other)['revision'],event=events(side)[0],before_id=before))
        add('A');d=add('A');d=add('B');self.assertEqual(d['events'][-1]['period'],2)
        first=d['events'][0]['id'];d=store.mutate(other,dict(action='delete',id=first,request_id=uuid.uuid4().hex,revision=d['revision']))
        self.assertEqual(d['events'][-1]['period'],1)
        d=add('B',d['events'][-1]['id']);self.assertEqual([e['side'] for e in d['events']],['A','A','B','B'])

    def test_repeated_anchor_uses_latest_correction_and_keeps_video_position(self):
        anchor={'video':'videos/continuous.mov','period':1,'video_time':10.25,'clock':0}
        self.mutate('anchor',anchor=anchor)
        e=events('A','goal')[0];e.update(video=anchor['video'],video_time=30.5,clock=None)
        d=self.mutate('add',event=e);self.assertEqual(d['events'][0]['clock'],20.25)
        d=self.mutate('anchor',anchor={**anchor,'clock':60})
        self.assertEqual(d['events'][0]['clock'],80.25);self.assertEqual(d['events'][0]['video_time'],30.5)

    def test_closed_match_requires_reopen_and_invalid_mutation_leaves_bytes(self):
        self.mutate('close');before=(self.root/store.STATE_FILE).read_bytes()
        with self.assertRaises(ValueError):self.mutate('add',event=events('A','goal')[0])
        self.assertEqual((self.root/store.STATE_FILE).read_bytes(),before)
        self.mutate('reopen');self.mutate('add',event=events('A','goal')[0])

    def test_outputs_manifest_stale_and_path_validation(self):
        p=self.root/'output/sports/test/report.png';p.parent.mkdir(parents=True);p.write_bytes(b'png')
        data=store.load(self.root);items=[dict(id='test',path='output/sports/test/report.png',name='report.png',kind='image')]
        outputs.publish(self.root,data,items);self.assertFalse(outputs.listing(self.root,0)['stale'])
        self.assertTrue(outputs.listing(self.root,1)['stale']);self.assertEqual(outputs.resolve_output(self.root,'test'),p.resolve())
        items[0]['path']='../../private.png';outputs.publish(self.root,data,items)
        with self.assertRaises(ValueError):outputs.resolve_output(self.root,'test')

    def test_long_chinese_names_have_portable_unique_filenames(self):
        name='很长的队伍名称'*15
        stem=outputs.output_stem(name,1)
        self.assertLess(len((stem+'_集锦.mp4').encode('utf-8')),255)
        self.assertNotEqual(stem,outputs.output_stem(name,2))


class IntegrationTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);root=Path(self.temp.name)
        self.app=desktop_app.AppState();self.app.data_root=root/'matches';self.app.support_root=root/'support';self.app.registry_path=self.app.support_root/'projects.json'
        self.app.data_root.mkdir();self.app.support_root.mkdir()

    def test_create_all_sports_reopen_and_basketball_guards(self):
        for sport in SPORTS:
            with self.subTest(sport=sport):
                data=self.app.create_sports_project(config(sport));project=data['project'];self.assertEqual(project['sport'],sport)
                self.assertEqual(self.app.activate(Path(project['path']))['sport'],sport)
                self.assertEqual(self.app.sports_response(project['path'])['config'],config(sport))
                self.assertEqual(self.app.team_branding()['teams']['A']['name'],'A队')
                with self.assertRaises(ValueError):self.app.sync({'events_csv':''})
                with self.assertRaises(ValueError):self.app.project_content()
                with self.assertRaises(ValueError):self.app.start_generation({})
        self.assertEqual(len(self.app.projects()),5)

    def test_export_charts_without_video_and_clips_rejected(self):
        data=self.app.create_sports_project(config('badminton'));payload=dict(project=data['project']['path'],revision=0,charts=False,clips=True)
        with self.assertRaises(ValueError):self.app.start_sports_export(payload)
        # Synchronous fake thread tests dispatch decisions, without touching video tools.
        class ImmediateThread:
            def __init__(self,target,**kw):self.target=target
            def start(self):self.target()
        with patch('threading.Thread',ImmediateThread),patch.object(outputs,'reports',return_value=[]) as reports,patch.object(outputs,'highlights') as clips:
            result=self.app.start_sports_export({**payload,'charts':True,'clips':False})
            self.assertEqual(result['status'],'success');reports.assert_called_once();clips.assert_not_called()

    def test_previous_basketball_data_untouched(self):
        old=self.app.create_project('既有篮球比赛');path=Path(old['path'])/'events.csv';path.write_text('existing basketball',encoding='utf-8');before=path.read_bytes()
        self.app.create_sports_project(config());self.assertEqual(path.read_bytes(),before)

    def test_report_serialization_keeps_names_and_blocks_script_closing(self):
        from src.image_generator import _write_template
        data={'language':'zh','config':config(),'report':analyze(config(),[]),'selected_player':None,'logo_uri':'','logos':{},'players':[],'teams':[]}
        data['config']['name']='</script><script>window.bad=true</script>'
        target=Path(self.temp.name)/'report.html';_write_template('sports_report.html',target,data)
        self.assertNotIn('window.bad=true</script>',target.read_text())


if __name__=='__main__':unittest.main()
