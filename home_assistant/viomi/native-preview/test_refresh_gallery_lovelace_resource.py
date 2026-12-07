"""Synthetic tests for HA Lovelace resource version refresh (no live HA)."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import refresh_gallery_lovelace_resource as fix

class FakeWS:
    def __init__(self,url):
        self.item={"id":"abc123","url":url,"type":"module"}
        self.commands=[]
        self.fail_once=False
    def call(self,op,**kw):
        self.commands.append((op,kw))
        if op=="lovelace/resources":
            return [self.item.copy()]
        if op=="lovelace/resources/update":
            self.item["url"]=kw["url"]
            if self.fail_once:
                self.fail_once=False
                raise RuntimeError("Simulated failure after HA update")
            return {}
        raise AssertionError(op)


class Tests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        card=root/"www"/"viomi-room-map.js"
        card.parent.mkdir(parents=True)
        data=(b"class ViomiRoomMap {}\n"
              b"// VIOMI_NATIVE_PREVIEW_ACTIONS_V2\n"
              b"// VIOMI_SAVED_FLOOR_GALLERY_V1\n")
        card.write_bytes(data)
        media=root/"media"
        media.mkdir()
        entries={}
        for floor,num in (("parter",5),("pietro",6)):
            img=b"\x89PNG\r\n\x1a\nSTUB:"+floor.encode()
            (media/("saved-"+floor+"-named.png")).write_bytes(img)
            entries[floor]={"label_count":num,"image_sha256":hashlib.sha256(img).hexdigest()}
        index=media/"saved-map-gallery-v1.json"
        index.write_text(json.dumps({"format":fix.FORMAT,"snapshot_only":True,
                                     "navigation_actions_allowed":False,
                                     "robot_current_floor_verified":False,
                                     "floors":entries}))
        self.ws=FakeWS(fix.EXPECTED_OLD)
        patches=[
            mock.patch.object(fix,"CARD",card),
            mock.patch.object(fix,"MEDIA",media),
            mock.patch.object(fix,"INDEX",index),
            mock.patch.object(fix,"ROOT",root),
            mock.patch.object(fix,"INSTALLED_SHA256",hashlib.sha256(data).hexdigest()),
        ]
        for p in patches:
            p.start();self.addCleanup(p.stop)

    def test_exact_single_resource_updated_and_read_back(self):
        report=fix.update(self.ws)
        self.assertEqual(report["result"],"updated")
        self.assertEqual(self.ws.item["url"],fix.WANTED)
        self.assertFalse(report["map_files_modified"])
        self.assertEqual(report["robot_commands"],0)
        files=list(fix.ROOT.glob("saved-gallery-resource-before-*.json"))
        self.assertEqual(len(files),1)
        backup=json.loads(files[0].read_text())
        self.assertEqual(backup["previous_url"],fix.EXPECTED_OLD)
        self.assertEqual(backup["new_url"],fix.WANTED)
        again=fix.update(self.ws)
        self.assertEqual(again["result"],"already_current")
        self.assertEqual(len(list(fix.ROOT.glob("saved-gallery-resource-before-*.json"))),1)

    def test_refuse_unexpected_resource(self):
        self.ws.item["url"]="/local/viomi/viomi-room-map.js?v=some-new-code"
        with self.assertRaisesRegex(ValueError,"Unexpected resource URL"):
            fix.update(self.ws)
        self.assertFalse(any(op=="lovelace/resources/update" for op,_ in self.ws.commands))

    def test_refuse_wrong_card_or_bad_gallery_before_write(self):
        img=fix.MEDIA/"saved-pietro-named.png"
        img.write_bytes(b"damage")
        with self.assertRaisesRegex(ValueError,"image changed"):
            fix.update(self.ws)
        self.assertFalse(any(op=="lovelace/resources/update" for op,_ in self.ws.commands))

    def test_postcommit_failure_recovers_old_url(self):
        self.ws.fail_once=True
        with self.assertRaisesRegex(RuntimeError,"Simulated failure"):
            fix.update(self.ws)
        self.assertEqual(self.ws.item["url"],fix.EXPECTED_OLD)
        writes=[op for op,_ in self.ws.commands if op=="lovelace/resources/update"]
        self.assertEqual(len(writes),2)

    def test_exactly_one_viomi_resource(self):
        original=self.ws.call
        def doubled(op,**kw):
            if op=="lovelace/resources":
                return [self.ws.item.copy(),self.ws.item.copy()]
            return original(op,**kw)
        self.ws.call=doubled
        with self.assertRaisesRegex(ValueError,"one and only one"):
            fix.update(self.ws)


if __name__=="__main__":
    unittest.main()
