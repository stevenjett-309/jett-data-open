import unittest
from src.preferences import validate_settings

class PickupBindingsTest(unittest.TestCase):
    def test_twelve_pickup_keys_leave_other_modes_unchanged(self):
        keys = validate_settings({})['bindings']
        self.assertEqual([keys[f'pickup_left{i}'] for i in range(1,7)], ['Key'+k for k in 'QWEASD'])
        self.assertEqual([keys[f'pickup_right{i}'] for i in range(1,7)], ['Key'+k for k in 'UIOJKL'])
        self.assertEqual([keys[f'left{i}'] for i in range(1,6)], ['Key'+k for k in 'QWASD'])

    def test_separate_modes_can_share_keys_but_same_mode_cannot(self):
        keys = validate_settings({'bindings':{'left1':'KeyZ','pickup_right6':'KeyZ'}})['bindings']
        self.assertEqual(keys['left1'], keys['pickup_right6'])
        with self.assertRaises(ValueError):
            validate_settings({'bindings':{'pickup_right6':'KeyE'}})
        with self.assertRaises(ValueError):
            validate_settings({'bindings':{'pickup_left6':'Space'}})

    def test_older_custom_event_bindings_are_preserved_on_migration(self):
        settings = validate_settings({'language':'ja','bindings':{'event1':'KeyE','left1':'KeyZ'}})
        self.assertEqual(settings['language'], 'ja')
        self.assertEqual(settings['bindings']['event1'], 'KeyE')
        self.assertEqual(settings['bindings']['left1'], 'KeyZ')
        self.assertEqual(settings['bindings']['pickup_left3'], '')
        self.assertEqual(settings['bindings']['pickup_right1'], 'KeyU')
