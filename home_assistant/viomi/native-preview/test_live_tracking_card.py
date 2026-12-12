"""Static safety and identity checks for append-only, read-only live Viomi panel."""
import hashlib
import unittest

import patch_live_tracking_card as patch

class TestLiveViewer(unittest.TestCase):
    def setUp(self):
        self.base=(b"class ViomiRoomMap extends HTMLElement {}\n"
                   b"// VIOMI_NATIVE_PREVIEW_ACTIONS_V2\n"
                   b"// VIOMI_SAVED_FLOOR_GALLERY_V1\n")
        self.before=patch.BASELINE

    def test_append_only_source_and_idempotent(self):
        patch.BASELINE=hashlib.sha256(self.base).hexdigest()
        try:
            changed=patch.patch(self.base)
            self.assertTrue(changed.startswith(self.base))
            self.assertEqual(changed.count(patch.MARKER.encode()),1)
            self.assertEqual(patch.patch(changed),changed)
        finally:
            patch.BASELINE=self.before

    def test_known_version_required(self):
        with self.assertRaisesRegex(ValueError,"differs from"):
            patch.patch(b"class ViomiRoomMap extends HTMLElement {}")
        altered=self.base+b"// VIOMI_LIVE_CLEANING_VIEW_V1\n// unexpected suffix"
        with self.assertRaisesRegex(ValueError,"altered"):
            patch.patch(altered)

    def test_only_read_paths_and_independent_native_interlocks(self):
        live=patch.SUFFIX
        self.assertIn("image.salon_mi_robot_vacuum_mop_p_live_map",live)
        self.assertIn("sensor.viomi_v8_local_map_position_x",live)
        self.assertIn("sensor.viomi_v8_local_map_position_y",live)
        self.assertIn('type:"history/history_during_period"',live)
        self.assertIn('significant_changes_only:false',live)
        self.assertIn('calibration_points',live)
        self.assertIn('last_updated',live)
        self.assertIn('Wyczyść lokalny ślad',live)
        self.assertIn('Nie potwierdza aktualnie używanej mapy',live)
        self.assertNotIn(".callService(",live)
        self.assertNotIn(".call_action(",live)
        self.assertNotIn("vacuum.start",live)
        self.assertNotIn("restore_map",live)
        self.assertNotIn("localStorage",live)
        self.assertNotIn("sessionStorage",live)
        self.assertNotIn("innerHTML",live)

if __name__=="__main__":
    unittest.main()
