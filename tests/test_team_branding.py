import base64,hashlib,json,struct,tempfile,unittest,zlib
from pathlib import Path
from src.team_branding import mutate,response,render_logos,png_bytes

def sample_png(color=(255,90,31,255)):
 def chunk(tag,data):return struct.pack('>I',len(data))+tag+data+struct.pack('>I',zlib.crc32(tag+data)&0xffffffff)
 raw=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',2,2,8,6,0,0,0))+chunk(b'IDAT',zlib.compress((b'\x00'+bytes(color)*2)*2))+chunk(b'IEND',b'')
 return 'data:image/png;base64,'+base64.b64encode(raw).decode()
class TeamBrandingTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.p=self.root/'match';self.p.mkdir();self.support=self.root/'support';self.names={'A':'红队','B':'蓝队'}
  for name in ['events.csv','events.json','match_config.json','project.json']:(self.p/name).write_text('{}')
  self.before={p.name:p.read_bytes() for p in self.p.iterdir()}
 def save(self,**kw):return mutate(self.p,self.support,self.names,{'action':'upload','team':'A','data_url':sample_png(),'save_library':True,**kw})
 def test_upload_keeps_events_and_config_unchanged(self):
  result=self.save();self.assertTrue(result['teams']['A']['data_url']);self.assertFalse(result['teams']['B']['data_url']);self.assertEqual(len(result['library']),1)
  self.assertEqual(self.before,{name:(self.p/name).read_bytes() for name in self.before});self.assertIn('红队',render_logos(self.p,self.names))
 def test_profile_reuse_is_a_match_snapshot(self):
  result=self.save();other=self.root/'other';other.mkdir();mutate(other,self.support,self.names,{'team':'B','action':'select','profile':result['library'][0]['id']})
  original=response(other,self.support,self.names)['teams']['B']['data_url'];self.save(data_url=sample_png((0,40,255,255)))
  self.assertEqual(original,response(other,self.support,self.names)['teams']['B']['data_url'])
 def test_remove_and_library_delete_do_not_remove_other_snapshots(self):
  r=self.save();self.save(team='B');mutate(self.p,self.support,self.names,{'team':'A','action':'remove'})
  self.assertTrue(response(self.p,self.support,self.names)['teams']['B']['data_url'])
  mutate(self.p,self.support,self.names,{'team':'A','action':'delete_profile','profile':r['library'][0]['id']});self.assertTrue(response(self.p,self.support,self.names)['teams']['B']['data_url'])
 def test_missing_asset_falls_back_without_blocking_output(self):
  self.save()
  for p in (self.p/'assets/team-logos').iterdir():p.unlink()
  self.assertTrue(response(self.p,self.support,self.names)['teams']['A']['missing']);self.assertEqual(render_logos(self.p,self.names),{})
 def test_corruption_rejected(self):
  for url in ['data:image/svg+xml;base64,AAAA','data:image/png;base64,not base64',sample_png()[:-4]+'AAAA']:
   with self.subTest(url=url[:30]),self.assertRaises(ValueError):png_bytes(url)
 def test_wrong_team_is_rejected(self):
  with self.assertRaises(ValueError):self.save(team='Z')
 def test_project_switch_is_rejected(self):
  from desktop_app import AppState
  state=AppState();state.current_project=self.p;state.support_root=self.support
  with self.assertRaisesRegex(ValueError,'切换'):state.team_branding({'project':str(self.root/'other')})
 def test_templates_copy_profile_assets_to_future_team_slots(self):
  r=self.save();identity=r['library'][0]['id']
  from src.match_presets import conditions
  c=conditions({'systemType':'pickup','teamCount':6,'teamLogoProfiles':{'C':identity}})
  self.assertEqual(c['teamLogoProfiles'],{'C':identity})
  mutate(self.p,self.support,self.names,{'action':'template','profiles':c['teamLogoProfiles']})
  self.assertTrue(render_logos(self.p,{'C':'new name'})['new name'])
 def test_invalid_template_reference_is_rejected_without_partial_change(self):
  r=self.save();before=(self.p/'.jett/team-branding.json').read_bytes()
  with self.assertRaises(ValueError):mutate(self.p,self.support,self.names,{'action':'template','profiles':{'B':r['library'][0]['id'],'C':'missing'}})
  self.assertEqual(before,(self.p/'.jett/team-branding.json').read_bytes())
  from src.match_presets import conditions
  with self.assertRaises(ValueError):conditions({'systemType':'pickup','teamLogoProfiles':{'A':'../file'}})
if __name__=='__main__':unittest.main()
