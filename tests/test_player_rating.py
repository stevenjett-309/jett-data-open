import unittest,json,re,copy
from pathlib import Path
from src.player_rating import calculate,radar_for,FIELDS
class RatingProposalChecks(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.data=json.loads((Path(__file__).parent/'fixtures/rating_match.json').read_text());cls.row=cls.data['player']
 def test_synthetic_record(self):
  r=calculate(self.row);self.assertEqual(r['rating'],8.2);self.assertEqual(r['eff'],24);self.assertEqual(r['contribution'],16)
 def test_same_points_different_contributions(self):
  p=copy.deepcopy(self.row)
  for k in ['篮板','前板','后板','助攻','抢断','盖帽']:p[k]=0
  self.assertLess(calculate(p)['rating'],calculate(self.row)['rating'])
 def test_turnovers_reduce_rating(self):
  p=dict(self.row,失误=2);self.assertLess(calculate(p)['rating'],calculate(self.row)['rating'])
 def test_missed_shots_reduce_rating(self):
  p=dict(self.row);p['2分出手']+=5;self.assertLess(calculate(p)['rating'],calculate(self.row)['rating'])
 def test_dnp_not_five_points(self):
  p={k:0 for k in FIELDS};self.assertIsNone(calculate(p)['rating'])
 def test_missing_stats_not_zero(self):
  p=dict(self.row);del p['助攻'];self.assertIsNone(calculate(p)['rating'])
 def test_invalid_counts_rejected(self):
  p=dict(self.row);p['2分命中']=99;self.assertIsNone(calculate(p)['rating'])
 def test_plus_minus_missing_vs_real_zero(self):
  p=dict(self.row,正负值=0)
  self.assertIsNone(calculate(p,'run')['plus_minus']);self.assertEqual(calculate(p,'friendly')['plus_minus'],0)
  p['正负值']='';self.assertIsNone(calculate(p,'friendly')['plus_minus'])
 def test_valid_zero_rating_is_not_missing(self):
  p={k:0 for k in FIELDS};p["2分出手"]=50
  r=calculate(p);self.assertEqual(r["rating"],0);self.assertEqual(r["status"],"ok")
 def test_no_fake_percentile_for_single_person(self):
  self.assertTrue(all(a['index'] is None for a in radar_for(self.row,[self.row])))
 def test_axes_are_finite_percentiles(self):
  axes=radar_for(self.row,self.data['players']);self.assertTrue(all(0<=a['index']<=100 for a in axes));self.assertTrue(all(a['peer_count']==8 for a in axes))
 def test_small_shooting_sample_does_not_get_perfect_finishing(self):
  p={k:0 for k in FIELDS};p.update({'得分':2,'2分命中':1,'2分出手':1})
  r=calculate(p);self.assertTrue(r['small_sample']);self.assertLess(r['axes_raw']['finishing'],1);self.assertGreater(r['axes_raw']['security'],0)
if __name__=='__main__':unittest.main()
