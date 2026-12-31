"""Exercise the desktop analytics routes with a real loopback HTTP server."""
import json
import os
import runpy
import sys
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlencode


class AnalyticsHTTPTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        # desktop_app creates STATE at import time and probes both roots.
        # Give even those probes temporary paths without replacing a running STATE.
        with patch.dict(os.environ, JETT_DATA_ROOT=str(root / "games"),
                        JETT_SUPPORT_ROOT=str(root / "support")), patch.object(sys, "dont_write_bytecode", True):
            app = runpy.run_path(str(Path(__file__).resolve().parents[1] / "desktop_app.py"))
        self.state = app["STATE"]
        self.addCleanup(self.state.playback_proxies.close)
        self.project = self.state.data_root / "蓝队 & 橙队"
        self.active = self.state.data_root / "记录中"
        self.other = root / "外部项目"
        self.content = bytes(range(256)) * 2
        for directory in (self.project, self.active, self.other):
            (directory / "videos").mkdir(parents=True)
            (directory / "project.json").write_text(json.dumps({"name": directory.name}), encoding="utf-8")
            (directory / "videos/第一节.mp4").write_bytes(self.content if directory == self.project else b"other")
        (self.project / "events.csv").write_text(
            "Team,Player,Time,Event,Info,Object,Description,VideoTime\n"
            "蓝队,林,1 - 0:02,2分球出手,进球,,,2.125\n", encoding="utf-8-sig")
        (self.project / "match_config.json").write_text(
            json.dumps({"game": {"period_to_video": {"1": "videos/第一节.mp4"}}}), encoding="utf-8")
        self.state.current_project = self.active
        self.before = self.snapshot()

        self.server = app["JettHTTPServer"](("127.0.0.1", 0), app["JettHandler"])
        worker = threading.Thread(target=self.server.serve_forever, args=(.01,), daemon=True)
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(worker.join, 3)
        self.addCleanup(self.server.shutdown)

    def snapshot(self):
        return {p: (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                for directory in (self.state.data_root, self.other) for p in directory.rglob("*")}

    def tearDown(self):
        self.assertEqual(self.state.current_project, self.active)
        self.assertEqual(self.snapshot(), self.before)

    def request(self, route, *, project=None, auth=True, status=200, byte_range=None, **payload):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        payload["project"] = str(self.project if project is None else project)
        path = "/api/analytics/" + route
        headers = {}
        try:
            if route == "video":
                if auth:
                    payload["token"] = self.state.token
                if byte_range:
                    headers["Range"] = byte_range
                connection.request("GET", path + "?" + urlencode(payload), headers=headers)
            else:
                if auth:
                    headers["X-JETT-Token"] = self.state.token
                headers["Content-Type"] = "application/json"
                connection.request("POST", path, json.dumps(payload).encode(), headers)
            response = connection.getresponse()
            data = response.read()
            self.assertEqual(response.status, status, (route, data[:200]))
            self.assertEqual(len(data), int(response.headers["Content-Length"]))
            self.assertEqual(self.state.current_project, self.active)
            if route == "video" and status in (200, 206, 416):
                return response.headers, data
            body = json.loads(data)
            if status >= 400:
                self.assertTrue(body["error"])
            return body
        finally:
            connection.close()

    def test_data_and_video_require_authentication(self):
        for route in ("context", "save", "load", "export"):
            with self.subTest(route=route):
                self.request(route, auth=False, status=403)
        video = self.request("context")["videos"][0]
        for query in ({}, {"token": "invalid"}):
            self.request("video", name=video["id"], auth=False, status=403, **query)
        self.assertFalse((self.state.support_root / "analytics-v1").exists())

    def test_explanation_requires_authenticated_same_origin_loopback(self):
        self.request("explain/options",auth=False,status=403)
        self.request("explain/options",status=403)
        host=f"127.0.0.1:{self.server.server_port}"
        for origin, name, expected in (("https://other.test",host,403),
                                       ("http://foreign.test","foreign.test",403),
                                       ("http://"+host,host,400)):
            connection=HTTPConnection("127.0.0.1",self.server.server_port,timeout=5)
            try:
                headers={"X-JETT-Token":self.state.token,"Origin":origin,"Host":name,
                         "Content-Type":"application/json"}
                connection.request("POST","/api/analytics/explain/send",
                                   json.dumps(dict(project=str(self.project),provider="gemini",
                                                   key="fake-local-secret")),headers)
                response=connection.getresponse()
                self.assertEqual(response.status,expected)
                self.assertNotIn(b"fake-local-secret",response.read())
            finally:
                connection.close()

    def test_video_ranges_use_requested_match_without_switching(self):
        context = self.request("context")
        self.assertEqual(context["name"], self.project.name)
        source = context["videos"][0]["id"]
        self.assertEqual(context["events"][0]["videoId"], source)
        self.assertEqual(context["events"][0]["videoTime"], 2.125)
        self.assertEqual(self.request("video", name=source)[1], self.content)
        for request, start, end in (("bytes=8-15", 8, 15), ("bytes=-7", 505, 511), ("bytes=510-", 510, 511)):
            headers, data = self.request("video", name=source, status=206, byte_range=request)
            self.assertEqual(headers["Accept-Ranges"], "bytes")
            self.assertEqual(headers["Content-Range"], f"bytes {start}-{end}/512")
            self.assertEqual(data, self.content[start:end+1])
        headers, data = self.request("video", name=source, status=416, byte_range="bytes=512-")
        self.assertEqual((headers["Content-Range"], data), ("bytes */512", b""))

    def test_video_id_and_project_membership_are_both_checked(self):
        source = self.request("context")["videos"][0]["id"]
        for name in ("missing", "videos/第一节.mp4", "../project.json"):
            self.request("video", name=name, status=404)
        self.request("video", project=self.active, name=source, status=404)
        self.state.registry_path.write_text(json.dumps({"projects": [str(self.other)]}), encoding="utf-8")
        other_source = self.request("context", project=self.other)["videos"][0]["id"]
        self.assertEqual(self.request("video", project=self.other, name=other_source)[1], b"other")
        self.state.registry_path.unlink()
        self.request("video", project=self.other, name=other_source, status=404)
        for route in ("context", "load", "save"):
            self.request(route, project=self.other, status=400)

    def test_save_load_and_revision_conflicts_stay_local_to_selected_match(self):
        context = self.request("context")
        self.assertEqual(context["clips"], [])
        clip = dict(schemaVersion=1, sport="basketball", coordinates="basketball-half-percent-v1",
                    start=2, end=6, videoId=context["videos"][0]["id"], simulated=False, side="left",
                    playhead=.125, tracks=[dict(id="t1", kind="player", label="林", team="蓝队",
                        playerId=context["players"][0]["id"], points=[
                            dict(t=.125, x=43, y=17, visibility="visible", source="manual", confidence="confirmed")
                        ])])
        saved = self.request("save", clip=clip)
        self.assertEqual(saved["revision"], 1)
        self.assertEqual(self.request("context")["clips"], saved["clips"])
        loaded = self.request("load", id=saved["id"])
        self.assertEqual(loaded["tracks"][0]["points"][0]["videoTime"], 2.125)
        updated = self.request("save", clip=dict(loaded, playhead=3.5))
        self.assertEqual(updated["revision"], 2)
        self.request("save", clip=loaded, status=400)
        self.assertEqual(self.request("load", id=saved["id"])["playhead"], 3.5)
        self.request("load", id=saved["id"], project=self.active, status=400)
        self.assertEqual(self.request("context", project=self.active)["clips"], [])
