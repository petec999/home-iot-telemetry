"""Guarded saved-map gallery installation, synthetic HA filesystem only."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import install_saved_gallery as install
import patch_saved_gallery_card as card
import saved_gallery_index as gallery


class TestGalleryInstall(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)/"viomi-map-manager"
        self.root.mkdir()
        (self.root/"floor-control").mkdir()
        self.js=Path(temp.name)/"www"/"viomi"/"viomi-room-map.js"
        self.js.parent.mkdir(parents=True)
        self.media=Path(temp.name)/"media"
        self.media.mkdir()
        self.baseline=(b"class ViomiRoomMap extends HTMLElement { }\n"
                       b"// VIOMI_NATIVE_FLOOR_PREVIEW_V2\n"
                       b"// VIOMI_NATIVE_PREVIEW_ACTIONS_V2\n")
        self.js.write_bytes(self.baseline)
        self.patch_globals=[
            mock.patch.object(install,"ROOT",self.root),
            mock.patch.object(install,"LOCK",self.root/"saved-gallery-install.lock"),
            mock.patch.object(install,"JS",self.js),
            mock.patch.object(gallery,"IMAGE_DIR",self.media),
            mock.patch.object(card,"BASELINE",hashlib.sha256(self.baseline).hexdigest()),
            mock.patch.object(install.shutil,"which",return_value=None),
        ]
        for p in self.patch_globals:
            p.start()
            self.addCleanup(p.stop)

    def publish(self):
        for floor in ("parter","pietro"):
            (self.media/("saved-"+floor+"-named.png")).write_bytes(b'\x89PNG\r\n\x1a\nTEST')
        return {"floor_count":2,"labels":11}

    def test_patch_once_and_remain_idempotent(self):
        with mock.patch.object(gallery,"publish",side_effect=self.publish):
            install.run()
            result=self.js.read_bytes()
            self.assertIn(card.MARKER.encode(),result)
            self.assertEqual(result,card.patch(result))
            install.run()
            self.assertEqual(result,self.js.read_bytes())
        backups=list(self.root.glob("saved-gallery-backup-*"))
        self.assertEqual(len(backups),2)
        self.assertIn(self.baseline,
                      {(entry/"viomi-room-map.js").read_bytes() for entry in backups})

    def test_fail_closed_before_frontend_write(self):
        original=self.js.read_bytes()
        with mock.patch.object(gallery,"publish",return_value={"floor_count":1,"labels":7}):
            with self.assertRaisesRegex(RuntimeError,'candidate count'):
                install.run()
        self.assertEqual(self.js.read_bytes(),original)

    def test_concurrent_modification_refused(self):
        def changed_publish():
            self.publish()
            self.js.write_bytes(b"Concurrent JS update")
            return {"floor_count":2,"labels":11}
        with mock.patch.object(gallery,"publish",side_effect=changed_publish):
            with self.assertRaisesRegex(RuntimeError,'concurrently'):
                install.run()
        self.assertEqual(self.js.read_bytes(),b"Concurrent JS update")


if __name__=="__main__":
    unittest.main()
