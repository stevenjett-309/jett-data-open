from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from desktop_app import AppState


class ReviewNotesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.state = AppState()
        self.state.data_root = root / "matches"
        self.state.support_root = root / "support"
        self.state.registry_path = self.state.support_root / "projects.json"
        self.state.data_root.mkdir()
        self.state.support_root.mkdir()
        self.project = Path(self.state.create_project("Review")['path'])

    def test_notes_survive_reopen_without_changing_events(self):
        csv = self.project / 'events.csv'
        csv.write_text('Team,Player,Time,Event,Info,Object,Description\nA,P,1 - 0 : 10,篮板,后场,,\n')
        before = hashlib.sha256(csv.read_bytes()).hexdigest()
        event_json = self.project / 'events.json'
        events_json_before = event_json.read_bytes() if event_json.exists() else None
        note = {'id': 'one', 'period': 2, 'video': 'videos/2.mp4', 'start': 3.5, 'end': 9.8, 'note': '拍摄遗漏'}
        self.state.review_notes({'project': str(self.project), 'notes': [note]})
        self.assertEqual(event_json.read_bytes() if event_json.exists() else None, events_json_before)
        self.state.activate(self.project)
        self.assertEqual(self.state.review_notes()['notes'], [note])
        self.assertEqual(hashlib.sha256(csv.read_bytes()).hexdigest(), before)
        self.state.review_notes({'project': str(self.project), 'notes': []})
        self.assertEqual(self.state.review_notes()['notes'], [])

    def test_rejects_invalid_ranges_and_other_match(self):
        for start, end in [(8, 2), (-1, 2), (float('nan'), 2), (1, float('inf'))]:
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                self.state.review_notes({'project': str(self.project), 'notes': [
                    {'id': 'bad', 'period': 1, 'start': start, 'end': end}]})
        with self.assertRaises(ValueError):
            self.state.review_notes({'project': str(self.project.parent / 'other'), 'notes': []})
        self.assertEqual(self.state.review_notes()['notes'], [])


if __name__ == '__main__':
    unittest.main()
