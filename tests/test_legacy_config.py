from __future__ import annotations

import unittest

from src.legacy_config import legacy_json_to_match_config


class LegacyConfigTest(unittest.TestCase):
    def test_legacy_json_maps_to_current_match_config_shape(self) -> None:
        config = legacy_json_to_match_config(
            {
                "match_name": "20260101_DEMO",
                "quarters": 9,
                "total_time": 72,
                "court": "示例体育馆",
                "video_format": "mov",
                "match_type": "友谊赛",
                "title": "示例联赛 常规赛",
                "stats_dir": "./",
                "bg": "spo",
                "target_stats": ["得分", "潜在助攻", ""],
            },
            generate_images=True,
        )

        self.assertEqual(config["brand"]["name"], "Jett")
        self.assertEqual(config["game"]["type"], "FRIENDLY GAME")
        self.assertEqual(config["game"]["title"], "示例联赛 常规赛")
        self.assertEqual(config["game"]["match_name"], "20260101_DEMO")
        self.assertEqual(config["game"]["date"], "2026.01.01")
        self.assertEqual(config["game"]["venue"], "示例体育馆")
        self.assertEqual(config["game"]["clock_mode"], "countup")
        self.assertEqual(config["game"]["period_duration_seconds"]["1"], 480)
        self.assertEqual(config["game"]["period_duration_seconds"]["9"], 480)
        self.assertEqual(config["game"]["period_to_video"]["9"], "9.mov")
        self.assertTrue(config["output"]["generate_images"])
        self.assertFalse(config["output"]["generate_video"])
        self.assertEqual(config["legacy"]["target_stats"], ["得分", "潜在助攻"])

    def test_manual_score_is_preserved_only_for_reference(self) -> None:
        config = legacy_json_to_match_config({"scores": "105:86"})
        self.assertEqual(config["game"]["manual_score"], "105:86")


if __name__ == "__main__":
    unittest.main()
