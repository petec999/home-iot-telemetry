"""Contract: SHA-pinned offline only owner-run full scheme audit launcher."""
from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess
import unittest

HERE=Path(__file__).parent
FILES=(
    "audit_stored_scheme_semantics.py",
    "audit_scheme_semantic_sections.py",
    "audit_stored_checkpoint_timeline_v2.py",
    "audit_stored_checkpoint_timeline.py",
    "audit_scheme_grid_consistency.py",
    "compare_current_saved_floor.py",
    "diagnose_unfinished.py",
)
PARSER_PIN="ffc26d41902164a9f82d713d990aa61273b67dc8bef82cad11bfb80bc02464b4"


class OfflineSchemeLauncherTests(unittest.TestCase):
    def test_exact_pins_commit_and_parser_safety(self):
        text=(HERE/"run-stored-scheme-semantics.sh").read_text(
            encoding="utf-8")
        self.assertIn("set -euo pipefail",text)
        self.assertIn('REF="757cec2d70ba01c44c8dcc00f4ea30d4619f27ad"',text)
        self.assertIn('DECODER_REPO="petec999/viomi-v8-local-map-manager"',text)
        self.assertIn('DECODER_REF="fad7bd5b955c67a0ed71da4d328d645c40ba8704"',text)
        self.assertIn('"'+PARSER_PIN+'" "native_mrpt.py"',text)
        self.assertIn("sha256sum -c -",text)
        self.assertIn("python3 -I -B -c",text)
        self.assertIn("sys.path.insert(0,sys.argv[1])",text)
        self.assertIn('audit_stored_scheme_semantics.py" "$@"',text)
        for name in FILES:
            digest=hashlib.sha256((HERE/name).read_bytes()).hexdigest()
            with self.subTest(name=name):
                self.assertIn('"'+digest+'" "'+name+'"',text)
        self.assertEqual(text.count(" | sha256sum -c -"),0)  # newline before pipe
        self.assertEqual(text.count("sha256sum -c -"),1)

    def test_shell_syntax_and_no_robot_ha_controls(self):
        path=HERE/"run-stored-scheme-semantics.sh"
        result=subprocess.run(["bash","-n",str(path)],capture_output=True,
                              text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        text=path.read_text(encoding="utf-8")
        for banned in ("ssh ","scp ","rsync ","vacuum.start",
                       "vacuum.return_to_base","shell_command.",
                       "map_restore","mqtt.publish","input_text.set_value",
                       "ha core restart","sudo ","eval ","curl | bash",
                       "SUPERVISOR_TOKEN","HA_TOKEN"):
            with self.subTest(banned=banned):
                self.assertNotIn(banned,text)


if __name__=="__main__":
    unittest.main()
