import copy,csv,json,tempfile,unittest
from pathlib import Path
from src.event_schema import EVENT_COLUMNS
from src.game_clock import legacy_video_targets,reconcile_bindings,verified_intervals
from test_game_clock import fixture

class ClockReconciliationTests(unittest.TestCase):
 def test_saved_boundary_confirms_numeric_end_after_csv_round_trip(self):
  frame,cfg=fixture(quarters=1);doc=cfg['game']['clock_timeline'];end=doc['events'][-1]
  doc['periods']['1']['end_video']={'segment_id':'1a','video_seconds':1200}
  end['row'][4]=1200;end['verified']=False;end['elapsed']=None
  before=copy.deepcopy(cfg);fixed=reconcile_bindings(cfg,frame.values.tolist())
  self.assertEqual(cfg,before);self.assertTrue(fixed['game']['clock_timeline']['events'][-1]['verified'])
  self.assertEqual(fixed['game']['clock_timeline']['events'][-1]['elapsed'],600)
  self.assertTrue(verified_intervals(frame,fixed)['ready'])
  self.assertEqual(fixed,reconcile_bindings(fixed,frame.values.tolist()))
 def test_changed_end_does_not_inherit_boundary(self):
  frame,cfg=fixture(quarters=1);doc=cfg['game']['clock_timeline'];doc['periods']['1']['end_video']={'segment_id':'1a','video_seconds':1200}
  doc['events'][-1]['verified']=False;frame.iloc[-1,4]='1190'
  self.assertFalse(reconcile_bindings(cfg,frame.values.tolist())['game']['clock_timeline']['events'][-1]['verified'])
 def test_original_video_target_is_independent_of_new_official_anchor(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);(root/'imported').mkdir()
   rows=[['','','2 - 0 : 0','计时开始','0','2',''],['A','A1','2 - 0 : 26','换人','','A6','']]
   with (root/'imported/raw.csv').open('w') as f:
    w=csv.writer(f);w.writerow(EVENT_COLUMNS);w.writerows(rows)
   (root/'imported/raw.json').write_text(json.dumps({'game':{'video_time_mode':'separate','period_to_video':{'2':'2.mp4'}}}))
   document={'legacy_import':{'csv':'raw.csv','config':'raw.json'},'video_imports':{'2.mp4':{'folder_relative':'2.mp4'}}}
   cfg={'game':{'stats_time_basis':'official_clock','period_video_start_seconds':{'2':18},'clock_timeline':{'version':1,'periods':{'2':{}},'segments':[{'id':'p2','period':2,'video':'videos/2.mp4','video_start':18}], 'events':[{'row':r[:],'period':2,'verified':False,'elapsed':None,'video_seconds':None} for r in rows]}}}
   before=(root/'imported/raw.csv').read_bytes();targets=legacy_video_targets(root,rows,cfg,document)
   self.assertEqual(targets[1]['start'],26)
   fixed=reconcile_bindings(cfg,rows,targets);item=fixed['game']['clock_timeline']['events'][1]
   self.assertEqual(item['video_seconds'],26);self.assertFalse(item['verified']);self.assertIsNone(item['elapsed'])
   edited=copy.deepcopy(rows);edited[1][1]='Edited';self.assertIsNone(legacy_video_targets(root,edited,cfg,document)[1])
   self.assertEqual((root/'imported/raw.csv').read_bytes(),before)
 def test_end_frame_anchor_repaired_only_with_matching_confirmed_start(self):
  row=['','','4 - 0 : 0','计时开始','18','4','']
  cfg={'game':{'stats_time_basis':'official_clock','period_video_start_seconds':{'4':18.09},'clock_timeline':{'version':1,'periods':{'4':{'end_video':{'segment_id':'s','video_seconds':1428}}},'segments':[{'id':'s','period':4,'video_start':1428}], 'events':[{'row':row,'period':4,'elapsed':0,'verified':True,'video_seconds':18.09,'segment_id':'s'}]}}}
  self.assertEqual(reconcile_bindings(cfg,[row])['game']['clock_timeline']['segments'][0]['video_start'],18.09)
  bad=copy.deepcopy(cfg);bad['game']['clock_timeline']['events'][0]['verified']=False
  self.assertEqual(reconcile_bindings(bad,[row])['game']['clock_timeline']['segments'][0]['video_start'],1428)
  bad=copy.deepcopy(cfg);bad['game']['period_video_start_seconds']['4']=20
  self.assertEqual(reconcile_bindings(bad,[row])['game']['clock_timeline']['segments'][0]['video_start'],1428)

if __name__=='__main__':unittest.main()
