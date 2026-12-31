import json
from pathlib import Path
import tempfile
import unittest

from src.playback_proxy import PlaybackProxyManager


class PlaybackProxyTest(unittest.TestCase):
    def test_cache_is_readable_without_starting_work_and_changes_with_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'original.mov';source.write_bytes(b'original')
            manager=PlaybackProxyManager(root/'cache')
            self.assertEqual(manager.status(source)['status'],'idle')
            self.assertFalse(manager.root.exists())
            key,video,metadata=manager.paths(source);manager.root.mkdir()
            video.write_bytes(b'playback copy');metadata.write_text(json.dumps({'duration':100,'basis':3}))
            self.assertEqual(manager.status(source),{'status':'ready','duration':100,'basis':3,'progress':100})
            self.assertEqual(manager.ready_path(source),video)
            source.write_bytes(b'a changed source')
            self.assertNotEqual(key,manager.paths(source)[0])
            self.assertEqual(manager.status(source)['status'],'idle')
            self.assertEqual(source.read_bytes(),b'a changed source')

    def test_partial_file_is_never_a_ready_video(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'source.mp4';source.write_bytes(b'original')
            manager=PlaybackProxyManager(root/'cache');_,video,metadata=manager.paths(source);manager.root.mkdir()
            video.with_suffix('.partial.mp4').write_bytes(b'unfinished')
            self.assertEqual(manager.status(source)['status'],'idle')
            with self.assertRaises(ValueError):manager.ready_path(source)
            manager.close()
            self.assertEqual(manager.status(source,start=True)['status'],'idle')
