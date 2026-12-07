"""Synthetic, offline Viomi map lifecycle diagnostics; no robot interaction."""
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
import zipfile

import diagnose_unfinished as d


def mkgrid(pixels, n=8):
    if isinstance(pixels,int): pixels=bytes([pixels]*(n*n))
    return d.MAGIC+struct.pack('<BII5f',8,n,n,0.,0.,1.,1.,0.05)+pixels


def ev(files):
    return {'files':{d.SHORT+k:v for k,v in files.items()},'capture_matches':2}


class StateTests(unittest.TestCase):
    def setUp(self):
        self.saved=ev({'carto_slam.data':mkgrid(42),'resume_data.info':b'finished',
                       'scheme_data.info123':b'map-scheme',
                       'customer_map_list_path.plan':b'catalog'})
        self.saved['files']['mnt/UDISK/config/memory_map_specail.ini']=b''
        p=bytes([43]*9+[42]*55)
        self.current=ev({'unfinished_carto_slam.data':mkgrid(p),'unfinished_data.info':b'unfinished',
                         'scheme_data.info123':b'changed-scheme',
                         'customer_map_list_path.plan':b'catalog'})
        self.current['files']['mnt/UDISK/config/memory_map_specail.ini']=b''

    def test_incomplete_only_is_never_navigation_proof(self):
        r=d.evaluate(self.current,self.saved)
        self.assertEqual(r['current_files_state'],'unfinished_only')
        self.assertEqual(r['different_grid_cells_from_saved'],9)
        self.assertEqual(r['fraction_grid_cells_different'],0.140625)
        self.assertTrue(r['grid_metric_frame_equal_to_saved'])
        self.assertTrue(r['map_catalog_equal_to_saved'])
        self.assertFalse(r['scheme_contents_equal_to_saved'])
        self.assertFalse(r['can_confirm_current_map'])
        self.assertFalse(r['can_start_cleaning'])
        self.assertEqual(r['robot_commands_sent'],0)

    def test_identical_unfinished_grid_is_not_finished(self):
        new=self.current['files'].copy()
        new[d.SHORT+'unfinished_carto_slam.data']=self.saved['files'][d.SHORT+'carto_slam.data']
        r=d.evaluate({'files':new,'capture_matches':2},self.saved)
        self.assertEqual(r['different_grid_cells_from_saved'],0)
        self.assertFalse(r['can_confirm_current_map'])

    def test_distinguishes_mixed_and_complete(self):
        finished=d.evaluate(self.saved,self.saved)
        self.assertEqual(finished['current_files_state'],'finished_files_present')
        self.assertFalse(finished['can_confirm_current_map'])
        mixed=self.saved['files'].copy()
        mixed[d.SHORT+'unfinished_carto_slam.data']=mkgrid(41)
        state=d.evaluate({'files':mixed,'capture_matches':2},self.saved)
        self.assertEqual(state['current_files_state'],'finished_and_unfinished_files')
        self.assertFalse(state['can_confirm_current_map'])

    def test_rejects_bad_reference_and_geometry(self):
        with self.assertRaisesRegex(ValueError,'Reference floor'):
            d.evaluate(self.current,self.current)
        changed=self.current['files'].copy()
        changed[d.SHORT+'unfinished_carto_slam.data']=mkgrid(41,9)
        r=d.evaluate({'files':changed,'capture_matches':2},self.saved)
        self.assertIsNone(r['different_grid_cells_from_saved'])
        self.assertFalse(r['grid_metric_frame_equal_to_saved'])

    def test_archive_sha_and_manifest(self):
        with tempfile.TemporaryDirectory() as t:
            archive=Path(t)/'candidate-20261207T120614875347Z-native.zip'
            raw=self.current['files']
            m={'format':'viomi-native-readonly-evidence-v1','matching_read_passes':2,
               'files':{k:{'bytes':len(v),'sha256':hashlib.sha256(v).hexdigest()} for k,v in raw.items()}}
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('manifest.json',json.dumps(m))
                for name,payload in raw.items():z.writestr('raw/'+name,payload)
            observed=d.read_evidence(archive)
            self.assertEqual(observed['files'],raw)
            bad=m.copy();bad['matching_read_passes']=1
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('manifest.json',json.dumps(bad))
                for name,payload in raw.items():z.writestr('raw/'+name,payload)
            with self.assertRaisesRegex(ValueError,'independently matched'):
                d.read_evidence(archive)
            # The packaged reference collector uses a metadata/manifest
            # member while standalone synthetic archives use root manifest.
            for manifest_path in ('meta/manifest.json', 'metadata/manifest.json',
                                  'viomi-private/v016/manifest.json', 'evidence.v0_16/manifest.json',
                                  'capture/native-evidence-manifest.json'):
                with zipfile.ZipFile(archive,'w') as z:
                    z.writestr(manifest_path,json.dumps(m))
                    for name,payload in raw.items():z.writestr('raw/'+name,payload)
                self.assertEqual(d.read_evidence(archive)['files'],raw)
            # An ambiguous layout is never silently resolved.
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('manifest.json',json.dumps(m))
                z.writestr('meta/manifest.json',json.dumps(m))
                for name,payload in raw.items():z.writestr('raw/'+name,payload)
            with self.assertRaisesRegex(ValueError,'safe and unique native ZIP manifest'):
                d.read_evidence(archive)
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('../manifest.json',json.dumps(m))
                for name,payload in raw.items():z.writestr('raw/'+name,payload)
            with self.assertRaisesRegex(ValueError,'safe and unique native ZIP manifest'):
                d.read_evidence(archive)


if __name__=='__main__':unittest.main()
