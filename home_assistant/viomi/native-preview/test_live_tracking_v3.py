"""Synthetic exact-upgrade checks for raster timestamp and docked-state UI V3."""
import hashlib
from unittest import TestCase, main
from unittest.mock import patch as mock
import patch_live_tracking_card as v1
import patch_live_tracking_v2 as v2
import patch_live_tracking_v3 as v3


class LiveV3Tests(TestCase):
    def setUp(self):
        self.prefix=(b"class ViomiRoomMap extends HTMLElement {}\n"
                     b"// VIOMI_NATIVE_PREVIEW_ACTIONS_V2\n"
                     b"// VIOMI_SAVED_FLOOR_GALLERY_V1\n")
        self.v2=self.prefix+v2.upgraded_suffix().encode()

    def test_exact_v2_upgrade_idempotent(self):
        with mock.object(v1,"BASELINE",hashlib.sha256(self.prefix).hexdigest()), \
             mock.object(v3,"INSTALLED_V2_SHA",hashlib.sha256(self.v2).hexdigest()):
            new=v3.patch(self.v2)
            self.assertTrue(new.startswith(self.prefix))
            self.assertIn(v3.V3_MARKER.encode(),new)
            self.assertNotIn(v3.V2_MARKER.encode(),new)
            self.assertEqual(v3.patch(new),new)

    def test_unknown_checksum_fails_closed(self):
        with self.assertRaisesRegex(ValueError,"SHA differs"):
            v3.patch(self.v2+b"unreviewed")

    def test_guardrails_and_explanation_are_present(self):
        js=v3.upgraded_suffix()
        self.assertIn("rasterLag(map)",js)
        self.assertIn("last_successful_update_timestamp",js)
        self.assertIn('ui.sourceWarning.hidden=!isDocked&&!rasterOld',js)
        self.assertIn("Ikona robota w źródłowym obrazie mapy może pokazywać jego DAWNĄ pozycję.",js)
        self.assertIn("Fioletowy punkt to ręcznie wskazana ładowarka",js)
        self.assertIn('"Ładowarka · robot w bazie (HA)"',js)
        self.assertIn("Obraz mapy pokazuje stan z",js)
        self.assertNotIn("vacuum.start",js)
        self.assertNotIn("callService(",js)
        self.assertNotIn("map_restore",js)
        self.assertIn('Nie potwierdza aktualnie używanej mapy',js)


if __name__=="__main__":
    main()
