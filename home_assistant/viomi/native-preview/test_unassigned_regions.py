"""Offline synthetic regression tests: unassigned region diagnostics never control Viomi."""
import unittest
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import unassigned_regions as r

class TestUnassigned(unittest.TestCase):
    def test_components_and_doorways(self):
        w,h=12,8
        cells=bytearray([0]*(w*h)); labels=bytearray(w*h); blocked=bytearray(w*h)
        # Two separate free areas; a single 'doorway' cell can merge them.
        for y in range(1,7):
            for x in list(range(1,5))+list(range(7,11)):
                cells[y*w+x]=40
        for y in range(1,7):blocked[y*w+6]=1
        result,marked=r.regions(cells,labels,blocked,w,h,.05,min_area_m2=.05)
        self.assertEqual(result['large_component_count'],2)
        self.assertEqual(result['displayed_component_count'],2)
        self.assertEqual(sorted([item['cells'] for item in result['candidates']]),[24,24])
        self.assertFalse(result['navigation_actions_allowed'])
        # A newly open connection can merge components; never creates a room.
        for x in (5,6):cells[3*w+x]=50; blocked[3*w+6]=0
        result2,marked2=r.regions(cells,labels,blocked,w,h,.05,min_area_m2=.05)
        self.assertEqual(result2['large_component_count'],1)
        self.assertTrue(result2['candidates'][0]['connected_free_space_not_verified_room'])

    def test_existing_rooms_and_unknown_not_falsely_assigned(self):
        w=h=8; cells=bytearray([60]*(w*h)); labels=bytearray(w*h);blocked=bytearray(w*h)
        for y in range(1,7):
            for x in range(1,4):labels[y*w+x]=1
        result,mark=r.regions(cells,labels,blocked,w,h,.05,min_area_m2=.05)
        self.assertGreater(result['all_eligible_unassigned_cells'],0)
        self.assertTrue(all(not mark[i] for i in range(w*h) if labels[i]))
        cells[0]=0;cells[1]=255 # unknown and occupied, not free
        result,mark=r.regions(cells,labels,blocked,w,h,.05,min_area_m2=.05)
        self.assertEqual(mark[0],0);self.assertEqual(mark[1],0)
        blocked[2]=1
        result,mark=r.regions(cells,labels,blocked,w,h,.05,min_area_m2=.05)
        self.assertEqual(mark[2],0)

    def test_png_is_deterministic_separate_from_room_candidates(self):
        w=h=8
        cells=bytes([40]*(w*h));room=bytes([1]*32+[0]*32)
        missing=bytes([0]*32+[1]*32)
        png=r.render_png(cells,room,missing,w,h)
        self.assertEqual(png,r.render_png(cells,room,missing,w,h))
        self.assertIn(b'NOT verified room',png)
        self.assertTrue(png.startswith(b'\x89PNG\r\n\x1a\n'))
        with self.assertRaisesRegex(ValueError,'overlaps'):
            r.render_png(cells,room,bytes([1]*(w*h)),w,h)
        with self.assertRaisesRegex(ValueError,'region index'):
            r.render_png(cells,bytes(w*h),bytes([255]+[0]*63),w,h)

    def test_strict_pixel_bound_and_floor_name(self):
        with self.assertRaisesRegex(ValueError,'size'):
            r.regions(b'\0',b'',b'\0',1,1,.05)
        with self.assertRaisesRegex(ValueError,'threshold'):
            r.regions(bytes([40]*4),bytes(4),bytes(4),2,2,.05,min_area_m2=-1)
        with self.assertRaisesRegex(ValueError,'boolean'):
            r.regions(bytes([40]*4),bytes(4),bytes([2,0,0,0]),2,2,.05)

if __name__=='__main__':unittest.main()
