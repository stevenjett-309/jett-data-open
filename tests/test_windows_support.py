import io,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import pandas as pd
import desktop_app
from src.media_paths import resolve_media,references
from src.video_generator import _source_video_for_row,_resolved_period_videos
from src.windows_dialogs import choose


class WindowsReferencesTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve()
        self.env=patch.dict(os.environ,{'JETT_DATA_ROOT':str(self.root/'library'),'JETT_SUPPORT_ROOT':str(self.root/'support')});self.env.start();self.addCleanup(self.env.stop)
        self.app=desktop_app.AppState();self.project=Path(self.app.create_project('Windows 中文比赛')['path']);self.source=self.root/'原录像.mov';self.source.write_bytes(b'original-media-data')
    def link(self):
        with patch('desktop_app.sys.platform','win32'),patch.object(Path,'symlink_to',side_effect=AssertionError('No symlink privileges required')):
            result=self.app.import_video_paths(self.project,[self.source],'reference')
        self.assertEqual(result['errors'],[]);return result
    def test_windows_reference_does_not_copy_or_symlink_video(self):
        self.link();self.assertEqual(list((self.project/'videos').iterdir()),[])
        row=self.app.project_summary()['videos'][0];self.assertEqual(row['relative_path'],'videos/原录像.mov');self.assertTrue(row['available']);self.assertEqual(row['storage'],'reference')
        self.assertEqual(self.app.video_path(row['relative_path'],str(self.project)),self.source);self.assertEqual(self.source.read_bytes(),b'original-media-data')
    def test_reference_reopen_and_duplicate_selection(self):
        self.link();again=self.link();self.assertEqual(again['skipped'],['原录像.mov'])
        self.app.activate(self.project);self.assertTrue(self.app.project_summary()['videos'][0]['available'])
    def test_missing_reference_remains_visible_and_rejects_playback(self):
        self.link();self.source.unlink();row=self.app.project_summary()['videos'][0];self.assertFalse(row['available'])
        with self.assertRaises(ValueError):self.app.video_path(row['relative_path'],str(self.project))
    def test_upload_cannot_overwrite_a_virtual_reference(self):
        self.link();result=self.app.import_video(io.BytesIO(b'new'),3,'原录像.mov');self.assertEqual(result['name'],'原录像_2.mov')
        self.assertEqual(self.app.video_path('videos/原录像.mov',str(self.project)).read_bytes(),b'original-media-data')
    def test_time_mapping_resolves_virtual_source_and_keeps_shared_video_identity(self):
        self.link();config={'game':{'period_to_video':{'1':'videos/原录像.mov','2':'videos/原录像.mov'}},'video':{'strict_period_mapping':True}}
        row=pd.Series({'Team':'A','Player':'P','Time':'1 - 0:10','Event':'2分球出手','Info':'进球'})
        self.assertEqual(_source_video_for_row(self.project,row,config),self.source)
        self.assertEqual(_resolved_period_videos(self.project,config),{'1':self.source,'2':self.source})
    def test_generation_snapshot_resolves_links_without_user_data_changes(self):
        stage=self.root/'stage';(stage/'.jett').mkdir(parents=True);(stage/'.jett/media-links.json').write_text(json.dumps({'videos/1.mov':str(self.source)}))
        self.assertEqual(resolve_media(stage,stage/'videos/1.mov'),self.source)
        self.assertFalse((stage/'videos/1.mov').exists());self.assertEqual(self.source.read_bytes(),b'original-media-data')
    def test_unregistered_path_cannot_be_streamed(self):
        self.link()
        with self.assertRaises(ValueError):self.app.video_path('../原录像.mov',str(self.project))
    def test_reference_aliases_cannot_escape_the_project(self):
        values={'video_imports':{'../evil.mp4':{'mode':'reference','source':str(self.source)}}}
        self.assertEqual(references(self.project,values),{})
    def test_windows_picker_dispatch(self):
        with patch('desktop_app.sys.platform','win32'),patch('src.windows_dialogs.choose',return_value=[str(self.source)]) as dialog:
            self.assertEqual(desktop_app._choose_logo_file(),self.source);self.assertEqual(desktop_app._choose_video_sources('files'),[self.source]);self.assertEqual(desktop_app._choose_chart_destination(),self.source)
        self.assertEqual([c.args[0] for c in dialog.call_args_list],['logo','videos','folder'])


class WindowsDialogProtocolTest(unittest.TestCase):
    def test_script_types_ignore_registry_associations(self):
        handler=object.__new__(desktop_app.JettHandler)
        with patch('desktop_app.mimetypes.guess_type',return_value=('text/plain',None)):
            self.assertEqual(handler.guess_type('assets/home.js'),'text/javascript')
            self.assertEqual(handler.guess_type('assets/home.css'),'text/css')
    def test_unregistered_desktop_cannot_open_a_pipe(self):
        with patch.dict(os.environ,{'JETT_DIALOG_PIPE':'../bad','JETT_DIALOG_TOKEN':'secret'}),patch('builtins.open') as opened:
            with self.assertRaises(ValueError):choose('logo','上传 Logo')
            opened.assert_not_called()
    def test_utf8_paths_and_cancellation(self):
        for reply,expected in [(b'{"paths":null}\n',None),(json.dumps({'paths':['C:/比赛/队标.png']},ensure_ascii=False).encode()+b'\n',['C:/比赛/队标.png'])]:
            stream=io.BytesIO(reply)
            class Connection:
                def __enter__(self):return self
                def __exit__(self,*args):pass
                def write(self,raw):self.request=json.loads(raw)
                def readline(self,*args):return reply
            connection=Connection()
            with patch.dict(os.environ,{'JETT_DIALOG_PIPE':'jett-test','JETT_DIALOG_TOKEN':'test-token'}),patch('builtins.open',return_value=connection):
                self.assertEqual(choose('logo','上传 Logo'),expected);self.assertEqual(connection.request['prompt'],'上传 Logo')


class PortableDownloadTest(unittest.TestCase):
    def test_exfat_fallback_preserves_bytes_and_never_overwrites(self):
        from src.chart_gallery import _exclusive_image_copy
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'source.png';target=Path(tmp)/'下载.png';source.write_bytes(b'original PNG')
            with patch('src.chart_gallery.os.link',side_effect=OSError('hard links unsupported')):
                _exclusive_image_copy(source,target);self.assertEqual(target.read_bytes(),source.read_bytes())
                with self.assertRaises(FileExistsError):_exclusive_image_copy(source,target)
            self.assertEqual(target.read_bytes(),b'original PNG')
