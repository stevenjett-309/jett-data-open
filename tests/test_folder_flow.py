import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
import desktop_app

class FolderFlowTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        env = patch.dict(os.environ, {"JETT_DATA_ROOT":str(self.root/"default"), "JETT_SUPPORT_ROOT":str(self.root/"support")})
        env.start()
        self.addCleanup(env.stop)
        self.state = desktop_app.AppState()
        self.folder = self.root / "1009_友谊赛"
        video = self.folder / "第一节" / "原视频.mp4"
        video.parent.mkdir(parents=True)
        video.write_bytes(b"original video")
        (self.folder/".jett").mkdir()
        (self.folder/".jett/project.json").write_text(json.dumps({"storage_mode":"folder","name":self.folder.name}))
        self.state.select_match_folder(self.folder)
        self.payload = {"project":str(self.folder),"game_id":"test-id", "events_csv":"Team,Player,Time,Event,Info,Object,Description\nA,球员,1 - 0:01,2分球出手,进球,,\n", "match_config":{"game":{"match_name":self.folder.name,"period_to_video":{"1":"第一节/原视频.mp4"}}}, "metadata":{"matchName":"manual name"},"roster":{"A":[{"name":"球员"}]},"record_state":{"current_quarter":1}}

    def test_folder_selection_does_not_copy_or_create_visible_scaffolding(self):
        summary = self.state.project_summary()
        self.assertEqual(summary["name"], self.folder.name)
        self.assertTrue(summary["folder_mode"])
        self.assertEqual(summary["videos"][0]["relative_path"], "第一节/原视频.mp4")
        self.assertEqual({p.name for p in self.folder.iterdir()}, {"第一节", ".jett"})
        self.assertEqual(self.state.video_path("第一节/原视频.mp4",str(self.folder)).read_bytes(),b"original video")

    def test_draft_restore_and_finish_export(self):
        summary = self.state.sync(self.payload)
        self.assertTrue(summary["has_draft"])
        self.assertEqual(summary["name"], "manual name")
        self.assertFalse((self.folder/"events.csv").exists())
        self.assertEqual(self.state.project_content()["events"][0][1], "球员")
        self.state.sync(self.payload,finalize=True)
        self.assertFalse((self.folder/".jett/draft.json").exists())
        self.assertIn("球员",(self.folder/"events.csv").read_text())
        self.assertTrue((self.folder/"events.json").exists())
        self.assertTrue((self.folder/"match_config.json").exists())
        self.state.sync(dict(self.payload,events_csv=self.payload["events_csv"].replace("球员","草稿球员")))
        self.assertEqual(self.state.project_content()["events_json"][0]["Player"],"草稿球员")
        self.assertNotIn("草稿球员",(self.folder/"events.csv").read_text())

    def test_stale_window_cannot_write_to_another_match(self):
        with self.assertRaisesRegex(ValueError,"比赛已变化"):
            self.state.sync(dict(self.payload,project="/wrong"),finalize=True)
        self.assertFalse((self.folder/"events.csv").exists())

    def test_generation_outputs_are_isolated_and_previous_files_preserved(self):
        self.state.sync(self.payload,finalize=True)
        old=self.folder/"output/keep.txt"
        old.parent.mkdir()
        old.write_text("do not delete")
        stage=self.folder/".jett/runs/test"
        delivery=stage/"output/交付文件"
        delivery.mkdir(parents=True)
        (delivery/"数据.xlsx").write_bytes(b"result")
        process=Mock(stdout=io.StringIO("done\n"))
        process.wait.return_value=0
        destination=self.folder/"生成结果/test"
        with patch.object(desktop_app.subprocess,"Popen",return_value=process):
            self.state._run_generation(["stub"],self.folder,self.folder/".jett/logs/test.log",stage,destination)
        self.assertEqual(self.state.job_snapshot()["status"],"success")
        self.assertTrue((destination/"数据.xlsx").exists())
        self.assertEqual(old.read_text(),"do not delete")
        self.assertEqual(self.state.project_summary()["result_path"],str(destination))

    def test_no_videos_and_generation_switch_are_rejected(self):
        empty=self.root/"empty"
        empty.mkdir()
        with self.assertRaisesRegex(ValueError,"没有视频"):
            self.state.select_match_folder(empty)
        self.state.job["running"]=True
        with self.assertRaisesRegex(ValueError,"正在生成"):
            self.state.select_match_folder(self.folder)

    def test_personal_recording_does_not_require_full_team_minutes(self):
        import pandas as pd
        from src.stats_engine import compute_stats
        from src.stat_validations import validate_mapped_player_minutes
        events = pd.DataFrame([
            {"Team":"A", "Player":"", "Time":"1 - 0:00", "Event":"换人", "Info":"", "Object":"球员"},
            {"Team":"A", "Player":"球员", "Time":"1 - 0:01", "Event":"2分球出手", "Info":"进球", "Object":""},
            {"Team":"", "Player":"", "Time":"1 - 0:04", "Event":"计时结束", "Info":"4", "Object":"1"},
        ])
        config = {"game":{"quarters":1,"total_time":10,"clock_mode":"countup","stats_time_basis":"standardized"}}
        events["source_row_index"] = range(1, len(events) + 1)
        events["Description"] = ""
        result = compute_stats(events, config)
        self.assertTrue(validate_mapped_player_minutes(result,config))
        config["game"]["recording_scope"] = "personal"
        self.assertEqual(validate_mapped_player_minutes(result,config), [])
