"""Pin and shell-safety tests for the owner-operated decoder JSON repair.

The script changes the HA native collector and reloads a single controlled
Floor Control worker only after the user executes it locally. This test never
uses HA credentials, SSH, robot services or real map files.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import subprocess
import unittest

HERE=Path(__file__).resolve().parent
SCRIPT=HERE/"manual-install-decoder-json-fix.sh"
PINS={
    "build_decoder_json_fix.py":"8cdc426b67012960dbd3063ec10abcbb338cec4eb003a4899864e565f0486b75",
    "install_decoder_json_fix.py":"843b21a2b9fab189953eda630daf2d0dd2e7e4d8d268567e6bf7d4c4a79bdd29",
    "install.py":"b243fca41349f18cc2747c19ecfd2f6d1acf6fc0df720bad07d8436f10ca9502",
    "compare_current_saved_floor.py":"0e52c20607e000ce897070cebbd318ea3dec9877d8ba2fcbd96a924993ce0536",
}

class DecoderOperatorLauncherTests(unittest.TestCase):
    def test_pins_match_exact_reviewed_sources_and_immutable_refs(self):
        content=SCRIPT.read_text(encoding="utf-8")
        self.assertIn("set -eu\n",content)
        self.assertIn("sha256sum -c -",content)
        self.assertIn("ref_fix='00ae8c8dbafe3bd96a828134bc8db8c9c8c506c6'",content)
        self.assertIn("ref_compare='2af2b20a1963101da1634cf7aa6ffd320ff7a624'",content)
        self.assertIn("SUPERVISOR_TOKEN",content)
        for name,digest in PINS.items():
            with self.subTest(name=name):
                self.assertEqual(hashlib.sha256((HERE/name).read_bytes()).hexdigest(),digest)
                self.assertIn(digest+"  "+name,content)
        self.assertEqual(
            len(re.findall(r"\b[0-9a-f]{64}  (?:build_decoder_json_fix|"
                           r"install_decoder_json_fix|install|"
                           r"compare_current_saved_floor)\.py\b",content)),
            4,
        )

    def test_dry_read_checks_precede_single_install_and_follow_it(self):
        content=SCRIPT.read_text(encoding="utf-8")
        first=content.find("python3 compare_current_saved_floor.py")
        dry=content.find("python3 build_decoder_json_fix.py")
        install=content.find("python3 install_decoder_json_fix.py")
        final=content.rfind("python3 compare_current_saved_floor.py")
        self.assertTrue(0<first<dry<install<final)
        self.assertEqual(content.count("python3 install_decoder_json_fix.py"),1)
        self.assertIn('trap \'rm -rf "$workdir"\' EXIT HUP INT TERM',content)

    def test_shell_syntax_and_no_robot_control_or_floor_override(self):
        result=subprocess.run(["sh","-n",str(SCRIPT)],capture_output=True,
                              text=True,timeout=10,check=False)
        self.assertEqual(result.returncode,0,result.stderr)
        content=SCRIPT.read_text(encoding="utf-8")
        for forbidden in ("vacuum.start","vacuum.return_to_base",
                          "vacuum.clean_spot","input_text.set_value",
                          "map_restore","room_cleaning_authorized=true",
                          "ha core restart","sudo ","eval ","curl | sh"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden,content)


if __name__=="__main__":
    unittest.main()
