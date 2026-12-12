"""Static regression for official, read-only Home Assistant Markdown status card.

Home Assistant's own render_template is used separately to validate Jinja on
the actual connected instance; this suite guards inadvertent removal of the
archive/nav separation and prevents the card growing action capabilities.
"""
from pathlib import Path
import unittest

CARD=Path(__file__).with_name("archival-floor-standard-markdown-card.yaml")


class StandardCardTest(unittest.TestCase):
    def setUp(self):
        self.text=CARD.read_text(encoding="utf-8")
        self.assertIn("\ncontent: |\n",self.text)
        self.template=self.text.split("\ncontent: |\n",1)[1]

    def test_is_standard_markdown_without_custom_js_or_actions(self):
        self.assertIn("\ntype: markdown\n",self.text)
        for word in ("  - sensor.viomi_archiwalny_kandydat_mapy",
                     "  - vacuum.viomi_v8_local",
                     "  - input_text.viomi_floor_status"):
            self.assertIn(word,self.text)
        for forbidden in ("tap_action:", "hold_action:", "double_tap_action:",
                          "custom:", "script:", "service:", "perform_action:",
                          "callWS", "callService", "eval(",
                          "innerHTML", "window.", "localStorage",
                          "mqtt.publish", "shell_command."):
            self.assertNotIn(forbidden,self.template)

    def test_candidate_requires_fresh_and_distinct_archives(self):
        for guard in ("age >= 0 and age < 180",
                      "verified_archive_count",
                      "two_consistent_ssh_reads",
                      "floor_labels == ['parter', 'pietro']",
                      "full_matches | length == 1",
                      "hits | length == 1",
                      "stable_scheme_sections_qualified",
                      "checkpoint_qualified_for_navigation",
                      "is_state('vacuum.viomi_v8_local', 'docked')",
                      "fc.get('a') == ''",
                      "fc.get('r') == 1",
                      "fc.get('b') == 0",
                      "fc.get('p') == 0"):
            with self.subTest(guard=guard):
                self.assertIn(guard,self.template)

    def test_every_navigation_permission_must_be_negative(self):
        for flag in ("navigation_authorized", "restore_authorized",
                     "room_cleaning_authorized", "physical_floor_confirmed",
                     "active_floor_confirmation"):
            self.assertIn("state_attr(sensor, '"+flag+"') is sameas false",
                          self.template)

    def test_outputs_only_whitelisted_floor_name_and_no_active_status(self):
        self.assertIn("candidate == 'parter' else 'piętro'",self.template)
        self.assertIn("Mapa niezatwierdzona",self.template)
        self.assertIn("Archiwalny kandydat:",self.template)
        self.assertIn("To nie jest potwierdzenie aktywnego piętra",self.template)
        self.assertNotIn("Aktywna mapa: parter",self.template)


if __name__=="__main__":
    unittest.main()
