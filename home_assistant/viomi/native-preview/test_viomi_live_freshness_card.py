"""Static contract tests for safe read-only HA image/pose freshness card.

The exact Jinja template is also checked with the real connected HA render
engine during development, not just against synthetic text.
"""
from pathlib import Path
import unittest

HERE=Path(__file__).parent
CARD=HERE/"viomi-live-freshness-markdown-card.yaml"

class FreshnessCardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw=CARD.read_text(encoding="utf-8")
        cls.raw=raw
        parts=raw.split("\ncontent: |\n")
        if len(parts)!=2:
            raise ValueError("Expected one card content section")
        cls.template="\n".join(
            line[2:] if line.startswith("  ") else line
            for line in parts[1].splitlines())

    def test_native_markdown_with_explicit_refresh_dependencies(self):
        self.assertIn("type: markdown\n",self.raw)
        self.assertIn("image.salon_mi_robot_vacuum_mop_p_live_map",self.raw)
        self.assertIn("vacuum.viomi_v8_local",self.raw)
        self.assertIn("sensor.viomi_v8_local_map_position_x",self.raw)
        self.assertIn("sensor.viomi_v8_local_map_position_y",self.raw)
        self.assertIn("as_timestamp(now())",self.template)

    def test_raster_is_not_last_polled_time(self):
        self.assertIn("raster=as_timestamp(raw,default=none)",self.template)
        self.assertIn("last_successful_update_timestamp",self.template)
        self.assertIn("lag=polled-raster",self.template)
        self.assertIn("age=now_s-raster",self.template)
        self.assertIn("Odpyt",self.template)
        self.assertNotIn("last_updated",self.template)

    def test_live_position_gated_on_fresh_samples_and_moving_robot(self):
        self.assertIn("position_x",self.template)
        self.assertIn("position_y",self.template)
        self.assertIn("position_sampled_at",self.template)
        self.assertIn("sampled=as_timestamp(state_attr(vac,'position_sampled_at'),default=none)",self.template)
        self.assertIn("is_state(vac,'cleaning')",self.template)
        self.assertIn("is_state(vac,'returning')",self.template)
        self.assertIn("pose_age >= 0 and pose_age <= 45",self.template)
        self.assertIn("age >= 0 and age <= 120",self.template)
        self.assertIn("fresh_pose and fresh_image",self.template)
        self.assertIn("if is_state(vac,'docked')",self.template)
        self.assertIn("nie potwierdza aktywnego piętra",self.template)

    def test_cannot_send_commands_or_publish_private_pose(self):
        for dangerous in ("tap_action","hold_action","double_tap_action",
                          "perform-action","call-service","mqtt.publish",
                          "shell_command","vacuum.start",
                          "input_text.set_value","command_topic"):
            with self.subTest(dangerous=dangerous):
                self.assertNotIn(dangerous,self.raw)
        for leaked in ("{{ x }}","{{ y }}","{{x}}","{{y}}",
                       "{{ pose_age * x }}"):
            self.assertNotIn(leaked,self.raw)

if __name__=="__main__":
    unittest.main()
