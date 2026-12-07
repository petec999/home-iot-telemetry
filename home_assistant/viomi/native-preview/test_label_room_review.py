"""Synthetic tests for human-review labels over native candidate map images."""
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).parent))
import native_room_diagnostics as native
import unassigned_regions as missing
import label_room_review as review

class TestLabelReview(unittest.TestCase):
    def fixture(self):
        w,h=120,100
        cells=bytearray([0]*(w*h))
        rooms=bytearray(w*h)
        missing_mask=bytearray(w*h)
        for y in range(10,55):
            for x in range(8,52):
                i=y*w+x;cells[i]=55;rooms[i]=1
        for y in range(25,75):
            for x in range(70,112):
                i=y*w+x;cells[i]=65;missing_mask[i]=1
        grid={'width':w,'height':h}
        return bytes(cells),bytes(rooms),bytes(missing_mask),grid

    def test_badges_preserve_id_and_decompressed_image(self):
        cells,rooms,missing_mask,grid=self.fixture()
        raw=missing.render_png(cells,rooms,missing_mask,grid['width'],grid['height'])
        rendered,position=review.labeled_image(cells,rooms,missing_mask,grid,[7],raw)
        self.assertEqual(set(position),{'K7','U1'})
        self.assertTrue(all(p['human_review_required'] for p in position.values()))
        self.assertEqual(rendered,review.labeled_image(cells,rooms,missing_mask,grid,[7],raw)[0])
        self.assertNotEqual(rendered,raw)
        w,h,rows=review.png_scanlines(rendered)
        self.assertGreater(w,80);self.assertGreater(h,60)
        self.assertEqual(len(rows),h)
        self.assertIn(b'K=',rendered)
        with self.assertRaisesRegex(ValueError,'overlapping|Overlapping'):
            review.labeled_image(cells,rooms,bytes([1]*len(rooms)),grid,[7],raw)

    def test_saved_grid_orientation_and_area_filter(self):
        w=h=20;room=bytearray(w*h);unassigned=bytearray(w*h)
        room[0]=1;room[1]=1;room[2]=1
        unassigned[-1]=1
        self.assertEqual(review.placements(room,unassigned,w,h,[3]),{})
        for y in range(15,20):
            for x in range(0,10):room[y*w+x]=1
        result=review.placements(room,unassigned,w,h,[3])
        self.assertIn('K3',result)
        self.assertGreater(result['K3']['pixel'][1],10)
        self.assertNotIn('U1',result)

    def test_refuse_duplicate_catalog_ids_and_invalid_png(self):
        cells,rooms,unassigned,grid=self.fixture()
        with self.assertRaisesRegex(ValueError,'Invalid native room IDs'):
            review.placements(rooms,unassigned,grid['width'],grid['height'],[7,7])
        raw=missing.render_png(cells,rooms,unassigned,grid['width'],grid['height'])
        bad=bytearray(raw);bad[30]^=1
        with self.assertRaisesRegex(ValueError,'CRC'):
            review.png_scanlines(bytes(bad))
        with self.assertRaisesRegex(ValueError,'Not a PNG'):
            review.png_scanlines(b'not a png')
        with self.assertRaisesRegex(ValueError,'Invalid badge label'):
            review.badge([bytearray(300)],0,0,'<')

if __name__=='__main__':unittest.main()
