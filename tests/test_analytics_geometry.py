"""Synthetic ground-plane and fixed-camera checks. No match library required."""
import json
import unittest

from src.analytics_geometry import CameraGuard, _landmarks, calibrate, project

try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None


def point(x, y):
    # Half-court perspective with known inverse and strong foreshortening.
    z = 1 + .006 * y
    return dict(x=x, y=y, u=.5 + (.008 * x - .4) / z, v=(.94 - .006 * y) / z)


def fraction_point(x, y):
    z = 1 + .25 * y
    return dict(x=x, y=y, u=(.1 + .8 * x) / z, v=(.1 + .9 * y) / z)


class LandmarkTests(unittest.TestCase):
    def test_validate_sport_without_importing_opencv(self):
        corners = [fraction_point(x, y) for x in (0, 1) for y in (0, 1)]
        for sport in ("football", "volleyball"):
            self.assertEqual(_landmarks(corners, sport), corners)
            for invalid in (dict(x=1.02), dict(y=1.02), dict(x=-.01), dict(y=True)):
                with self.assertRaises(ValueError):
                    _landmarks([dict(corners[0], **invalid), *corners[1:]], sport)
        for unknown in (None, {}, "tennis"):
            with self.assertRaises(ValueError):
                _landmarks(corners, unknown)


@unittest.skipUnless(cv2, "Requires optional OpenCV worker")
class CalibrationTest(unittest.TestCase):
    def setUp(self):
        self.base = [point(0, 0), point(100, 0), point(0, 100), point(100, 100)]

    def test_four_pairs_preview_and_independent_checkpoints(self):
        result = json.loads(json.dumps(calibrate(self.base), allow_nan=False))
        self.assertLess(result["errorM"], .00001)
        self.assertEqual(result["pairs"], self.base)
        for x, y in [(0, 0), (100, 100), (14, 35), (60, 87), (50, 150)]:
            p = point(x, y)
            a, b = project(result["matrix"], p["u"], p["v"])
            self.assertAlmostEqual(a, x, places=4)
            self.assertAlmostEqual(b, y, places=4)
        self.assertGreater(len(result["lines"]), 5)
        for line in result["lines"]:
            self.assertGreaterEqual(len(line), 2)
            self.assertTrue(all(0 <= p["u"] <= 1 and 0 <= p["v"] <= 1 for p in line))
        for u, v in [(0, .9), (1, .95), (.1, 1), (-.1, .5), (.5, float("nan"))]:
            self.assertIsNone(project(result["matrix"], u, v))
        self.assertIsNone(project([[1, 0, 0], [0, 1, 0], [0, 0, 0]], .1, .2))

    def test_additional_points_can_share_a_line_and_are_not_discarded(self):
        extra = [point(45, 0), point(55, 100), point(50, 41)]
        extra[-1]["u"] += .002
        result = calibrate(self.base + extra)
        self.assertGreater(result["errorM"], 0)
        self.assertLess(result["errorM"], .1)
        extra[-1]["u"] += .24
        with self.assertRaises(ValueError):
            calibrate(self.base + extra)

    def test_fractional_pitch_and_net_floor_projection(self):
        corners = [fraction_point(x, y) for x in (0, 1) for y in (0, 1)]
        for sport in ("football", "volleyball"):
            with self.subTest(sport=sport):
                out = calibrate(corners, sport)
                self.assertLess(out["errorM"], .0001)
                for x, y in [(0, 0), (1, 1), (.127, .833), (.762, .201)]:
                    p = fraction_point(x, y)
                    q = project(out["matrix"], p["u"], p["v"], sport)
                    self.assertAlmostEqual(q[0], x, places=6)
                    self.assertAlmostEqual(q[1], y, places=6)
                for x, y in [(-.01, .5), (.5, -.01), (.5, 1.01), (1.01, .5)]:
                    p = fraction_point(x, y)
                    self.assertIsNone(project(out["matrix"], p["u"], p["v"], sport))

                # Check preview locations in video pixels independent of project().
                if sport == "football":
                    expected = [(.5, 0), (.5, 1), (.5 + 9.15/105, .5),
                                (16.5/105, (34 - 20.16)/68), (1 - 5.5/105, (34 + 9.16)/68)]
                else:
                    expected = [(x, y) for x in (0, 1) for y in (1/3, .5, 2/3)]
                for x, y in expected:
                    p = fraction_point(x, y)
                    self.assertTrue(any(abs(q["u"] - p["u"]) < 1e-6 and abs(q["v"] - p["v"]) < 1e-6
                                        for line in out["lines"] for q in line), (sport, x, y))

    def test_residual_in_metres_and_bad_fit(self):
        pairs = [fraction_point(x, y) for x in (0, .5, 1) for y in (0, .5, 1)]
        pairs[4]["u"] += .002
        pairs[4]["v"] += .001
        for sport, dimensions in (("football", [105, 68]), ("volleyball", [9, 18])):
            with self.subTest(sport=sport):
                out = calibrate(pairs, sport)
                observed = np.array([[p["u"], p["v"], 1] for p in pairs]) @ np.array(out["matrix"]).T
                coordinates = observed[:, :2] / observed[:, 2:]
                actual = np.array([[p["x"], p["y"]] for p in pairs])
                delta = np.linalg.norm((coordinates - actual) * dimensions, axis=1)
                self.assertGreater(out["errorM"], 0)
                self.assertAlmostEqual(out["errorM"], float(delta.mean()), places=8)
                with self.assertRaises(ValueError):
                    calibrate([*pairs[:4], dict(pairs[4], u=.85), *pairs[5:]], sport)
                with self.assertRaises(ValueError):
                    calibrate([fraction_point(x, .5) for x in (0, .25, .5, 1)], sport)

    def test_reject_degenerate_mislabeled_and_malformed_pairs(self):
        a, b, c, d = self.base
        for pairs in ([], self.base[:3], self.base + [d],
                      [a, b, point(40, 0), c], [a, b, c, dict(d, u=c["u"], v=c["v"])],
                      [a, b, dict(c, x=100), dict(d, x=0)], [a, b, c, dict(d, u=float('nan'))],
                      [a, b, c, dict(d, x=101)], [a, b, c, dict(d, y=True)], [a, b, c, None]):
            with self.subTest(pairs=pairs), self.assertRaises(ValueError):
                calibrate(pairs)


@unittest.skipUnless(cv2, "Requires optional OpenCV worker")
class CameraTest(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(188)
        self.image = np.full((360, 640, 3), 160, np.uint8)
        for i in range(120):
            cv2.circle(self.image, tuple(rng.integers([0, 0], [640, 360])), 3, (70, 100, 80), -1)

    def test_fixed_camera_moving_subjects(self):
        guard = CameraGuard()
        for j in range(12):
            frame = self.image.copy()
            for n in range(10):
                x, y = 40 + 57 * n + j * 3, 75 + 3 * n
                cv2.rectangle(frame, (x, y), (x+23, y+84), (235, 50, 20), -1)
            self.assertIsNone(guard.update(frame))

    def test_camera_stop_is_latched_until_new_guard(self):
        zoom = cv2.warpAffine(self.image, cv2.getRotationMatrix2D((320, 180), 0, 1.05), (640, 360))
        for new in [zoom, np.roll(self.image, 12, axis=1), self.image[::-1],
                    np.zeros_like(self.image), self.image[:120], None]:
            guard = CameraGuard()
            self.assertIsNone(guard.update(self.image))
            reason = guard.update(new)
            self.assertTrue(reason)
            self.assertEqual(guard.update(self.image), reason)

    def test_accumulated_drift_against_first_frame(self):
        guard = CameraGuard()
        results = [guard.update(np.roll(self.image, j, axis=1)) for j in range(12)]
        self.assertIsNone(results[0])
        self.assertTrue(results[-1])

    def test_low_texture_ground_with_only_four_corners(self):
        ground = np.full((360, 640, 3), (50, 110, 50), np.uint8)
        cv2.rectangle(ground, (60, 40), (580, 320), (255, 255, 255), 3)
        guard = CameraGuard()
        self.assertIsNone(guard.update(ground))
        self.assertEqual(len(guard.first[2]), 4)
        self.assertIsNone(guard.update(np.roll(ground, 1, axis=1)))
        occluded = ground.copy()
        cv2.rectangle(occluded, (44, 20), (75, 100), (235, 50, 20), -1)
        self.assertIsNone(guard.update(occluded))
        for shift in (7, 55, 115):
            with self.subTest(shift=shift):
                guard = CameraGuard()
                self.assertIsNone(guard.update(ground))
                self.assertTrue(guard.update(np.roll(ground, shift, axis=1)))

    def test_single_moving_rectangle_is_not_camera_motion(self):
        guard = CameraGuard()
        for x in [60, 70, 160, 300]:
            frame = np.full((360, 640, 3), (50, 110, 50), np.uint8)
            cv2.rectangle(frame, (x, 50), (x + 25, 145), (240, 80, 60), -1)
            self.assertIsNone(guard.update(frame))
