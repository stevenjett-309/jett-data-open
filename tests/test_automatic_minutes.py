import copy,tempfile,unittest
from pathlib import Path
from test_game_clock import fixture
from src.game_clock import verified_intervals,video_coordinate
from src.stats_engine import compute_stats
from src.match_preview import build_preview


def automatic_fixture(layout='whole',quarters=1):
 frame,cfg=fixture(layout,quarters);cfg['game']['stats_time_basis']='video_estimated';doc=cfg['game']['clock_timeline']
 for p in range(1,quarters+1):
  ends=[e for e in doc['events'] if e['period']==p and e['row'][3]=='计时结束']
  doc['periods'][str(p)]['end_video']={k:ends[-1][k] for k in ['segment_id','video_seconds']}
  # The uninterrupted selected footage is 20 minutes per 10 minute period.
  for s in doc['segments']:
   if s['period']==p and s['order']==0:s['video_duration']=600 if layout=='parts' else p*1200 if layout=='whole' else 1200
 for i,e in enumerate(doc['events']):
  if e['row'][3]=='换人' and not e.get('initial'):e['verified']=False;e['elapsed']=None
  # Carry the actual five through the break; old repeated initial declarations
  # and copied per-period lineup snapshots must not reset the rotation.
  if e['period']%2==0:
   if frame.iloc[i,3]=='换人' and frame.iloc[i,1]=='A1':frame.iloc[i,1]='A6';frame.iloc[i,5]='A1'
   elif frame.iloc[i,1]=='A1':frame.iloc[i,1]='A6'
   elif frame.iloc[i,1]=='A6':frame.iloc[i,1]='A1'
   e['row']=frame.iloc[i].tolist()
 return frame,cfg

class AutomaticMinutesTests(unittest.TestCase):
 def test_period_boundaries_and_unverified_subs_are_sufficient(self):
  frame,cfg=automatic_fixture();before=copy.deepcopy(cfg);report=verified_intervals(frame,cfg)
  self.assertTrue(report['ready'],report['issues']);self.assertTrue(report['estimated']);self.assertTrue(report['plus_minus_ready'])
  self.assertEqual(report['minutes']['A','A1'],300);self.assertEqual(report['minutes']['A','A6'],300)
  for team in 'AB':self.assertEqual(sum(v for (t,n),v in report['minutes'].items() if t==team),3000)
  self.assertEqual(before,cfg)
 def test_continuous_quarter_and_split_files_produce_same_minutes(self):
  reports=[]
  for layout in ['whole','quarters','parts']:
   frame,cfg=automatic_fixture(layout);q=verified_intervals(frame,cfg);self.assertTrue(q['ready'],q['issues']);reports.append(q['minutes'])
  self.assertEqual(reports[0],reports[1]);self.assertEqual(reports[1],reports[2])
 def test_initial_lineup_is_not_reset_at_every_period(self):
  frame,cfg=automatic_fixture(quarters=2);q=verified_intervals(frame,cfg);self.assertTrue(q['ready'],q['issues'])
  self.assertEqual(q['minutes']['A','A1'],600);self.assertEqual(q['minutes']['A','A6'],600)
  for team in 'AB':self.assertEqual(sum(v for (t,n),v in q['minutes'].items() if t==team),6000)
 def test_missing_end_still_preserves_counting_data(self):
  frame,cfg=automatic_fixture();del cfg['game']['clock_timeline']['periods']['1']['end_video'];r=compute_stats(frame,cfg)
  self.assertTrue((r.player_stats['上场时间']=='待核实').all());self.assertEqual(r.player_stats['得分'].sum(),5)
 def test_invalid_rotation_is_reviewable_and_correction_recomputes(self):
  frame,cfg=automatic_fixture();frame.iloc[11,1]='Wrong';cfg['game']['clock_timeline']['events'][11]['row']=frame.iloc[11].tolist()
  self.assertFalse(verified_intervals(frame,cfg)['ready'])
  frame.iloc[11,1]='A1';cfg['game']['clock_timeline']['events'][11]['row']=frame.iloc[11].tolist()
  self.assertTrue(verified_intervals(frame,cfg)['ready'])
 def test_missing_intermediate_file_extent_is_not_guessed(self):
  frame,cfg=automatic_fixture('parts');del cfg['game']['clock_timeline']['segments'][0]['video_duration']
  self.assertFalse(verified_intervals(frame,cfg)['ready'])
 def test_estimate_never_moves_clip_coordinates_or_claims_official_clock(self):
  frame,cfg=automatic_fixture();item=cfg['game']['clock_timeline']['events'][11];before=video_coordinate(frame.iloc[11],cfg)
  item['verified']=True;item['elapsed']=42
  self.assertEqual(verified_intervals(frame,cfg)['minutes']['A','A1'],300);self.assertEqual(video_coordinate(frame.iloc[11],cfg),before)
  p=build_preview(frame.values.tolist(),cfg,{})
  self.assertTrue(p['clock_quality']['estimated']);self.assertNotIn('估算',p['clock_quality']['note']);self.assertFalse(p['advanced_error'])
  self.assertNotIn('上场时间口径',[r[0] for r in p['overview']['rows']]);self.assertFalse(p['sequence_axis'])
 def test_score_timeline_uses_confirmed_boundaries_and_computes_lead_duration(self):
  from src.image_generator import _score_timeline
  timelines=[]
  for layout in ['whole','quarters','parts']:
   frame,cfg=automatic_fixture(layout);r=compute_stats(frame,cfg);timeline=_score_timeline(r,cfg)
   self.assertFalse(timeline['sequence_axis']);self.assertEqual(timeline['total_seconds'],600)
   scores=[v for v in timeline['points'] if v['event_points']]
   self.assertEqual(scores[0]['absolute_seconds'],120);self.assertEqual(scores[1]['absolute_seconds'],330)
   self.assertEqual(scores[0]['label'],'Q1 02:00');self.assertEqual(timeline['lead_durations']['A'],480)
   self.assertEqual(timeline['final_scores'],{'A':5,'B':0});timelines.append(timeline['points'])
  self.assertEqual(timelines[0],timelines[1]);self.assertEqual(timelines[1],timelines[2])
 def test_clip_generation_uses_identical_original_coordinates(self):
  from src.video_generator import _clip_events
  frame,cfg=automatic_fixture('parts')
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp)
   for segment in cfg['game']['clock_timeline']['segments']:(root/segment['video']).write_bytes(b'fixture')
   before=copy.deepcopy(cfg);before['game']['stats_time_basis']='official_clock'
   targets=lambda c:[(clip.source_video.name,clip.computed_second) for clip in _clip_events(root,frame,c)]
   self.assertEqual(targets(before),targets(cfg));self.assertEqual(len(targets(cfg)),2)
 def test_row_edit_cannot_inherit_stale_binding(self):
  frame,cfg=automatic_fixture();frame.iloc[11,2]='1 - 9 : 0';self.assertFalse(verified_intervals(frame,cfg)['ready'])
 def test_image_exports_keep_original_footer_and_symbol_only_brand(self):
  from src.image_generator import _shared_context,_write_template
  frame,cfg=automatic_fixture();result=compute_stats(frame,cfg)
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);shared=_shared_context(root,result,cfg);self.assertTrue(shared['brand']['logo_uri'].endswith('jett-symbol.svg'))
   target=root/'report.html';_write_template('player_card.html',target,shared)
   self.assertNotIn('上场时间按录像占比折算',target.read_text());self.assertIn('数据由 JETT DATA 提供',target.read_text());self.assertNotIn('class="brand-sub">DATA REPORT',target.read_text())

if __name__=='__main__':unittest.main()
