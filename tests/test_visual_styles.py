import json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from src.preferences import validate_settings,validate_charts,VISUAL_CATALOG
from src.image_generator import _write_template,_shared_context
from src.stats_engine import compute_stats
from src.load_events import load_events
ROOT=Path(__file__).resolve().parents[1]
class VisualStyleTests(unittest.TestCase):
    def test_existing_profiles_preserve_controls_and_default_classic(self):
        value=validate_settings({'theme':'dark','language':'ja','player':{'width':70},'bindings':{'confirm':'KeyX'}})
        self.assertEqual(value['charts']['style'],'classic');self.assertEqual(value['appearance']['preset'],'default');self.assertEqual(value['bindings']['confirm'],'KeyX');self.assertEqual(value['player']['width'],70)
    def test_invalid_style_and_color_are_rejected(self):
        for value in [{'appearance':{'accent':'red'}},{'appearance':{'preset':'<script>'}},{'charts':{'style':'unknown'}},{'charts':{'overrides':{'player_card':'../file'}}}]:
            with self.subTest(value=value),self.assertRaises(ValueError):validate_settings(value)
    def test_per_picture_override_and_classic_are_independent(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'out.html';settings={'style':'candy','overrides':{'player_card':'arena','highlight_cover':'classic'}}
            _write_template('player_card.html',p,{'visual_styles':settings});s=p.read_text();self.assertIn('data-report-style="arena"',s);self.assertIn('--visual-accent:#111111',s)
            _write_template('highlight_cover.html',p,{'visual_styles':settings});self.assertNotIn('data-report-style=',p.read_text())
    def test_all_picture_kinds_support_all_styles_without_changing_data(self):
        with tempfile.TemporaryDirectory() as folder:
            for style in VISUAL_CATALOG['styles']:
                for kind in VISUAL_CATALOG['kinds']:
                    p=Path(folder)/(kind+'.html');data={'visual_styles':{'style':style['id']},'scoreline':'A 52 : B 53'};before=json.dumps(data)
                    _write_template(kind+'.html',p,data);self.assertEqual(json.dumps(data),before);self.assertIn('A 52 : B 53',p.read_text())
                    if style['id']!='classic':self.assertIn('data-report-style="'+style['id']+'"',p.read_text())
    def test_cover_sports_treatment_survives_global_palette(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / 'cover.html'
            _write_template('highlight_cover.html', p, {'visual_styles': {'style': 'arena'}})
            html = p.read_text()
            self.assertIn('data-report-style="arena"', html)
            self.assertNotIn('id="jett-report-style"', html)
            self.assertIn('cover_sports.js', html)
            self.assertIn('jett-symbol.svg', html)

    def test_generation_snapshot_style_wins_over_match_config(self):
        match=ROOT/'matches/demo_phase1';config=json.loads((match/'match_config.json').read_text());config.setdefault('output',{})['visual_styles']={'style':'candy'};result=compute_stats(load_events(match/'events.csv'),config)
        with patch.dict(os.environ,{'JETT_VISUAL_STYLES':json.dumps({'style':'arena','overrides':{'player_card':'neon'}})}):data=_shared_context(match,result,config)
        self.assertEqual(data['visual_styles']['style'],'arena');self.assertEqual(data['visual_styles']['overrides']['player_card'],'neon');self.assertEqual(config['output']['visual_styles']['style'],'candy')
    def test_preferences_round_trip_including_per_picture_styles(self):
        from desktop_app import AppState
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,{'JETT_SUPPORT_ROOT':folder+'/support','JETT_DATA_ROOT':folder+'/matches'}):
            state=AppState();saved=state.update_settings({'appearance':{'preset':'custom','accent':'#224499','background':'#f0f4ff','surface':'#ffffff'},'charts':{'style':'arena','overrides':{'player_card':'candy'}}});self.assertEqual(AppState().settings(),saved)
