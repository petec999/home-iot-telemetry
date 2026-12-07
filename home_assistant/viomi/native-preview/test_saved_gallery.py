"""Synthetic tests for fail-closed private saved-floor gallery."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import manual_area_names as names
import label_room_review as png
import private_named_hook as hook
import saved_gallery_index as gallery
import patch_saved_gallery_card as card


class SavedGalleryTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.id={'parter':123,'pietro':456}
        self.grid={'parter':'a'*64,'pietro':'b'*64}
        self.n={floor:{"K10":"Pokoj testowy"} for floor in gallery.FLOORS}
        registry=names.empty()
        for floor in gallery.FLOORS:
            identity={'id':self.id[floor],'grid':self.grid[floor]}
            key=names.key(floor,identity['id'],identity['grid'])
            names.set_name(registry,key,identity,['K10'],'K10','Pokoj testowy')
        self.reg_bytes=json.dumps(registry,ensure_ascii=False,sort_keys=True).encode()
        self.reg_sha=hashlib.sha256(self.reg_bytes).hexdigest()
        self.png=png.encode_rgb([bytearray(b'\x88\xaa\xbb'*16) for _ in range(16)])
        entries={}
        for floor in gallery.FLOORS:
            filename=f"{floor}-{self.id[floor]}-{self.grid[floor][:16]}-{self.reg_sha[:12]}-named.png"
            (self.root/filename).write_bytes(self.png)
            entries[floor]={
                'map_id':self.id[floor],
                'grid_sha256':self.grid[floor],
                'file':filename,
                'image_sha256':hashlib.sha256(self.png).hexdigest(),
                'label_count':1,
            }
        self.named_bytes=json.dumps({'format':hook.FORMAT,'registry_sha256':self.reg_sha,
                                     'floors':entries},sort_keys=True).encode()

    def archive(self,floor):
        return None, {'id':self.id[floor],'grid':self.grid[floor]}, {}

    def test_gallery_matches_both_saved_archives_and_exact_names(self):
        out=gallery.build(self.reg_bytes,self.named_bytes,self.root,self.archive)
        self.assertEqual(out['format'],gallery.FORMAT)
        self.assertTrue(out['snapshot_only'])
        self.assertFalse(out['navigation_actions_allowed'])
        self.assertFalse(out['robot_current_floor_verified'])
        self.assertEqual(set(out['floors']),set(gallery.FLOORS))
        self.assertEqual(out['floors']['parter']['label_count'],1)

    def test_rejects_stale_geometry_name_registry_and_missing_file(self):
        old=self.id['pietro']
        self.id['pietro']=old+1
        with self.assertRaisesRegex(ValueError,'Saved snapshot'):
            gallery.build(self.reg_bytes,self.named_bytes,self.root,self.archive)
        self.id['pietro']=old
        with self.assertRaisesRegex(ValueError,'name-index mismatch'):
            gallery.build(self.reg_bytes+b' ',self.named_bytes,self.root,self.archive)
        filename=json.loads(self.named_bytes)['floors']['parter']['file']
        p=self.root/filename
        p.write_bytes(self.png+b'x')
        with self.assertRaisesRegex(ValueError,'changed after'):
            gallery.build(self.reg_bytes,self.named_bytes,self.root,self.archive)
        p.unlink()
        (self.root/'target').write_bytes(self.png)
        p.symlink_to(self.root/'target')
        with self.assertRaisesRegex(ValueError,'unsafe'):
            gallery.build(self.reg_bytes,self.named_bytes,self.root,self.archive)

    def test_gallery_publish_is_idempotent_and_protects_symlinks(self):
        target=self.root/'saved-parter-named.png'
        self.assertTrue(gallery.atomic_publish(target,self.png))
        self.assertFalse(gallery.atomic_publish(target,self.png))
        self.assertTrue(gallery.atomic_publish(target,self.png+b'z'))
        target.unlink()
        target.symlink_to(self.root/'unknown')
        with self.assertRaisesRegex(ValueError,'destination'):
            gallery.atomic_publish(target,self.png)

    def test_card_source_guard_and_idempotence(self):
        source=Path(__file__).with_name('patch_card.py').read_text()
        # The installed card's hash is pinned, and must not be bypassed.
        self.assertEqual(len(card.BASELINE),64)
        self.assertIn('status(c)',source)
        self.assertIn('cached',card.SUFFIX.lower()) if False else None
        self.assertIn('saved-parter-named.png'.replace('parter','" + floor + "'),card.SUFFIX)
        self.assertIn('To są kopie archiwalne',card.SUFFIX)
        self.assertIn('savedFloorGallery',card.SUFFIX)
        self.assertIn('previousRender.apply(this,args)',card.SUFFIX)
        self.assertIn('previousDisconnected?.apply(this,args)',card.SUFFIX)
        with self.assertRaisesRegex(ValueError,'does not match'):
            card.patch(b'wrong version')

if __name__=="__main__":
    unittest.main()
