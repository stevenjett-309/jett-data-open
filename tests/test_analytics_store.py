import csv
import io
import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock

from src.analytics_store import BALL_HZ, DEMO_VIDEO, Library, validate, video_path
from src import sports_store


class AnalyticsStoreTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.state = SimpleNamespace(data_root=self.root / "games", support_root=self.root / "support",
                                     registry=lambda: {"projects": []})
        self.game = self.state.data_root / "game"
        self.game.mkdir(parents=True)
        self.video = self.game / "第一节.mp4"
        self.video.write_bytes(b"synthetic fixture")
        self.metadata = self.game / "project.json"
        self.metadata.write_text(json.dumps({
            "team_names": {"A": "红", "B": "蓝"},
            "roster_snapshot": {"A": [{"id": "p7", "name": "林", "number": "07"}]},
        }), encoding="utf-8")
        (self.game / "events.csv").write_text("Team,Player,Time,Event,Info,Object,Description\n",
                                               encoding="utf-8")
        self.library = Library(self.state, str(self.game))
        self.context = self.library.context()
        self.clip = {
            "schemaVersion": 1, "sport": "basketball", "coordinates": "basketball-half-percent-v1",
            "videoId": self.context["videos"][0]["id"], "start": 51.2, "end": 56.2,
            "playhead": 2.25, "simulated": False, "side": "right",
            "tracks": [{
                "id": "T1", "kind": "player", "playerId": "p7", "team": "红", "label": "林",
                "points": [
                    dict(t=0, x=0, y=200, visibility="visible", source="manual", confidence="confirmed"),
                    dict(t=.125, x=None, y=None, visibility="missing", source="manual", confidence="unknown"),
                    dict(t=5, x=100, y=0, visibility="visible", source="manual", confidence="confirmed"),
                ],
            }],
        }

    def snapshot(self):
        return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.game.rglob("*") if p.is_file()}

    def test_create_reopen_edit_without_writing_to_match(self):
        before = self.snapshot()
        self.assertEqual(self.library.request("context", {}, None, None)["clips"], [])
        self.assertFalse(self.state.support_root.exists())
        self.clip["videoName"] = "obsolete.mp4"
        self.clip["tracks"][0]["points"][1]["videoTime"] = 999
        result = self.library.request("save", {"clip": self.clip}, None, None)
        self.assertEqual(result["revision"], 1)
        self.assertEqual(result["clips"][0]["id"], result["id"])
        reopened = Library(self.state, str(self.game))
        clip = reopened.request("load", {"id": result["id"]}, None, None)
        self.assertEqual((clip["videoName"], clip["side"], clip["playhead"]), (self.video.name, "right", 2.25))
        points = clip["tracks"][0]["points"]
        self.assertEqual([p["videoTime"] for p in points], [51.2, 51.325, 56.2])
        self.assertEqual((points[1]["x"], points[1]["y"], points[1]["confidence"]), (None, None, "unknown"))
        points[0]["x"] = 32
        clip["playhead"] = 3.125
        saved = reopened.save(clip)
        self.assertEqual((saved["id"], saved["revision"]), (result["id"], 2))
        self.assertEqual(self.library.load(result["id"]), saved)
        self.assertEqual(len(self.library.list()), 1)
        self.assertEqual(before, self.snapshot())

    def test_stale_revision_or_retargeting_cannot_overwrite(self):
        first = self.library.save(self.clip)
        latest = self.library.save(dict(first, playhead=3))
        for invalid in (first, dict(latest, end=57), dict(latest, start=51),
                        dict(latest, revision=True), dict(latest, revision=-1)):
            with self.subTest(start=invalid["start"], end=invalid["end"], revision=invalid["revision"]):
                with self.assertRaises(ValueError):
                    self.library.save(invalid)
        self.assertEqual(self.library.load(first["id"]), latest)
        copy = self.library.save(dict(first, revision=0))
        self.assertNotEqual(copy["id"], first["id"])
        self.assertEqual(len(self.library.list()), 2)

    def test_identical_context_in_another_match_cannot_read_or_update(self):
        saved = self.library.save(self.clip)
        other = self.state.data_root / "other"
        other.mkdir()
        second = Library(self.state, str(other))
        # Force identical valid video and player IDs to test the storage scope itself.
        second.context = lambda: self.context
        self.assertEqual(second.list(), [])
        with self.assertRaises(ValueError):
            second.load(saved["id"])
        with self.assertRaises(ValueError):
            second.save(saved)
        self.assertEqual(self.library.load(saved["id"]), saved)
        self.assertEqual(Library(self.state, "demo").list(), [])

    def test_project_membership_and_replaced_video(self):
        outside = self.root / "outside"
        outside.mkdir()
        with self.assertRaises(ValueError):
            Library(self.state, str(outside))
        self.state.registry = lambda: {"projects": [str(outside)]}
        self.assertEqual(Library(self.state, str(outside)).project, outside)
        video_id = self.clip["videoId"]
        self.assertEqual(video_path(self.state, str(self.game), video_id), self.video)
        self.video.write_bytes(b"replacement file of a different length")
        with self.assertRaises(ValueError):
            video_path(self.state, str(self.game), video_id)
        with self.assertRaises(ValueError):
            self.library.save(self.clip)
        self.assertEqual(self.library.list(), [])

    def test_bad_clip_or_point_never_replaces_a_saved_revision(self):
        saved = self.library.save(self.clip)
        for change in (dict(sport="football"), dict(schemaVersion=2), dict(schemaVersion=True), dict(tracks=None),
                       dict(coordinates="pixels"), dict(side="unknown"), dict(simulated=1),
                       dict(start=-1), dict(end=51.2), dict(end=172), dict(playhead=6)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.library.save(dict(saved, **change))
        for change in (dict(t=0), dict(t=5.1), dict(t=float("nan")), dict(x=1),
                       dict(confidence="confirmed"), dict(visibility="visible"), dict(source="simulation")):
            bad = deepcopy(saved)
            bad["tracks"][0]["points"][1].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.library.save(bad)
        for change in (dict(x=False), dict(x=-1), dict(x=float("inf")), dict(y=201), dict(y=None),
                       dict(confidence="simulated"), dict(source="unknown")):
            bad = deepcopy(saved)
            bad["tracks"][0]["points"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.library.save(bad)
        self.assertEqual(self.library.load(saved["id"]), saved)

    def test_identity_binding_and_ball_are_independent(self):
        player = self.clip["tracks"][0]
        ball = dict(player, id="B1", kind="ball", label="球", team=None, playerId=None)
        for tracks in ([dict(player, team="蓝")], [dict(player, playerId="unknown")],
                       [player, dict(player, id="T2")], [player, dict(ball, id="T1")],
                       [dict(ball, playerId="p7")], [dict(ball, team="红")], [ball, dict(ball, id="B2")]):
            with self.subTest(ids=[t["id"] for t in tracks]), self.assertRaises(ValueError):
                validate(dict(self.clip, tracks=tracks), self.context)
        saved = self.library.save(dict(self.clip, tracks=[player, ball]))
        self.assertEqual(saved["tracks"][1]["kind"], "ball")
        self.assertIsNone(saved["tracks"][1]["points"][1]["x"])
        self.metadata.write_text("{}", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.library.save(saved)

    def ball_clip(self, sport="basketball"):
        library = self.library
        if sport != "basketball":
            project = self.state.data_root / sport
            project.mkdir()
            (project / "video.mp4").write_bytes(b"synthetic fixture")
            sports_store.create(project, dict(sport=sport, name="训练", teams={
                "A": {"name": "红", "players": ["林"]}, "B": {"name": "蓝", "players": ["叶"]}}))
            library = Library(self.state, str(project))
        width, height = (100, 200) if sport == "basketball" else (1, 1)
        pairs = [dict(u=x, v=y, x=x * width, y=y * height) for x in (0, 1) for y in (0, 1)]
        gap = dict(t=.6, source="tracking", x=None, y=None, confidence="unknown", visibility="missing")
        points = [dict(gap, t=i/10, box=[.100001, .2, .12, .26], trackId="B1", score=.83,
                       method=method) for i, method in enumerate(("model", "motion", "hybrid", "appearance"))]
        points.append(gap)
        ball = dict(id="ball", kind="ball", label="球", playerId=None, team=None, review="pending", points=points)
        clip = dict(self.clip, sport=sport, videoId=library.context()["videos"][0]["id"],
                    coordinates=self.clip["coordinates"] if sport=="basketball" else "actor-perspective-v1",
                    calibration=pairs, tracks=[ball], analysis=dict(provider="CPU", samples=30, preset="medium",
                        device="cpu", ball=True, ballHz=12, ballSamples=60))
        return library, clip

    def test_ball_boxes_derive_image_centers_and_export_without_ground_coordinates(self):
        for sport in ("basketball", "football", "volleyball"):
            with self.subTest(sport=sport):
                library, clip = self.ball_clip(sport)
                for point in clip["tracks"][0]["points"]:
                    point.update(imageU=999, imageV=-1)
                saved = library.save(clip)
                reopened = Library(self.state, str(library.project)).load(saved["id"])
                self.assertEqual(reopened, saved)
                self.assertEqual((saved["analysis"]["ballHz"], saved["analysis"]["ballSamples"]), (12, 60))
                observed = reopened["tracks"][0]["points"]
                for i, method in enumerate(("model", "motion", "hybrid", "appearance")):
                    p = observed[i]
                    self.assertEqual((p["imageU"], p["imageV"], p["method"]), (.1100005, .23, method))
                    self.assertEqual((p["x"], p["y"], p["visibility"], p["confidence"]),
                                     (None, None, "missing", "unknown"))
                self.assertTrue({"method","box","imageU","imageV"}.isdisjoint(observed[-1]))

                # Correct a candidate manually, including a stale image observation in the input.
                observed[2].update(source="manual", confidence="confirmed", visibility="visible", x=.4, y=.5)
                reopened["tracks"][0]["review"] = "accepted"
                adjusted = library.save(reopened)
                manual = adjusted["tracks"][0]["points"][2]
                self.assertEqual((manual["x"], manual["y"]), (.4, .5))
                self.assertTrue({"method","box","imageU","imageV","trackId","score"}.isdisjoint(manual))
                self.assertEqual(adjusted, library.load(saved["id"]))
                outputs = {}
                for fmt in ("csv", "json"):
                    library.request("export", dict(format=fmt, clip=reopened), lambda _: self.root,
                                    lambda path, body: outputs.update({path.suffix: body}))
                rows = list(csv.DictReader(io.StringIO(outputs[".csv"].lstrip("\ufeff"))))
                self.assertEqual(list(rows[0])[-4:], ["breakBefore", "imageU", "imageV", "method"])
                self.assertEqual((rows[0]["imageU"], rows[0]["imageV"], rows[0]["method"]),
                                 ("0.1100005", "0.23", "model"))
                self.assertEqual((rows[0]["x"], rows[0]["y"], rows[0]["detectorTrackId"]), ("", "", "B1"))
                self.assertEqual((rows[2]["x"], rows[2]["y"]), ("0.4", "0.5"))
                self.assertEqual((rows[3]["method"], rows[3]["imageU"], rows[3]["imageV"]),
                                 ("appearance", "0.1100005", "0.23"))
                self.assertEqual((rows[3]["x"], rows[3]["y"]), ("", ""))
                for row in (rows[2], rows[-1]):
                    self.assertEqual((row["imageU"], row["imageV"], row["method"]), ("", "", ""))
                self.assertEqual(json.loads(outputs[".json"])["tracks"], adjusted["tracks"])

    def test_stationary_and_partial_ball_export_only_observed_geometry(self):
        library, clip = self.ball_clip("football")
        ball = clip["tracks"][0]
        points = ball["points"]
        points[0]["method"] = "stationary"
        # Inject stale full-ball coordinates. A visible patch cannot supply a centre.
        patch = [.1, .22, .11, .24]
        points[1].update(method="partial", box=patch, imageU=.11, imageV=.23)
        saved = library.save(clip)
        reopened = library.load(saved["id"])
        self.assertEqual(reopened, saved)
        self.assertEqual(reopened["tracks"][0]["review"], "pending")
        reopened["tracks"][0]["review"] = "accepted"
        confirmed = library.save(reopened)
        observed = confirmed["tracks"][0]["points"]
        self.assertEqual((observed[0]["method"], observed[0]["imageU"], observed[0]["imageV"]),
                         ("stationary", .1100005, .23))
        self.assertEqual((observed[1]["method"], observed[1]["box"], observed[1]["trackId"]),
                         ("partial", patch, "B1"))
        self.assertTrue({"imageU", "imageV"}.isdisjoint(observed[1]))
        for p in observed[:2]:
            self.assertEqual((p["x"], p["y"], p["visibility"], p["confidence"]),
                             (None, None, "missing", "unknown"))
        outputs = {}
        for fmt in ("csv", "json"):
            library.request("export", dict(format=fmt, clip=confirmed), lambda _: self.root,
                            lambda path, body: outputs.update({path.suffix: body}))
        self.assertEqual(json.loads(outputs[".json"])["tracks"], confirmed["tracks"])
        rows = list(csv.DictReader(io.StringIO(outputs[".csv"].lstrip("\ufeff"))))
        self.assertEqual((rows[0]["method"], rows[0]["imageU"], rows[0]["imageV"]),
                         ("stationary", "0.1100005", "0.23"))
        self.assertEqual(rows[1]["method"], "partial")
        self.assertEqual([float(rows[1][field]) for field in ("boxLeft", "boxTop", "boxRight", "boxBottom")],
                         patch)
        self.assertTrue(all(rows[1][name] == "" for name in ("imageU", "imageV", "x", "y")))
        for change in (dict(box=None), dict(visibility="visible", confidence="candidate", x=.4, y=.5)):
            invalid = deepcopy(confirmed)
            invalid["tracks"][0]["points"][1].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                library.save(invalid)
        self.assertEqual(library.load(confirmed["id"]), confirmed)

    def test_ball_sampling_bounds_and_legacy_boxes(self):
        library, clip = self.ball_clip()
        for key in ("ballHz", "ballSamples"):
            clip["analysis"].pop(key)
        for p in clip["tracks"][0]["points"]:
            p.pop("method", None)
        old = library.save(clip)
        self.assertTrue({"ballHz","ballSamples"}.isdisjoint(old["analysis"]))
        point = old["tracks"][0]["points"][0]
        self.assertNotIn("method", point)
        self.assertEqual(point["imageV"], .23)
        for preset, hz in (("low", 6), ("medium", 12), ("high", 20)):
            for count in (1, 2500):
                info = dict(clip["analysis"], preset=preset, ballHz=hz, ballSamples=count)
                self.assertEqual(validate(dict(clip, analysis=info), self.context)["analysis"],
                                 dict(info, stop=None))
        for change in (dict(ballHz=20), dict(ballHz=12.), dict(ballHz=True), dict(ballHz=None),
                       dict(ballSamples=0), dict(ballSamples=2501), dict(ballSamples=False),
                       dict(ballSamples=2.5), dict(ballSamples="60"), dict(ball=False, ballHz=12),
                       dict(ball=False)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                library.save(dict(old, analysis=dict(old["analysis"], **change)))
        self.assertEqual(library.load(old["id"]), old)

    def test_high_ball_sampling_round_trip_and_limits(self):
        self.assertEqual(BALL_HZ, {"low": 6, "medium": 12, "high": 30})
        library, clip = self.ball_clip()
        info = dict(clip["analysis"], preset="high")
        del info["ballHz"]
        for hz, limit in ((None, 2500), (20, 2500), (30, 3700)):
            with self.subTest(hz=hz):
                settings = dict(info, ballSamples=limit)
                if hz is not None:
                    settings["ballHz"] = hz
                saved = library.save(dict(clip, analysis=settings))
                loaded = library.load(saved["id"])
                self.assertEqual(loaded["analysis"], dict(settings, stop=None))
                self.assertEqual(library.save(loaded)["analysis"], loaded["analysis"])
                with self.assertRaisesRegex(ValueError, "球采样帧数"):
                    validate(dict(clip, analysis=dict(settings, ballSamples=limit+1)), self.context)
        for preset, hz in (("low", 20), ("medium", 20), ("low", 30), ("medium", 30),
                           ("high", 12), ("high", 20.), ("high", 30.)):
            with self.subTest(preset=preset, hz=hz), self.assertRaisesRegex(ValueError, "球采样频率"):
                library.save(dict(clip, analysis=dict(info, preset=preset, ballHz=hz)))

    def test_low_football_ball_bursts_reopen_and_reject_invalid_metadata(self):
        library, clip = self.ball_clip("football")
        info = dict(clip["analysis"], preset="low", ballHz=6, ballSamples=30)
        legacy = library.save(dict(clip, analysis=info))
        self.assertNotIn("ballBurstHz", library.load(legacy["id"])["analysis"])
        with self.assertRaisesRegex(ValueError, "球采样帧数"):
            library.save(dict(clip, analysis=dict(info, ballSamples=2501)))
        burst = dict(info, ballBurstHz=30, ballSamples=57)
        saved = library.save(dict(clip, analysis=burst))
        reopened = library.load(saved["id"])
        self.assertEqual(reopened["analysis"], dict(burst, stop=None))
        self.assertEqual(library.save(reopened)["analysis"], reopened["analysis"])
        validate(dict(clip, analysis=dict(burst, ballSamples=3700)), library.context())
        for change in (dict(ball=False), dict(ballHz=30), dict(ballBurstHz=30.0), dict(ballBurstHz=True),
                       dict(ballBurstHz=None), dict(ballBurstHz=6), dict(ballBurstHz="30"),
                       dict(ballSamples=3701), dict(ballSamples=0), dict(ballSamples=8.5),
                       dict(preset="medium", ballHz=12), dict(preset="high", ballHz=30)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                library.save(dict(clip, analysis=dict(burst, **change)))
        for missing in ("ballHz", "ballSamples"):
            incomplete = burst.copy()
            del incomplete[missing]
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                library.save(dict(clip, analysis=incomplete))
        for sport in ("basketball", "volleyball"):
            other, data = self.ball_clip(sport)
            with self.subTest(sport=sport), self.assertRaises(ValueError):
                other.save(dict(data, analysis=burst))

    def test_unsupported_ball_observations_cannot_overwrite_saved_data(self):
        library, clip = self.ball_clip()
        before = library.save(clip)
        for invalid in (dict(method="predicted"), dict(method=None), dict(method=[]), dict(box=None),
                        dict(box=[.1,.2,.1,.3]), dict(score=1.001), dict(trackId=""), dict(x=.6),
                        dict(visibility="visible", confidence="candidate", x=.4, y=.5)):
            changed = deepcopy(before)
            changed["tracks"][0]["points"][0].update(invalid)
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                library.save(changed)
        self.assertEqual(library.load(before["id"]), before)

    def test_demo_must_remain_simulated_and_unbound(self):
        demo = Library(self.state, "demo")
        clip = dict(self.clip, videoId=DEMO_VIDEO, simulated=True, start=0, end=12)
        track = clip["tracks"][0]
        track["playerId"] = None
        for point in track["points"]:
            point["source"] = "simulation"
            if point["visibility"] == "visible":
                point["confidence"] = "simulated"
        saved = demo.save(clip)
        self.assertTrue(demo.load(saved["id"])["simulated"])
        for bad in (dict(clip, simulated=False), dict(clip, end=12.1)):
            with self.assertRaises(ValueError):
                demo.save(bad)
        with self.assertRaises(ValueError):
            self.library.save(dict(clip, videoId=self.clip["videoId"], tracks=[dict(track, playerId="p7")]))

    def test_csv_and_json_export_keep_gaps_and_both_time_axes(self):
        before = self.snapshot()
        self.clip["tracks"][0]["label"] = " =1+2,林"
        choose = Mock(return_value=self.root)

        def export(fmt):
            result = self.library.request("export", {"format": fmt, "clip": self.clip}, choose,
                                          lambda path, body: path.write_bytes(body.encode("utf-8")))
            path = Path(result["path"])
            self.assertEqual((path.parent, path.suffix), (self.root, "." + fmt))
            return path.read_bytes().decode("utf-8")

        data = export("csv")
        self.assertTrue(data.startswith("\ufeff"))
        rows = list(csv.DictReader(io.StringIO(data[1:])))
        self.assertEqual(len(rows), 3)
        missing = rows[1]
        self.assertEqual(missing["side"], "right")
        self.assertEqual((missing["trackId"], missing["playerId"], missing["team"]), ("T1", "p7", "红"))
        self.assertEqual((missing["clipTime"], missing["videoTime"]), ("0.125", "51.325"))
        self.assertEqual((missing["x"], missing["y"], missing["visibility"]), ("", "", "missing"))
        self.assertEqual(missing["label"], "' =1+2,林")
        exported = json.loads(export("json"))
        self.assertEqual(exported, validate(self.clip, self.context))
        self.assertEqual(exported["tracks"][0]["label"], " =1+2,林")
        self.assertEqual(self.library.list(), [])
        self.assertEqual(before, self.snapshot())

    def test_cancel_and_invalid_export_do_not_write(self):
        choose, write = Mock(return_value=None), Mock()
        for fmt in ("csv", "json"):
            self.assertEqual(self.library.request("export", {"format": fmt, "clip": self.clip}, choose, write),
                             {"cancelled": True})
        choose.reset_mock()
        for payload in ({"format": "csv", "clip": None}, {"format": "xml", "clip": self.clip}):
            with self.assertRaises(ValueError):
                self.library.request("export", payload, choose, write)
        choose.assert_not_called()
        write.assert_not_called()
        self.assertFalse(self.state.support_root.exists())

    def test_field_sports_manual_tracks_reopen_and_export_without_match_writes(self):
        for sport in ("football", "volleyball"):
            with self.subTest(sport=sport):
                project = self.state.data_root / sport
                project.mkdir()
                video = project / "original.mp4"
                video.write_bytes(b"temporary sports fixture")
                sports_store.create(project, dict(sport=sport, name="训练", teams={
                    "A": {"name": "红", "players": ["林"]}, "B": {"name": "蓝", "players": ["林"]}}))
                def snapshot():
                    return {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in project.iterdir()}
                before = snapshot()
                library = Library(self.state, str(project))
                ctx = library.context()
                clip = deepcopy(self.clip)
                clip.update(sport=sport, videoId=ctx["videos"][0]["id"], coordinates="actor-perspective-v1")
                player = clip["tracks"][0]
                player.update(playerId=ctx["players"][1]["id"], team="B")
                player["points"][0].update(x=.83, y=.0625)
                player["points"][2].update(x=1, y=0)
                saved = library.save(clip)
                reopened = Library(self.state, str(project))
                self.assertEqual(reopened.load(saved["id"]), saved)
                self.assertEqual(video_path(self.state, str(project), clip["videoId"]), video)
                outputs = {}
                for fmt in ("csv", "json"):
                    library.request("export", dict(format=fmt, clip=saved), lambda _: self.root,
                                    lambda path, body: outputs.update({path.suffix: body}))
                rows = list(csv.DictReader(io.StringIO(outputs[".csv"].lstrip("\ufeff"))))
                self.assertEqual((rows[0]["sport"], rows[0]["coordinates"], rows[0]["team"]),
                                 (sport, "actor-perspective-v1", "B"))
                self.assertEqual((rows[0]["x"], rows[0]["y"], rows[0]["videoTime"]), ("0.83", "0.0625", "51.2"))
                self.assertEqual((rows[1]["x"], rows[1]["y"]), ("", ""))
                self.assertEqual(json.loads(outputs[".json"]), validate(clip, ctx))
                for change in (dict(simulated=True, tracks=[]), dict(coordinates="basketball-half-percent-v1"),
                               dict(calibration=[]), dict(analysis={}), dict(tracks=[dict(player, team="A")]),
                               dict(tracks=[dict(player, team="C", playerId=None)])):
                    with self.assertRaises(ValueError):
                        library.save(dict(saved, **change))
                for change in (dict(x=-.02), dict(y=1.01), dict(source="simulation"), dict(source="tracking")):
                    invalid = deepcopy(saved)
                    invalid["tracks"][0]["points"][0].update(change)
                    with self.assertRaises(ValueError):
                        library.save(invalid)
                self.assertEqual(reopened.load(saved["id"]), saved)
                self.assertEqual(snapshot(), before)
