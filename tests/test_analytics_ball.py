"""Ball tracking safety and behaviour on synthetic frames. No network or weights."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from src import analytics_ball as ball, analytics_worker as worker
from src.analytics_detector import _ball_colors, _jerseys

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None


def dot(x, y=100, method="motion", score=.92, diameter=10):
    r = diameter / 2
    return ball.Candidate(x, y, diameter, score, (195, 205, 210), method,
                          ((x-r)/500, (y-r)/300, (x+r)/500, (y+r)/300))


def frames(xs, method="motion", score=.92):
    return [(i*.05, [] if x is None else [dot(x, method=method, score=score)]) for i,x in enumerate(xs)]


class BallAssociationTests(unittest.TestCase):
    def test_partial_patches_cannot_bootstrap_or_resolve_a_dispute(self):
        profile = ball.appearance.Profile((195,205,210),10,True)
        rows = frames([10,16,22,28,None,None,None,None,None,None,None,None])
        patches = [[dot(10+6*i,method="partial",diameter=5)] for i in range(len(rows))]
        got = ball.associate(rows,"basketball",profile=profile,patches=patches)
        self.assertEqual(got[4]["method"],"partial")
        self.assertNotIn("box",got[-1])  # bounded by the actual clock
        patches[4].append(dot(35,method="partial",diameter=5))
        disputed = ball.associate(rows,"basketball",profile=profile,patches=patches)
        self.assertTrue(all("box" not in p for p in disputed[4:]))
        empty = ball.associate(frames([None]*len(rows)),"basketball",profile=profile,patches=patches)
        self.assertTrue(all("box" not in p for p in empty))

    def test_still_candidates_do_not_override_a_moving_ball_or_connect_across_time_jump(self):
        moving = frames([30,40,50,60,70,80,90,100,110,120])
        spare = [[dot(180,method="stationary")] for _ in moving]
        points = ball.associate(moving,"football",still=spare)
        self.assertTrue(all(p.get("method")=="motion" for p in points))
        rows = [(i*.05 + (1 if i>=8 else 0),[]) for i in range(16)]
        stationary = [[dot(180,method="stationary")] for _ in rows]
        points = ball.associate(rows,"football",still=stationary)
        self.assertNotEqual(points[7]["trackId"],points[8]["trackId"])
        self.assertTrue(points[8]["breakBefore"])

    def test_stationary_highlight_can_shrink_but_cannot_drift_or_cross_an_absence(self):
        rows = frames([None]*24)
        still = [[dot(150,method="stationary",diameter=8)] for _ in rows]
        for i,width in ((9,6),(10,11)):
            still[i] = [dot(150,method="stationary",diameter=width,score=.58)]
        still[11] = []
        still[12] = [dot(150,method="stationary",diameter=8,score=.58)]
        result = ball.associate(rows,"football",still=still)
        self.assertEqual(result[8]["trackId"],result[10]["trackId"])
        self.assertEqual(result[11],{"t":rows[11][0]})
        self.assertTrue(result[12]["breakBefore"])
        drifting = [[dot(120+2*i,method="stationary",diameter=8)] for i in range(24)]
        self.assertFalse(any("box" in p for p in ball.associate(rows,"football",still=drifting)))

    def test_football_burst_rechecks_the_speed_at_a_sample_rate_change(self):
        # A large jump in 167 ms followed by tiny steps in 33 ms. These
        # glints must not become a path at the start of a fast interval.
        rows = [(t,[dot(x,diameter=5)]) for t,x in
                ((0,120),(.167,188),(.2,189),(.234,190))]
        contacts = [[] for _ in rows]
        self.assertFalse(any("box" in p for p in ball.associate(rows,"football",contacts=contacts)))
        real = [(t,[dot(120+300*t,diameter=5)]) for t,_ in rows]
        self.assertTrue(all("box" in p for p in ball.associate(real,"football",contacts=contacts)))

    def test_measured_release_needs_a_single_highlight_and_actual_flight(self):
        rows = [(i/30,[] if i<=1 else [dot(30+25*i)]) for i in range(7)]
        first = dot(55,diameter=8,score=.76)
        for prior,flash,accept in [([],[],False),([first],[first],False),
                                   ([],[first,dot(56)],False),
                                   ([],[first],True)]:
            contacts = [prior,flash,[],[],[],[],[]]
            result = ball.associate(rows,"football",contacts=contacts)
            self.assertEqual("box" in result[1],accept)
            self.assertNotIn("box",result[0])
            if accept:
                self.assertEqual(result[1]["trackId"],result[2]["trackId"])
                self.assertEqual(result[1]["box"],[round(n,6) for n in first.box])

    def test_fast_endpoints_require_a_unique_neighbour_and_real_motion(self):
        # A hybrid detection can match either motion or appearance. Only
        # a match with an actual moving contour validates a release.
        rows = [(i/30,[dot(30+25*i)] if 2<=i<=5 else []) for i in range(9)]
        contacts = [[] for _ in rows]
        adjacent = [[] for _ in rows]
        adjacent[1] = [dot(55,score=.75)]
        adjacent[6] = [dot(180)]
        adjacent[7] = [dot(205)]
        def hits():
            measured = ball.associate(rows,"football",contacts=contacts,adjacent=adjacent)
            return [i for i,p in enumerate(measured) if "box" in p]
        self.assertEqual(hits(),[1,2,3,4,5,6])
        rows[3] = (3/30,[dot(105,method="hybrid")])
        self.assertEqual(hits(),[2,3,4,5])
        hit = rows[3][1][0]
        rows[3] = (3/30,[ball.Candidate(**dict(vars(hit),motion_match=True))])
        self.assertEqual(hits(),[1,2,3,4,5,6])
        contacts[1].append(dot(56))
        adjacent[6].append(dot(181))
        self.assertEqual(hits(),[2,3,4,5])

    def test_old_low_football_cache_reuses_people_and_refreshes_only_ball_once(self):
        with TemporaryDirectory() as folder:
            src = Path(folder)/"clip.mp4"
            src.touch()
            cache = Path(folder)/"cache"/"run.json"
            raw = dict(stop=None,provider="test",samples=[dict(t=0,player=[],ball=[])],
                       ballFrames=[dict(t=0),dict(t=.167)])
            worker.save_cache(cache,raw)
            spec = dict(sport="football",device="cpu",preset="low",ball=True,start=10,end=11,
                        pairs=[],source=str(src),cache=str(cache))
            frames = ball.associate([(i/30,[dot(35+16*i)]) for i in range(5)],
                                    "football") + [dict(t=.167),dict(t=.333)]
            with patch.dict("sys.modules",{"cv2":Mock()}), \
                    patch.object(worker,"sample_frames") as decode, \
                    patch.object(worker,"calibrate",return_value=dict(matrix=None,errorM=0)), \
                    patch.object(ball,"observe",return_value=(frames,None)) as observe:
                people = worker.analyse(dict(spec,ball=False),Mock())
                self.assertTrue(people["cached"])
                self.assertNotIn("ballBurstHz",people)
                decode.assert_not_called()
                result = worker.analyse(spec,Mock())
                self.assertFalse(result["cached"])
                self.assertEqual((result["ballHz"],result["ballBurstHz"],result["ballSamples"]),(6,30,7))
                points = result["tracks"][0]["points"]
                self.assertEqual(points[-1]["videoTime"],10.167)
                self.assertNotIn("box",points[-1])
                self.assertEqual(worker.analyse(spec,Mock()),dict(result,cached=True))
                decode.assert_called_once_with(src,10,11,"low",ball=True,sport="football")
                observe.assert_called_once()
            cached = worker.read_cache(cache)
            self.assertEqual(cached["samples"],raw["samples"])
            self.assertEqual(cached["ballRevision"],worker.BALL_REVISION)
            for hz in (True,30.,20,60):
                worker.save_cache(cache,dict(cached,ballBurstHz=hz))
                self.assertIsNone(worker.read_cache(cache))

    def test_existing_burst_cache_also_refreshes_outdated_ball_association(self):
        with TemporaryDirectory() as folder:
            src = Path(folder)/"clip.mp4"
            src.touch()
            cache = Path(folder)/"cache"/"run.json"
            samples = [dict(t=0,player=[],ball=[]),dict(t=.333,player=[],ball=[])]
            worker.save_cache(cache,dict(stop=None,provider="test",samples=samples,
                                         ballFrames=[dict(t=0),dict(t=.167)],ballBurstHz=30))
            spec = dict(sport="football",device="cpu",preset="low",ball=True,start=0,end=1,
                        pairs=[],source=str(src),cache=str(cache))
            with patch.dict("sys.modules",{"cv2":Mock()}), \
                    patch.object(worker,"sample_frames") as decode, \
                    patch.object(worker,"calibrate",return_value=dict(matrix=None,errorM=0)), \
                    patch.object(ball,"observe",return_value=([dict(t=0)],dict(t=.1,reason="cut"))):
                self.assertTrue(worker.analyse(dict(spec,ball=False),Mock())["cached"])
                first = worker.analyse(spec,Mock())
                self.assertFalse(first["cached"])
                self.assertEqual(first["samples"],1)
                self.assertEqual(first["stop"]["t"],.1)
                self.assertEqual(worker.analyse(spec,Mock()),dict(first,cached=True))
                decode.assert_called_once_with(src,0,1,"low",ball=True,sport="football")

    def test_burst_clock_matches_model_and_base_on_fractional_frame_boundaries(self):
        from src.analytics_football_sampling import select
        fake = Mock()
        frame = Mock(shape=(180,320,3))
        def decode(pts,start,end,preset="low",**kwargs):
            stream = fake.VideoCapture.return_value
            stream.grab.side_effect = [True]*len(pts)+[False]
            stream.get.side_effect = pts
            stream.retrieve.return_value = True,frame
            return list(worker.sample_frames("video",start,end,preset,**kwargs))
        with patch.dict("sys.modules",{"cv2":fake}), \
                patch.object(ball.stationary,"regions",return_value=[]), \
                patch.object(ball.football,"_flashes",return_value=[]):
            # 29.97 fps, clip start 1 ms into the first frame.
            pts = [i*1001/30 for i in range(32)]
            player = decode(pts,.001,1.001)
            base = decode(pts,.001,1.001,ball=True)
            dense = decode(pts,.001,1.001,ball=True,sport="football")
            selected = list(select(dense,None))
            self.assertEqual([t for t,_ in player],[.032,.366,.666])
            self.assertEqual(selected,base)
            self.assertTrue(all(p in selected for p in player))
            # Two distinct PTS on either side of a clock boundary both
            # round to .333. They must not produce duplicate cache entries.
            pts = [0,33,67,100,133,168,202,247,279,332.7,333,368,400,500]
            high = decode(pts,0,.5,"high",ball=True)
            self.assertEqual([t for t,_ in high].count(.333),1)
            dense = decode(pts,0,.5,ball=True,sport="football")
            self.assertIn(.333,[t for t,_ in dense])
            self.assertNotIn(.3327,[t for t,_ in dense])
            self.assertEqual(list(select(dense,None)),decode(pts,0,.5,ball=True))
            # If the second frame is outside the clip, retain the first.
            tail = decode(pts,0,.3329,ball=True,sport="football")
            self.assertEqual(tail[-1][0],.3327)
            # Here only the 6 Hz clock crosses a boundary. All clocks
            # still need the same image, not just the same stored time.
            pts = [166.05,166.4,400,500]
            early = Mock(shape=frame.shape)
            for options in ({},{"ball":True},{"ball":True,"sport":"football"}):
                fake.VideoCapture.return_value.retrieve.side_effect = [
                    (True,early),(True,frame),(True,frame)]
                data = decode(pts,0,.5,**options)
                if "sport" in options:
                    data = list(select(data,None))
                self.assertEqual(data[0],(.166,frame))

    def test_profile_needs_consistent_model_evidence_in_one_shot(self):
        def row(t,x,score=.6):
            return dict(t=t,ball=[dict(tone=[30,45,129],box=dot(x).box,score=score)])
        def learn(*rows):
            return ball.appearance.learn(rows,500,300)
        self.assertIsNone(learn(row(0,50)))
        self.assertIsNone(learn(row(0,50),row(.1,400)))
        self.assertIsNone(learn(row(0,50),row(1,51)))
        self.assertIsNone(learn(row(0,50,.25),row(.1,55,.25)))
        self.assertTrue(learn(row(0,50),row(.1,60),row(.2,71)).distinctive)

    def test_peak_recheck_needs_a_unique_observation_and_never_fills_the_gap(self):
        single = frames([30,40,50,60,None,80])
        result = ball.associate(single,"volleyball")
        self.assertEqual(result[4],{"t":.2})
        self.assertTrue(result[5]["breakBefore"])
        self.assertEqual(result[5]["trackId"],"B2")
        single[-1][1].append(dot(82))
        self.assertNotIn("box",ball.associate(single,"volleyball")[-1])
        backwards = frames([100,None,120,130,140,150])
        self.assertTrue(ball.associate(backwards,"basketball")[2]["breakBefore"])
        wrong = frames([30,40,50,60,None,105])
        self.assertNotIn("box",ball.associate(wrong,"basketball")[-1])

    def test_occlusion_can_support_two_real_pairs_without_a_cross_gap_edge(self):
        for sport in ("football","basketball","volleyball"):
            for count in (1,2):
                rows = frames([20,30]+[None]*count+[40+10*count,50+10*count])
                points = ball.associate(rows,sport)
                self.assertEqual([p.get("trackId") for p in points],
                                 ["B1","B1"]+[None]*count+["B2","B2"])
                self.assertTrue(points[-2]["breakBefore"])
                rows[-1][1].append(dot(180))
                self.assertFalse(any("box" in p for p in ball.associate(rows,sport)))
            for xs in ([20,30,None,30,20], [20,30,None,None,None,70,80], [20,30,None,80,90]):
                self.assertFalse(any("box" in p for p in ball.associate(frames(xs),sport)))

    def test_cache_accepts_a_long_30_hz_clip_but_not_an_invalid_swatch(self):
        with TemporaryDirectory() as root:
            path = Path(root)/"cache"/"run.json"
            detection = dict(score=.8, box=[.2,.3,.23,.35],tone=[20,30,120])
            raw = dict(samples=[dict(t=0,player=[],ball=[detection])],provider="test",stop=None,
                       ballFrames=[{"t":i/30} for i in range(3600)])
            raw["ballFrames"][4].update(method="appearance",box=detection["box"],score=.91,trackId="B1")
            worker.save_cache(path,raw)
            self.assertEqual(worker.read_cache(path),raw)
            for tone in ([1,2,256],[True,1,1],[-1,0,0],[1,2],"123"):
                detection["tone"]=tone
                worker.save_cache(path,raw)
                self.assertIsNone(worker.read_cache(path))

    def test_two_unrelated_segments_never_share_a_trail(self):
        rows = frames([20,40,60,80,160,180,200,220])
        points = ball.associate(rows, "football")
        self.assertTrue(all(p.get("box") for p in points))
        self.assertEqual(points[3]["trackId"], "B1")
        self.assertEqual(points[4]["trackId"], "B2")
        self.assertTrue(points[4]["breakBefore"])

    def test_motion_requires_consensus_not_an_isolated_highlight(self):
        for sport in ("basketball", "football", "volleyball"):
            for xs in ([30, 40], [50]*5, [10, 20, 200, 210], [20,None,40,None,60]):
                self.assertFalse(any("box" in p for p in ball.associate(frames(xs), sport)))
            two = [(i*.05,[dot(40+i*12),dot(420-i*10,y=200)]) for i in range(7)]
            self.assertFalse(any("box" in p for p in ball.associate(two, sport)))

    def test_position_is_from_measured_box_and_missing_points_stay_empty(self):
        rows = frames([30,40,50,60,None,None,90,100,110,120])
        result = ball.associate(rows,"basketball")
        self.assertEqual(result[4],{"t":.2})
        self.assertTrue(result[6]["breakBefore"])
        self.assertEqual(result[6]["box"],[round(x, 6) for x in dot(90).box])
        for sport in ("basketball","football","volleyball"):
            spec = dict(start=12.5, sport=sport, ball=True)
            raw = dict(samples=[dict(t=0,player=[],ball=[])],ballFrames=result)
            tr, = worker.trajectory_samples(spec,raw,None)
            self.assertEqual((tr["review"],tr["kind"]),("pending","ball"))
            self.assertEqual(tr["points"][6]["videoTime"],12.8)
            self.assertEqual(tr["points"][6]["method"],"motion")
            self.assertTrue(all(p["x"] is None and p["y"] is None for p in tr["points"]))
            self.assertNotIn("box",tr["points"][4])
            self.assertFalse(worker.trajectory_samples(dict(spec,ball=False),raw,None))

    def test_model_clock_does_not_fill_intermediate_frames(self):
        rows = frames([40,None,50,None,60], "model")
        result = ball.associate(rows, "volleyball", {0,.1,.2})
        self.assertEqual([i for i,p in enumerate(result) if "box" in p], [0,2,4])
        self.assertTrue(result[2]["breakBefore"])
        weak = frames([40,50,60,70,80], "model", .15)
        self.assertFalse(any("box" in p for p in ball.associate(weak,"basketball")))

    def test_cache_keeps_ball_clock_but_rejects_invalid_observations(self):
        with TemporaryDirectory() as root:
            path = Path(root)/"cache"/"ball.json"
            data = dict(samples=[dict(t=0,player=[],ball=[])],stop=None,provider="test",
                        ballFrames=ball.associate(frames([30,40,50,60]),"basketball"))
            worker.save_cache(path, data)
            self.assertEqual(worker.read_cache(path),data)
            for method in ("stationary","partial"):
                updated = dict(data,ballFrames=[dict(p,method=method) for p in data["ballFrames"]])
                worker.save_cache(path,updated)
                self.assertEqual(worker.read_cache(path),updated)
            for change in ({"method":"guess"},{"box":[.2,.1,.1,.6]}, {"t":.08}, {"trackId":"V1"}):
                bad = [*data["ballFrames"]]
                bad[-1] = dict(bad[-1], **change)
                worker.save_cache(path,dict(data,ballFrames=bad))
                self.assertIsNone(worker.read_cache(path))
            worker.save_cache(path,dict(data,stop={"t":.11,"reason":"cut"}))
            self.assertIsNone(worker.read_cache(path))


@unittest.skipUnless(cv2 is not None,"Optional OpenCV runtime")
class BallFrameTests(unittest.TestCase):
    def test_low_football_catches_a_flight_entirely_between_base_samples(self):
        for first in range(11,16):
            with self.subTest(first=first):
                # At 30 fps the baseline contains indices 0,5,10,15...
                # Four successive frames may all fall between samples.
                frames = []
                for i in range(30):
                    image = self.court("football")
                    if first<=i<first+4:
                        k = i-first
                        cv2.circle(image,(50+27*k,130-6*k),5,(245,245,245),-1)
                    frames.append((round(i/30,3),image))
                raw = dict(samples=[dict(t=t,ball=[],player=[]) for t,_ in frames[::10]],stop=None)
                out,stop = ball.observe(iter(frames),raw,"football","low",Mock())
                self.assertIsNone(stop)
                stamps = [p["t"] for p in out]
                self.assertEqual(stamps,sorted(set(stamps)))
                self.assertLess(len(stamps),len(frames))
                self.assertTrue(set(t for t,_ in frames[::5]).issubset(stamps))
                hits = [p for p in out if "box" in p]
                self.assertEqual([p["t"] for p in hits],[t for t,_ in frames[first:first+4]])
                for k,p in enumerate(hits):
                    self.assertAlmostEqual(sum(p["box"][::2])*320,50+27*k,delta=1)
                    self.assertAlmostEqual(sum(p["box"][1::2])*180,130-6*k,delta=1)

    def test_football_at_boot_needs_independent_outgoing_motion(self):
        player = dict(box=[.1,.12,155/640,182/360],score=.84)
        for count in (1,7):
            video = []
            for i in range(30):
                f = self.court("football")
                if 11<=i<11+count:
                    cv2.circle(f,(151+23*(i-11),160-4*(i-11)),5,(245,245,245),-1)
                video.append((round(i/30,3),f))
            raw = dict(samples=[dict(t=t,ball=[],player=[player]) for t,_ in video[::10]],stop=None)
            for preset in ("low","high"):
                with self.subTest(preset=preset,count=count):
                    out,_ = ball.observe(iter(video),raw,"football",preset,Mock())
                    hits = [p for p in out if "box" in p]
                    if count==1:
                        self.assertFalse(hits)
                    else:
                        self.assertEqual(len(hits),7)
                        self.assertAlmostEqual(sum(hits[0]["box"][::2])*320,151,delta=1)
                        self.assertEqual(len({p["trackId"] for p in hits}),1)

    def test_low_football_glare_and_brief_exposure_on_turf(self):
        def run(count):
            video = []
            for i in range(30):
                f = self.court("football")
                if 11<=i<11+count:
                    cv2.circle(f,(120,115),5,(203,209,206),-1)
                    cv2.circle(f,(120,114),4,(246,250,246),-1)
                video.append((round(i/30,3),f))
            raw = dict(samples=[dict(t=t,ball=[],player=[]) for t,_ in video[::10]],stop=None)
            return ball.observe(iter(video),raw,"football","low",Mock())[0]
        # One flash cannot become a trajectory, a genuine short stop can.
        for length in (0,1,2):
            self.assertFalse(any("box" in r for r in run(length)))
        out = run(10)
        self.assertEqual([r["t"] for r in out if "box" in r],[round(i/30,3) for i in range(11,21)])

    def test_intermediate_cut_does_not_leak_buffered_frames_into_track(self):
        base = self.court("football")
        for change in (np.zeros_like(base),base[:180,:320],None,base[:,:,0]):
            video = [(round(i/30,3), change if i==12 else base) for i in range(30)]
            raw = dict(samples=[dict(t=t,ball=[],player=[]) for t,_ in video[::10]],stop=None)
            out,stop = ball.observe(iter(video),raw,"football","low",Mock())
            self.assertEqual(stop["t"],.4)
            self.assertTrue(all(p["t"]<.4 for p in out))
            self.assertTrue(all("box" not in p for p in out))

    def test_football_pan_between_base_frames_ends_run_and_flushes_previous_samples(self):
        field = np.full((360,640,3),(60,120,60),dtype=np.uint8)
        for x,y in ((100,80),(520,80),(100,280),(520,280),(310,170)):
            cv2.line(field,(x-27,y),(x+27,y),(230,230,230),2)
            cv2.line(field,(x,y-16),(x,y+16),(230,230,230),2)
        pan = np.roll(field,12,axis=1)
        video = [(i/30,pan if 11<=i<=13 else field) for i in range(30)]
        raw = dict(samples=[dict(t=round(t,3),ball=[],player=[]) for t,_ in video[::10]],stop=None)
        out,stop = ball.observe(iter(video),raw,"football","low",Mock())
        self.assertEqual(stop["t"],.367)
        self.assertEqual([p["t"] for p in out],[0,.167,.333])

    def test_low_football_checks_the_first_occluded_frame_without_a_reappearance(self):
        video = []
        for i in range(40):
            f = self.court("football")
            if i<=30:
                cv2.circle(f,(120,115),5,(203,209,206),-1)
                cv2.circle(f,(120,114),4,(246,250,246),-1)
            video.append((i/30,f))
        raw = dict(samples=[dict(t=round(t,3),ball=[],player=[]) for t,_ in video[::10]],stop=None)
        out,stop = ball.observe(iter(video),raw,"football","low",Mock())
        self.assertIsNone(stop)
        last = max(i for i,p in enumerate(out) if "box" in p)
        self.assertEqual(out[last]["t"],1.)
        self.assertEqual(out[last+1],dict(t=1.033))

    def test_dark_shorts_under_a_bright_jersey_cannot_seed_a_second_still_ball(self):
        f = self.court("football")
        for x in (120,225):
            cv2.circle(f,(x,115),5,(203,209,206),-1)
            cv2.circle(f,(x,114),4,(246,250,246),-1)
        cv2.rectangle(f,(116,121),(124,123),(18,22,16),-1)  # contact shadow
        cv2.rectangle(f,(221,121),(229,134),(18,22,16),-1)  # shorts
        candidates = ball.stationary.regions(f,[])
        self.assertEqual([round(sum(box[::2])*320) for clear,box in candidates if clear],[120])

    def test_ten_fps_football_preserves_brief_motion_on_the_original_clock(self):
        video = []
        for i in range(15):
            f = self.court("football")
            if 5<=i<=8:
                cv2.circle(f,(50+27*(i-5),130),5,(245,245,245),-1)
            video.append((i/10,f))
        raw = dict(samples=[dict(t=t,ball=[],player=[]) for t,_ in video[::4]],stop=None)
        out,_ = ball.observe(iter(video),raw,"football","low",Mock())
        self.assertEqual([p["t"] for p in out if "box" in p],[.5,.6,.7,.8])
        self.assertTrue(all(p["t"] in dict(video) for p in out))

    def test_football_queue_obeys_vfr_camera_stop_and_empty_intervals(self):
        from src.analytics_football_sampling import select
        img = self.court("football")
        pts = [0,.033,.080,.127,.189,.234,.321,.370,.421,.503,.613,.747]
        video = [(t,img) for t in pts]
        self.assertEqual([t for t,_ in select(iter(video),None)],[0,.189,.370,.503,.747])
        self.assertEqual([t for t,_ in select(iter(video),dict(t=.36))],[0,.189])
        slow = [(i/4,img) for i in range(5)]
        self.assertEqual([t for t,_ in select(iter(slow),None)],[i/4 for i in range(5)])

    def test_burst_can_separate_a_bright_core_from_a_dim_edge(self):
        from src.analytics_football_sampling import split_merged
        delta = np.zeros((48,64),np.uint8)
        cv2.line(delta,(30,21),(39,16),25,2)
        cv2.circle(delta,(31,24),4,90,-1)
        parts = split_merged(delta,25,14,17,17)
        self.assertEqual([cv2.boundingRect(p) for p in parts],[(27,20,9,9)])
        self.assertFalse(split_merged(np.minimum(delta,25),25,14,17,17))

    def test_stationary_football_on_grass_requires_unique_sustained_observations(self):
        def surface(xs):
            pitch = self.court("football")
            # Flat painted disk, a line intersection, and a white shoe
            # under a dark sock. No player model is available to mask them.
            cv2.circle(pitch,(123,201),6,(247,247,247),-1)
            cv2.line(pitch,(400,180),(578,180),(255,255,255),4)
            cv2.rectangle(pitch,(347,76),(354,106),(40,28,23),-1)
            for x in [350,*xs]:
                cv2.circle(pitch,(x,110),5,(203,209,206),-1)
                cv2.circle(pitch,(x,109),4,(246,250,246),-1)
            return pitch

        def detect(choices,sport="football"):
            frames = [(i/30,surface(xs)) for i,xs in enumerate(choices)]
            raw = dict(samples=[dict(t=t,ball=[],player=[]) for t,_ in frames[::3]],stop=None)
            return ball.observe(frames,raw,sport,"high",Mock())[0]

        for xs in ([],[155,232]):
            self.assertFalse(any("box" in p for p in detect([xs]*14)))
        self.assertFalse(any("box" in p for p in detect([[155]]*3+[[]]*9)))
        self.assertFalse(any("box" in p for p in detect([[155]]*14,"volleyball")))
        result = detect([[155]]*13+[[]]*9+[[155]]*14)
        self.assertTrue(all("box" not in p for p in result[13:22]))
        self.assertTrue(result[22]["breakBefore"])
        self.assertNotEqual(result[12]["trackId"],result[22]["trackId"])
        for p in result[:13]+result[22:]:
            self.assertEqual(p["method"],"stationary")
            self.assertAlmostEqual(sum(p["box"][::2])*320,155,delta=1)

    def test_partial_occlusion_keeps_only_visible_patch_and_stops_at_full_cover(self):
        for sport,tone in (("basketball",(25,35,149)),("volleyball",(27,180,221))):
            frames,samples = [],[]
            # A passing occluder covers more than two thirds, then all
            # of the ball. Strong model hits occur only outside that range.
            for i in range(39):
                f = self.court(sport)
                f[50:270,150:320]=(29,42,49)
                cv2.circle(f,(220,150),12,tone,-1)
                if 10<=i<29:
                    f[127:174, (203 if 15<=i<24 else 216):246]=(60,46,36)
                frames.append((i/30,f))
                if i%3==0:
                    shots = [] if 10<=i<29 else [dict(box=[208/640,138/360,232/640,162/360],
                                                        tone=list(tone),score=.72)]
                    samples.append(dict(t=i/30,ball=shots,player=[dict(box=[.23,.14,.5,.75],score=.9)]))
            raw = dict(samples=samples,stop=None)
            result,stop = ball.observe(frames,raw,sport,"high",Mock())
            self.assertIsNone(stop)
            self.assertTrue(all("box" not in p for p in result[15:24]))
            self.assertNotEqual(result[14]["trackId"],result[24]["trackId"])
            for p in result[10:15]+result[24:29]:
                self.assertEqual(p["method"],"partial")
                self.assertLessEqual(p["box"][2]*640,216.001)
            # No independent colour evidence, including after an early cut.
            for sample in samples:
                sample["ball"] = []
            no_profile,_ = ball.observe(frames,raw,sport,"high",Mock())
            self.assertFalse(any(p.get("method")=="partial" for p in no_profile))

    def test_camera_cut_discards_the_profile_of_later_frames(self):
        video = []
        for i in range(10):
            f = self.court("basketball")
            cv2.circle(f,(150+4*i,140),12,(25,35,144),-1)
            video.append((i/30,f))
        people = [dict(box=[.15,.1,.4,.7],score=.8)]
        shot = dict(box=[.32,.35,.36,.42],score=.65,tone=[25,35,144])
        raw = dict(samples=[dict(t=i/10,ball=[shot] if i>=2 else [],player=people)
                            for i in range(4)],stop=None)
        with patch.object(ball,"CameraGuard") as guard:
            guard.return_value.update.side_effect = [None]*6+["cut"]
            result,stop = ball.observe(video,raw,"basketball","high",Mock())
        self.assertEqual(stop["t"],.2)
        self.assertEqual(result,[{"t":i/30} for i in range(6)])

    def test_streaks_must_be_moving_along_their_long_axis(self):
        for sport in ("football","basketball","volleyball"):
            for angle in (0,90):
                with self.subTest(sport=sport,angle=angle):
                    video=[]
                    for i in range(12):
                        frame = self.court(sport)
                        cv2.ellipse(frame,(45+46*i,120),(10,4),angle,0,360,(10,44,205),-1)
                        video.append((i/30,frame))
                    raw = dict(samples=[dict(t=t,player=[],ball=[]) for t,_ in video[::3]],stop=None)
                    result,_ = ball.observe(video,raw,sport,"high",Mock())
                    hits = [p for p in result if "box" in p]
                    if angle==90:
                        self.assertFalse(hits)
                    else:
                        self.assertGreaterEqual(len(hits),8)
                        for p in hits:
                            l,_,r,_ = p["box"]
                            self.assertAlmostEqual((l+r)*320,45+46*30*p["t"],delta=1)

    def test_motionless_ball_against_a_jersey_and_real_occlusion(self):
        for sport,tone in (("basketball",(22,36,145)),("football",(220,220,220)),
                           ("volleyball",(35,200,225))):
            frames, samples = [], []
            for i in range(24):
                image = self.court(sport)
                image[70:290,180:310] = (32,42,52)
                visible = not 9<=i<15
                if visible:
                    cv2.circle(image,(242,146),11,tone,-1)
                frames.append((i/30,image))
                if i%3==0:
                    boxes = [dict(box=[231/640,135/360,253/640,157/360],score=.73)] if visible else []
                    _ball_colors(image,boxes)
                    samples.append(dict(t=i/30,player=[dict(box=[.28,.19,.49,.81],score=.8)],ball=boxes))
            raw = dict(samples=samples,stop=None)
            result,_ = ball.observe(frames,raw,sport,"high",Mock())
            self.assertTrue(all("box" not in p for p in result[9:15]))
            self.assertGreaterEqual(sum(p.get("method")=="appearance" for p in result),8)
            self.assertNotEqual(result[7]["trackId"],result[16]["trackId"])
            for p in result:
                if "box" in p:
                    self.assertAlmostEqual(sum(p["box"][::2])*320,242,delta=1)
            for sample in samples:
                sample["ball"]=[]
            rejected,_ = ball.observe(frames,raw,sport,"high",Mock())
            self.assertFalse(any("box" in p for p in rejected))

    def test_ball_in_front_of_shirt_is_not_learned_as_a_jersey_colour(self):
        image = np.full((160,160,3),200,np.uint8)
        image[44:65,68:92] = (25,45,169)
        people = [dict(box=[.2,0.05,.8,.95])]
        boxes = [dict(box=[68/160,44/160,92/160,65/160],score=.65)]
        _ball_colors(image,boxes)
        self.assertEqual(boxes[0]["tone"],[25,45,169])
        _jerseys(image,people,cv2,boxes)
        self.assertEqual(people[0]["appearance"][-1],1.)

    def test_enable_ball_reuses_players_and_earlier_cut_stops_both(self):
        with TemporaryDirectory() as root:
            cache = Path(root)/"cache"/"run.json"
            source = Path(root)/"clip.mp4"
            source.touch()
            spec = dict(sport="football", preset="high", device="cpu", start=0, end=1,
                        source=str(source), pairs=[], ball=True, cache=str(cache))
            raw = dict(samples=[dict(t=i/10, player=[], ball=[]) for i in range(6)],
                       provider="test", stop=None)
            worker.save_cache(cache, raw)
            stop = {"t":.25, "reason":"cut"}
            out = [{"t":i/20} for i in range(5)]
            with patch.object(worker, "calibrate", return_value=dict(matrix=None,errorM=0)), \
                 patch.object(worker, "sample_frames") as decode, \
                 patch.object(ball, "observe", return_value=(out,stop)) as observe:
                first = worker.analyse(spec, Mock())
                self.assertFalse(first["cached"])
                self.assertEqual((first["samples"],first["ballSamples"],first["stop"]), (3,5,stop))
                again = worker.analyse(spec, Mock())
                self.assertEqual(again, dict(first, cached=True))
                players = worker.analyse(dict(spec,ball=False), Mock())
                self.assertTrue(players["cached"])
                self.assertEqual(players["samples"], 3)
                self.assertNotIn("ballSamples", players)
                decode.assert_called_once_with(source, 0, 1, "high", ball=True, sport="football")
                decode.return_value.close.assert_called_once()
                observe.assert_called_once()

    def court(self, sport):
        surface = np.zeros((360,640,3),np.uint8)
        surface[:]=(65,128,48) if sport=="football" else (165,168,152)
        for u in (13,280,450,618):
            cv2.line(surface,(u,20),(u,330),(210,210,210),2)
        # An inactive ball with a similar appearance must not become the game ball.
        cv2.circle(surface,(310,270),7,(0,45,238),-1)
        return surface

    def test_three_sports_motion_at_irregular_pts_without_neural_ball_hits(self):
        for sport,col in (("football",(245,245,245)),("volleyball",(35,210,255)),
                          ("basketball",(18,55,177))):
            with self.subTest(sport=sport):
                video, refs = [], {}
                for i in range(15):
                    t = round((i+(i%3)*.08)/20,3)
                    frame = self.court(sport)
                    x,y = round(50+360*t),round(130-140*t+150*t*t)
                    cv2.circle(frame,(x,y),6,col,-1)
                    video.append((t,frame))
                    refs[t]=(x,y)
                raw = dict(samples=[dict(t=t,player=[],ball=[]) for t,_ in video[::2]],stop=None)
                points,stop = ball.observe(video,raw,sport,"high",Mock())
                self.assertIsNone(stop)
                self.assertEqual([p["t"] for p in points],list(refs))
                self.assertGreaterEqual(sum("box" in p for p in points),10)
                for p in points:
                    if "box" not in p:
                        continue
                    l,t,r,b = p["box"]
                    x,y = refs[p["t"]]
                    self.assertAlmostEqual((l+r)*320,x,delta=1)
                    self.assertAlmostEqual((t+b)*180,y,delta=1)

    def test_guard_cuts_off_all_windows_and_short_inputs_are_not_padded(self):
        raw = dict(samples=[dict(t=0,player=[],ball=[])],stop=None)
        for count in range(1,9):
            video = [(i*.05,self.court("football")) for i in range(count+1)]
            with patch.object(ball,"CameraGuard") as guard:
                guard.return_value.update.side_effect = [None]*count+["cut"]
                out,stop = ball.observe(video,raw,"football","high",Mock())
            self.assertEqual(stop["t"],count*.05)
            self.assertEqual([r["t"] for r in out],[t for t,_ in video[:-1]])
            self.assertFalse(any("box" in r for r in out))

    def test_jersey_features_ignore_faces_and_separate_grey_kits(self):
        image = np.zeros((160,200,3),np.uint8)
        image[:30] = (0,120,210)
        image[32:100,:100] = (238,238,238)
        image[32:100,100:] = (20,20,20)
        people = [dict(box=[.1,.05,.3,.95]),dict(box=[.6,.05,.8,.95]),
                  dict(box=[.1,.05,.11,.14])]
        _jerseys(image,people,cv2)
        a,b = (p["appearance"] for p in people[:2])
        self.assertAlmostEqual(sum(a),1)
        self.assertAlmostEqual(sum(b),1)
        self.assertGreater(sum(abs(x-y) for x,y in zip(a,b)),1.6)
        self.assertNotIn("appearance",people[-1])
