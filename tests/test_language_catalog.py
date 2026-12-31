import json,re,unittest,subprocess
from pathlib import Path
from src.localization import CATALOG,LANGUAGE_CONFIG,LANGUAGES,EVENT_FIELDS,SHOT_PREFIXES,localize_event_value,normalize_event_value
from src.preferences import validate_settings
ROOT=Path(__file__).resolve().parents[1]
class LanguageCatalogTest(unittest.TestCase):
    def test_all_registered_languages_have_every_phrase_and_placeholders(self):
        self.assertEqual(len(LANGUAGES),10)
        for key,values in CATALOG.items():
            self.assertEqual(set(values),LANGUAGES,key)
            for code,value in values.items():
                self.assertTrue(value.strip(),(key,code))
                self.assertEqual(re.findall(r'\{[^}]+\}',value),re.findall(r'\{[^}]+\}',key),(key,code))
    def test_preferences_accept_all_languages_without_changing_other_settings(self):
        for code in LANGUAGES:
            settings=validate_settings({'language':code,'font_scale':1.2,'theme':'dark','bindings':{'confirm':'KeyX'}})
            self.assertEqual(settings['language'],code);self.assertEqual(settings['theme'],'dark');self.assertEqual(settings['bindings']['confirm'],'KeyX')
        with self.assertRaises(ValueError):validate_settings({'language':'not-supported'})
    def test_shot_coordinates_round_trip_in_every_language(self):
        for code in LANGUAGES:
            for colon in [':','：']:
                value=SHOT_PREFIXES[code]+colon+'36.3,36'
                self.assertEqual(normalize_event_value(value,'Description'),'投篮点:36.3,36')
                self.assertEqual(localize_event_value(value,'Description','zh'),'投篮点:36.3,36')
                self.assertEqual(localize_event_value('投篮点:36.3,36','Description',code),SHOT_PREFIXES[code]+':36.3,36')
    def test_browser_and_backend_csv_labels_and_values_are_identical(self):
        script="""const fs=require('fs'),vm=require('vm');const body={nodeType:1,tagName:'BODY',matches:()=>false,hasAttribute:()=>false,childNodes:[]};const c={window:{alert(){},confirm(){},prompt(){}},document:{body,documentElement:{}},Node:{TEXT_NODE:3,ELEMENT_NODE:1},MutationObserver:class{observe(){}}};vm.createContext(c);for(const file of ['assets/locales.js','assets/i18n.js'])vm.runInContext(fs.readFileSync(file,'utf8'),c);const rows=[['名字保持中文','张三','1 - 0:01','2分球出手','进球','','投篮点:36.3,36']];const result={};for(const code of Object.keys(c.window.JETT_LANGUAGE_CONFIG)){c.window.JETTI18n.applyLanguage(code);result[code]={csv:c.window.JETTI18n.eventsCSV(rows,code),location:c.window.JETTI18n.normalizeValue(c.window.JETT_LANGUAGE_CONFIG[code].shot_prefix+':36.3,36'),lang:c.document.documentElement.lang};}process.stdout.write(JSON.stringify(result));"""
        import csv,io
        values=json.loads(subprocess.check_output(['node','-e',script],cwd=ROOT,text=True))
        for code,result in values.items():
            rows=list(csv.reader(io.StringIO(result['csv'])))
            self.assertEqual(rows[0],EVENT_FIELDS[code]);self.assertEqual(rows[1][0:2],['名字保持中文','张三'])
            self.assertEqual(rows[1][3],localize_event_value('2分球出手','Event',code));self.assertEqual(rows[1][4],localize_event_value('进球','Info',code));self.assertEqual(result['location'],'投篮点:36.3,36');self.assertEqual(result['lang'],LANGUAGE_CONFIG[code]['locale'])
    def test_numeric_player_names_do_not_corrupt_score_or_time(self):
        script="""const fs=require('fs'),vm=require('vm');const c={window:{alert(){},confirm(){},prompt(){}}};vm.createContext(c);for(const f of ['assets/locales.js','assets/i18n.js'])vm.runInContext(fs.readFileSync(f,'utf8'),c);const m=c.window.JETTI18n;m.setNames(['1','2','3','4','5','6','7','8','9','0','张三']);const input=['96','101','4 - 23 : 42','最终比分 致敬威少 96 - 101 曼巴精神','张三 20分'];for(const lang of Object.keys(c.window.JETT_LANGUAGE_CONFIG)){for(const value of input){const result=m.translate(value,lang);if(result.includes('§'))throw Error(result);if(value==='96'&&result!=='96')throw Error(result);if(value==='4 - 23 : 42'&&result!==value)throw Error(result);if(!result.includes(value==='101'?'101':value==='96'?'96':''))throw Error(result);}}process.stdout.write('ok');"""
        self.assertEqual(subprocess.check_output(['node','-e',script],cwd=ROOT,text=True),'ok')
    def test_overlapping_and_punctuation_names_remain_unchanged(self):
        script="""const fs=require('fs'),vm=require('vm');const c={window:{alert(){},confirm(){},prompt(){}}};vm.createContext(c);for(const f of ['assets/locales.js','assets/i18n.js'])vm.runInContext(fs.readFileSync(f,'utf8'),c);const m=c.window.JETTI18n;m.setNames(['Team A','Team','A+B','球员1','1','0']);for(const name of ['Team A','A+B','球员1']){const result=m.translate(name+' 篮板 10','en');if(!result.startsWith(name+' ')||!result.endsWith(' 10')||result.includes('§')||result.includes('篮板'))throw Error(result);}process.stdout.write('ok');"""
        self.assertEqual(subprocess.check_output(['node','-e',script],cwd=ROOT,text=True),'ok')
