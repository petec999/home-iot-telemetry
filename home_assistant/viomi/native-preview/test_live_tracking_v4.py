"""V4 Viomi source patch: old V2 is required, unknown source never overwritten."""
import hashlib
import unittest
from unittest import mock

import patch_live_tracking_card as v1
import patch_live_tracking_v2 as v2
import patch_live_tracking_v3 as v3
import patch_live_tracking_v4 as v4


class LiveV4Tests(unittest.TestCase):
    def setUp(self):
        self.prefix=(
            b"class ViomiRoomMap extends HTMLElement {}\n"
            b"// VIOMI_NATIVE_PREVIEW_ACTIONS_V2\n"
            b"// VIOMI_SAVED_FLOOR_GALLERY_V1\n")
        self.v2=self.prefix+v2.upgraded_suffix().encode("utf-8")
        self.digest=hashlib.sha256(self.v2).hexdigest()

    def test_exact_v2_upgrade_idempotent(self):
        with mock.patch.object(v1,"BASELINE",hashlib.sha256(self.prefix).hexdigest()), \
             mock.patch.object(v4,"INSTALLED_V2_SHA",self.digest):
            final=v4.patch(self.v2)
            self.assertTrue(final.startswith(self.prefix))
            self.assertEqual(final.count(v4.V4_MARKER.encode()),1)
            self.assertNotIn(v2.V2_MARKER.encode(),final)
            self.assertNotIn(v3.V3_MARKER.encode(),final)
            self.assertEqual(v4.patch(final),final)

    def test_unknown_existing_card_is_refused(self):
        with self.assertRaisesRegex(ValueError,"checksum differs"):
            v4.patch(self.v2+b"\n//not-reviewed\n")
        with mock.patch.object(v4,"INSTALLED_V2_SHA",self.digest):
            with self.assertRaisesRegex(ValueError,"checksum differs"):
                v4.patch(self.v2+b"\n//not-reviewed\n")

    def test_v3_cannot_be_silently_overwritten(self):
        with mock.patch.object(v1,"BASELINE",hashlib.sha256(self.prefix).hexdigest()), \
             mock.patch.object(v4,"INSTALLED_V2_SHA",
                               hashlib.sha256(self.prefix+v3.upgraded_suffix().encode()).hexdigest()):
            with self.assertRaisesRegex(ValueError,"must be exact installed V2"):
                v4.patch(self.prefix+v3.upgraded_suffix().encode())

    def test_guardrails_and_trace_contract(self):
        s=v4.upgraded_suffix()
        self.assertIn("rasterFresh(map)",s)
        self.assertIn("pollAge+lag",s)
        self.assertIn("rasterLag(map)",s)
        self.assertIn("rasterAge<=120000",s)
        self.assertIn("age<=45000",s)
        self.assertIn('["cleaning","returning"].includes(card.vac?.state)',s)
        self.assertIn('const live=activePose(card,map)',s)
        self.assertIn('ui.path.setAttribute("d",currentRaster?path.trim():"")',s)
        self.assertIn('const pictureAvailable=map?.entity_id===IMAGE',s)
        self.assertIn("previous=null;",s)
        self.assertIn('geometry=calibrationKey(map)',s)
        self.assertIn("Nowy cykl sprzątania",s)
        self.assertIn("Number.isFinite(ui.runStartAt)?ui.runStartAt:0",s)
        self.assertIn("Date.parse(card.vac?.last_changed",s)
        self.assertIn("Ślad od otwarcia panelu (brak początku cyklu)",s)
        self.assertIn("dockedPose(card)",s)
        self.assertIn("Zmieniono geometrię mapy — ślad przerwany",s)
        self.assertIn("Math.abs(delta)<=2500",s)
        self.assertIn("plausibleStep(previous,pt)",s)
        self.assertIn("last_successful_update_timestamp",s)
        self.assertIn("Ikona robota w źródłowym obrazie mapy może pokazywać jego DAWNĄ pozycję.",s)
        for banned in ("vacuum.start","callService(","map_restore","shell_command",
                       "homeassistant.update_entity","input_text.set_value"):
            self.assertNotIn(banned,s)


if __name__=="__main__":
    unittest.main()
