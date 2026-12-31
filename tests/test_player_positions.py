"""Roles remain optional metadata and never alter identity, timing or scoring."""
import copy
import json
import tempfile
import unittest
import uuid
from pathlib import Path
from src.player_positions import catalog, label
from src.sports import analyze, validate_config
from src import sports_store as store
from src.image_generator import _apply_player_positions
from tests.test_sports import config
from tests.test_sport_modes import conditions


class PlayerPositionsTest(unittest.TestCase):
    def test_catalog_is_sport_specific_and_blank_is_blank(self):
        self.assertEqual(set(catalog()), {'basketball','football','volleyball','badminton','tabletennis','tennis'})
        for sport, spec in catalog().items():
            self.assertEqual(label(sport, ''), '')
            self.assertEqual(len(spec['options']),len(dict(spec['options'])))
        self.assertEqual(label('basketball','PG'),'控球后卫')
        self.assertEqual(label('football','GK'),'门将')
        self.assertNotIn('PG',dict(catalog()['tennis']['options']))

    def test_positions_validate_without_rewriting_old_configs(self):
        for sport in catalog():
            if sport=='basketball':continue
            old=config(sport)
            self.assertEqual(validate_config(old),old)
            new=copy.deepcopy(old)
            new['teams']['A']['positions']={'同名':catalog()[sport]['options'][0][0]}
            self.assertEqual(validate_config(new)['teams']['A']['positions'],new['teams']['A']['positions'])
            new['teams']['A']['positions']={'同名':''}
            self.assertEqual(validate_config(new)['teams']['A']['positions'],{})
            for invalid in [{'不存在':'GK'},{'同名':'NOT_A_POSITION'},{'同名':True},[]]:
                new['teams']['A']['positions']=invalid
                with self.assertRaises(ValueError):validate_config(new)

    def test_metadata_update_preserves_events_clock_and_creation_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            original=config()
            data=store.create(d,original)
            data=store.mutate(d,dict(action='add',revision=data['revision'],request_id=str(uuid.uuid4()),event=dict(code='goal',side='A',player='同名',video='1.mp4',video_time=12,period=2,clock=700,location={'x':.8,'y':.3})),['1.mp4'])
            before=copy.deepcopy(data)
            data=store.mutate(d,dict(action='positions',revision=data['revision'],request_id=str(uuid.uuid4()),positions={'A':{'同名':'GK'},'B':{'同名':'ST'}}))
            self.assertEqual(data['events'],before['events'])
            self.assertEqual(data['anchors'],before['anchors'])
            self.assertEqual(data['creation_config'],original)
            report=store.response(data)['analysis']
            people={(p['side'],p['name']):p for p in report['players']}
            self.assertEqual(people['A','同名']['position'],'门将')
            self.assertEqual(people['B','同名']['position'],'中锋')
            self.assertEqual(report['score'],[1,0])
            exported=json.loads(store.files(d,data)['match_config.json'])
            self.assertEqual(exported['teams']['A']['positions'],{'同名':'GK'})
            data=store.mutate(d,dict(action='positions',revision=data['revision'],request_id=str(uuid.uuid4()),positions={'A':{},'B':{}}))
            self.assertTrue(all(not p['position'] for p in store.response(data)['analysis']['players']))

    def test_rotation_fixture_keeps_global_team_roles(self):
        from src.sport_modes import fixture_report, summarize
        c=conditions('football')
        for side in c['teams']:c['teams'][side]['positions']={c['teams'][side]['players'][0]:'GK' if side=='C' else 'ST'}
        with tempfile.TemporaryDirectory() as d:
            data=store.create(d,c)
            data=store.mutate(d,dict(action='new_game',revision=data['revision'],request_id=str(uuid.uuid4()),sides=['C','A']))
            report=store.response(data)
            for key in ['analysis','session_analysis']:
                p=next(p for p in report[key]['players'] if p['side']=='C')
                self.assertEqual(p['position'],'门将')

    def test_basketball_same_names_do_not_share_positions(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);p.joinpath('project.json').write_text(json.dumps({'team_names':{'A':'红队','B':'蓝队'},'roster_snapshot':{'A':[{'name':'1#同名','position':'PG'}],'B':[{'name':'1#同名','position':'C'}]}}))
            players=[{'球队名':'红队','球员名':'1#同名'},{'球队名':'蓝队','球员名':'1#同名'},{'球队名':'红队','球员名':'未选位置'}]
            _apply_player_positions(players,p,{})
            self.assertEqual([v['player_position'] for v in players],['控球后卫','中锋',''])
            self.assertEqual([v['球员名'] for v in players],['1#同名','1#同名','未选位置'])
