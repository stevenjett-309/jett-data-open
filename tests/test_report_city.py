"""Offline city decorations stay optional and cannot change sports data or layout."""
import copy
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch
from src.preferences import validate_charts
from src.report_city import catalog, artwork, validate
from src.image_generator import _write_template

ROOT=Path(__file__).resolve().parents[1]

class ReportCityTests(unittest.TestCase):
    def test_ten_unique_bundled_safe_vector_assets(self):
        cities=catalog()['cities']
        self.assertEqual([c['name'] for c in cities],['上海','北京','深圳','重庆','广州','苏州','成都','杭州','武汉','南京'])
        self.assertEqual(len({c['id'] for c in cities}),10)
        geometries=[]
        for c in cities:
            svg=artwork(c['id']);root=ET.fromstring(svg)
            self.assertEqual(root.get('viewBox'),'0 0 420 102')
            for e in root.iter():
                self.assertIn(e.tag.split('}')[-1],{'svg','g','title','path','line','circle','ellipse','rect','polyline','polygon'})
                self.assertFalse(any(k.startswith('on') or k.endswith('href') for k in e.attrib))
            geometries.append([e.get('d') for e in root.iter() if e.tag.endswith('path')])
        self.assertEqual(len({json.dumps(g) for g in geometries}),10)

    def test_detailed_landmarks_share_the_same_palette_in_settings_and_reports(self):
        for city in catalog()['cities']:
            with self.subTest(city=city['id']):
                root=ET.fromstring(artwork(city['id']))
                landmarks={g.attrib['data-landmark']: g for g in root.iter() if 'data-landmark' in g.attrib}
                self.assertEqual(set(landmarks),set(city['landmarks']))
                for name,group in landmarks.items():
                    self.assertTrue(len(group),name)
                widths={float(e.attrib['stroke-width']) for e in root.iter() if 'stroke-width' in e.attrib}
                self.assertGreaterEqual(len(widths),3)
                fills={e.get('fill') for e in root.iter() if e.get('fill')}
                self.assertEqual(fills,{'none','currentColor'})
        css=(ROOT/'assets/report_city.css').read_text()
        self.assertNotIn('non-scaling-stroke',css)
        self.assertNotIn('stroke-width:',css)

    def test_blank_default_and_invalid_ids(self):
        self.assertEqual(validate_charts({})['city'],'')
        self.assertEqual(artwork(''),'')
        for value in [None,False,[],{},'unknown','../shanghai','shanghai.svg','https://example.com']:
            with self.subTest(value=value),self.assertRaises(ValueError):validate_charts({'city':value})
        settings={'style':'neon','city':'shanghai','overrides':{'team_report':'arena'}}
        self.assertEqual(validate_charts(validate_charts(settings)),validate_charts(settings))

    def test_only_charts_opt_in_without_mutating_input_or_cover(self):
        with tempfile.TemporaryDirectory() as d:
            for template in ['match_report','team_report','player_card','sports_report','sports_activity','sports_showcase']:
                data={'visual_styles':{'city':'shanghai'},'players':[{'球员名':'完整姓名','球队名':'完整球队名'}]}
                before=copy.deepcopy(data);p=Path(d)/(template+'.html');_write_template(template+'.html',p,data);html=p.read_text()
                self.assertEqual(data,before)
                self.assertIn('id="jettReportCity"',html);self.assertIn('report_city.js',html);self.assertIn('report_city.css',html)
                self.assertNotIn('http://www.google',html)
            p=Path(d)/'cover.html';_write_template('highlight_cover.html',p,{'visual_styles':{'city':'shanghai'}})
            self.assertNotIn('id="jettReportCity"',p.read_text())
            p=Path(d)/'blank.html';_write_template('player_card.html',p,{})
            self.assertNotIn('report_city.js',p.read_text())

    def test_preferences_roundtrip_city_reset_preserves_other_fields(self):
        from desktop_app import AppState
        with tempfile.TemporaryDirectory() as d,patch.dict('os.environ',{'JETT_SUPPORT_ROOT':d+'/support','JETT_DATA_ROOT':d+'/matches'}):
            state=AppState();first=state.update_settings({'language':'ja','theme':'dark','font_scale':1.2,'player':{'width':70},'charts':{'style':'candy','overrides':{'team_report':'arena'},'city':'shanghai'}})
            second=state.settings();self.assertEqual(first,second)
            second['charts']['city']='beijing';saved=state.update_settings(second)
            self.assertEqual(saved['charts']['city'],'beijing');self.assertEqual(saved['player'],first['player']);self.assertEqual(saved['bindings'],first['bindings']);self.assertEqual(saved['appearance'],first['appearance'])
            saved['charts']['city']='';self.assertEqual(state.update_settings(saved)['charts']['city'],'')

    def test_gallery_invalidates_on_city_and_city_asset_changes(self):
        from src.chart_gallery import fingerprint
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);project=root/'match';project.mkdir();(project/'events.csv').write_text('Team,Player\n')
            app=root/'app';(app/'assets/cities').mkdir(parents=True);art=app/'assets/cities/shanghai.svg';art.write_text('v1')
            blank={'charts':{'city':''}};settings={'charts':{'city':'shanghai'}}
            a=fingerprint(project,blank,app);b=fingerprint(project,settings,app);self.assertNotEqual(a,b)
            art.write_text('v2');self.assertNotEqual(b,fingerprint(project,settings,app));self.assertEqual(a,fingerprint(project,blank,app))
