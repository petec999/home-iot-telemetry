"""Synthetic tests: private Viomi room labels cannot be used for navigation."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import native_room_diagnostics as native
import label_room_review as review
import private_named_preview as named
import private_named_hook as hook
import patch_private_backend as patch


class TestPrivateNamedOverlay(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.img=self.root/'images'
        self.img.mkdir()
        self.a=self.root/'names.json'
        self.index=self.root/'index.json'
        self.reg=b'{"format":"viomi-native-area-names-v1"}'
        self.a.write_bytes(self.reg)
        self.hash=hashlib.sha256(self.reg).hexdigest()
        self.grid='f'*64
        self.id=231
        self.png=review.encode_rgb([bytearray(b'\xf5\xf5\xf5'*30) for _ in range(20)])
        self.filename=f"parter-{self.id}-{self.grid[:16]}-{self.hash[:12]}-named.png"
        (self.img/self.filename).write_bytes(self.png)
        self.obj={'format':hook.FORMAT,'registry_sha256':self.hash,
                  'floors':{'parter':{'map_id':self.id,'grid_sha256':self.grid,
                                     'file':self.filename,'image_sha256':hashlib.sha256(self.png).hexdigest(),'label_count':5},
                            'pietro':{'map_id':232,'grid_sha256':'e'*64,
                                      'file':f"pietro-232-{'e'*16}-{self.hash[:12]}-named.png",
                                      'image_sha256':'0'*64,'label_count':6}}}
        self.index.write_text(json.dumps(self.obj))

    def test_strict_identity_digest_and_private_files(self):
        old=(hook.INDEX,hook.NAMES,hook.MEDIA)
        hook.INDEX=self.index;hook.NAMES=self.a;hook.MEDIA=self.img
        try:
            self.assertEqual(hook.matching_png('parter',self.id,self.grid),self.png)
            self.assertIsNone(hook.matching_png('parter',self.id+1,self.grid))
            self.assertIsNone(hook.matching_png('parter',self.id,'0'*64))
            self.a.write_text('changed')
            self.assertIsNone(hook.matching_png('parter',self.id,self.grid))
            self.a.write_bytes(self.reg)
            (self.img/self.filename).write_bytes(self.png+b'a')
            with self.assertRaisesRegex(ValueError,'modified|PNG'):
                hook.matching_png('parter',self.id,self.grid)
            (self.img/self.filename).unlink()
            (self.img/self.filename).symlink_to(self.a)
            with self.assertRaisesRegex(ValueError,'unsafe'):
                hook.matching_png('parter',self.id,self.grid)
        finally:
            hook.INDEX,hook.NAMES,hook.MEDIA=old

    def test_legend_and_long_polish_name(self):
        w,h=100,120
        cells=bytearray(w*h);rooms=bytearray(w*h)
        for y in range(10,100):
            for x in range(10,85):
                cells[y*w+x]=60
                rooms[y*w+x]=1
        color=native.render_png(bytes(cells),bytes(rooms),w,h,1)
        placements={'K10':{'pixel':(40,40),'cells':6750,'human_review_required':True}}
        outcome=named.image_with_names(color,bytes(cells),bytes(rooms),{'width':w,'height':h},
                                       placements,{'K10':'Pomieszczenie próbne'},'pietro')
        iw,ih,rows=review.png_scanlines(outcome)
        self.assertGreater(ih,90)
        self.assertEqual(len(rows),ih)
        self.assertIn(b'IEND',outcome)
        self.assertNotEqual(outcome,color)
        with self.assertRaisesRegex(ValueError,'differs'):
            named.image_with_names(color,bytes(cells),bytes(rooms),{'width':w,'height':h},
                                   placements,{'U1':'Nieistniejący'},'pietro')

    def test_reviewed_backend_patch_is_idempotent(self):
        source=Path(__file__).with_name('backend.py').read_bytes()
        patched=patch.apply(source)
        self.assertIn(patch.MARKER.encode(),patched)
        self.assertEqual(patch.apply(patched),patched)
        with self.assertRaisesRegex(ValueError,'baseline'):
            patch.apply(source+b'\n# changed')
        with self.assertRaisesRegex(ValueError,'Incomplete'):
            patch.apply(patched+b'\n# '+patch.MARKER.encode())

if __name__=='__main__':unittest.main()
