#!/usr/bin/env python3
"""Sectionless synthetic dynamic ELF and ARM PLT relocation tests."""
import struct
import unittest
from trace_stock_room_dispatch import ELF32ARM
import arm_everest_dynamic_imports as audit

def fixture(*,rela=False,duplicate=False,missing_null=False):
    raw=bytearray(0x900)
    raw[:52]=struct.pack("<16sHHIIIIIHHHHHH",
        b"\x7fELF\x01\x01\x01"+bytes(9),2,40,1,0x1000,
        52,0,0,52,32,3,0,0,0)
    struct.pack_into("<8I",raw,52,1,0x100,0x1000,0,0x300,0x300,5,0x100)
    struct.pack_into("<8I",raw,84,1,0x400,0x2000,0,0x400,0x400,6,0x100)
    # GOT slot 0x2140 = 0x1000+8+0x1000+0x138.
    # ADD ip,pc,#0; ADD ip,ip,#4096; LDR pc,[ip,#312]!
    struct.pack_into("<III",raw,0x100,0xe28fc000,0xe28cca01,0xe5bcf138)
    strings=b"\0_Znwj\0fopen\0"
    raw[0x580:0x580+len(strings)]=strings
    struct.pack_into("<IIIBBH",raw,0x510,1,0,0,0x12,0,0)
    struct.pack_into("<IIIBBH",raw,0x520,7,0,0,0x12,0,0)
    fmt="<III" if rela else "<II"
    data=struct.pack(fmt,0x2140,(1<<8)|22,*([0] if rela else []))
    if duplicate:
        data+=struct.pack(fmt,0x2140,(2<<8)|22,*([0] if rela else []))
    raw[0x600:0x600+len(data)]=data
    tags=[(5,0x2180),(6,0x2100),(10,len(strings)),(11,16),
          (2,len(data)),(20,7 if rela else 17),(23,0x2200)]
    if not missing_null:tags.append((0,0))
    dyn=b"".join(struct.pack("<II",*row) for row in tags)
    raw[0x400:0x400+len(dyn)]=dyn
    struct.pack_into("<8I",raw,116,2,0x400,0x2000,0,len(dyn),len(dyn),6,4)
    return ELF32ARM(bytes(raw))

class DynamicImportTests(unittest.TestCase):
    def test_sectionless_rel_and_rela(self):
        for rela in (False,True):
            elf=fixture(rela=rela)
            self.assertEqual(elf.sections,[])
            report,slots=audit.import_slots(elf)
            self.assertEqual(slots,{0x2140:"_Znwj"})
            self.assertFalse(report["section_headers_required"])
            self.assertEqual(audit.classic_plt_slot(elf,0x1000),0x2140)
            self.assertEqual(audit.resolve(elf,0x1000,slots)["relocation_bound_import"],"_Znwj")
            self.assertIsNone(audit.resolve(elf,0x1004,slots)["relocation_bound_import"])

    def test_reject_duplicate_slot_and_unterminated_dynamic(self):
        for elf in (fixture(duplicate=True),fixture(missing_null=True)):
            with self.assertRaises(ValueError):
                audit.import_slots(elf)

    def test_bound_and_no_symbol_guess(self):
        elf=fixture()
        self.assertIsNone(audit.resolve(elf,0x1000,{})["relocation_bound_import"])
        with self.assertRaises(ValueError):
            audit.mapped(elf,0x23ff,2)

if __name__=="__main__":
    unittest.main()
