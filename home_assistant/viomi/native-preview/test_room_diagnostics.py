"""Synthetic regression tests for the household Viomi native-room diagnostic adapter."""
import hashlib
import importlib.util
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

source=Path(__file__).with_name('native_room_diagnostics.py')
spec=importlib.util.spec_from_file_location('vroom', source)
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)

class TestRooms(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)
        self.cells=bytes([0,24,0,0,60,90,0,100,0,0,0,0])
        self.digest=hashlib.sha256(self.cells).hexdigest()
        self.labels=bytes([0,1,0,0,2,0,0,1,0,0,0,0])
        self.identity={'id':7,'grid':self.digest}
        self.grid={'width':4,'height':3,'cells_sha256':self.digest}
        self.report={'map_id':7,'candidate_interiors_only':True,'room_masks_verified':False,
                     'snapshot_only':True,'active_map_verified':False,'rooms':[{'room_id':8},{'room_id':11}]}
        self.fake=types.ModuleType('native_room_masks')
        self.fake.inspect=lambda files:(self.report,self.labels,None,self.grid,self.cells)

    def analyse(self):
        with patch.dict(sys.modules,{'native_room_masks':self.fake}):
            return r.analyze({'log/carto_slam.data':b'synthetic'},self.identity,self.path)

    def test_strict_identity_and_disclaimer(self):
        data=self.analyse()
        self.assertEqual(len(data[1]),12)
        self.assertEqual(data[0]['map_id'],7)
        for field,value in [('id',8),('grid','f'*64)]:
            with self.subTest(field=field):
                identity=self.identity
                self.identity={**identity,field:value}
                with self.assertRaisesRegex(ValueError,'identity'):
                    self.analyse()
                self.identity=identity
        for key,value in [('room_masks_verified',True),('active_map_verified',True),('snapshot_only',False)]:
            with self.subTest(key=key):
                old=self.report[key];self.report[key]=value
                with self.assertRaisesRegex(ValueError,'qualification'):
                    self.analyse()
                self.report[key]=old

    def test_png_rgb_dimensions_and_immutability(self):
        png=r.render_png(self.cells,self.labels,4,3,2)
        self.assertEqual(png,r.render_png(self.cells,self.labels,4,3,2))
        self.assertTrue(png.startswith(b'\x89PNG\r\n\x1a\n'))
        self.assertIn(b'not navigation calibrated',png)
        self.assertNotEqual(png,r.render_png(self.cells,bytes(12),4,3,2))
        with self.assertRaises(ValueError):
            r.render_png(self.cells,bytes([9])+self.labels[1:],4,3,2)

    def test_media_no_overwrite_no_symlink_follow(self):
        media=self.path/'media'
        media.mkdir()
        file=media/'map.png'
        r.write_private_media(file,b'png bytes')
        self.assertEqual(file.read_bytes(),b'png bytes')
        r.write_private_media(file,b'png bytes')
        with self.assertRaisesRegex(ValueError,'conflicting'):
            r.write_private_media(file,b'other')
        self.assertEqual(file.read_bytes(),b'png bytes')
        file.unlink()
        other=self.path/'outside';other.write_bytes(b'protected')
        file.symlink_to(other)
        with self.assertRaises(ValueError):
            r.write_private_media(file,b'new')
        self.assertEqual(other.read_bytes(),b'protected')

    def test_reject_unsafe_floor(self):
        with self.assertRaisesRegex(ValueError,'Invalid floor'):
            r.read_household_floor('../bad')

if __name__=='__main__':unittest.main()
