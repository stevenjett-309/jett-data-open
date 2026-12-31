from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import desktop_app


class VideoImportTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = patch.dict(os.environ, {
            "JETT_DATA_ROOT": str(self.root / "matches"),
            "JETT_SUPPORT_ROOT": str(self.root / "support"),
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.state = desktop_app.AppState()
        self.project = Path(self.state.create_project("视频验收")["path"])
        self.source = self.root / "网盘下载" / "第一节.mp4"
        self.source.parent.mkdir()
        self.source.write_bytes(bytes(range(256)) * 32)

    def test_copy_collision_repeat_and_original_preserved(self):
        other = self.root / "另一文件夹" / self.source.name
        other.parent.mkdir()
        other.write_bytes(b"different video")
        result = self.state.import_video_paths(self.project, [self.source, other], "copy")
        self.assertEqual(result["imported"], ["第一节.mp4", "第一节_2.mp4"])
        self.assertEqual((self.project / "videos/第一节.mp4").read_bytes(), self.source.read_bytes())
        again = self.state.import_video_paths(self.project, [self.source], "copy")
        self.assertEqual(again["skipped"], ["第一节.mp4"])
        self.assertEqual(len(again["project"]["videos"]), 2)
        self.assertTrue(self.source.is_file())

    def test_reference_missing_and_copy_after_reference(self):
        result = self.state.import_video_paths(self.project, [self.source], "reference")
        video = result["project"]["videos"][0]
        self.assertEqual(video["storage"], "reference")
        self.assertEqual((self.project / video["relative_path"]).is_symlink(), os.name != 'nt')
        self.assertEqual(self.state.video_path(video['relative_path'],str(self.project)).resolve(),self.source.resolve())
        copied = self.state.import_video_paths(self.project, [self.source], "copy")
        self.assertEqual(copied["imported"], ["第一节_2.mp4"])
        self.source.unlink()
        videos = self.state.project_summary()["videos"]
        self.assertFalse(next(v for v in videos if v["storage"] == "reference")["available"])
        self.assertTrue(next(v for v in videos if v["storage"] == "copy")["available"])
        with self.assertRaisesRegex(ValueError, "原视频"):
            self.state.video_path(video["relative_path"], str(self.project))

    def test_folder_recursion_filter_and_cancel(self):
        nested = self.source.parent / "第二节"
        nested.mkdir()
        (nested / "录像.MOV").write_bytes(b"video")
        (nested / "说明.txt").write_text("ignored")
        with patch.object(desktop_app, "_choose_video_sources", return_value=[self.source.parent]):
            result = self.state.choose_videos("folder", "reference", str(self.project))
        self.assertEqual(len(result["imported"]), 2)
        with patch.object(desktop_app, "_choose_video_sources", return_value=None):
            self.assertTrue(self.state.choose_videos("files", "copy", str(self.project))["cancelled"])
        with self.assertRaisesRegex(ValueError, "比赛已变化"):
            self.state.choose_videos("files", "copy", "/wrong")

    def test_partial_failure_does_not_lose_successful_imports(self):
        result = self.state.import_video_paths(self.project, [self.source, self.root / "missing.mp4"], "copy")
        self.assertEqual(len(result["imported"]), 1)
        self.assertEqual(len(result["errors"]), 1)
        with patch.object(desktop_app.shutil, "copyfile", side_effect=OSError("disk full")):
            other = self.root / "other.mp4"
            other.write_bytes(b"other")
            result = self.state.import_video_paths(self.project, [other], "copy")
        self.assertEqual(len(result["errors"]), 1)
        self.assertFalse(list((self.project / "videos").glob("*.part")))

    def test_legacy_upload_does_not_overwrite_broken_reference(self):
        self.state.import_video_paths(self.project, [self.source], "reference")
        self.source.unlink()
        result = self.state.import_video(io.BytesIO(b"new"), 3, "第一节.mp4")
        self.assertEqual(result["name"], "第一节_2.mp4")
        self.assertEqual((self.project / "videos/第一节.mp4").is_symlink(), os.name != 'nt')
        self.assertFalse(next(v for v in self.state.project_summary()['videos'] if v['relative_path']=='videos/第一节.mp4')['available'])

    def test_stream_auth_range_and_path_boundaries(self):
        self.state.import_video_paths(self.project, [self.source], "reference")
        with patch.object(desktop_app, "STATE", self.state):
            server = desktop_app.ThreadingHTTPServer(("127.0.0.1", 0), desktop_app.JettHandler)
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                base = "http://127.0.0.1:%d/api/project/video-content?" % server.server_port
                query = dict(name="videos/第一节.mp4", project=str(self.project), token=self.state.token)
                address = base + urlencode(query)
                with urlopen(Request(address, headers={"Range": "bytes=5-15"})) as response:
                    self.assertEqual(response.status, 206)
                    self.assertEqual(response.headers["Content-Range"], "bytes 5-15/8192")
                    self.assertEqual(response.read(), self.source.read_bytes()[5:16])
                with urlopen(Request(address, headers={"Range": "bytes=-10"})) as response:
                    self.assertEqual(response.read(), self.source.read_bytes()[-10:])
                with self.assertRaises(HTTPError) as error:
                    urlopen(Request(address, headers={"Range": "bytes=99999-"}))
                self.assertEqual(error.exception.code, 416)
                for change, status in [({"token": "wrong"}, 403), ({"name": "../project.json"}, 404), ({"project": "/other"}, 404)]:
                    with self.assertRaises(HTTPError) as error:
                        urlopen(base + urlencode(dict(query, **change)))
                    self.assertEqual(error.exception.code, status)
                self.source.unlink()
                with self.assertRaises(HTTPError) as error:
                    urlopen(address)
                self.assertEqual(error.exception.code, 404)
            finally:
                server.shutdown()
                worker.join()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
