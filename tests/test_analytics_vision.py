"""Offline vision integration tests with synthetic observations and temporary storage."""
import csv
import io
import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src import analytics_vision as vision
from src import analytics_worker as worker
from src import sports_store
from src.analytics_store import Library, validate


MATRIX = [[100, 0, 0], [0, 200, 0], [0, 0, 1]]
PAIRS = [dict(u=u, v=v, x=100*u, y=200*v) for u in (0, 1) for v in (0, 1)]
FIELD_PAIRS = [dict(u=u, v=v, x=u, y=v) for u in (0, 1) for v in (0, 1)]
IDENTITY = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]


def samples():
    # Weak association, a missed frame and reacquisition in the middle.
    rows = []
    for i, score in enumerate([.91, .91, .20, None, .93, .93, .93, .93]):
        people = [] if score is None else [dict(box=[.2, .3, .4, .7], score=score)]
        rows.append(dict(t=i/10, player=people, ball=[dict(box=[.5, .4, .52, .42], score=.85)]))
    return dict(provider="test", stop=None, samples=rows)


class VisionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.state = SimpleNamespace(data_root=self.root/"games", support_root=self.root/"support")
        game = self.state.data_root/"fixture"
        game.mkdir(parents=True)
        self.video = game/"fixture.mp4"
        self.video.write_bytes(b"offline stub")
        self.library = Library(self.state, str(game))
        self.context = dict(sport="basketball", videos=[dict(id="v1", name=self.video.name)],
                            players=[dict(id="p7", name="测试", team="A")])
        self.library.context = lambda: self.context
        self.spec = dict(sport="basketball", videoId="v1", start=10.125, end=11.125, pairs=deepcopy(PAIRS),
                         preset="high", device="cpu", ball=True)

    def clip(self):
        return dict(schemaVersion=1, sport="basketball", videoId="v1", start=10.125, end=11.125,
                    coordinates="basketball-half-percent-v1", simulated=False, side="left",
                    calibration=deepcopy(PAIRS), analysis=dict(provider="test", samples=8, ball=True,
                    preset="high", device="cpu", stop=dict(t=.8, reason="切镜")),
                    tracks=worker.trajectory_samples(self.spec, samples(), MATRIX))

    def test_ground_contact_unknown_samples_and_optional_ball(self):
        tracks = self.clip()["tracks"]
        self.assertEqual({tr["kind"] for tr in tracks}, {"player", "ball"})
        person = next(tr for tr in tracks if tr["kind"] == "player")
        self.assertEqual((person["review"], person["playerId"], person["team"]), ("pending", None, None))
        points = person["points"]
        self.assertEqual((points[0]["x"], points[0]["y"]), (30, 140))  # Bottom centre.
        self.assertEqual((points[-1]["t"], points[-1]["videoTime"]), (.7, 10.825))
        for p in points[2:5]:
            self.assertEqual((p["x"], p["y"], p["visibility"], p["confidence"]),
                             (None, None, "missing", "unknown"))
        self.assertNotIn("box", points[3])
        ball = next(tr for tr in tracks if tr["kind"] == "ball")
        self.assertTrue(all(p.get("box") and p["x"] is None and p["y"] is None for p in ball["points"]))
        self.assertEqual(worker.trajectory_samples(dict(self.spec, ball=False), samples(), MATRIX), [person])

    def test_marginal_person_needs_two_neighbours_and_a_measured_foot(self):
        def middle(score=.39, offset=.01, colors=(.95,.05), dt=.1, last=.85, duplicate=False):
            frames = []
            for i, measurement in enumerate((.85,score,last,.85)):
                dx = offset if i==1 else 0
                people = [] if measurement is None else [
                    dict(box=[.2+dx,.3,.4+dx,.7],score=measurement,
                         appearance=(colors if i==1 else (.95,.05)))]
                if duplicate and i==1:
                    people.append(dict(people[0]))
                frames.append(dict(t=i*dt,player=people,ball=[]))
            result = worker.trajectory_samples(dict(self.spec,ball=False),dict(samples=frames),MATRIX)
            point = result[0]["points"][1]
            self.assertNotIn("_measured",point)
            return point

        kept = middle()
        self.assertEqual((kept["score"],kept["visibility"],kept["confidence"]),(.39,"visible","candidate"))
        # The measurement is at X=31. A prediction at the midpoint would give 30.
        self.assertEqual((kept["x"],kept["y"]),(31,140))
        for changes in (dict(score=None),dict(score=.26),dict(colors=None),dict(colors=(.05,.95)),
                        dict(offset=.03),dict(last=.46),dict(dt=.32),dict(duplicate=True)):
            with self.subTest(changes=changes):
                self.assertIsNone(middle(**changes)["x"])

    def field_project(self, sport):
        project = self.state.data_root / sport
        project.mkdir()
        (project / "match.mp4").write_bytes(b"offline field fixture")
        sports_store.create(project, dict(sport=sport, name="训练", teams={
            "A": dict(name="红", players=["林"]), "B": dict(name="蓝", players=["林"])}))
        library = Library(self.state, str(project))
        request = dict(self.spec, sport=sport, pairs=deepcopy(FIELD_PAIRS),
                       videoId=library.context()["videos"][0]["id"])
        return library, request

    def test_field_prepare_and_preview_use_project_sport_and_distinct_cache(self):
        # Even identical source IDs and times must not share sport-specific detections.
        keys = {vision.cache_key(dict(self.spec, sport=s)) for s in ("football", "volleyball", "basketball")}
        self.assertEqual(len(keys), 3)
        jobs = vision.VisionJobs(self.state)
        for sport, other in (("football", "volleyball"), ("volleyball", "football")):
            with self.subTest(sport=sport):
                library, request = self.field_project(sport)
                self.assertEqual(vision.prepare(library, request), request)
                implicit = request.copy()
                del implicit["sport"]
                self.assertEqual(vision.prepare(library, implicit), request)
                with patch.object(vision.subprocess, "run") as run:
                    for change in (dict(sport=other), dict(sport="basketball"), dict(pairs=PAIRS)):
                        invalid = dict(request, **change)
                        with self.assertRaises(ValueError):
                            vision.prepare(library, invalid)
                        with self.assertRaises(ValueError):
                            jobs.handle(library, "calibrate", invalid)
                    run.assert_not_called()
                    run.return_value.stdout = '{"calibration":{"errorM":0}}'
                    self.assertEqual(jobs.handle(library, "calibrate", implicit), {"errorM": 0})
                    self.assertEqual(json.loads(run.call_args.kwargs["input"])["sport"], sport)

    def test_field_candidates_bind_and_reopen_normalized_without_writing_match(self):
        for sport in ("football", "volleyball"):
            with self.subTest(sport=sport):
                library, request = self.field_project(sport)
                def snapshot():
                    return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in library.project.iterdir()}
                before = snapshot()
                raw = samples()
                for row in raw["samples"]:
                    for detection in row["player"]:
                        detection["box"] = [.201234, .3, .401234, .712345]
                tracks = worker.trajectory_samples(vision.prepare(library, request), raw, IDENTITY)
                clip = dict(self.clip(), sport=sport, videoId=request["videoId"], tracks=tracks,
                            calibration=request["pairs"], coordinates="actor-perspective-v1")
                stored = library.save(clip)
                tr = next(t for t in stored["tracks"] if t["kind"] == "player")
                self.assertEqual((tr["review"], tr["team"], tr["playerId"]), ("pending", None, None))
                point = tr["points"][0]
                self.assertEqual((point["x"], point["y"]), (.301234, .712345))
                self.assertEqual((point["source"], point["videoTime"], point["trackId"]),
                                 ("tracking", 10.125, tr["id"]))
                self.assertIsNone(tr["points"][3]["x"])
                player = next(p for p in library.context()["players"] if p["team"] == "B")
                tr.update(playerId=player["id"], team="B", review="accepted")
                edited = library.save(stored)
                reopened = Library(self.state, str(library.project)).load(edited["id"])
                self.assertEqual(reopened, edited)
                self.assertIn(tr, reopened["tracks"])
                self.assertEqual(reopened["calibration"], FIELD_PAIRS)
                bad = deepcopy(edited)
                bad["tracks"][0]["points"][0]["x"] = 1.001
                with self.assertRaises(ValueError):
                    library.save(bad)
                self.assertEqual(snapshot(), before)

    def test_field_crowd_does_not_create_a_third_player_or_use_truncated_feet(self):
        far = dict(box=[.4, .2, .45, .4], score=.76)
        near = dict(box=[.38, .39, .44, .6], score=.71)
        both = dict(box=[.37, .19, .46, .6], score=.6)
        self.assertEqual(worker._individual_people([both, far, near]), [far, near])
        weak = dict(far, score=.2)
        self.assertEqual(worker._individual_people([both, weak, near]), [both, weak, near])
        other = dict(box=[.38, .22, .43, .41], score=.68)
        self.assertEqual(worker._individual_people([both, far, other]), [both, far, other])
        for sport in ("volleyball", "football"):
            raw = samples()
            for i, row in enumerate(raw["samples"]):
                row["player"] = [dict(box=[.25, .75, .34, .995 if i==2 else .985], score=.92)]
            tr, = worker.trajectory_samples(dict(self.spec, sport=sport, ball=False), raw, IDENTITY)
            self.assertEqual(tr["points"][0]["y"], .985)
            self.assertIsNone(tr["points"][2]["y"])
            self.assertEqual(tr["points"][2]["box"][-1], .995)

    def test_ball_needs_nearby_support_within_each_identity(self):
        def observe(sport, positions):
            raw = samples()
            for i, row in enumerate(raw["samples"]):
                row["player"] = []
                x = positions.get(i)
                row["ball"] = [] if x is None else [dict(box=[x, .3, x+.02, .32], score=.95)]
            return worker.trajectory_samples(dict(self.spec, sport=sport), raw, IDENTITY)

        for sport in ("football", "volleyball"):
            with self.subTest(sport=sport):
                self.assertEqual(observe(sport, {0: .2, 6: .75}), [])
                ball, = observe(sport, {0: .2, 1: .21, 6: .75, 7: .76})
                self.assertEqual(ball["kind"], "ball")
                points = ball["points"]
                self.assertTrue(all(p["x"] is None and p["y"] is None for p in points))
                self.assertEqual([p["t"] for p in points if "box" in p], [0, .1, .6, .7])
                self.assertNotEqual(points[0]["trackId"], points[6]["trackId"])
                self.assertTrue(points[6]["breakBefore"])
                self.assertFalse(points[7].get("breakBefore"))

    def test_ground_spike_keeps_box_and_persistent_change_breaks_trail(self):
        times = [0, .1, .2, .3, .4, .5]
        # At 0.1 s both offsets exceed 1.25 m only along the specified axis.
        for sport, axis, delta in (("football", "x", .015), ("volleyball", "y", .10)):
            with self.subTest(sport=sport):
                box = [.2, .1, .4, .75]
                rows = {i: dict(x=.3, y=.75, box=box.copy(), trackId="V1", score=.9,
                                confidence="candidate", visibility="visible") for i in range(len(times))}
                for i in (1, 4, 5):
                    rows[i][axis] += delta
                worker._check_ground(rows, times, sport)
                self.assertEqual(rows[1], dict(box=box, trackId="V1", score=.9))
                self.assertTrue(rows[4]["breakBefore"])
                self.assertFalse(rows[5].get("breakBefore"))
                self.assertEqual(rows[4][axis], rows[5][axis])

    def test_review_bind_save_and_export_preserve_provenance(self):
        saved = self.library.save(self.clip())
        loaded = self.library.load(saved["id"])
        person = next(tr for tr in loaded["tracks"] if tr["kind"] == "player")
        self.assertEqual(person["review"], "pending")
        person.update(playerId="p7", team="A", label="07", review="accepted")
        person["points"][5]["breakBefore"] = True
        person["points"][6] = dict(t=.6, source="manual", visibility="visible",
                                   confidence="confirmed", x=32, y=139)
        edited = self.library.save(loaded)
        self.assertEqual(edited, self.library.load(saved["id"]))
        self.assertEqual(edited["calibration"], PAIRS)
        self.assertEqual(edited["analysis"]["stop"], dict(t=.8, reason="切镜"))
        def export(fmt):
            result = self.library.request("export", dict(clip=edited, format=fmt), lambda _: self.root,
                                          lambda path, text: path.write_text(text, encoding="utf8"))
            return Path(result["path"]).read_text(encoding="utf-8-sig")
        self.assertEqual(json.loads(export("json")), validate(edited, self.context))
        rows = [r for r in csv.DictReader(io.StringIO(export("csv"))) if r["kind"] == "player"]
        self.assertEqual((rows[0]["review"], rows[0]["playerId"], rows[0]["detectorTrackId"]),
                         ("accepted", "p7", person["id"]))
        self.assertEqual((rows[0]["score"], rows[0]["boxBottom"], rows[0]["confidence"]),
                         ("0.91", "0.7", "candidate"))
        self.assertEqual((rows[3]["x"], rows[3]["y"], rows[3]["boxLeft"]), ("", "", ""))
        self.assertEqual(rows[5]["breakBefore"], "True")
        self.assertEqual((rows[6]["source"], rows[6]["score"]), ("manual", ""))
        self.assertEqual(list(self.video.parent.iterdir()), [self.video])
        self.assertEqual(self.video.read_bytes(), b"offline stub")

    def test_store_rejects_invalid_candidates_and_post_cut_points(self):
        clip = self.clip()
        for fields in (dict(calibration=None), dict(calibration=PAIRS[:3]), dict(analysis=None),
                       dict(simulated=True), dict(analysis=dict(clip["analysis"], stop=dict(t=.7, reason="切镜")))):
            with self.assertRaises(ValueError):
                self.library.save(dict(clip, **fields))
        for fields in (dict(score=float("nan")), dict(score=1.2), dict(box=None), dict(box=[.4,.3,.2,.7]),
                       dict(box=[-.1,.3,.4,.7]), dict(trackId=""), dict(confidence="confirmed")):
            bad = deepcopy(clip)
            bad["tracks"][0]["points"][0].update(fields)
            with self.assertRaises(ValueError):
                self.library.save(bad)
        bad = deepcopy(clip)
        bad["tracks"][0].pop("review")
        with self.assertRaises(ValueError):
            self.library.save(bad)
        ball = next(tr for tr in clip["tracks"] if tr["kind"] == "ball")
        ball["points"][0].update(visibility="visible", confidence="candidate", x=40, y=60)
        with self.assertRaises(ValueError):
            self.library.save(clip)
        self.assertEqual(self.library.list(), [])

    def test_stop_before_detecting_new_camera_frame(self):
        detector = Mock(provider="test")
        detector.detect.return_value = dict(player=[], ball=[])
        progress = Mock()
        frames = iter([(0, "one"), (.1, "two"), (.2, "cut"), (.3, "next")])
        with patch.object(worker, "CameraGuard") as guard:
            guard.return_value.update.side_effect = [None, None, "切镜"]
            raw = worker.detections(self.spec, frames, detector, progress)
        self.assertEqual(raw["stop"], dict(t=.2, reason="切镜"))
        self.assertEqual([p["t"] for p in raw["samples"]], [0, .1])
        self.assertEqual(detector.detect.call_count, 2)
        self.assertEqual(progress.call_count, 2)
        self.assertEqual(next(frames), (.3, "next"))

    def test_real_pts_not_frame_number_and_fail_closed_on_discontinuities(self):
        def decode(timestamps):
            stream = Mock()
            stream.grab.side_effect = [True]*len(timestamps) + [False]
            stream.get.side_effect = timestamps
            stream.retrieve.return_value = True, SimpleNamespace(shape=(240, 320, 3))
            with patch.dict(sys.modules, {"cv2": Mock(VideoCapture=Mock(return_value=stream))}):
                try:
                    return [t for t, _ in worker.sample_frames(self.video, 10, 10.5, "high")]
                finally:
                    stream.release.assert_called_once()
        self.assertEqual(decode([9950, 10020, 10090, 10112, 10236, 10301, 10410, 10500]),
                         [.02, .112, .236, .301, .41])
        for sequence in ([10020, 10020], [10020, 9980], [float("nan")], [10300], []):
            with self.assertRaises(ValueError):
                decode(sequence)

    def test_cache_reprojects_without_inference_or_user_data(self):
        key = vision.cache_key(self.spec)
        altered = [dict(p, x=p["x"]*.8) for p in PAIRS]
        self.assertEqual(key, vision.cache_key(dict(self.spec, pairs=altered, ball=False)))
        for field, value in (("videoId","v2"), ("start",10), ("end",11), ("preset","low"), ("device","auto")):
            self.assertNotEqual(key, vision.cache_key(dict(self.spec, **{field:value})))
        path = self.root/"cache"/(key+".json")
        worker.save_cache(path, samples())
        self.assertEqual(worker.read_cache(path), samples())
        spec = dict(self.spec, source=str(self.video), cache=str(path), pairs=altered, ball=False)
        with patch.dict(sys.modules, {"cv2": Mock()}), patch.object(worker, "sample_frames") as decode, \
                patch.object(worker, "calibrate", return_value=dict(matrix=[[80,0,0],*MATRIX[1:]], errorM=0)):
            result = worker.analyse(spec, progress=Mock())
        decode.assert_not_called()
        self.assertTrue(result["cached"])
        self.assertEqual(len(result["tracks"]), 1)
        self.assertEqual(result["tracks"][0]["points"][0]["x"], 24)
        path.write_text('{"samples":', encoding="utf8")
        self.assertIsNone(worker.read_cache(path))
        path.write_text('{"provider":"test","stop":null,"samples":[{}]}', encoding="utf8")
        self.assertIsNone(worker.read_cache(path))

    def test_prepare_uses_known_video_and_limits_clip_and_models(self):
        self.assertEqual(vision.prepare(self.library, self.spec), self.spec)
        for fields in (dict(videoId="unregistered"), dict(start=-1), dict(end=200), dict(end=10),
                       dict(preset="unknown"), dict(device="unknown"), dict(pairs=PAIRS[:2])):
            with self.assertRaises(ValueError):
                vision.prepare(self.library, dict(self.spec, **fields))
        path = self.root/"model.onnx"
        with self.assertRaises(ValueError):
            vision.check_model(path)
        path.write_bytes(b"unknown weights")
        with self.assertRaises(ValueError):
            vision.check_model(path)

    def test_cancel_scope_queue_and_expired_handles(self):
        jobs = vision.VisionJobs(self.state)
        # Hold the worker at the scheduling boundary so these checks have no timing race.
        with patch.object(vision.threading, "Thread") as thread:
            first = jobs.start(self.library.scope, self.spec, self.video)
            foreign = SimpleNamespace(scope="elsewhere")
            for operation in ("status", "cancel"):
                with self.assertRaises(ValueError):
                    jobs.handle(foreign, operation, first)
            with self.assertRaises(ValueError):
                jobs.start(self.library.scope, self.spec, self.video)
            cancelled = jobs.handle(self.library, "cancel", first)
            self.assertEqual(cancelled["status"], "cancelled")
            with patch.object(vision.subprocess, "Popen") as spawn:
                thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
            spawn.assert_not_called()
            for _ in range(3):
                task = jobs.start(self.library.scope, self.spec, self.video)
                jobs.close()
                self.assertEqual(jobs.handle(self.library, "status", task)["status"], "cancelled")
            with self.assertRaises(ValueError):
                jobs.handle(self.library, "status", first)

    def test_live_process_cancel_discards_late_result(self):
        jobs = vision.VisionJobs(self.state)
        with patch.object(vision.threading, "Thread") as thread:
            task = jobs.start(self.library.scope, self.spec, self.video)
        proc = Mock(stdin=io.StringIO(), stdout=io.StringIO('{"result":{"tracks":[]}}\n'))
        proc.poll.return_value = None
        def cancel_before_exit(timeout=None):
            if timeout is not None:
                jobs.handle(self.library, "cancel", task)
                proc.poll.return_value = 0
            return 0
        proc.wait.side_effect = cancel_before_exit
        with patch.object(vision.subprocess, "Popen", return_value=proc):
            thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
        proc.kill.assert_called_once()
        status = jobs.handle(self.library, "status", task)
        self.assertEqual(status["status"], "cancelled")
        self.assertTrue({"scope","proc","result"}.isdisjoint(status))
