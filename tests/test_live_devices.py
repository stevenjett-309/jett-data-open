"""No physical device is opened in these tests."""
from pathlib import Path
import plistlib
import subprocess
import unittest
from unittest.mock import patch

from src.live_devices import camera_args, devices


BINARY = Path("ffmpeg")
MAC = """[AVFoundation indev @ 0x10] AVFoundation video devices:
[AVFoundation indev @ 0x10] [0] 内建摄像头
[AVFoundation indev @ 0x10] [1] 4K USB Capture
[AVFoundation indev @ 0x10] [2] Capture screen 0
[AVFoundation indev @ 0x10] [3] Capture screen 1
[AVFoundation indev @ 0x10] AVFoundation audio devices:
[AVFoundation indev @ 0x10] [0] MacBook Pro 麦克风
[AVFoundation indev @ 0x10] [1] USB Audio
[in#0 @ 0x10] Error opening input: Input/output error
"""
MODES = """[AVFoundation indev @ 0x12] Supported modes:
[AVFoundation indev @ 0x12]   3840x2160@[1.000000 30.000000]fps
[AVFoundation indev @ 0x12]   1920x1080@[1.000000 59.940060]fps
[AVFoundation indev @ 0x12]   1920x1080@[1.000000 29.970030]fps
[AVFoundation indev @ 0x12]   1280x720@[1.000000 30.000000]fps
"""
WINDOWS = r"""[dshow @ 0x13] "USB 摄像机" (video)
[dshow @ 0x13]   Alternative name "@device_pnp_usb_card_01"
[dshow @ 0x13] "USB 摄像机" (video)
[dshow @ 0x13]   Alternative name "@device_pnp_usb_card_02"
[dshow @ 0x13] "screen-capture-recorder" (video)
[dshow @ 0x13]   Alternative name "@device_sw_screen"
[dshow @ 0x13] "桌面麦克风" (audio)
[dshow @ 0x13]   Alternative name "@device_sw_mic_01"
"""


def probe(log):
    return subprocess.CompletedProcess(["ffmpeg"], 1, stderr=log)


class DeviceTest(unittest.TestCase):
    def setUp(self):
        platform = patch("src.live_devices.sys.platform", "darwin")
        self.addCleanup(platform.stop)
        platform.start()
        # Always mock subprocess at the boundary, including negative cases.
        run = patch("src.live_devices.subprocess.run", return_value=probe(MAC))
        self.addCleanup(run.stop)
        self.run = run.start()

    def test_enumeration_never_records_or_lists_screens(self):
        items = devices(BINARY)
        self.assertEqual([d["name"] for d in items["video"]], ["内建摄像头", "4K USB Capture"])
        self.assertEqual(len(items["audio"]), 2)
        self.assertEqual(len({d["id"] for group in items.values() for d in group}), 4)
        self.assertEqual(self.run.call_count, 1)
        self.assertEqual(self.run.call_args.args[0][-4:], ["-list_devices", "true", "-i", ""])
        self.assertEqual(devices(BINARY), items)

    def test_selects_supported_hd_rate_and_never_enables_audio_by_default(self):
        camera = devices(BINARY)["video"][0]["id"]
        self.run.side_effect = [probe(MAC), probe(MODES)]
        args = camera_args(BINARY, camera, "")
        self.assertEqual(args[-1], "内建摄像头:none")
        self.assertEqual(args[args.index("-video_size") + 1], "1920x1080")
        self.assertEqual(args[args.index("-framerate") + 1], "29.970030")

    def test_only_uses_chosen_audio_for_recording(self):
        inputs = devices(BINARY)
        self.run.side_effect = [probe(MAC), probe("1280x720@[25.000000 25.000000]fps"), probe(MAC)]
        args = camera_args(BINARY, inputs["video"][1]["id"], inputs["audio"][1]["id"])
        self.assertEqual(args[-1], "1:USB Audio")
        self.assertIn("1:none", self.run.call_args_list[-2].args[0])
        self.assertIn("1280x720", args)
        self.assertIn("25.000000", args)

    def test_rejects_raw_indices_screen_names_stale_and_cross_kind_ids(self):
        inputs = devices(BINARY)
        video, audio = inputs["video"][0]["id"], inputs["audio"][1]["id"]
        for v, a in (("2", ""), ("Capture screen 1", ""), (audio, ""), (video, video),
                     (video, "0"), (video, None), ("", audio)):
            with self.assertRaises(ValueError):
                camera_args(BINARY, v, a)
        self.run.return_value = probe(MAC.replace("内建摄像头", "另一台相机"))
        with self.assertRaises(ValueError):
            camera_args(BINARY, video, audio)
        self.assertTrue(all("-list_devices" in call.args[0] for call in self.run.call_args_list))

    def test_rechecks_numeric_selector_after_permissions(self):
        video = devices(BINARY)["video"][1]["id"]
        self.run.side_effect = [probe(MAC), probe(MODES), probe(MAC.replace("4K USB Capture", "Capture screen 2"))]
        with self.assertRaisesRegex(ValueError, "刷新"):
            camera_args(BINARY, video)

    def test_same_name_devices_remain_distinct(self):
        log = MAC.replace("内建摄像头", "4K USB Capture")
        self.run.return_value = probe(log)
        first, second = devices(BINARY)["video"]
        self.assertNotEqual(first["id"], second["id"])
        self.assertNotEqual(first["name"], second["name"])
        self.run.side_effect = [probe(log), probe(MODES), probe(log)]
        self.assertEqual(camera_args(BINARY, first["id"])[-1], "0:none")

    def test_windows_disambiguates_cards_without_exposing_serial_numbers(self):
        self.run.return_value = probe(WINDOWS)
        with patch("src.live_devices.sys.platform", "win32"):
            inputs = devices(BINARY)
            self.assertEqual(len(inputs["video"]), 2)
            self.assertNotIn("device_pnp", str(inputs))
            video = inputs["video"][1]["id"]
            args = camera_args(BINARY, video, inputs["audio"][0]["id"])
            self.assertEqual(args[-1], "video=@device_pnp_usb_card_02:audio=@device_sw_mic_01")
            self.assertEqual(camera_args(BINARY, video)[-1], "video=@device_pnp_usb_card_02")

    def test_failed_probe_reports_user_action(self):
        video = devices(BINARY)["video"][0]["id"]
        self.run.side_effect = [probe(MAC), probe("Failed to create AV capture input device"),
                                probe("Unknown input format"), OSError(), subprocess.TimeoutExpired("ffmpeg", 15)]
        with self.assertRaisesRegex(ValueError, "权限"):
            camera_args(BINARY, video)
        for msg in ("AVFoundation", "FFmpeg", "超时"):
            with self.assertRaisesRegex(ValueError, msg):
                devices(BINARY)

    def test_macos_permissions_declared(self):
        root = Path(__file__).resolve().parents[1]
        info = plistlib.loads((root / "native/macos/Info.plist").read_bytes())
        for key in ("NSCameraUsageDescription", "NSMicrophoneUsageDescription", "NSLocalNetworkUsageDescription"):
            self.assertTrue(info[key].strip())
