"""UI vocabulary is complete in every supported language; event identity stays canonical."""
import json,re,subprocess,unittest
from pathlib import Path
from html.parser import HTMLParser
from src.localization import CATALOG,LANGUAGES,translate
from src.sports import catalog,SPORTS
from src.player_positions import catalog as positions
ROOT=Path(__file__).resolve().parents[1]

class SportsLocalizationTests(unittest.TestCase):
 def test_sports_groups_modes_and_positions_have_all_ten_languages(self):
  labels=['团队运动','球拍运动','篮球','足球','排球','羽毛球','乒乓球','网球']
  for profile in catalog():
   labels += [profile['name'],*[m['label'] for m in profile['recording_modes']],*[m['description'] for m in profile['recording_modes']],*[e[1] for e in profile['events']],*[m[1] for m in profile['metrics']]]
  for spec in positions().values():labels += [spec['title'],spec['hint'],*[label for code,label in spec['options']]]
  for label in labels:
   self.assertTrue(label in CATALOG,label);self.assertEqual(set(CATALOG[label]),LANGUAGES,label)
   self.assertTrue(all(CATALOG[label].values()))
 def test_entire_sports_page_static_copy_is_registered(self):
  class Parser(HTMLParser):
   def handle_data(inner,text):
    if re.search('[\u4e00-\u9fff]',text):
     value=text.strip()
     if value.startswith('JETT DATA'):value=value.split(' · ')[-1]
     self.assertTrue(value in CATALOG,value)
  Parser().feed((ROOT/'sports.html').read_text())
 def test_sports_browser_and_python_catalogs_match(self):
  data=json.loads((ROOT/'assets/sports-locales.json').read_text());script=(ROOT/'assets/sports-locales.js').read_text()
  self.assertEqual(json.loads(script.split(', ',1)[1].rsplit(');',1)[0]),data)
  for key,values in data.items():self.assertEqual(CATALOG[key],values)
 def test_script_order_in_home_recorder_and_exports(self):
  root=(ROOT/'JETT篮球数据系统.html').read_text();page=(ROOT/'sports.html').read_text()
  for html in [root,page]:
   self.assertLess(html.index('/assets/locales.js'),html.index('/assets/sports-locales.js'))
   self.assertLess(html.index('/assets/sports-locales.js'),html.index('/assets/i18n.js'))
  self.assertIn('sports-locales.js',(ROOT/'src/image_generator.py').read_text())
  self.assertIn('applyLanguage(boot.settings?.language',(ROOT/'assets/sports-workspace.js').read_text())
 def test_contextual_terms_do_not_change_basketball_or_english_sport_names(self):
  self.assertEqual(translate('足球进球','en'),'Goal')
  self.assertEqual(translate('进球','en'),'Made')
  self.assertEqual(translate('足球抢断','en'),'Tackle')
  self.assertEqual(translate('足球中锋','en'),'Striker')
  for code in LANGUAGES:
   self.assertEqual(translate('FOOTBALL / VOLLEYBALL / TABLETENNIS',code),'FOOTBALL / VOLLEYBALL / TABLETENNIS')
 def test_browser_translation_matches_backend_and_preserves_numeric_names(self):
  script="""const fs=require('fs'),vm=require('vm');const c={window:{alert(){},confirm(){},prompt(){}}};vm.createContext(c);for(const f of ['assets/locales.js','assets/sports-locales.js','assets/i18n.js'])vm.runInContext(fs.readFileSync(f,'utf8'),c);const m=c.window.JETTI18n;m.setNames(['球队[ALL]','个人表现','1']);const result={};for(const lang of Object.keys(c.window.JETT_LANGUAGE_CONFIG)){result[lang]=['足球','团队运动','个人表现','双队比赛','单打','足球进球','足球抢断','FOOTBALL'].map(s=>m.translate(s,lang));const text=m.translate('球队[ALL] 1 篮板 12',lang);if(!text.startsWith('球队[ALL] 1 ')||!text.endsWith(' 12'))throw Error(text);}process.stdout.write(JSON.stringify(result));"""
  result=json.loads(subprocess.check_output(['node','-e',script],cwd=ROOT,text=True))
  for lang,values in result.items():self.assertEqual(values,[translate(s,lang) for s in ['足球','团队运动','个人表现','双队比赛','单打','足球进球','足球抢断','FOOTBALL']])
