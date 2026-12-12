"""Synthetic tests: private Viomi human names cannot authorize robot navigation."""
import json
from pathlib import Path
import tempfile
import unittest

import manual_area_names as m


class TestHumanNames(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.doc=m.empty()
        self.a='a'*64
        self.b='b'*64
        self.ground=m.key('parter',121,self.a)
        self.upstairs=m.key('pietro',122,self.b)
        self.gid={'id':121,'grid':self.a}
        self.uid={'id':122,'grid':self.b}

    def test_strict_floor_specific_registry_and_names(self):
        m.set_name(self.doc,self.ground,self.gid,['K10','K11','U1'],'K10','Salon')
        m.set_name(self.doc,self.upstairs,self.uid,['K10','K13','U1'],'K10','Pokój syna')
        m.set_name(self.doc,self.ground,self.gid,['K10','K11','U1'],'U1','  Mały   pokój ')
        self.assertEqual(self.doc['snapshots'][self.ground]['names']['K10'],'Salon')
        self.assertEqual(self.doc['snapshots'][self.upstairs]['names']['K10'],'Pokój syna')
        self.assertEqual(self.doc['snapshots'][self.ground]['names']['U1'],'Mały pokój')
        self.assertEqual(m.preview_registry(self.doc,self.ground,self.gid,['K10','K11','U1'])['names']['K11'],None)
        self.assertFalse(m.preview_registry(self.doc,self.ground,self.gid,['K10'])['navigation_actions_allowed'])
        m.set_name(self.doc,self.ground,self.gid,['K10','K11','U1'],'K10',clear=True)
        self.assertNotIn('K10',self.doc['snapshots'][self.ground]['names'])

    def test_no_name_reuse_on_new_map_identity(self):
        m.set_name(self.doc,self.ground,self.gid,['K10'],'K10','Salon')
        another=m.key('parter',121,self.b)
        self.assertEqual(m.preview_registry(self.doc,another,{'id':121,'grid':self.b},['K10'])['names']['K10'],None)
        self.assertIn(self.ground,self.doc['snapshots'])
        with self.assertRaisesRegex(ValueError,'Unknown room'):
            m.set_name(self.doc,another,{'id':121,'grid':self.b},['K10'],'U1','Niewłaściwe')

    def test_untrusted_and_ambiguous_names_rejected(self):
        for name in ('','  ','<b>html</b>','Niebezpieczne'+chr(0x202e)+'kierunek','x'*61,'{}','<script>'):
            with self.subTest(name=name),self.assertRaises(ValueError):
                m.name_text(name)
        for label in ('K999','U0','U25','Kabc','K10/..','k10'):
            with self.subTest(label=label),self.assertRaises(ValueError):
                m.set_name(self.doc,self.ground,self.gid,['K10'],'K10' if label!='K10' else label,'Valid')
                m.set_name(self.doc,self.ground,self.gid,['K10'],label,'Valid')

    def test_json_duplicate_keys_schema_and_immutable_diagnostic_flags(self):
        with self.assertRaisesRegex(ValueError,'Duplicate'):
            json.loads('{"x":1,"x":2}',object_pairs_hook=m.unique_pairs)
        with self.assertRaises(ValueError):
            m.parse_document({'format':m.FORMAT,'engine':'future-unknown','snapshots':{}})
        m.set_name(self.doc,self.ground,self.gid,['K10'],'K10','Salon')
        self.assertEqual(m.parse_document(self.doc),self.doc)
        broken=json.loads(json.dumps(self.doc))
        broken['snapshots'][self.ground]['names']['U99']='Bad'
        with self.assertRaises(ValueError):
            m.parse_document(broken)

    def test_atomic_save_and_symlink_refusal(self):
        path=self.root/'labels.json'
        m.set_name(self.doc,self.ground,self.gid,['K10'],'K10','Salon')
        self.assertTrue(m.atomic_save(path,self.doc))
        self.assertFalse(m.atomic_save(path,self.doc))
        self.assertEqual(m.read_registry(path),self.doc)
        self.assertEqual(path.stat().st_mode & 0o777,0o600)
        content=path.read_bytes()
        m.set_name(self.doc,self.ground,self.gid,['K10'],'K10','Gabinet')
        self.assertTrue(m.atomic_save(path,self.doc))
        self.assertNotEqual(path.read_bytes(),content)
        path.unlink()
        external=self.root/'external.txt'
        external.write_text('leave unchanged')
        path.symlink_to(external)
        with self.assertRaisesRegex(ValueError,'symbolic'):
            m.read_registry(path)
        with self.assertRaisesRegex(ValueError,'Unsafe'):
            m.atomic_save(path,self.doc)
        self.assertEqual(external.read_text(),'leave unchanged')


if __name__=='__main__':
    unittest.main()
