"""V5 safe async history epoch invalidation; V4 remains untouched."""
from __future__ import annotations

import hashlib
import unittest
from unittest import mock

import patch_live_tracking_v4 as prior
import patch_live_tracking_v5 as candidate


class V5PatchTests(unittest.TestCase):
    def setUp(self):
        self.prefix=(
            b"class ViomiRoomMap extends HTMLElement {}\n"
            b"// VIOMI_NATIVE_PREVIEW_ACTIONS_V2\n"
            b"// VIOMI_SAVED_FLOOR_GALLERY_V1\n")
        self.v4=self.prefix+prior.upgraded_suffix().encode("utf-8")
        self.sha=hashlib.sha256(self.v4).hexdigest()

    def test_exact_v4_only_and_idempotent(self):
        with mock.patch.object(candidate,"INSTALLED_V4_SHA",self.sha):
            v5=candidate.patch(self.v4)
            self.assertTrue(v5.startswith(self.prefix))
            self.assertEqual(v5.count(candidate.MARKER.encode()),1)
            self.assertNotIn(prior.V4_MARKER.encode(),v5)
            self.assertEqual(candidate.patch(v5),v5)

    def test_unrecognized_or_modified_installed_v4_refused(self):
        with mock.patch.object(candidate,"INSTALLED_V4_SHA",self.sha):
            with self.assertRaisesRegex(ValueError,"SHA-256 differs"):
                candidate.patch(self.v4+b"\n// changed after install")
        with self.assertRaisesRegex(ValueError,"SHA-256 differs"):
            candidate.patch(self.v4)

    def test_cancel_history_on_all_three_reset_paths(self):
        s=candidate.upgraded_suffix()
        self.assertIn('if(card._liveCleaningView!==ui||ui.generation!==generation)return;',s)
        self.assertIn('function cancelHistory(ui){\n    ++ui.generation;',s)
        self.assertEqual(s.count('cancelHistory(ui);'),3)
        self.assertIn('''if(geometry&&ui.geometry&&geometry!==ui.geometry){
      cancelHistory(ui);''',s)
        self.assertIn('''       !["cleaning","returning"].includes(ui.lastVacuumState))){
      cancelHistory(ui);''',s)
        self.assertIn('''reset.onclick=()=>{
      cancelHistory(ui);''',s)
        self.assertIn("runStartAt",s)
        self.assertIn("pairedHistory",s)
        self.assertIn("dockedPose",s)
        self.assertIn("rasterFresh(map)",s)

    def test_no_robot_commands_or_map_writes(self):
        s=candidate.upgraded_suffix()
        for bad in ("vacuum.start","vacuum.return_to_base",
                    "map_restore","shell_command","callService(",
                    "input_text.set_value","mqtt.publish",
                    "ha core restart"):
            self.assertNotIn(bad,s)


if __name__=="__main__":
    unittest.main()
