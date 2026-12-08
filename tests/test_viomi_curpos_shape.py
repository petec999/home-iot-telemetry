"""Regression tests for sanitized Viomi get_curpos response metadata."""
import importlib.util
from pathlib import Path
import unittest

SOURCE=Path(__file__).resolve().parents[1]/"home_assistant"/"viomi"/"map-diagnostics-curpos-v1.py"

class Fake:
    def __init__(self,result=None,error=None):
        self.result=result
        self.error=error
        self.commands=[]
    def send(self,name,args=None,retry_count=1):
        self.commands.append((name,args,retry_count))
        if name=="get_curpos":
            if self.error: raise self.error
            return self.result
        return []


class CurposShapeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec=importlib.util.spec_from_file_location("viomi_curpos_diag",SOURCE)
        cls.module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def test_empty(self):
        d=Fake([])
        output=self.module.probe(d)
        self.assertEqual(output["position"],{"response_type":"list","count":0,"quartets":0,
                                               "remainder":0,"item_types":[]})
        self.assertEqual([x for x in d.commands if x[0]=="get_curpos"],[("get_curpos",[],0)])

    def test_scalar_and_dict_results_preserved(self):
        class Values(Fake):
            def send(self,name,args=None,retry_count=1):
                if name=="get_prop":
                    return ["3.5.3_0017"]
                if name=="get_downloadstatus":
                    return {"status":0,"url":"private"}
                return super().send(name,args,retry_count)
        out=self.module.probe(Values([]))
        self.assertEqual(out["properties"]["sw_info"],["3.5.3_0017"])
        self.assertEqual(out["methods"]["get_downloadstatus"],{"status":0,"_other_field_count":1})
        self.assertNotIn("UnboundLocalError",str(out))

    def test_numeric_values_not_disclosed(self):
        d=Fake([45.1,2.1,1.3,1])
        out=self.module.probe(d)["position"]
        self.assertEqual((out["quartets"],out["remainder"]), (1,0))
        self.assertEqual(out["item_types"],["float","float","float","int"])
        self.assertNotIn("45.1",str(out))

    def test_incomplete(self):
        out=self.module.probe(Fake([1,2,3]))["position"]
        self.assertEqual((out["count"],out["quartets"],out["remainder"]),(3,0,3))

    def test_failure_discloses_type_only(self):
        out=self.module.probe(Fake(error=OSError("private network address")) )["position"]
        self.assertEqual(out,{"error_type":"OSError"})
        self.assertNotIn("private",str(out))

    def test_no_write_command(self):
        d=Fake([1,2,3,4])
        self.module.probe(d)
        self.assertTrue(all(name.startswith("get_") for name,_,_ in d.commands))

if __name__=="__main__":
    unittest.main()
