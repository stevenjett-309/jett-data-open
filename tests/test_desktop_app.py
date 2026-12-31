from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import desktop_app
import main


class DesktopProjectTest(unittest.TestCase):
    def make_state(self) -> tuple[desktop_app.AppState, tempfile.TemporaryDirectory[str]]:
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        state = desktop_app.AppState()
        state.data_root = root / "matches"
        state.support_root = root / "support"
        state.registry_path = state.support_root / "projects.json"
        state.data_root.mkdir(parents=True)
        state.support_root.mkdir(parents=True)
        return state, temporary

    def test_create_and_sync_keeps_data_outside_app_root(self) -> None:
        state, temporary = self.make_state()
        self.addCleanup(temporary.cleanup)

        summary = state.create_project("测试比赛")
        project = Path(summary["path"])

        self.assertFalse(desktop_app._is_inside(project, desktop_app.APP_ROOT))
        self.assertTrue((project / "videos").is_dir())
        self.assertTrue((project / "output").is_dir())
        self.assertTrue((project / "logs").is_dir())

        synced = state.sync(
            {
                "game_id": "测试比赛_2026-07-24",
                "events_csv": "Team,Player,Time,Event,Info,Object,Description\nA队,球员A,1 - 0 : 10,2分球出手,进球,,\n",
                "match_config": {"game": {"match_name": "测试比赛"}},
                "metadata": {"matchName": "测试比赛"},
                "roster": {"A": [{"name": "1#球员A"}]},
                "record_state": {
                    "current_quarter": 1,
                    "quarter_start": 0,
                    "shot_points": [],
                    "period_to_video": {},
                },
            }
        )

        self.assertTrue(synced["has_events"])
        self.assertTrue(synced["has_events_json"])
        self.assertTrue(synced["has_config"])
        self.assertEqual(
            (project / "events.csv").read_text(encoding="utf-8"),
            "\ufeffTeam,Player,Time,Event,Info,Object,Description\nA队,球员A,1 - 0 : 10,2分球出手,进球,,\n",
        )
        events_json = json.loads(
            (project / "events.json").read_text(encoding="utf-8")
        )
        self.assertEqual(events_json[0]["球队"], "A队")
        self.assertEqual(events_json[0]["球员"], "球员A")
        self.assertEqual(events_json[0]["事件"], "2分球出手")
        config = json.loads((project / "match_config.json").read_text(encoding="utf-8"))
        self.assertEqual(config["game"]["match_name"], "测试比赛")
        project_doc = json.loads((project / "project.json").read_text(encoding="utf-8"))
        self.assertEqual(project_doc["source_game_id"], "测试比赛_2026-07-24")
        self.assertEqual(project_doc["roster_snapshot"]["A"][0]["name"], "1#球员A")
        self.assertEqual(project_doc["team_names"]["A"], "Team A")
        self.assertEqual(project_doc["record_state"]["current_quarter"], 1)
        self.assertEqual(project_doc["files"]["events_json"], "events.json")
        restored = state.project_content()
        self.assertEqual(
            restored["events"][0],
            ["A队", "球员A", "1 - 0 : 10", "2分球出手", "进球", "", ""],
        )

    def test_sync_rejects_incompatible_csv_header(self) -> None:
        state, temporary = self.make_state()
        self.addCleanup(temporary.cleanup)
        state.create_project("表头检查")

        with self.assertRaisesRegex(ValueError, "CSV 表头"):
            state.sync(
                {
                    "events_csv": "bad,header\n",
                    "match_config": {},
                }
            )

    def test_activate_rejects_program_and_parent_directories_without_writing(self) -> None:
        state, temporary = self.make_state()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        engine = root / "旧数据系统"
        engine.mkdir()
        (engine / "main.py").write_text("", encoding="utf-8")
        for name in ("src", "templates", "tools"):
            (engine / name).mkdir()
        before = sorted(path.relative_to(engine) for path in engine.rglob("*"))

        with self.assertRaisesRegex(ValueError, "出数据程序目录"):
            state.activate(engine)
        self.assertEqual(
            sorted(path.relative_to(engine) for path in engine.rglob("*")),
            before,
        )
        self.assertFalse((engine / "project.json").exists())

        with self.assertRaisesRegex(ValueError, "总目录"):
            state.activate(state.data_root)
        self.assertFalse((state.data_root / "project.json").exists())

    def test_direct_generator_rejects_install_directory_data(self) -> None:
        match = desktop_app.APP_ROOT / "matches" / "demo_phase1"
        with self.assertRaisesRegex(ValueError, "安装目录"):
            main._validate_match_location(match)

    def test_generation_stops_before_worker_when_image_runtime_is_missing(self) -> None:
        state, temporary = self.make_state()
        self.addCleanup(temporary.cleanup)
        state.create_project("依赖检查")
        state.sync(
            {
                "events_csv": (
                    "Team,Player,Time,Event,Info,Object,Description\n"
                    "A队,球员A,1 - 0 : 10,2分球出手,进球,,\n"
                ),
                "match_config": {},
            }
        )
        state.dependency_status = lambda: {  # type: ignore[method-assign]
            "python": {"ok": True},
            "python_packages": {
                "ok": True,
                "items": {
                    "pandas": True,
                    "openpyxl": True,
                    "imageio_ffmpeg": True,
                },
            },
            "node": {"ok": False},
            "playwright": {"ok": True},
            "chromium": {"ok": True},
            "ffmpeg": {"ok": True},
            "ffprobe": {"ok": True},
        }

        with self.assertRaisesRegex(ValueError, "node"):
            state.start_generation({"images": True, "video": False})
        self.assertFalse(state.job["running"])


if __name__ == "__main__":
    unittest.main()
