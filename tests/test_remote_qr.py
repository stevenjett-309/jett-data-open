"""Offline checks for the SVG shown in the remote camera dialog."""

from hashlib import sha256
import re
import unittest
import xml.etree.ElementTree as ET

from src.remote_qr import svg


class RemoteQrTests(unittest.TestCase):
    def test_pairing_links_keep_the_full_fragment_and_white_border(self):
        # Reference matrices for links verified with macOS Vision at 232 px.
        cases = [
            ("word-word-word-word", 41,
             "6a720535d7ce0d3137c69057f7bc65377334e9a1874579e45f4a0f5fd0011122"),
            ("some-very-long-name-representing-the-remote-host-on-the-road", 49,
             "4f6a20d4c2d765951ee90572543c5eaded43c057e525474e1966a741c81fbaac"),
        ]
        for host, size, digest in cases:
            with self.subTest(host=host):
                link = f"https://{host}.trycloudflare.com/#" + "Abc1_-ZQ" * 5 + "7YN"
                image = ET.fromstring(svg(link))
                side = size + 8
                self.assertEqual(image.attrib["viewBox"], f"0 0 {side} {side}")
                background, ink = image
                self.assertEqual(background.attrib, {
                    "width": str(side), "height": str(side), "fill": "white",
                })
                self.assertEqual(ink.attrib["fill"], "black")
                modules = bytearray(size * size)
                for run in ink.attrib["d"].split("M")[1:]:
                    x, y, length, end = map(int, re.fullmatch(r"(\d+) (\d+)h(\d+)v1H(\d+)z", run).groups())
                    self.assertEqual(x, end)
                    self.assertTrue(4 <= y < side - 4 and 4 <= x < x + length <= side - 4)
                    offset = (y - 4) * size + x - 4
                    modules[offset:offset + length] = bytes([1]) * length
                self.assertEqual(sha256(modules).hexdigest(), digest)

    def test_input_cannot_add_markup_or_external_resources(self):
        source = 'https://example.org/#"><script>alert("example")</script>'
        markup = svg(source)
        self.assertNotIn("example", markup)
        self.assertNotIn("href", markup)
        tags = [node.tag.split("}")[-1] for node in ET.fromstring(markup).iter()]
        self.assertEqual(tags, ["svg", "rect", "path"])
