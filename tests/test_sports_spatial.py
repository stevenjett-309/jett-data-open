"""Manual point persistence and denominator/fixture integrity checks."""
import copy
import csv
import io
import json
import tempfile
import unittest
import uuid
from pathlib import Path

from src.sports import SPORTS, analyze, catalog, validate_event
from src.sports_spatial import analyze_spatial, location_spec, validate_location
from src import sports_store as store
from tests.test_sports import config, events
from tests.test_sport_modes import conditions


def metrics(report, side="A"):
    return {v["key"]: v for v in next(t for t in report["teams"] if t["side"] == side)["metrics"]}


class SpatialValidationTest(unittest.TestCase):
    def test_specs_are_sport_specific_and_detached(self):
        entries = {p["id"]: p for p in catalog()}
        self.assertEqual(entries["football"]["spatial"]["events"]["goal"]["kind"], "origin")
        self.assertEqual(entries["volleyball"]["spatial"]["events"]["dig"]["kind"], "position")
        self.assertNotIn("assist", entries["football"]["spatial"]["events"])
        entries["tennis"]["spatial"]["events"]["ace"]["kind"] = "bad"
        self.assertEqual(location_spec("tennis", "ace")["kind"], "landing")

    def test_old_events_do_not_gain_fake_coordinates(self):
        event = validate_event(events("A", "goal")[0], config())
        self.assertNotIn("location", event)
        spatial = analyze(config(), [dict(event, id="old")])["spatial"]
        self.assertEqual(spatial["coverage"], {"eligible": 1, "located": 0, "missing": 1, "ratio": 0.0})
        self.assertEqual(spatial["locations"], [])

    def test_nonfinite_boolean_missing_and_wrong_semantics_rejected(self):
        for bad in [float("nan"), float("inf"), True, None, "invalid", 1.01, -0.01]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_location(dict(x=bad, y=.5, kind="origin"), "football", "goal")
        for point in [{"x": .2}, {"x": .2, "y": .4, "kind": "landing"}, {"x": .2, "y": .4, "other": 2}]:
            with self.assertRaises(ValueError):
                validate_location(point, "football", "goal")
        with self.assertRaises(ValueError):
            validate_location(dict(x=.2, y=.4), "football", "yellow")

    def test_out_landing_survives_without_clamping(self):
        for sport in ["volleyball", "badminton", "tabletennis", "tennis"]:
            code = "unforced_error" if sport == "tennis" else "error"
            point = validate_location(dict(x=-.12, y=1.1, kind="landing"), sport, code)
            self.assertEqual(point["x"], -.12)
            self.assertEqual(point["y"], 1.1)
            with self.assertRaises(ValueError):
                validate_location(dict(x=-.16, y=.5), sport, code)


class ObservedAnalysisTest(unittest.TestCase):
    def test_football_rates_ignore_own_goals_shootout_and_deleted_shots(self):
        es = events("AAAAAAA", "goal")
        for e, code in zip(es, ["goal", "shot_on", "shot_off", "own_goal", "shootout_goal", "goal", "shot_blocked"]):
            e["code"] = code
        es[5]["deleted"] = True
        for e in [es[0], es[1], es[2]]:
            e["location"] = dict(x=.8, y=.5, kind="origin")
        s = analyze(config(), es)["spatial"]
        m = metrics(s)
        self.assertEqual(m["shot_accuracy"]["value"], 50.0)
        self.assertEqual(m["shot_conversion"]["value"], 25.0)
        self.assertEqual(s["coverage"]["eligible"], 4)
        self.assertEqual(s["coverage"]["located"], 3)
        self.assertEqual(s["zones"][0]["count"], 3)
        self.assertEqual(s["zones"][0]["score"], 1)

    def test_missing_denominators_are_unknown_not_zero(self):
        for sport in SPORTS:
            result = analyze(config(sport), [])["spatial"]
            self.assertIsNone(result["coverage"]["ratio"])
            for row in metrics(result).values():
                if row["unit"] == "%":
                    self.assertIsNone(row["value"])
                    self.assertEqual(row["denominator"], 0)

    def test_volleyball_attack_rate_does_not_guess_error_type(self):
        es = events("AAAAB", "attack")
        for e, code in zip(es, ["attack", "attack_attempt", "error", "dig", "error"]):
            e["code"] = code
        m = metrics(analyze(config("volleyball"), es)["spatial"])
        self.assertEqual(m["attack_success"]["value"], 50.0)
        self.assertEqual(m["attack_success"]["denominator"], 2)
        self.assertEqual(m["opponent_error_points"]["value"], 1)
        self.assertEqual(m["error_concession_share"]["value"], 100.0)

    def test_racket_metrics_differ_and_error_points_are_not_player_points(self):
        cases = [("badminton", "smash", "finishing_share"), ("tabletennis", "attack", "attack_share"), ("tennis", "winner", "winner_share")]
        for sport, code, key in cases:
            with self.subTest(sport=sport):
                es = events("AAB", code)
                es[1]["code"] = "point"
                es[2]["code"] = "double_fault" if sport == "tennis" else "error"
                for e in es:
                    e["player"] = "同名"
                s = analyze(config(sport), es)["spatial"]
                self.assertEqual(metrics(s)[key]["value"], 50.0)
                self.assertEqual(metrics(s)["opponent_error_points"]["value"], 1)
                p = next(p for p in s["players"] if p["side"] == "A")
                self.assertNotIn("opponent_error_points", {m["key"] for m in p["metrics"]})

    def test_outside_map_zone_keeps_error_and_actor_identity(self):
        e = events("B", "unforced_error")[0]
        e.update(player="同名", location=dict(x=1.1, y=.2, kind="landing"))
        s = analyze(config("tennis"), [e])["spatial"]
        self.assertEqual(s["locations"][0]["side"], "B")
        self.assertEqual(s["locations"][0]["x"], 1.1)
        self.assertEqual(s["zones"][0]["id"], "out")
        self.assertEqual(s["zones"][0]["error"], 1)

    def test_personal_metrics_do_not_invent_opponent_denominators(self):
        c = conditions("tennis", "personal")
        es = events("A", "unforced_error")
        es[0]["player"] = "同名"
        s = analyze(c, es)["spatial"]
        self.assertEqual(len(s["teams"]), 1)
        self.assertNotIn("error_concession_share", metrics(s))


class SpatialStoreTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        store.create(self.root, config("volleyball"))

    def mutate(self, action, **kw):
        d = store.load(self.root)
        return store.mutate(self.root, dict(action=action, revision=d["revision"], request_id=uuid.uuid4().hex, **kw), ["videos/one.mp4"])

    def event(self, code="attack", **kw):
        return dict(side="A", code=code, player="同名", video="videos/one.mp4", video_time=22.75, period=1, clock=12, **kw)

    def test_roundtrip_csv_json_edit_delete_restore_clear(self):
        d = self.mutate("add", event=self.event(location=dict(x=.3, y=-.1, kind="landing")))
        identity = d["events"][0]["id"]
        point = d["events"][0]["location"]
        d = self.mutate("edit", id=identity, event=self.event(note="只改备注"))
        self.assertEqual(d["events"][0]["location"], point)
        self.assertEqual(d["events"][0]["video_time"], 22.75)
        views = store.files(self.root, d)
        row = list(csv.DictReader(io.StringIO(views["events.csv"])))[0]
        self.assertEqual(row["LocationY"], "-0.1")
        self.assertEqual(json.loads(views["events.json"])["events"][0]["location"], point)
        d = self.mutate("delete", id=identity)
        self.assertEqual(store.response(d)["analysis"]["spatial"]["locations"], [])
        d = self.mutate("restore", id=identity)
        self.assertEqual(store.response(d)["analysis"]["spatial"]["locations"][0]["y"], -.1)
        d = self.mutate("edit", id=identity, event=self.event(location=None))
        self.assertNotIn("location", d["events"][0])

    def test_change_meaning_clears_stale_point_and_invalid_write_is_atomic(self):
        d = self.mutate("add", event=self.event(location=dict(x=.2, y=.7, kind="landing")))
        identity = d["events"][0]["id"]
        before = (self.root/store.STATE_FILE).read_bytes()
        with self.assertRaises(ValueError):
            self.mutate("edit", id=identity, event=self.event(location=dict(x=2, y=.4, kind="landing")))
        self.assertEqual((self.root/store.STATE_FILE).read_bytes(), before)
        d = self.mutate("edit", id=identity, event=self.event("dig"))
        self.assertNotIn("location", d["events"][0])
        self.assertEqual(d["events"][0]["id"], identity)

    def test_legacy_csv_header_and_creation_conditions_remain_unchanged(self):
        d = store.load(self.root)
        initial = copy.deepcopy(d["creation_config"])
        self.assertNotIn("Location", store.events_csv(d))
        d = self.mutate("add", event=self.event())
        self.assertNotIn("Location", store.events_csv(d))
        self.assertEqual(d["config"], initial)
        self.assertEqual(d["creation_config"], initial)

    def test_rotation_remaps_maps_and_limits_opponents_to_actual_fixture(self):
        root = self.root/"rotation"
        d = store.create(root, conditions("badminton"))
        def change(action, **kw):
            nonlocal d
            d = store.mutate(root, dict(action=action, revision=d["revision"], request_id=uuid.uuid4().hex, **kw))
            return d
        change("add", event=dict(side="B", code="error", player="同名", location=dict(x=1.1, y=.3, kind="landing")))
        change("new_game", sides=["C", "B"])
        change("add", event=dict(side="C", code="smash", player="同名", location=dict(x=.2, y=.1, kind="landing")))
        response = store.response(d)
        current = response["analysis"]["spatial"]
        self.assertEqual(current["locations"][0]["side"], "C")
        self.assertEqual(current["zones"][0]["side"], "C")
        self.assertEqual(current["players"][0]["side"], "C")
        session = response["session_analysis"]["spatial"]
        self.assertEqual(metrics(session, "A")["opponent_error_points"]["value"], 1)
        self.assertEqual(metrics(session, "C")["opponent_error_points"]["value"], 0)
        self.assertEqual(session["coverage"]["located"], 2)
        self.assertEqual({p["side"] for p in session["locations"]}, {"B", "C"})


if __name__ == "__main__":
    unittest.main()
