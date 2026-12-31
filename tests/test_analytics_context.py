import csv
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.analytics_context import build_context, video_sources
from src.event_schema import EVENT_COLUMNS
from src.media_paths import resolve_media
from src import sports_store


def csv_text(rows, columns=EVENT_COLUMNS):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(columns)
    writer.writerows(rows)
    return output.getvalue()


class AnalyticsContextTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "game"
        (self.root / "videos").mkdir(parents=True)

    def put(self, path, data):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, dict):
            data = json.dumps(data, ensure_ascii=False)
        target.write_text(data, encoding="utf-8")
        return target

    def snapshot(self):
        return {p: (p.stat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                for p in self.root.rglob("*")}

    def test_segments_shots_and_roster_are_read_only(self):
        rows = [
            ["红", "林", "1 - 0:01", "2分球出手", "进球", "", "投篮点:0.5,18.4"],
            ["蓝", "林", "1 - 0:01", "助攻", "3分", "叶", "投篮点:42,99"],
            ["蓝", "改名", "1 - 0:05", "传球", "", "", ""],
        ]
        self.put("project.json", {"name": "校队赛", "team_names": {"A": "红", "B": "蓝"},
                                  "roster_snapshot": {"A": [{"name": "林", "number": "07", "id": "r"}],
                                                      "B": [{"name": "林"}, {"name": "叶"}]}})
        self.put("events.csv", csv_text(rows))
        segments = [{"id": "f", "period": 1, "video": "same.mp4", "video_start": 0, "order": 0},
                    {"id": "s", "period": 1, "video": "videos/same.mp4", "video_start": 0, "order": 1}]
        entries = [{"id": str(i), "row": row[:], "period": 1, "verified": True, "elapsed": i + 1,
                    "segment_id": "s" if i else "f", "video_seconds": 100.123 if i == 0 else 1.25}
                   for i, row in enumerate(rows)]
        entries[2]["row"][1] = "原名"
        self.put("match_config.json", {"game": {"period_to_video": {"1": "same.mp4"},
                                               "clock_timeline": {"version": 1, "segments": segments,
                                                                  "events": entries}}})
        self.put("same.mp4", "first")
        self.put("videos/same.mp4", "second")
        before = self.snapshot()
        context = build_context(self.root)
        self.assertEqual(context, build_context(self.root))
        self.assertEqual(before, self.snapshot())
        self.assertEqual(context["name"], "校队赛")
        by_path = {v["path"]: v["id"] for v in context["videos"]}
        self.assertEqual(len(set(by_path.values())), 2)
        a, b, edited = context["events"]
        self.assertEqual((a["videoId"], a["videoTime"]), (by_path["same.mp4"], 100.123))
        self.assertEqual((b["videoId"], b["videoTime"]), (by_path["videos/same.mp4"], 1.25))
        self.assertEqual((a["id"], a["clock"], a["playerId"]), ("0", "0:01", "r"))
        self.assertEqual(a["shot"], {"x": .5, "y": 18.4})
        self.assertEqual(context["players"][0]["number"], "07")
        self.assertNotEqual(a["playerId"], b["playerId"])
        self.assertEqual(b["objectId"], context["players"][2]["id"])
        self.assertIsNone(edited["videoId"])
        self.assertIsNone(edited["videoTime"])
        self.assertTrue(context["warnings"])

    def test_timecode_precision_and_shot_columns_in_draft(self):
        self.put(".jett/project.json", {"storage_mode": "folder"})
        self.put("folder/recording.mov", "source")
        self.put("output/generated.mp4", "ignored")
        self.put("logs/ignored.mp4", "ignored")
        self.put("events.csv", "invalid old data")
        rows = [["A", "王", "1 - 2:00", "投篮", "", "", "", value, ".99", "0.25%"]
                for value in ["00:01:03.125", "03:12.625", "1.75", "", "bad", "0"]]
        self.put(".jett/draft.json", {
            "events_csv": csv_text(rows, EVENT_COLUMNS + ["VideoTime", "ShotX", "ShotY"]),
            "match_config": {"game": {"period_to_video": {"1": "folder/recording.mov"}}}})
        before = self.snapshot()
        context = build_context(self.root)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual([v["path"] for v in context["videos"]], ["folder/recording.mov"])
        self.assertEqual([e["videoTime"] for e in context["events"]], [63.125, 192.625, 1.75, None, None, 0])
        self.assertEqual(context["events"][0]["shot"], {"x": 99, "y": .25})

    def test_legacy_repeat_starts_and_video_reference(self):
        external = self.root.parent / "source.mp4"
        external.write_bytes(b"source")
        self.put("project.json", {"video_imports": {"1.mp4": {"mode": "reference", "source": str(external)}}})
        self.put("events.csv", csv_text([
            ["", "", "1 - 0:00", "计时开始", "12.5", "", ""],
            ["A", "甲", "1 - 1:03", "投篮", "", "", ""],
            ["", "", "1 - 0:00", "计时开始", "160.75", "", ""],
            ["B", "乙", "1 - 0:04", "投篮", "", "", ""],
            ["", "", "1 - 0:05", "计时结束", "165.85", "", ""],
            ["B", "乙", "2 - 0:01", "投篮", "", "", ""],
        ]))
        self.put("match_config.json", {"game": {"video_time_mode": "separate",
                                               "period_to_video": {"1": "1.mp4"},
                                               "period_video_start_seconds": {"1": 160.75}}})
        context = build_context(self.root)
        self.assertEqual([e["videoTime"] for e in context["events"]],
                         [12.5, 75.5, 160.75, 164.75, 165.85, None])
        source, = context["videos"]
        self.assertEqual(resolve_media(self.root, self.root / source["path"]), external)
        self.assertNotIn(str(external), json.dumps(context))
        external.write_bytes(b"replacement")
        self.assertNotEqual(source["id"], video_sources(self.root)[0]["id"])
        external.unlink()
        self.assertEqual(video_sources(self.root), [])

    def test_countdown_full_recording_and_missing_bindings(self):
        self.put("game.mp4", "source")
        self.put("events.csv", csv_text([["A", "王", f"{period} - {7 if period == 1 else 9}:54", "投篮", "", "", ""]
                                        for period in range(1, 5)]))
        self.put("match_config.json", {"game": {"clock_mode": "countdown",
                                               "period_duration_seconds": {"1": 480, "2": 600},
                                               "period_to_video": {"1": "game.mp4", "2": "game.mp4",
                                                                   "3": "missing.mov"}}})
        context = build_context(self.root)
        self.assertEqual([e["videoTime"] for e in context["events"]], [6, 486, None, None])

    def test_explicit_mode_without_binding_and_duplicate_roster_ids(self):
        self.put(".jett/draft.json", {
            "roster": {"A": [{"id": "7", "name": "甲"}], "B": [{"id": "7", "name": "乙"}]},
            "events_csv": csv_text([["A", "甲", "1 - 0:05", "投篮", "", "", ""]]),
            "match_config": {"game": {"video_time_mode": "explicit",
                                      "period_to_video": {"1": "game.mp4"}}}})
        self.put("game.mp4", "video")
        context = build_context(self.root)
        self.assertEqual(len(set(p["id"] for p in context["players"])), 2)
        self.assertIsNone(context["events"][0]["videoTime"])

    def test_ambiguous_basename_and_unrelated_files_are_not_used(self):
        self.put(".jett/project.json", {"storage_mode": "folder"})
        self.put("a/x.mp4", "video a")
        self.put("b/x.mp4", "video b")
        self.put("events.csv", csv_text([["A", "王", "1 - 1:23", "传球", "", "", ""]]))
        self.put("match_config.json", {"game": {"period_to_video": {"1": "x.mp4"}}})
        self.assertIsNone(build_context(self.root)["events"][0]["videoId"])
        self.put("match_config.json", {"game": {"period_to_video": {"1": "b/x.mp4"}}})
        self.assertEqual(build_context(self.root)["events"][0]["videoTime"], 83)

    def test_empty_and_unsupported_project(self):
        before = self.snapshot()
        context = build_context(self.root)
        self.assertEqual(context["events"], [])
        self.assertEqual(context["videos"], [])
        self.assertEqual(self.snapshot(), before)
        self.put("project.json", {"sport": "football"})
        with self.assertRaisesRegex(ValueError, "篮球"):
            build_context(self.root)

    def _sports_fixture(self, sport="football", mode="match"):
        teams = {"A": {"name": "北队", "players": ["林", "叶"]},
                 "B": {"name": "南队", "players": ["林"]}}
        if mode == "rotation":
            teams["C"] = {"name": "东队", "players": ["林"]}
        elif mode == "personal":
            teams["A"]["players"] = ["林"]
            teams["B"]["players"] = []
        self.put("project.json", {"sport": sport})
        self.put("videos/x.mp4", "test")
        return sports_store.create(self.root, dict(name="校赛", sport=sport, recording_mode=mode, teams=teams))

    def _sports_record(self, action, **params):
        revision = sports_store.load(self.root)["revision"]
        return sports_store.mutate(self.root, dict(action=action, revision=revision,
                                   request_id=f"record-{revision}", **params), ["videos/x.mp4"])

    def test_football_uses_original_video_time_and_manual_spatial_observation(self):
        self._sports_fixture()
        self._sports_record("anchor", anchor=dict(video="videos/x.mp4", period=2, clock=60, video_time=10))
        location = dict(kind="origin", x=.97, y=.125)
        self._sports_record("add", event=dict(code="goal", side="B", player="林", period=2,
                            video="videos/x.mp4", video_time=12.375, location=location))
        self._sports_record("add", event=dict(code="substitution", side="A", player="林", related="叶",
                            video="videos/x.mp4", video_time=0))
        last = self._sports_record("add", event=dict(code="yellow", side="A", player="叶"))
        self._sports_record("delete", id=last["events"][-1]["id"])
        self.put("events.csv", "obsolete projection")
        before = self.snapshot()
        result = build_context(self.root)
        self.assertEqual(result, build_context(self.root))
        self.assertEqual(before, self.snapshot())
        self.assertEqual((result["sport"], result["name"]), ("football", "校赛"))
        self.assertEqual(result["teamNames"], {"A": "北队", "B": "南队"})
        self.assertEqual(len(result["players"]), 3)
        goal, switch = result["events"]
        self.assertEqual((goal["type"], goal["team"], goal["side"], goal["location"]),
                         ("进球", "B", "B", location))
        self.assertEqual((goal["videoTime"], goal["clock"], goal["period"]), (12.375, "01:02", 2))
        self.assertEqual(goal["videoId"], result["videos"][0]["id"])
        self.assertIsNone(goal["shot"])
        self.assertEqual(switch["videoTime"], 0)
        self.assertIsNone(switch["location"])
        self.assertNotEqual(switch["playerId"], goal["playerId"])
        self.assertEqual(switch["objectId"], result["players"][1]["id"])

    def test_rotation_preserves_global_roster_with_local_fixture_sides(self):
        self._sports_fixture("volleyball", "rotation")
        self._sports_record("add", event=dict(code="attack", side="A", player="林",
                            location=dict(x=1.02, y=.2), video="videos/x.mp4", video_time=2))
        self._sports_record("new_game", sides=["C", "A"])
        self._sports_record("add", event=dict(code="dig", side="A", player="林",
                            location=dict(x=.4, y=.65), video="videos/x.mp4", video_time=3))
        data = self._sports_record("add", event=dict(code="ace", side="C", player="林"))
        before = self.snapshot()
        result = build_context(self.root)
        self.assertEqual(before, self.snapshot())
        a, b, c = result["events"]
        self.assertEqual([e["side"] for e in result["events"]], ["A", "B", "A"])
        self.assertEqual([e["team"] for e in result["events"]], ["A", "A", "C"])
        self.assertEqual((a["fixture"], b["fixture"]), ("第1场", "第2场"))
        self.assertEqual(a["playerId"], b["playerId"])
        self.assertNotEqual(b["playerId"], c["playerId"])
        self.assertEqual(a["location"], dict(kind="landing", x=1.02, y=.2))
        self.assertEqual(b["location"], dict(kind="position", x=.4, y=.65))
        self.assertIsNone(c["videoTime"])
        self.assertIsNone(c["videoId"])
        data["events"][0]["game_id"] = "unknown"
        data["events"][1]["location"]["kind"] = "landing"
        self.put("sport_state.json", data)
        result = build_context(self.root)
        self.assertIsNone(result["events"][0]["side"])
        self.assertIsNone(result["events"][1]["location"])
        self.assertTrue(any("方位" in w for w in result["warnings"]))

    def test_sports_personal_missing_source_cannot_bind_to_another_file(self):
        self._sports_fixture("football", "personal")
        self._sports_record("add", event=dict(code="goal", side="A", player="林",
                            video="videos/x.mp4", video_time=3))
        (self.root / "videos/x.mp4").rename(self.root / "x.mp4")
        result = build_context(self.root)
        self.assertEqual(result["recordingMode"], "personal")
        self.assertEqual(len(result["players"]), 1)
        self.assertIsNone(result["events"][0]["videoTime"])
        self.assertIsNone(result["events"][0]["videoId"])
        self.assertTrue(result["warnings"])

    def test_other_sports_never_inherit_basketball_or_football_mapping(self):
        self._sports_fixture("tennis", "personal")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "战术复盘"):
            build_context(self.root)
        self.assertEqual(before, self.snapshot())
