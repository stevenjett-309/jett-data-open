import csv,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from desktop_app import AppState
from src.event_schema import EVENT_COLUMNS
from src.load_events import load_events
from src.stats_engine import compute_stats
from src.image_generator import generate_images
import main

ROOT=Path(__file__).resolve().parents[1]
DEPS={k:{'ok':True} for k in ['python','python_packages','node','playwright','chromium','ffmpeg','ffprobe']};DEPS['python_packages']['items']={'pandas':True}
class OutputSelectionTests(unittest.TestCase):
    def state(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);root=Path(temp.name);state=AppState();state.data_root=root/'matches';state.support_root=root/'support';state.registry_path=state.support_root/'projects.json';state.create_project('无视频测试')
        state.sync({'events_csv':'Team,Player,Time,Event,Info,Object,Description\n,,1 - 0 : 0,计时开始,,1,\nA,p,1 - 0 : 10,2分球出手,进球,,\n','match_config':{'match_mode':'run','game':{'team_a_name':'A','period_to_video':{'1':'1.mov'}},'output':{'generate_images':True,'generate_video':True}},'metadata':{'systemType':'pickup','teamAName':'A'},'roster':{'A':[{'name':'p','displayName':'p'}]}})
        state.dependency_status=lambda:DEPS
        return state
    def test_timer_video_reference_is_not_a_player_and_does_not_block_images(self):
        state=self.state();before=(state.current_project/'events.csv').read_bytes();report=state.audit({'action':'scan'})['audit'];self.assertTrue(report['delivery']['statistics']);self.assertTrue(report['delivery']['images']);self.assertFalse(report['delivery']['video']);self.assertFalse(any(i['code']=='roster_identity' for i in report['issues']));self.assertEqual((state.current_project/'events.csv').read_bytes(),before)
    def test_real_unknown_player_still_blocks_stats(self):
        state=self.state();path=state.current_project/'events.csv';path.write_text(path.read_text().replace('A,p,1 - 0 : 10','A,unknown,1 - 0 : 10'));report=state.audit({'action':'scan'})['audit'];self.assertFalse(report['delivery']['images']);self.assertTrue(any(i['code']=='roster_identity' for i in report['issues']))
    def test_charts_only_with_no_videos_or_ffmpeg_runs_in_snapshot(self):
        state=self.state();deps={k:dict(v) for k,v in DEPS.items()};deps['ffmpeg']={'ok':False};deps['ffprobe']={'ok':False};state.dependency_status=lambda:deps
        before=(state.current_project/'match_config.json').read_bytes()
        with patch('desktop_app.threading.Thread') as thread:
            state.start_generation({'images':True,'video':False});args=thread.call_args.kwargs['args'];command,_,_,snapshot,_=args;config=json.loads((snapshot/'match_config.json').read_text());self.assertNotEqual(snapshot,state.current_project);self.assertTrue(config['output']['generate_images']);self.assertFalse(config['output']['generate_video']);self.assertIn('--images',command);self.assertNotIn('--video',command)
        self.assertEqual((state.current_project/'match_config.json').read_bytes(),before)
    def test_highlights_only_does_not_inherit_old_chart_flag(self):
        state=self.state();video=state.current_project/'1.mov';video.write_bytes(b'placeholder');state.audit=lambda:{'audit':{'issues':[],'delivery':{'statistics':True,'advanced':True,'images':True,'video':True},'version':'qa'}}
        with patch('desktop_app.threading.Thread') as thread:
            state.start_generation({'images':False,'video':True});args=thread.call_args.kwargs['args'];command,_,_,snapshot,_=args;config=json.loads((snapshot/'match_config.json').read_text());self.assertFalse(config['output']['generate_images']);self.assertTrue(config['output']['generate_video']);self.assertNotIn('--images',command);self.assertIn('--video',command)
    def test_missing_video_blocks_only_requested_highlights(self):
        state=self.state()
        with self.assertRaisesRegex(ValueError,'视频'):state.start_generation({'images':False,'video':True})
        self.assertFalse(state.job['running'])
    def test_charts_do_not_call_cover_background_or_render_covers(self):
        match=ROOT/'matches/demo_phase1';config=json.loads((match/'match_config.json').read_text());result=compute_stats(load_events(match/'events.csv'),config)
        with tempfile.TemporaryDirectory() as tmp,patch('src.image_generator._highlight_cover_backgrounds',side_effect=AssertionError('Chart generation touched video')),patch('src.image_generator._render_pngs') as render:
            generate_images(Path(tmp),result,config,include_covers=False);tasks=render.call_args.args[0];self.assertTrue(tasks);self.assertFalse(any('highlight_covers' in str(t['output']) for t in tasks))
    def test_video_only_pipeline_renders_covers_not_stat_charts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'match_config.json').write_text(json.dumps({'match_mode':'run','output':{'generate_images':False,'generate_video':False}}));(root/'events.csv').write_text('Team,Player,Time,Event,Info,Object,Description\nA,p,1 - 0 : 10,2分球出手,进球,,\n')
            from src.preflight import PreflightReport
            with patch('main.run_preflight',return_value=PreflightReport()),patch('main.generate_images',return_value=root/'output/images') as image,patch('main.generate_highlights') as video:
                main.run_match(root,force_video=True);self.assertTrue(image.call_args.kwargs['only_covers']);video.assert_called_once()
