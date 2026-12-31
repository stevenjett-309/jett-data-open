"""Source-quality export policy and reuse of clips across team/player highlights."""
import json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from src.sports_video import probe_video,render_segment
from src.sports_outputs import highlights


def media(**video):
    return {'streams':[{'codec_type':'video','codec_name':'hevc','width':3840,'height':2160,'avg_frame_rate':'60000/1001',
                        'r_frame_rate':'60000/1001','pix_fmt':'yuv420p10le','color_primaries':'bt2020',
                        'color_transfer':'arib-std-b67','color_space':'bt2020nc','color_range':'tv',**video}],
            'format':{'duration':'60'}}


def spec(**video):
    with patch('src.sports_video._find_binary',return_value=Path('/ffprobe')),patch('src.sports_video.subprocess.run',return_value=SimpleNamespace(stdout=json.dumps(media(**video)))):
        return probe_video(Path('/source.mov'))


class SportsVideoTest(unittest.TestCase):
    def test_probe_keeps_4k_fractional_fps_and_hdr(self):
        s=spec();self.assertEqual((s['width'],s['height'],s['fps']),(3840,2160,'60000/1001'));self.assertTrue(s['high']);self.assertEqual(s['colors'],('bt2020','arib-std-b67','bt2020nc','tv'))
        self.assertEqual(s['timescale']%60000,0)
    def test_zero_average_rate_falls_back_to_nominal_and_orientation_is_display_size(self):
        s=spec(avg_frame_rate='0/0',r_frame_rate='60/1',side_data_list=[{'rotation':-90}]);self.assertEqual((s['width'],s['height'],s['fps']),(2160,3840,'60'))
    def test_variable_frame_rate_cannot_overflow_mov_timescale(self):
        s=spec(avg_frame_rate='174578291/5820398');self.assertEqual(s['fps'],'174578291/5820398');self.assertLessEqual(s['timescale'],2147483647)
    def test_dolby_vision_and_raw_cannot_silently_lose_source_information(self):
        for video in [{'side_data_list':[{'side_data_type':'DOVI configuration record'}]},{'codec_name':'prores_raw'}]:
            with self.subTest(video=video),self.assertRaises(ValueError):spec(**video)
    def test_high_depth_render_has_no_downscale_or_forced_fps(self):
        s=spec()
        with patch('src.sports_video.subprocess.run') as run:render_segment('/ffmpeg',Path('/source.mov'),Path('/out.mp4'),12.25,8,s)
        command=run.call_args.args[0];self.assertNotIn('-vf',command);self.assertNotIn('-r',command);self.assertEqual(command[command.index('-pix_fmt')+1],'yuv420p10le');self.assertIn('libx265',command);self.assertIn('arib-std-b67',command);self.assertIn('passthrough',command)
    def test_prores_preserves_original_compressed_frames_and_alpha(self):
        s=spec(codec_name='prores',profile='4444',pix_fmt='yuva444p12le')
        with patch('src.sports_video.subprocess.run') as run:render_segment('/ffmpeg',Path('/source.mov'),Path('/out.mov'),12.25,8,s)
        command=run.call_args.args[0];self.assertEqual(command[command.index('-c')+1],'copy');self.assertNotIn('-pix_fmt',command);self.assertLess(command.index('-i'),command.index('-ss'))
    def run_export(self,extra_video=False,fail=False):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);root=Path(self.tmp.name);a=root/'a.mp4';a.write_bytes(b'original A');b=root/'b.mp4';b.write_bytes(b'original B')
        data={'config':{'sport':'football','recording_mode':'match','teams':{'A':{'name':'A'},'B':{'name':'B'}}},'events':[{'video':'a','code':'goal','side':'A','player':'P','video_time':20}]}
        if extra_video:data['events'].append({'video':'b','code':'goal','side':'A','player':'P','video_time':30})
        one=spec(pix_fmt='yuv420p',width=1920,height=1080);two=spec(width=3840,height=2160)
        def probe(source):return one if source==a else two
        def render(ffmpeg,source,target,start,duration,metadata):
            target.write_bytes(b'clip')
            if fail:raise RuntimeError('encode failed')
        def concat(ffmpeg,pieces,manifest,target,metadata):target.write_bytes(b''.join(p.read_bytes() for p in pieces))
        with patch('src.sports_video.probe_video',side_effect=probe),patch('src.sports_video.render_segment',side_effect=render) as renderer,patch('src.sports_video.concatenate',side_effect=concat),patch('imageio_ffmpeg.get_ffmpeg_exe',return_value='/ffmpeg'):
            if fail:
                with self.assertRaises(RuntimeError):highlights(root,data,lambda name:a if name=='a' else b)
                items=[]
            else:items=highlights(root,data,lambda name:a if name=='a' else b)
        self.assertEqual(a.read_bytes(),b'original A');self.assertEqual(b.read_bytes(),b'original B');self.assertFalse(list((root/'output').rglob('part_*')))
        return root,items,renderer
    def test_same_event_is_encoded_once_for_team_and_player(self):
        root,items,renderer=self.run_export();self.assertEqual(len(items),2);self.assertEqual(renderer.call_count,1)
        self.assertEqual(renderer.call_args.args[3:5],(15,8))
    def test_mixed_1080p_and_4k_stay_in_separate_files_without_reducing_quality(self):
        root,items,renderer=self.run_export(extra_video=True);self.assertEqual(len(items),4);self.assertEqual(renderer.call_count,2)
        self.assertEqual({c.args[5]['width'] for c in renderer.call_args_list},{1920,3840})
    def test_encoding_failure_cleans_partial_files(self):
        self.run_export(fail=True)
