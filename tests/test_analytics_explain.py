"""Only isolated fixtures, synthetic video, fake credentials and fake HTTPS."""
import base64
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src import analytics_explain as review, analytics_providers as providers
from src.analytics_store import Library


FINDING = {"at": 1.125, "kind": "战术", "text": "复核弱侧空位。"}
CONTENT = json.dumps({"findings": [FINDING]}, ensure_ascii=False)
SECRET = "test-not-a-real-credential"


class InterpretationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        state = SimpleNamespace(data_root=base/"games", support_root=base/"support")
        project = state.data_root/"private"
        (project/"videos").mkdir(parents=True)
        self.source = project/"videos/private-name.mp4"
        self.source.write_bytes(b"sample")
        (project/"events.csv").write_text(
            "Team,Player,Time,Event,Info,Object,Description,VideoTime\n"
            "南队,姓名甲,1 - 0:01,2分球出手,进球,,私人笔记,1.625\n"
            "南队,姓名甲,1 - 0:02,私人备注,,,,2.3\n"
            "南队,姓名甲,1 - 0:03,传球,,姓名乙,,4.5\n",encoding="utf8")
        (project/"match_config.json").write_text(json.dumps({"game":{"period_to_video":{"1":"videos/private-name.mp4"}}}))
        self.library = Library(state, str(project))
        self.service = review.Interpretations(state)
        self.ctx = self.library.context()
        self.clip = dict(schemaVersion=1, sport="basketball", coordinates="basketball-half-percent-v1",
                         start=1.5,end=4.5,videoId=self.ctx["videos"][0]["id"], playhead=0,
                         simulated=False,side="left",tracks=[])
        for target in ("src.analytics_explain.keys", "src.analytics_explain.explain", "src.analytics_explain.encode"):
            mock = patch(target)
            obj = mock.start()
            self.addCleanup(mock.stop)
            setattr(self,target.split(".")[-1],obj)
        self.keys.available.return_value=True
        self.keys.load.return_value=SECRET
        self.encode.return_value=b"silent-clipped-mp4"
        self.explain.return_value=[FINDING]
        self.addCleanup(self.cleanup_ticket)

    def cleanup_ticket(self):
        if self.service.pending:
            self.service._discard(self.service.pending["token"])

    def call(self,action,**payload):
        return self.service.handle(self.library,action,payload)

    def prepare(self):
        data=self.call("prepare",clip=self.clip,provider="qwen-cn")
        return dict(provider="qwen-cn",token=data["token"],key=SECRET,upload=True,region=True,billing=True)

    def test_only_aliases_allowlisted_events_and_confirmed_samples(self):
        confirmed = dict(id="t1",kind="player",team="南队",playerId=self.ctx["players"][0]["id"],
                         points=[dict(t=0,x=10,y=25,source="manual",visibility="visible")])
        candidate = dict(confirmed,id="t2",review="pending",playerId=None)
        accepted = dict(confirmed,id="t3",review="accepted",playerId=None,points=[
            dict(t=.1,x=58,y=29,source="tracking",score=.25,visibility="visible"),
            dict(t=.3,x=59,y=30,source="tracking",score=.85,visibility="visible")])
        clip = dict(self.clip,tracks=[confirmed,candidate,accepted])
        data,aliases=review.material(clip,self.ctx)
        self.assertIn("姓名甲",aliases.values())
        for word in ("姓名","私人","南队","private",SECRET,self.ctx["players"][0]["id"]):
            self.assertNotIn(word,json.dumps(data,ensure_ascii=False))
        self.assertEqual([e["at"] for e in data["events"]],[.125])
        self.assertEqual(data["events"][0]["player"],data["tracks"][0]["player"])
        self.assertEqual(len(data["tracks"]),2)
        self.assertEqual(data["tracks"][1]["samples"],[[.3,59,30,"复核",True]])
        self.assertFalse(review.material(clip,dict(self.ctx,usesDraft=True))[0]["events"])
        self.assertFalse(review.material(clip,dict(self.ctx,events=[
            dict(e,verified=False) for e in self.ctx["events"]]))[0]["events"])
        clip["analysis"]={"stop":{"t":2}}
        self.assertEqual(review.material(clip,self.ctx)[0]["duration"],2)

    def test_no_implicit_call_no_replay_or_region_switch(self):
        options=self.call("options",clip=self.clip)
        self.assertIsNone(options["report"])
        payload=self.prepare()
        self.encode.assert_called_once_with(self.source,1.5,3)
        for bad in (dict(region=False),dict(upload=False),dict(billing="yes"),dict(token="bad"),
                    dict(provider="gemini"),dict(provider="https://invalid.test")):
            with self.assertRaises(ValueError):
                self.call("send",**{**payload,**bad})
        with self.assertRaises(ValueError):
            self.service.handle(SimpleNamespace(scope="other"),"send",payload)
        self.keys.load.assert_not_called()
        self.explain.assert_not_called()
        result=self.call("send",**payload,remember=True)
        self.assertEqual(result["report"]["findings"],[FINDING])
        self.keys.store.assert_called_once_with("qwen-cn",SECRET)
        with self.assertRaises(ValueError):
            self.call("send",**payload)
        self.explain.assert_called_once()
        self.assertEqual(self.explain.call_args.args[2],base64.b64encode(self.encode.return_value).decode())
        restored=self.call("options",clip=dict(self.clip,playhead=2))
        self.assertEqual(restored["report"],result["report"])
        self.assertIsNone(self.call("options",clip=dict(self.clip,start=1))["report"])
        self.assertNotIn(SECRET.encode(),self.library.db.read_bytes())
        self.call("delete",digest=options["digest"],confirmed=True)
        self.assertIsNone(self.call("options",clip=self.clip)["report"])

    def test_cancel_expiry_or_simulation_never_reads_keys(self):
        with self.assertRaises(ValueError):
            self.call("prepare",clip=dict(self.clip,simulated=True),provider="gemini")
        payload=self.prepare()
        self.call("discard",**payload)
        with self.assertRaises(ValueError):
            self.call("send",**payload,useSaved=True)
        payload=self.prepare()
        self.service.pending["expires"]=0
        with self.assertRaises(ValueError):
            self.call("send",**payload,useSaved=True)
        self.keys.load.assert_not_called()
        self.explain.assert_not_called()

    def test_stored_key_only_after_consent_and_provider_failure_consumes_ticket(self):
        payload=self.prepare()
        self.explain.side_effect=ValueError("模拟服务错误")
        with self.assertRaises(ValueError):
            self.call("send",**payload,useSaved=True)
        with self.assertRaises(ValueError):
            self.call("send",**payload,useSaved=True)
        self.keys.load.assert_called_once_with("qwen-cn")
        self.explain.assert_called_once()
        self.keys.store.assert_not_called()

    def test_ffmpeg_real_silent_range_no_metadata(self):
        ffmpeg=str(review._find_binary("ffmpeg"))
        subprocess.run([ffmpeg,"-y","-loglevel","error","-f","lavfi","-i","testsrc2=size=480x270:rate=24",
                        "-f","lavfi","-i","sine=frequency=440","-metadata","title=private-tag",
                        "-c:v","libx264","-c:a","aac","-t","5",str(self.source)],check=True,capture_output=True)
        data=REAL_ENCODE(self.source,1.5,3)
        self.assertNotIn(b"private-tag",data)
        self.assertIn(b"vide",data)
        self.assertNotIn(b"soun",data)
        target=self.source.with_name("out.mp4")
        target.write_bytes(data)
        info=subprocess.run([ffmpeg,"-i",str(target),"-f","null","-"],check=True,capture_output=True)
        self.assertIn(b"Duration: 00:00:03.00",info.stderr)
        self.assertNotIn(b"Audio:",info.stderr)


REAL_ENCODE=review.encode


class ProviderTests(unittest.TestCase):
    def test_reject_out_of_range_or_untrusted_output(self):
        for extra in (dict(at=-1),dict(at=2),dict(at=True),dict(at=float("nan")),dict(x=.8),
                      dict(text="<img>"),dict(text="https://example.test"),dict(kind="事件")):
            with self.assertRaises(ValueError):
                providers.parse_findings(json.dumps({"findings":[dict(FINDING,**extra)]}),2)

    @patch("src.analytics_providers.http.client.HTTPSConnection")
    def test_wire_protocols_no_redirect_retry_or_secret_echo(self,https):
        conn=https.return_value
        response=conn.getresponse.return_value
        for provider, descriptor in providers.PROVIDERS.items():
            gemini=provider=="gemini"
            reply=({"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":CONTENT}]}}]}
                   if gemini else {"choices":[{"finish_reason":"stop","message":{"content":CONTENT}}]})
            response.status=200
            response.read.return_value=json.dumps(reply).encode()
            self.assertEqual(providers.explain(provider,SECRET,"VIDEO",{"duration":2}),[FINDING])
            https.assert_called_with(descriptor.host,timeout=90)
            method,path,body,headers=conn.request.call_args.args
            self.assertEqual(method,"POST")
            self.assertNotIn(SECRET,path+body.decode())
            self.assertIn("VIDEO",body.decode())
            self.assertEqual(headers.get("x-goog-api-key") if gemini else headers.get("Authorization"),
                             SECRET if gemini else "Bearer "+SECRET)
        for status in (301,403,429,500):
            conn.reset_mock()
            response.status=status
            response.read.return_value=SECRET.encode()
            with self.assertRaises(ValueError) as err:
                providers.explain("gemini",SECRET,"VIDEO",{"duration":2})
            self.assertNotIn(SECRET,str(err.exception))
            conn.request.assert_called_once()
            response.read.assert_not_called()

