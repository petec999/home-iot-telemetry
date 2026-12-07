"""Synthetic exact-upgrade tests for Viomi V1->V2 live trace / charger overlay."""
import hashlib
import unittest
from unittest import mock

import patch_live_tracking_card as prior
import patch_live_tracking_v2 as v2


class LiveV2Tests(unittest.TestCase):
    def setUp(self):
        self.prefix=(b"class ViomiRoomMap extends HTMLElement {}\n"
                     b"// VIOMI_NATIVE_PREVIEW_ACTIONS_V2\n"
                     b"// VIOMI_SAVED_FLOOR_GALLERY_V1\n")
        self.v1=self.prefix+prior.SUFFIX.encode()
        self.digest=hashlib.sha256(self.v1).hexdigest()

    def test_exact_v1_suffix_upgrade_idempotent(self):
        with mock.patch.object(prior,"BASELINE",hashlib.sha256(self.prefix).hexdigest()), \
             mock.patch.object(v2,"INSTALLED_V1_SHA",self.digest):
            final=v2.patch(self.v1)
            self.assertTrue(final.startswith(self.prefix))
            self.assertEqual(final.count(v2.V2_MARKER.encode()),1)
            self.assertNotIn(v2.V1_MARKER.encode(),final)
            self.assertEqual(v2.patch(final),final)

    def test_unknown_or_modified_existing_card_is_refused(self):
        with self.assertRaisesRegex(ValueError,"does not match"):
            v2.patch(self.v1+b"foreign change")
        with mock.patch.object(v2,"INSTALLED_V1_SHA",hashlib.sha256(self.v1+b"x").hexdigest()):
            with self.assertRaisesRegex(ValueError,"does not match"):
                v2.patch(self.v1)

    def test_data_and_visual_safety_contracts(self):
        s=v2.upgraded_suffix()
        self.assertIn("Math.abs(delta)<=2500",s)
        self.assertIn("plausibleStep(previous,pt)",s)
        self.assertIn("ui.path.style.display=ui.showTrace",s)
        self.assertIn('showTrace:false',s)
        self.assertIn("Ładowarka · parter",s)
        self.assertIn('Zaznacz ładowarkę (kliknij mapę)',s)
        self.assertIn("Stacja z pozycji robota po dokowaniu",s)
        self.assertIn('window.localStorage.setItem',s)
        self.assertIn('floor:"parter"',s)
        self.assertNotIn("vacuum.start",s)
        self.assertNotIn("callService(",s)
        self.assertNotIn("call_action(",s)
        self.assertNotIn("map_restore",s)
        self.assertNotIn('navigator.geolocation',s)
        self.assertIn("Nie potwierdza aktualnie używanej mapy",s)


if __name__=="__main__":
    unittest.main()
