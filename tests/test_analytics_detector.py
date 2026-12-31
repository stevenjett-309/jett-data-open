"""Offline NanoDet contract tests. No weights, user media or optional packages."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from src import analytics_detector as detector


def heads():
    return [np.zeros((1, side**2, channels), np.float32)
            for side in (52, 26, 13) for channels in (80, 32)]


def set_cell(outputs, x, y, category=0, score=.8, distances=(1, 2, 1, 2)):
    # All fake detections use the stride-8 map. Large logits check stable softmax.
    idx = 52 * y + x
    outputs[0][0, idx, category] = score
    logits = outputs[1][0, idx].reshape(4, 8)
    logits[range(4), distances] = 1000


def decode(outputs, fit=(0, 0, 416, 416), tile=(0, 0, 416, 416), size=(416, 416)):
    return list(detector._decode(outputs, fit, tile, size))


class DetectorTests(unittest.TestCase):
    def test_order_independent_decoder_inverts_padding_and_tile_crop(self):
        outputs = heads()
        set_cell(outputs, 18, 23)
        # ORT groups scores and distances while OpenCV alternates them.
        grouped = outputs[::2] + outputs[1::2]
        args = ((0, 104, 416, 208), (300, 50, 1132, 466), (1280, 720))
        self.assertEqual(decode(grouped, *args), decode(outputs, *args))
        (kind, item), = decode(grouped, *args)
        self.assertEqual(kind, "player")
        self.assertAlmostEqual(item["score"], .8)
        expected = [(300 + 2 * x) / 1280 for x in (139.5, 155.5)]
        expected_y = [(50 + 2 * (y - 104)) / 720 for y in (171.5, 203.5)]
        np.testing.assert_allclose(item["box"], [expected[0], expected_y[0], expected[1], expected_y[1]])

    def test_weak_association_scores_and_sports_ball_are_independent(self):
        outputs = heads()
        set_cell(outputs, 10, 13, score=.16)
        set_cell(outputs, 11, 13, score=.14)
        set_cell(outputs, 13, 13, 32, .31, (1, 1, 1, 1))
        set_cell(outputs, 15, 13, 32, .29, (1, 1, 1, 1))
        set_cell(outputs, 18, 13, 32, .9, (1, 4, 1, 4))
        set_cell(outputs, 21, 13, score=.64)
        set_cell(outputs, 21, 13, 2, .89)  # a car ranks higher at this cell
        result = decode(outputs)
        self.assertEqual([entry[0] for entry in result], ["player", "ball"])
        self.assertAlmostEqual(result[0][1]["score"], .16)
        self.assertAlmostEqual(result[1][1]["score"], .31)

    def test_missing_feet_at_crop_seam_or_bottom_do_not_project(self):
        outputs = heads()
        set_cell(outputs, 22, 51)
        set_cell(outputs, 1, 25, distances=(3, 2, 1, 2))
        self.assertFalse(decode(outputs, tile=(300, 0, 716, 416), size=(900, 720)))
        # Left clip edge of the actual frame is legal, bottom-truncated body is not.
        self.assertEqual(decode(outputs)[0][1]["box"][0], 0)
        self.assertEqual(len(decode(outputs)), 1)
        self.assertFalse(decode(heads()))

    def test_malformed_tensor_fails_instead_of_reporting_no_detections(self):
        for outputs in ([], heads()[1:], heads() * 2, [np.zeros((1, 50, 33))]):
            with self.subTest(length=len(outputs)), self.assertRaises(ValueError):
                decode(outputs)
        outputs = heads()
        set_cell(outputs, 7, 7)
        outputs[1][0, 7 * 52 + 7, 1] = np.nan
        with self.assertRaises(ValueError):
            decode(outputs)

    def test_overlapping_views_suppress_duplicate_boxes_without_merging_teammates(self):
        candidates = [
            {"score": .4, "box": [0, .1, .1, .3]},
            {"score": .7, "box": [.003, .099, .102, .302]},
            {"score": .5, "box": [.08, .12, .18, .31]},
        ]
        self.assertEqual(detector._suppress(candidates, .52, 5), candidates[1:])
        self.assertEqual(detector._suppress(candidates, .52, 1), candidates[1:2])

    def test_nested_crop_needs_similar_kit_and_same_foot_level(self):
        full = (0,0,1280,720)
        crop = (0,274,794,720)
        def keep(box, color=(.85,.15), tile=crop):
            wide = dict(tile=full,box=[.25,.46,.35,.72],score=.7,appearance=[.91,.09])
            other = dict(tile=tile,box=box,score=.58,appearance=color)
            result = detector._distinct_players([wide,other],720)
            self.assertTrue(all("tile" not in p for p in result))
            return len(result)
        inner = [.26,.52,.32,.71]
        self.assertEqual(keep(inner),1)
        self.assertEqual(keep(inner,(.05,.95)),2)
        self.assertEqual(keep(inner,tile=full),1)
        # A single distant player behind the first may still have similar kit.
        self.assertEqual(keep([.26,.62,.32,.71],tile=full),2)
        self.assertEqual(keep([.24,.52,.30,.71],tile=full),2)
        self.assertEqual(keep([.26,.49,.32,.64]),2)
        self.assertEqual(keep([.32,.52,.38,.71]),2)

    def test_torso_at_tile_edge_requires_another_view_of_the_feet(self):
        def torso():
            return dict(tile=(0,0,794,446),box=[.2,.45,.26,444/720],score=.66)
        complete = dict(tile=(0,0,1280,720),box=[.21,.44,.28,.72],score=.54)
        self.assertEqual(len(detector._distinct_players([torso()],720)),1)
        self.assertEqual(detector._distinct_players([torso(),complete],720),[complete])

    def test_presets_cover_full_frame_and_tensor_is_rgb_float(self):
        cv = Mock()
        cv.resize.side_effect = lambda img, wh, interpolation: np.broadcast_to(img[0, 0], (*wh[::-1], 3))
        image = np.full((270, 480, 3), [10, 20, 30], dtype=np.uint8)
        blob, transform = detector._input(image, cv)
        self.assertEqual(transform, (0, 91, 416, 234))
        self.assertEqual(blob.shape, (1, 3, 416, 416))
        self.assertEqual(blob.dtype, np.float32)
        self.assertTrue(blob.flags.c_contiguous)
        self.assertAlmostEqual(float(blob[0, 0, 92, 2]), (30 - 103.53) / 57.375, places=5)
        self.assertAlmostEqual(float(blob[0, 0, 90, 2]), -103.53 / 57.375, places=5)
        for w, h in ((781, 490), (490, 781)):
            for preset, count in (("low", 1), ("medium", 2), ("high", 5)):
                tiles = list(detector._tiles(w, h, preset))
                self.assertEqual(len(tiles), count)
                covered = np.zeros((h, w), np.uint8)
                for x, y, r, b in tiles:
                    covered[y:b, x:r] += 1
                self.assertTrue(covered.all())
                self.assertEqual(int(covered[h // 2, w // 2]), count)

    def _session(self, platform, accelerator, failure):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        model = Path(temp.name) / "fixture.onnx"
        model.write_bytes(b"mock")
        ort, cv = Mock(), Mock()
        ort.get_available_providers.return_value = [accelerator, "CPUExecutionProvider"]
        ort.SessionOptions.side_effect = SimpleNamespace

        def create(data, sess_options, providers):
            session = Mock()
            selected = providers[0] if isinstance(providers[0], str) else providers[0][0]
            if selected == accelerator and failure == "load":
                raise RuntimeError("unavailable")
            session.get_inputs.return_value = [SimpleNamespace(name="test")]
            session.get_providers.return_value = [selected]
            if selected == accelerator and failure == "predict":
                session.run.side_effect = RuntimeError("connection lost")
            else:
                session.run.return_value = heads()
            return session

        ort.InferenceSession.side_effect = create
        with patch.dict(sys.modules, {"onnxruntime": ort, "cv2": cv}), patch.object(
                sys, "platform", platform), patch.object(detector.platform, "machine", return_value="arm64"):
            instance = detector.Detector(model)
            self.assertEqual(len(instance._predict(None)), 6)
        return instance, ort

    def test_field_high_preset_uses_overlapping_crops_even_in_portrait(self):
        for sport, count in (("football", 9), ("volleyball", 7)):
            for w, h in ((1280,720), (720,1280), (721,721), (1440,360)):
                with self.subTest(sport=sport, w=w, h=h):
                    tiles = list(detector._tiles(w, h, "high", sport))
                    self.assertEqual(tiles[0], (0,0,w,h))
                    self.assertEqual(len(set(tiles)), len(tiles))
                    coverage = np.zeros((h,w), np.uint8)
                    for l,t,r,b in tiles[1:]:
                        self.assertTrue(0 <= l < r <= w and 0 <= t < b <= h)
                        coverage[t:b,l:r] += 1
                        if max(w,h) == 1280:
                            self.assertEqual(len(tiles), count)
                            self.assertEqual(r-l, b-t)
                            self.assertLessEqual(r-l, .4 * max(w,h))
                    self.assertTrue(coverage.all())
                    self.assertGreaterEqual(coverage.max(), 4 if h != 360 else 2)
                    for preset in ("low", "medium"):
                        self.assertEqual(list(detector._tiles(w,h,preset,sport)),
                                         list(detector._tiles(w,h,preset)))

    def test_acceleration_falls_back_once_on_load_or_during_inference(self):
        for failure in ("load", "predict"):
            with self.subTest(failure=failure):
                instance, ort = self._session("darwin", "CoreMLExecutionProvider", failure)
                self.assertEqual(instance.provider, "CPUExecutionProvider")
                instance._predict(None)
                self.assertEqual(ort.InferenceSession.call_count, 2)
                self.assertEqual(ort.InferenceSession.call_args.kwargs["providers"], ["CPUExecutionProvider"])

    def test_directml_requires_sequential_execution(self):
        instance, ort = self._session("win32", "DmlExecutionProvider", None)
        self.assertEqual(instance.provider, "DmlExecutionProvider")
        opts = ort.InferenceSession.call_args.kwargs["sess_options"]
        self.assertFalse(opts.enable_mem_pattern)
        self.assertEqual(opts.execution_mode, ort.ExecutionMode.ORT_SEQUENTIAL)

    def test_opencv_fallback_when_ort_missing_and_bad_frames_fail_early(self):
        with TemporaryDirectory() as tmp, patch.dict(sys.modules, {"onnxruntime": None, "cv2": Mock()}):
            model = Path(tmp) / "fixture.onnx"
            model.write_bytes(b"mock")
            instance = detector.Detector(model, device="cpu")
            self.assertEqual(instance.provider, "OpenCV CPU")
            for frame in (None, np.zeros((2, 2, 3)), np.zeros((2, 2), np.uint8)):
                with self.assertRaises(ValueError):
                    instance.detect(frame)
            instance._engine.forward.side_effect = RuntimeError("invalid")
            with self.assertRaises(ValueError):
                instance._predict(None)
