"""Synthetic tests: private Viomi advisory MQTT sensor publishes no action or map data."""
from __future__ import annotations
import json
import unittest
from unittest import mock
import mqtt_floor_advisory as channel

NOW=1796666000

def fixture():
    comparisons=[]
    for f in ("parter","pietro"):
        hit=f=="parter"
        comparisons.append({"floor":f,"same_map_id":hit,"same_map_catalogue":hit,
                            "same_static_scheme_grid":hit,
                            "stable_scheme_sections_qualified":hit,
                            "two_pose_section_changed":True if hit else None,
                            "archive_content_candidate":hit})
    return {"format":channel.FORMAT,"type":"ARCHIVE_OBSERVATION_ONLY",
            "outcome":"completed","observed_at_epoch":NOW-10,
            "verified_archive_count":2,"two_consistent_ssh_reads":True,
            "archive_content_candidate":"parter",
            "archived_floor_comparisons":comparisons,
            "live_checkpoint":{"scheme_vs_finished_changed_cells":9965,
                               "scheme_vs_finished_same_cells":False,
                               "unfinished_pair_state":"complete_pair",
                               "checkpoint_qualified_for_navigation":False},
            "private_raw_data_in_output":False,"robot_commands":0,
            "robot_file_writes":0,"ha_config_writes":0,
            "physical_floor_confirmed":False,"active_floor_confirmation":False,
            "navigation_authorized":False,"restore_authorized":False,
            "room_cleaning_authorized":False}

class FakeHTTP:
    def __init__(self):
        self.status=200
    def read(self,sz):
        return b'[]'
    def __enter__(self):return self
    def __exit__(self,*args):return False

class FakeOpener:
    def __init__(self):self.requests=[];self.timeout=None
    def open(self,request,timeout):
        self.requests.append(request);self.timeout=timeout
        return FakeHTTP()

class MQTTReportTests(unittest.TestCase):
    def test_strict_minimized_allowlist_drops_extraneous_private_fields(self):
        item=fixture()
        item["device_mac"]="PRIVATE_MAC"
        item["private_map_id"]=12345
        item["raw_zip_contents"]="SECRET_MAP"
        item["archived_floor_comparisons"][0]["private_room"]="BEDROOM"
        out=channel.sanitized(item,NOW)
        text=json.dumps(out,ensure_ascii=False)
        for word in ("PRIVATE","SECRET_MAP","BEDROOM","private_map_id","device_mac"):
            self.assertNotIn(word,text)
        self.assertEqual(out["archive_content_candidate"],"parter")
        self.assertFalse(out["navigation_authorized"])
        self.assertFalse(out["active_floor_confirmation"])

    def test_reject_stale_future_missing_time(self):
        for when in (NOW-181,NOW+1,None,"1796665990"):
            item=fixture()
            item["observed_at_epoch"]=when
            with self.subTest(when=when),self.assertRaises(ValueError):
                channel.sanitized(item,NOW)

    def test_reject_unauthorized_flags(self):
        for key in ("robot_commands","robot_file_writes","ha_config_writes",
                    "navigation_authorized","restore_authorized",
                    "room_cleaning_authorized","active_floor_confirmation",
                    "physical_floor_confirmed","private_raw_data_in_output"):
            item=fixture();item[key]=1 if key.endswith("commands") or key.endswith("writes") else True
            with self.subTest(key=key),self.assertRaises(ValueError):
                channel.sanitized(item,NOW)

    def test_reject_duplicate_and_hidden_double_match(self):
        for modify in ("duplicate","hidden","false_match","wrong_catalog"):
            item=fixture()
            a,b=item["archived_floor_comparisons"]
            if modify=="duplicate":b["floor"]="parter"
            elif modify=="hidden":
                b.update({"same_map_id":True,"same_map_catalogue":True,
                          "same_static_scheme_grid":True,"stable_scheme_sections_qualified":True})
            elif modify=="false_match":b["archive_content_candidate"]=True
            else:a["same_map_catalogue"]=False
            with self.subTest(modify=modify),self.assertRaises(ValueError):
                channel.sanitized(item,NOW)

    def test_invalid_checkpoint_and_counterfeit_age(self):
        for key,value in (("scheme_vs_finished_same_cells",True),
                          ("scheme_vs_finished_changed_cells",-1),
                          ("scheme_vs_finished_changed_cells",1.5),
                          ("unfinished_pair_state","partial_pair"),
                          ("checkpoint_qualified_for_navigation",True)):
            item=fixture();item["live_checkpoint"][key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):
                channel.sanitized(item,NOW)

    def test_publish_uses_same_topic_no_retain_and_no_ssh_or_robot_commands(self):
        opener=FakeOpener()
        result=channel.publish(fixture(),NOW,opener=opener,token="test-only")
        self.assertEqual(opener.timeout,15)
        self.assertEqual(len(opener.requests),2)
        for req in opener.requests:
            self.assertEqual(req.full_url,
                             "http://supervisor/core/api/services/mqtt/publish")
            self.assertTrue(any("Authorization" in k for k in req.headers))
        first,second=[json.loads(r.data) for r in opener.requests]
        self.assertEqual(first["topic"],channel.ATTR_TOPIC)
        self.assertEqual(second["topic"],channel.TOPIC)
        self.assertFalse(first["retain"])
        self.assertFalse(second["retain"])
        self.assertEqual(first["qos"],1)
        self.assertEqual(second["payload"],"obserwacja")
        payload=json.loads(first["payload"])
        self.assertEqual(payload["archive_content_candidate"],"parter")
        self.assertFalse(payload["navigation_authorized"])
        self.assertEqual(result["robot_commands"],0)
        self.assertFalse(result["floor_control_changed"])

    def test_refuse_without_supervisor_token(self):
        with mock.patch.dict("os.environ",{"SUPERVISOR_TOKEN":""}):
            with self.assertRaisesRegex(ValueError,"token"):
                channel.publish(fixture(),NOW)

    def test_discovery_entity_has_ttl_and_never_accepts_commands(self):
        d=channel.discovery()
        self.assertEqual(d["expire_after"],channel.TTL)
        self.assertEqual(d["default_entity_id"],channel.ENTITY)
        self.assertNotIn("command_topic",d)
        self.assertEqual(d["json_attributes_topic"],channel.ATTR_TOPIC)
        self.assertNotIn("value_template",d)
        self.assertEqual(d["state_topic"],channel.TOPIC)

if __name__=="__main__":
    unittest.main()
