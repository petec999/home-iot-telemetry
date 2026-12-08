"""Static contract for offline Viomi two-reference checkpoint audit runner."""
from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess
import unittest

HERE=Path(__file__).parent
FILES=(
    "audit_stored_checkpoint_timeline_v2.py",
    "audit_stored_checkpoint_timeline.py",
    "diagnose_unfinished.py",
    "audit_scheme_grid_consistency.py",
    "compare_current_saved_floor.py",
)


class TwoFloorLauncherTests(unittest.TestCase):
    def test_exact_pins_and_iso(self):
        text=(HERE/"run-stored-checkpoint-timeline-v2.sh").read_text(
            encoding="utf-8")
        self.assertIn('REF="d0ecf64b658202a8311132de1c71178250c5c774"',text)
        self.assertIn("set -euo pipefail",text)
        self.assertIn("sha256sum -c -",text)
        self.assertIn("python3 -I -B -c",text)
        self.assertIn("sys.path.insert(0,sys.argv[1])",text)
        for name in FILES:
            digest=hashlib.sha256((HERE/name).read_bytes()).hexdigest()
            with self.subTest(name=name):
                self.assertIn('"'+digest+'" "'+name+'"',text)

    def test_syntax_and_no_robot_ha_controls(self):
        path=HERE/"run-stored-checkpoint-timeline-v2.sh"
        result=subprocess.run(["bash","-n",str(path)],capture_output=True,
                              text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr)
        text=path.read_text(encoding="utf-8")
        for banned in ("ssh ","scp ","rsync ","vacuum.start",
                       "vacuum.return_to_base","shell_command.",
                       "map_restore","mqtt.publish","input_text.set_value",
                       "ha core restart","sudo ","eval "):
            self.assertNotIn(banned,text)


if __name__=="__main__":
    unittest.main()
