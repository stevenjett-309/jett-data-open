"""Offline checks for the isolated phone listener and recording lifecycle."""
from __future__ import annotations

import io
import json
import queue
import subprocess
import tempfile
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import Mock, patch

from src import live_capture, remote_camera as phone


class PhoneSessionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = self.root / "project"
        self.project.mkdir()
        self.tunnel = Mock(url="https://example-test.trycloudflare.com")
        self.tunnel.alive.return_value = True
        service = patch("src.remote_tunnel.open_tunnel", return_value=self.tunnel)
        self.open_tunnel = service.start()
        self.addCleanup(service.stop)
        self.client = "a" * 32

    def wait(self, condition, timeout=5):
        end = time.monotonic() + timeout
        while not condition():
            if time.monotonic() > end:
                self.fail("Remote camera timed out")
            time.sleep(.025)

    def launch(self, ffmpeg=None):
        self.live = phone.RemoteCapture(self.project, ffmpeg or "unused", self.root)
        self.addCleanup(self.live.stop)
        self.wait(lambda: self.live.status()["phase"] == "waiting")
        self.port = self.live.server.server_port

    def request(self, target, data=None, expected=200, *, client=None, seq=None, **headers):
        h = {"X-JETT-Client": client or self.client, "X-JETT-Pair": self.live.ticket,
             "Origin": self.tunnel.url, **headers}
        if seq is not None:
            h["X-JETT-Seq"] = str(seq)
        conn = HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            body = data if data is None or isinstance(data, bytes) else json.dumps(data).encode()
            conn.request("GET" if data is None else "POST", target, body, h)
            r = conn.getresponse()
            self.assertEqual(r.status, expected)
            raw = r.read()
            return raw if data is None else json.loads(raw)
        finally:
            conn.close()

    def test_public_listener_has_only_camera_resources(self):
        self.launch()
        state = self.live.status()
        self.assertEqual(state["invite"], self.tunnel.url + "/#" + self.live.ticket)
        self.assertTrue(state["qr"].startswith("data:image/svg+xml;base64,"))
        self.assertEqual(self.live.server.server_address[0], "127.0.0.1")
        for path in ("/", "/camera.js", "/camera.css"):
            raw = self.request(path)
            self.assertNotIn(self.live.ticket.encode(), raw)
            self.assertNotIn(str(self.project).encode(), raw)
        for path in ("/api/bootstrap", "/api/live/status", "/../desktop_app.py", "/camera.js?other"):
            self.request(path, expected=404)
        self.request("/api/live/start", {}, 404)
        self.request("/start", {"format":"mp4"}, 403, **{"X-JETT-Pair":"wrong"})
        self.request("/start", {"format":"mp4"}, 403, Origin="https://other.example")
        self.request("/start", {"format":"file"}, 415)
        self.request("/chunk", b"1", 410, seq=0)
        self.assertIsNone(self.live.capture)
        self.assertFalse(self.live.stop()["active"])
        self.tunnel.close.assert_called_once()
        with self.assertRaises(OSError):
            self.request("/")

    def test_pair_expires_and_cancel_does_not_create_a_movie(self):
        self.launch()
        self.live.expiry = time.monotonic() - 1
        self.wait(lambda: not self.live.active)
        self.assertIn("过期", self.live.status()["error"])
        self.assertNotIn("invite", self.live.status())
        self.assertEqual(list(self.project.iterdir()), [])
        self.tunnel.close.assert_called_once()

    def test_queued_chunks_keep_order_across_retry_and_forbid_second_phone(self):
        self.launch()
        recorder = Mock(active=True, incoming=queue.Queue(maxsize=1))
        recorder.stop_requested.is_set.return_value = False
        recorder.status.return_value = {"error":""}
        with patch.object(live_capture, "LiveCapture", return_value=recorder) as start:
            for _ in range(2):
                self.assertEqual(self.request("/start", {"format":"webm"})["next"], 0)
            start.assert_called_once()
            self.assertEqual(start.call_args.args[2][-4:], ["-f", "webm", "-i", "pipe:0"])
            self.assertNotIn("invite", self.live.status())
            self.request("/start", {"format":"webm"}, 409, client="b"*32)
            self.request("/chunk", b"a", 409, seq=0, client="b"*32)
            self.request("/chunk", b"b", 409, seq=1)
            for _ in range(2):
                self.assertEqual(self.request("/chunk", b"a", seq=0)["next"],1)
            self.request("/chunk", b"b", 429, seq=1)
            self.assertEqual(recorder.incoming.get_nowait(),b"a")
            self.live.last -= 7
            self.assertEqual(self.live.status()["phase"], "reconnecting")
            self.assertEqual(self.request("/chunk", b"b", seq=1)["next"],2)
            self.assertEqual(self.live.status()["phase"], "sending")
            self.assertEqual(recorder.incoming.get_nowait(),b"b")
            self.request("/finish", {"next":1}, 409)
            self.request("/finish", {"next":2}, 409, client="b"*32)
            self.request("/finish", {"next":2})
            self.wait(lambda: not self.live.active)
            recorder.stop.assert_called_once()

    def test_missing_or_invalid_custom_relay_never_opens_public_tunnel(self):
        for value in (None, {"url":"http://camera.example","port":9091},
                      {"url":"https://example.org/a","port":9091},
                      {"url":"https://camera.example","port":8765}):
            if value:
                (self.root/"remote-camera.json").write_text(json.dumps(value))
            with self.assertRaises(ValueError):
                phone.RemoteCapture(self.project, "unused", self.root, "custom")
        self.open_tunnel.assert_not_called()

    def test_direct_and_https_share_one_ordered_recording(self):
        self.launch()
        self.live.offer = "test-offer"
        recorder = Mock(active=True, incoming=queue.Queue(maxsize=4))
        recorder.stop_requested.is_set.return_value = False
        recorder.status.return_value = {"error":""}
        with patch.object(live_capture, "LiveCapture", return_value=recorder):
            self.assertEqual(self.request("/start", {"format":"mp4"})["offer"], self.live.offer)
            with self.assertRaises(ValueError):
                self.live.direct_chunk(0, b"no")
            answer = "v=0\r\nm=application 9 UDP/DTLS/SCTP webrtc-datachannel\r\n"
            self.request("/answer", {"answer":answer}, 409, client="b"*32)
            self.request("/answer", {"answer":answer+"m=video 0\r\n"}, 400)
            self.request("/answer", {"answer":answer})
            self.assertEqual(self.live.status()["answer"],answer)
            self.assertEqual(self.live.direct_chunk(0, b"first")["next"], 1)
            self.assertNotIn("answer",self.live.status())
            self.tunnel.alive.return_value = False
            time.sleep(.35)
            self.assertTrue(self.live.active)
            with self.assertRaises(ValueError):
                self.live.direct_finish(0)
            self.request("/chunk", b"first", seq=0)
            self.request("/chunk", b"second", seq=1)
            self.assertEqual(list(recorder.incoming.queue), [b"first", b"second"])
            self.assertTrue(self.live.direct_finish(2)["ok"])

    def test_real_fragmented_mp4_upload_and_replay(self):
        try:
            binary = live_capture.binary()
            data = subprocess.check_output([str(binary), "-v","error", "-f","lavfi", "-i",
                "testsrc2=s=320x180:r=30", "-f","lavfi","-i","sine=frequency=440:sample_rate=48000",
                "-t","5.4", "-c:v","libx264", "-preset","ultrafast","-g","30","-c:a","aac",
                "-f","mp4", "-movflags","frag_keyframe+empty_moov+default_base_moof", "pipe:1"],timeout=12)
        except (OSError,subprocess.CalledProcessError) as exc:
            self.skipTest(f"FFmpeg with lavfi required: {exc}")
        self.launch(binary)
        self.request("/start", {"format":"mp4"})
        chunks = list(live_capture.fragments(io.BytesIO(data)))
        for n, (_, block) in enumerate(chunks):
            self.wait(lambda: not self.live.capture.incoming.full())
            self.request("/chunk",block,seq=n)
            if n==1:
                self.request("/chunk",block,seq=n)
        self.wait(lambda: self.live.status()["count"]>=2)
        head = self.live.fragment(0)
        first = self.live.fragment(1)
        self.assertEqual(head[4:8], b"ftyp")
        self.assertEqual(first[4:8], b"moof")
        self.request("/finish",{"next":len(chunks)})
        self.wait(lambda: not self.live.active)
        status=self.live.status()
        self.assertFalse(status["error"])
        self.assertAlmostEqual(status["duration"],5.4,delta=.2)
        movie = self.project/status["name"]
        self.assertEqual(movie.stat().st_size,status["bytes"])
        self.assertTrue(movie.read_bytes().startswith(head+first))
        subprocess.run([str(binary),"-v","error","-xerror","-ss","2.1","-i",str(movie),"-map","0:v",
                        "-map","0:a","-t","0.5","-f","null","-"],check=True,timeout=8)
