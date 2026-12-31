import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from desktop_app import AppState
from src.preferences import validate_settings


class RosterLayoutSettingsTest(unittest.TestCase):
    def test_existing_preferences_default_to_original_inside_arrangement(self):
        settings=validate_settings({'player':{'rotation':90,'aspect':'9:16'}})
        self.assertEqual(settings['player']['roster_layout'],'inside')
        self.assertEqual(settings['player']['rotation'],90)

    def test_outside_preference_is_saved_and_restored(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with patch.dict('os.environ',{'JETT_SUPPORT_ROOT':str(root/'support'),'JETT_DATA_ROOT':str(root/'matches')}):
                state=AppState()
                saved=state.update_settings({'player':{'roster_layout':'outside','width':70}})
                restored=AppState().settings()
            self.assertEqual(restored,saved)
            self.assertEqual(restored['player']['roster_layout'],'outside')
            self.assertEqual(restored['player']['width'],70)

    def test_unrecognized_layout_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_settings({'player':{'roster_layout':'floating'}})
