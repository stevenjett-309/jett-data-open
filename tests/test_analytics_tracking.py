"""Synthetic box sequences only. No detector weights or real match data."""
import math
import unittest
from itertools import product
from random import Random

from src.analytics_tracking import Tracker, _assign


def person(x, score=.80):
    return {"box": [x - .045, .4, x + .045, .6], "score": score}


def ball(x, score=.80):
    return {"box": [x - .01, .35, x + .01, .38], "score": score}


def jersey(x, shade=.94, score=.8):
    return dict(person(x, score), appearance=[shade, 1-shade])


def sprint_scores():
    # Two runners start quickly in opposite directions. Drop boxes only during
    # the crossing and vary actual sample times, apparent body size and colour.
    rng = Random(771)
    switches = observed = detections = retained = 0
    for hz, height, speed, missed in product((3, 6, 10), (.045, .07), (2.9, 3.5, 3.85), (0, 1, 2)):
        width = .20*height
        tracker = Tracker()
        last, original = {}, {}
        t = 0.
        for frame in range(11):
            if frame:
                t += (1 + rng.uniform(-.035, .035)) / hz
            center = .5 + (t - 5/hz) * height * speed
            samples, truth = [], {}
            for tag, x in enumerate((center, 1-center)):
                if frame == 5 and tag < missed:
                    continue
                x += rng.uniform(-.01, .01)*height
                y = .5 + rng.uniform(-.02, .02)*height
                weight = rng.uniform(.86, .94)
                colors = [weight, 1-weight] if not tag else [1-weight, weight]
                box = [x-width/2, y-height/2, x+width/2, y+height/2]
                samples.append(dict(box=box, score=.85, appearance=colors))
                truth[tuple(box)] = tag
            rng.shuffle(samples)
            detections += len(samples)
            for row in tracker.update(t, samples):
                tag = truth[tuple(row["box"])]
                if not row["uncertain"]:
                    key = row["id"]
                    switches += int(last.get(tag, key) != key)
                    retained += int(original.setdefault(tag, key) == key)
                    last[tag] = key
                    observed += 1
    return switches, observed, retained, detections


def crossing_scores(use_color):
    # Ground truth tags never enter the detector or the tracker's cost.
    rng = Random(153)
    switches = observed = detections = 0
    for hz, turn, missed in product([3, 6, 10], [False, True], [0, 1, 2]):
        track = Tracker()
        last = {}
        for i, center in enumerate([.31, .37, .43, .475, .49, .535, .59, .65, .71]):
            if turn and i > 4:
                center = 1-center
            frame = []
            truth = {}
            for tag, x in enumerate([center, 1-center]):
                if i == 4 and tag < missed:
                    continue
                box = person(x + rng.uniform(-.003, .003))
                truth[tuple(box["box"])] = tag
                weight = rng.uniform(.76, .9)
                if use_color:
                    box["appearance"] = [weight, .95-weight, .05] if not tag else [.95-weight, weight, .05]
                frame.append(box)
            rng.shuffle(frame)
            detections += len(frame)
            for row in track.update(i/hz, frame):
                if row["uncertain"]:
                    continue
                tag = truth[tuple(row["box"])]
                key = row["id"]
                switches += int(last.get(tag, key) != key)
                last[tag] = key
                observed += 1
    return switches, observed, detections


def merged_scores(turn):
    # Same-colour crossings and turns have identical unlabelled observations.
    # Only the evaluator sees which player went to which side after hiding.
    rng = Random(419)
    composite = correct = wrong = fresh = 0
    for hz, step, shirts, h in product((6, 10), (.45, .55, .65), ("alike", "distinct", "missing"), (.08, .18)):
        tracker = Tracker()
        w = .35 * h
        first = {}
        for i in range(10):
            middle = .5 + w * rng.uniform(-.02, .02)
            dx = w * ((i - 4.5) * step + rng.uniform(-.015, .015))
            if turn and i > 4:
                dx = -dx
            merged = i in (4, 5)
            frame, truth = [], {}
            for tag, x in enumerate((middle + dx, middle - dx)):
                box = [x-w/2, .5-h/2, x+w/2, .5+h/2]
                sample = dict(box=box, score=.85)
                if shirts != "missing":
                    shade = .2 if tag and shirts == "distinct" else .8
                    sample["appearance"] = [shade, 1-shade]
                truth[tuple(box)] = tag
                frame.append(sample)
            if merged:
                # One envelope for two bodies, coloured by the front shirt.
                frame = [dict(frame[0], box=[middle-abs(dx)-w/2, .5-h/2, middle+abs(dx)+w/2, .5+h/2])]
            rng.shuffle(frame)
            for row in tracker.update(i/hz, frame):
                if row["uncertain"]:
                    continue
                if merged:
                    composite += 1
                    continue
                tag = truth[tuple(row["box"])]
                if i == 0:
                    first[tag] = row["id"]
                if i >= 7:  # first reappearance may be uncertain
                    if row["id"] == first[tag]:
                        correct += 1
                    elif row["id"] == first[1-tag]:
                        wrong += 1
                    else:
                        fresh += 1
    return composite, correct, wrong, fresh


class TrackingTests(unittest.TestCase):
    def test_assignment_is_global_with_unmatched_rows(self):
        # Taking column 0 greedily for the first row loses the second track.
        costs = [[.1, .2], [.15, 2], [2, 2]]
        self.assertEqual(set(_assign(costs, .85)), {(0, 1), (1, 0)})
        # Compare rectangular problems to exhaustive search, including ties.
        rng = Random(4)
        for n, m in product(range(1, 5), repeat=2):
            for _ in range(6):
                costs = [[rng.randrange(11)/10 for _ in range(m)] for _ in range(n)]
                pairs = _assign(costs, .6)
                self.assertEqual(len(pairs), len({row for row, col in pairs}))
                self.assertEqual(len(pairs), len({col for row, col in pairs}))
                total = sum(costs[i][j] for i, j in pairs) + .6 * (n - len(pairs))
                best = min(sum(.6 if j == -1 else costs[i][j] for i, j in enumerate(cols))
                           for cols in product(range(-1, m), repeat=n)
                           if len(set(cols) - {-1}) == n - cols.count(-1))
                self.assertAlmostEqual(total, best)

    def test_real_boxes_only_with_priority_for_high_confidence(self):
        tracker = Tracker()
        self.assertEqual(tracker.update(0, [person(.2, .2)]), [])
        detection = person(.2)
        item = tracker.update(.1, [detection])[0]
        self.assertEqual(item, {**detection, "id": "V1", "uncertain": False})
        # Mutations by detector or renderer should not alias tracker state.
        item["box"][0] = 0
        detection["box"][0] = 1
        chosen = person(.22)
        result = tracker.update(.2, [person(.2, .22), chosen])
        self.assertEqual(result, [{**chosen, "id": "V1", "uncertain": False}])
        weak = person(.24, .20)
        result = tracker.update(.3, [weak, person(.55, .25)])
        self.assertEqual(result, [{**weak, "id": "V1", "uncertain": True}])
        self.assertEqual(tracker.update(.4, [person(.26, .02)]), [])
        self.assertEqual(tracker.update(.5, [person(.28, .22)]), [])

    def test_partial_occlusion_does_not_swap_crossing_ids(self):
        for crossing in ([], [person(.5)], [person(.501), person(.499)]):
            with self.subTest(crossing=crossing):
                tracker = Tracker()
                tracker.update(0, [person(.4), person(.6)])
                tracker.update(.1, [person(.55), person(.45)])
                middle = tracker.update(.2, crossing)
                self.assertEqual(len(middle), len(crossing))
                self.assertTrue(all(item["uncertain"] for item in middle))
                recovered = tracker.update(.3, [person(.45), person(.55)])
                self.assertTrue(all(item["uncertain"] for item in recovered))
                observed = tracker.update(.4, [person(.4), person(.6)])
                self.assertEqual(observed, [{**person(.6), "id": "V1", "uncertain": False},
                                            {**person(.4), "id": "V2", "uncertain": False}])

    def test_elapsed_time_and_lost_tracks(self):
        tracker = Tracker()
        tracker.update(13.25, [person(.5)])
        self.assertEqual(tracker.update(13.34, []), [])
        self.assertEqual(tracker.update(13.5, [person(.5)])[0]["id"], "V1")
        # The time gap is measured in seconds regardless of sample frequency.
        self.assertEqual(tracker.update(14.4, [person(.5)])[0]["id"], "V2")
        self.assertEqual(tracker.update(14.5, [person(.91)])[0]["id"], "V3")
        self.assertEqual(tracker.update(14.6, [ball(.91)])[0]["id"], "V4")

    def test_two_body_boxes_do_not_supply_one_person_or_guess_identity(self):
        # Before filtering, 48 composites appeared as real positions and 133
        # of 432 post-occlusion samples carried the other player's original ID.
        for turn in (False, True):
            with self.subTest(turn=turn):
                merged, correct, swapped, fresh = merged_scores(turn)
                self.assertEqual((merged, swapped), (0, 0))
                self.assertEqual((correct, fresh), (72, 144))

    def test_compound_boxes_leave_ground_points_missing_until_verified(self):
        from src.analytics_worker import trajectory_samples
        samples = []
        for i in range(7):
            x = .29 + .06*i
            pair = [jersey(x), jersey(1-x, .06)]
            if i in (3, 4):
                pair = [dict(jersey(.5), box=[.425, .4, .575, .6])]
            samples.append(dict(t=i/10, player=pair))
        matrix = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
        tracks = trajectory_samples(dict(sport="volleyball", start=0, ball=False),
                                    dict(samples=samples), matrix)
        self.assertEqual([tr["id"] for tr in tracks], ["V1", "V2"])
        for tr, end in zip(tracks, [.65, .35]):
            points = tr["points"]
            for i in (3, 4):
                self.assertNotIn("box", points[i])
                self.assertIsNone(points[i]["x"])
            self.assertIn("box", points[5])
            self.assertIsNone(points[5]["x"])
            self.assertEqual(points[6]["x"], end)

    def test_wide_pose_and_parallel_players_do_not_prove_a_merge(self):
        for initial in [(.45,), (.45, .51)]:
            tracker = Tracker()
            tracker.update(0, [person(x) for x in initial])
            tracker.update(.1, [person(x+.01) for x in initial])
            wide = dict(person(.5), box=[.425, .4, .575, .6])
            observed, = tracker.update(.2, [wide])
            self.assertEqual(observed["box"], wide["box"])

    def test_disappeared_player_does_not_lend_id_to_new_shirt(self):
        tracker = Tracker()
        for i in range(3):
            tracker.update(i/10, [jersey(.3 + .01*i)])
        self.assertEqual(tracker.update(.3, []), [])
        other, = tracker.update(.4, [jersey(.34, .36)])
        self.assertNotEqual(other["id"], "V1")
        recovered = tracker.update(.5, [jersey(.33, .36), jersey(.35)])
        self.assertEqual([p["id"] for p in recovered], ["V1", other["id"]])
        self.assertEqual(recovered[0]["box"], person(.35)["box"])
        self.assertTrue(recovered[0]["uncertain"])
        self.assertNotIn("checkNeighbors", recovered[0])

    def test_low_scores_cannot_extend_a_track_indefinitely(self):
        tracker = Tracker()
        tracker.update(0, [person(.4)])
        for i in range(1, 8):
            self.assertEqual(tracker.update(i / 10, [person(.4, .25)])[0]["id"], "V1")
        self.assertEqual(tracker.update(.8, [person(.4, .25)]), [])
        self.assertEqual(tracker.update(.9, [person(.4)])[0]["id"], "V2")

    def test_crossings_and_turns_reduce_id_switches_without_hiding_players(self):
        # The original motion-only tracker made 34 ID switches on 283 trusted
        # observations across 18 synthetic clips. Compare on identical frames.
        motion_switches, motion_boxes, total = crossing_scores(False)
        switches, boxes, identical_total = crossing_scores(True)
        self.assertEqual((total, identical_total), (306, 306))
        self.assertLessEqual(switches, motion_switches)
        self.assertEqual(switches, 0)
        self.assertGreaterEqual(boxes, motion_boxes)
        self.assertGreaterEqual(boxes, 280)

    def test_sprints_keep_the_first_id_through_crossings(self):
        # Before the sprint gate, these 54 synthetic sequences gave 338 ID
        # changes, 1027 trusted observations and only 646 retaining the first ID.
        switches, observed, retained, total = sprint_scores()
        self.assertEqual(total, 1134)
        self.assertEqual(switches, 0)
        self.assertGreaterEqual(retained, 1000)
        self.assertEqual(retained, observed)

    def test_fast_start_requires_colour_and_scale_and_stays_unconfirmed(self):
        def runner(x, score=.85, color=.9, height=.10):
            return dict(box=[x-.01, .50-height, x+.01, .50], score=score,
                        appearance=[color, 1-color] if color is not None else None)
        tracker = Tracker(high=.44)
        first, = tracker.update(0, [runner(.1)])
        start, = tracker.update(.1, [runner(.14)])
        self.assertEqual((start["id"], start["box"]), (first["id"], runner(.14)["box"]))
        self.assertTrue(start["uncertain"] and start["checkNeighbors"])
        self.assertEqual(tracker.update(.2, []), [])
        for wrong in [runner(.14, color=None), runner(.14, color=.55),
                      runner(.14, score=.5), runner(.14, height=.13), runner(.16)]:
            with self.subTest(wrong=wrong):
                tracker = Tracker(high=.44)
                tracker.update(0, [runner(.1)])
                self.assertNotEqual(tracker.update(.1, [wrong])[0]["id"], first["id"])
        tracker = Tracker(high=.44)
        tracker.update(0, [runner(.1)])
        near, *_ = tracker.update(.1, [runner(.14), runner(.141)])
        self.assertTrue(near["uncertain"])
        self.assertNotIn("checkNeighbors", near)

    def test_fast_start_needs_real_neighbours_and_plausible_ground_speed(self):
        from src.analytics_worker import trajectory_samples
        # A 0.04 image step in 0.1 seconds projects to 0.36 m at unit scale.
        # The first step is uncertain until the next strong sample confirms it.
        def points(last, *, scale=1., low=False, irregular=False):
            spec = dict(sport="volleyball", start=0, ball=False)
            matrix = [[scale, 0, 0], [0, 1, 0], [0, 0, 1]]
            boxes = [.1, .14, last, .196, .235, .27] if irregular else [.1, .14, last, .22, .26]
            samples = []
            for i, x in enumerate(boxes):
                player = [] if x is None else [
                    dict(box=[x-.01, .4, x+.01, .5], score=.39 if i == 2 and low else .85,
                         appearance=[.64, .36] if irregular and i >= 2 else [.9, .1])]
                samples.append(dict(t=i/10, player=player))
            tracks = trajectory_samples(spec, dict(samples=samples), matrix)
            return {p["t"]: p for tr in tracks for p in tr["points"] if tr["id"] == "V1"}
        self.assertEqual(points(.182)[.1]["x"], .14)
        following_weak = points(.18, low=True)
        self.assertIsNone(following_weak[.2]["x"])
        # High detection scores alone cannot validate consecutive doubtful
        # associations. There is a real box, but no measured court location.
        doubtful = points(.145, irregular=True)
        for t in (.1, .2, .3):
            self.assertIsNone(doubtful[t]["x"])
            self.assertIn("box", doubtful[t])
        for samples in [points(None), following_weak, points(.18, scale=4)]:
            self.assertIsNone(samples[.1]["x"])
            self.assertIn("box", samples[.1])

    def test_shirt_obscured_by_a_different_colour_does_not_poison_identity(self):
        tracker = Tracker()
        for i in range(7):
            # A moving ball or a foreground occluder covers half of the shirt.
            current = jersey(.3 + .03*i, .96 if i < 2 else .46)
            row, = tracker.update(i/10, [current])
            self.assertEqual((row["id"], row["box"]), ("V1", current["box"]))
        other, = tracker.update(.7, [jersey(.51, .04)])
        self.assertNotEqual(other["id"], "V1")

    def test_reappearance_needs_unique_colour_motion_and_clean_history(self):
        def prepare(mirror=False, weak=False):
            tracker = Tracker()
            for i in range(4):
                x = .2 + .03*i
                frame = [jersey(x, score=.3 if weak and i == 2 else .8)]
                if mirror:
                    frame.append(jersey(1.12-x))
                tracker.update(i/10, frame)
            for i in range(4, 12):
                self.assertEqual(tracker.update(i/10, []), [])
            return tracker
        track = prepare()
        returned, = track.update(1.2, [jersey(.56)])
        self.assertEqual(returned, {**person(.56), "id": "V1", "uncertain": True})
        verified, = track.update(1.3, [jersey(.59)])
        self.assertEqual((verified["id"], verified["uncertain"]), ("V1", False))
        # A similar live track takes priority over the stale prediction.
        active = prepare()
        competitor, = active.update(1.11, [jersey(.46)])
        self.assertNotEqual(competitor["id"], "V1")
        current, = active.update(1.21, [jersey(.54)])
        self.assertEqual(current["id"], competitor["id"])
        for options, time, appearances in [
                ({}, 1.2, [jersey(.56), jersey(.57)]),
                ({"mirror": True}, 1.2, [jersey(.56)]),
                ({"weak": True}, 1.2, [jersey(.56)]),
                ({}, 1.2, [person(.56)]),
                ({}, 1.2, [jersey(.56, .52)]),
                ({}, 1.2, [jersey(.56, score=.45)]),
                ({}, 1.2, [jersey(.36)]),
                ({}, 1.4, [jersey(.62)])]:
            with self.subTest(options=options, time=time, appearances=appearances):
                rows = prepare(**options).update(time, appearances)
                self.assertEqual(len(rows), len(appearances))
                self.assertNotIn("V1", {row["id"] for row in rows})
                if options.get("mirror"):
                    self.assertNotIn("V2", {row["id"] for row in rows})

    def test_small_person_tolerates_noisy_shirt_but_rejects_hard_mismatch(self):
        def distant(x, color):
            return dict(box=[x-.01,.4,x+.01,.45],score=.76,appearance=color)
        tracker = Tracker()
        first, = tracker.update(0,[distant(.2,[1.,0.])])
        shifted, = tracker.update(.1,[distant(.208,[.30,.70])])
        self.assertEqual(shifted["id"],first["id"])
        self.assertFalse(shifted["uncertain"])
        other, = tracker.update(.2,[distant(.216,[0.,1.])])
        self.assertNotEqual(other["id"],first["id"])

    def test_same_jersey_during_overlap_is_not_identity_evidence(self):
        def player(x):
            return dict(person(x), appearance=[.7, .3])
        tracker = Tracker()
        tracker.update(0, [player(.4), player(.6)])
        tracker.update(.1, [player(.45), player(.55)])
        single, = tracker.update(.2, [player(.5)])
        self.assertTrue(single["uncertain"])
        recovered = tracker.update(.3, [player(.45), player(.55)])
        self.assertTrue(all(p["uncertain"] for p in recovered))
        resolved = tracker.update(.4, [player(.4), player(.6)])
        self.assertEqual(resolved, [{**person(.6), "id": "V1", "uncertain": False},
                                    {**person(.4), "id": "V2", "uncertain": False}])

    def test_weak_colors_do_not_relabel_and_hard_mismatch_cannot_steal_an_id(self):
        tracker = Tracker()
        original = dict(person(.5), appearance=[.94, .06])
        first, = tracker.update(0, [original])
        self.assertNotIn("appearance", first)
        original["appearance"][:] = [.02, .98]
        for i in range(1, 5):
            weak = dict(person(.5, .20), appearance=[.45, .55])
            result, = tracker.update(i / 10, [weak])
            self.assertEqual((result["id"], result["uncertain"]), ("V1", True))
        new, = tracker.update(.5, [original])
        self.assertNotEqual(new["id"], first["id"])

    def test_missing_and_malformed_colors_fall_back_to_box_matching(self):
        for appearance in (None, "red", [], [1./65]*65, [True], [1, -.1],
                           [math.inf], [math.nan], [0, 0], [.1, .05], [.1, .6, .3]):
            with self.subTest(appearance=appearance):
                tracker = Tracker()
                tracker.update(0, [dict(person(.4), appearance=[1., 0.])])
                current = person(.42)
                self.assertEqual(tracker.update(.1, [dict(current, appearance=appearance)]),
                                 [{**current, "id": "V1", "uncertain": False}])

    def test_same_color_does_not_override_implausible_displacement(self):
        tracker = Tracker()
        def frame(t, x):
            return tracker.update(t, [dict(person(x), appearance=[.3, .7])])[0]
        start = frame(0, .10)
        self.assertTrue(frame(.1, .195)["uncertain"])
        # Large apparent velocity of the previous sample predicts this distant
        # detection, but the actual displacement from that sample is too large.
        self.assertNotEqual(frame(.2, .365)["id"], start["id"])

    def test_ball_association_ignores_player_appearance(self):
        tracker = Tracker(kind="ball")
        tracker.update(0, [dict(ball(.3), appearance=[1., 0.])])
        self.assertEqual(tracker.update(.1, [dict(ball(.31), appearance=[0., 1.])]),
                         [{**ball(.31), "id": "B1", "uncertain": False}])

    def test_single_ball_ignores_ambiguity_and_implausible_jumps(self):
        tracker = Tracker(kind="ball")
        self.assertEqual(tracker.update(0, [ball(.32), ball(.75)]), [])
        self.assertEqual(tracker.update(.1, [ball(.35)])[0]["id"], "B1")
        self.assertEqual(tracker.update(.2, [ball(.96)]), [])
        self.assertEqual(tracker.update(.3, [ball(.35), ball(.39)]), [])
        self.assertEqual(tracker.update(.4, []), [])
        self.assertEqual(tracker.update(.55, [ball(.96)])[0]["id"], "B2")

    def test_validation_and_threshold_overrides(self):
        for kwargs in ({"kind": "car"}, {"high": .2, "low": .2},
                       {"high": math.nan}, {"low": -1}, {"high": True}):
            with self.assertRaises(ValueError):
                Tracker(**kwargs)
        tracker = Tracker(high=.25, low=.1)
        invalid = [None, {}, person(.01), person(.5, math.inf), person(.5, 2),
                   person(math.nan), {"box": [0, 0, 0, 1], "score": .8}]
        self.assertEqual(tracker.update(1, invalid), [])
        for t in (-1, 0, 1, True, math.inf, math.nan):
            with self.assertRaises(ValueError):
                tracker.update(t, [])
        self.assertEqual(tracker.update(1.1, [person(.2, .25)])[0]["id"], "V1")
