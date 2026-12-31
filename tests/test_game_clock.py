import copy,tempfile,unittest
from pathlib import Path
import pandas as pd
from src.event_schema import EVENT_COLUMNS
from src.game_clock import apply_bindings,verified_intervals
from src.stats_engine import compute_stats
from src.video_generator import _clip_events
from src.time_mapping import apply_standardized_time_mapping


def fixture(layout='whole',quarters=4):
 rows=[];entries=[];segments=[];periods={}
 def add(row,period,elapsed,segment,seconds,initial=False):
  rows.append(row);entries.append({'id':str(len(rows)),'row':row[:],'period':period,'elapsed':elapsed,'verified':elapsed is not None,'segment_id':segment,'video_seconds':seconds,'initial':initial})
 for p in range(1,quarters+1):
  name='whole.mp4' if layout=='whole' else f'q{p}.mp4';start=(p-1)*1200 if layout=='whole' else 0
  sid=f'{p}a';segments.append({'id':sid,'video':name,'period':p,'video_start':start,'start_elapsed':0,'order':0,'gap_confirmed':True})
  periods[str(p)]={'started':True,'end_elapsed':600,'lineups':{'A':[f'A{i}' for i in range(1,6)],'B':[f'B{i}' for i in range(1,6)]}}
  for t in 'AB':
   for i in range(1,6):add([t,'',f'{p} - 0 : 0','换人','',f'{t}{i}',''],p,0,sid,start,True)
  add(['A','A1',f'{p} - 4 : 0','2分球出手','进球','',''],p,None,sid,start+240)
  # Video elapsed 10 min corresponds to only 3 min of official time.
  add(['A','A1',f'{p} - 10 : 0','换人','','A6',''],p,180,sid,start+600)
  add(['A','A6',f'{p} - 11 : 0','3分球出手','进球','',''],p,None,sid,start+660)
  if layout=='parts':
   sid=f'{p}b';name=f'q{p}-part2.mp4';start=-600
   segments.append({'id':sid,'video':name,'period':p,'video_start':0,'start_elapsed':200,'order':1,'gap_confirmed':True})
   # The previous sub stays bound to the first file. A6's score is in part 2.
   entries[-1].update(segment_id=sid,video_seconds=60)
  add(['A','',f'{p} - 20 : 0','计时结束','1200','',''],p,600,sid,start+1200)
 cfg={'game':{'recording_scope':'friendly','quarters':quarters,'total_time':quarters*10,'clock_mode':'countup','stats_time_basis':'official_clock','clock_timeline':{'version':1,'events':entries,'segments':segments,'periods':periods}}}
 return pd.DataFrame(rows,columns=EVENT_COLUMNS),cfg

class GameClockTests(unittest.TestCase):
 def test_exact_minutes_are_identical_for_whole_quarters_and_parts(self):
  all_results=[]
  for layout in ['whole','quarters','parts']:
   frame,cfg=fixture(layout);report=verified_intervals(frame,cfg);self.assertTrue(report['ready'],report['issues']);self.assertTrue(report['plus_minus_ready'],report['issues'])
   self.assertEqual(report['minutes']['A','A1'],720);self.assertEqual(report['minutes']['A','A6'],1680)
   self.assertEqual(sum(v for (t,p),v in report['minutes'].items() if t=='A'),12000)
   self.assertEqual(sum(v for (t,p),v in report['minutes'].items() if t=='B'),12000)
   result=compute_stats(frame,cfg).player_stats.set_index('球员名')
   self.assertEqual(result.loc['A1','上场时间'],'12:00');self.assertEqual(result.loc['A6','上场时间'],'28:00')
   self.assertEqual(result.loc['A1','正负值'],8);self.assertEqual(result.loc['A6','正负值'],12)
   all_results.append((report['minutes'],report['plus_minus']))
  self.assertEqual(all_results[0],all_results[1]);self.assertEqual(all_results[1],all_results[2])
 def test_missing_calibration_is_pending_never_proportional(self):
  frame,cfg=fixture(quarters=1);cfg['game']['clock_timeline']['events'][11]['verified']=False
  result=compute_stats(frame,cfg).player_stats
  self.assertTrue((result['上场时间']=='待核实').all());self.assertTrue(result['上场秒'].isna().all());self.assertEqual(result['得分'].sum(),5)
 def test_unresolved_gap_and_missing_segment_confirmation_block_minutes(self):
  frame,cfg=fixture('parts',1);cfg['game']['clock_timeline']['periods']['1']['gap_unresolved']=True
  self.assertFalse(verified_intervals(frame,cfg)['ready'])
 def test_changed_row_cannot_inherit_neighbour_clock(self):
  frame,cfg=fixture(quarters=1);frame.loc[11,'Time']='1 - 9 : 0';self.assertFalse(verified_intervals(frame,cfg)['ready'])
 def test_calibration_edit_does_not_move_clips(self):
  frame,cfg=fixture('parts',1)
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp)
   for segment in cfg['game']['clock_timeline']['segments']:(root/segment['video']).write_bytes(b'video fixture')
   before=[(v.source_video.name,v.computed_second) for v in _clip_events(root,frame,cfg)]
   cfg['game']['clock_timeline']['events'][11]['elapsed']=150
   after=[(v.source_video.name,v.computed_second) for v in _clip_events(root,frame,cfg)]
   self.assertEqual(before,after);self.assertIn(('q1.mp4',240),before);self.assertIn(('q1-part2.mp4',60),before)
 def test_missing_original_video_does_not_fall_back_to_wrong_file(self):
  frame,cfg=fixture('parts',1)
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);(root/'wrong.mp4').write_bytes(b'wrong');self.assertEqual(_clip_events(root,frame,cfg),[])
 def test_game_clock_does_not_use_legacy_proportional_mapping(self):
  frame,cfg=fixture(quarters=1);mapped=apply_standardized_time_mapping(frame,cfg)
  self.assertNotIn('mapped_absolute_seconds',mapped);self.assertEqual(mapped.loc[11,'game_clock'],'3:00');self.assertEqual(mapped.loc[11,'video_time'],'600.0')
 def test_clock_reversal_and_invalid_rotation_are_rejected(self):
  frame,cfg=fixture(quarters=1)
  # A second swap happens later on video but the official clock goes backwards.
  row=['A','A6','1 - 12 : 0','换人','','A1',''];frame.loc[len(frame)]=row
  cfg['game']['clock_timeline']['events'].append({'id':'later','row':row,'period':1,'elapsed':100,'verified':True,'segment_id':'1a','video_seconds':720})
  self.assertFalse(verified_intervals(frame,cfg)['ready'])
 def test_incomplete_period_keeps_counts_and_pending_minutes(self):
  frame,cfg=fixture(quarters=1);del cfg['game']['clock_timeline']['periods']['1']['end_elapsed'];result=compute_stats(frame,cfg).player_stats
  self.assertEqual(result['得分'].sum(),5);self.assertTrue((result['上场时间']=='待核实').all())
 def test_late_sub_repair_cannot_change_confirmed_clocks(self):
  from src.data_audit import audit_frame
  frame,cfg=fixture(quarters=1);before=frame.copy();_,audit=audit_frame(frame,cfg,repair=True)
  self.assertFalse(any(c.get('inferred') for c in audit['changes']));pd.testing.assert_frame_equal(frame,before)
 def test_segment_gap_requires_confirmation_even_without_legacy_flag(self):
  frame,cfg=fixture('parts',1);cfg['game']['clock_timeline']['segments'][1]['gap_confirmed']=False
  self.assertFalse(verified_intervals(frame,cfg)['ready'])
 def test_fractional_official_clock_is_not_truncated(self):
  frame,cfg=fixture(quarters=1);cfg['game']['clock_timeline']['events'][11]['elapsed']=180.5
  self.assertFalse(verified_intervals(frame,cfg)['ready'])
 def test_score_curve_preserves_sequence_across_reset_video_time(self):
  from src.match_preview import build_preview
  frame,cfg=fixture('parts',1);frame.loc[12,'Time']='1 - 1 : 0';cfg['game']['clock_timeline']['events'][12]['row'][2]='1 - 1 : 0'
  preview=build_preview(frame.values.tolist(),cfg,{})
  self.assertTrue(preview['sequence_axis']);self.assertEqual([p['points'] for p in preview['timeline'] if p.get('points')],[2,3]);self.assertTrue(preview['clock_quality']['ready'])
 def test_anchor_conflict_is_not_silently_sorted_away(self):
  frame,cfg=fixture('parts',1);cfg['game']['clock_timeline']['segments'][1]['start_elapsed']=100
  self.assertFalse(verified_intervals(frame,cfg)['ready'])
 def test_generation_snapshot_keeps_duplicate_basenames_separate(self):
  from unittest.mock import patch
  import json
  from desktop_app import AppState
  frame,cfg=fixture('parts',1);cfg['game']['clock_timeline']['segments'][0]['video']='same.mp4';cfg['game']['clock_timeline']['segments'][1]['video']='videos/same.mp4'
  cfg['game']['period_to_video']={'1':'videos/same.mp4'}
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);state=AppState();state.data_root=root/'matches';state.support_root=root/'support';state.registry_path=state.support_root/'projects.json';state.create_project('snapshot')
   project=state.current_project;state.sync({'events_csv':frame.to_csv(index=False),'match_config':cfg,'metadata':{'systemType':'friendly'}})
   (project/'videos').mkdir(exist_ok=True);(project/'same.mp4').write_bytes(b'root video');(project/'videos/same.mp4').write_bytes(b'second video')
   state.dependency_status=lambda:{k:{'ok':True,'items':{'pandas':True}} for k in ['python','python_packages','node','playwright','chromium','ffmpeg','ffprobe']}
   state.audit=lambda:{'audit':{'issues':[],'version':'qa','delivery':{k:True for k in ['statistics','advanced','images','video']}}}
   with patch('desktop_app.threading.Thread') as worker:
    state.start_generation({'images':False,'video':True});snapshot=worker.call_args.kwargs['args'][3]
    from src.media_paths import resolve_media
    first=resolve_media(snapshot,snapshot/'same.mp4');second=resolve_media(snapshot,snapshot/'videos/same.mp4')
    self.assertEqual(first.read_bytes(),b'root video');self.assertEqual(second.read_bytes(),b'second video')
    clips=_clip_events(snapshot,frame,cfg);self.assertEqual([c.source_video for c in clips],[first,second])
if __name__=='__main__':unittest.main()
