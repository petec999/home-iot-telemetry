"""Verify pinned, owner-operated OFFLINE Viomi evidence timeline launcher."""
from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess
import unittest

HERE=Path(__file__).parent
FILES=("audit_stored_checkpoint_timeline.py","diagnose_unfinished.py",
       "audit_scheme_grid_consistency.py","compare_current_saved_floor.py")

class CheckpointLauncherTests(unittest.TestCase):
    def test_exact_pins_commit_and_isolated_python(self):
        launcher=(HERE/"run-stored-checkpoint-timeline.sh").read_text(
            encoding="utf-8")
        self.assertIn("set -euo pipefail",launcher)
        self.assertIn('REF="8d401911170861a1bba99a20e0e231c74769cbdf"',launcher)
        self.assertIn("sha256sum -c -",launcher)
        self.assertIn("python3 -I -B -c",launcher)
        self.assertIn("sys.path.insert(0,sys.argv[1])",launcher)
        self.assertIn('audit_stored_checkpoint_timeline.py" "$@"',launcher)
        for name in FILES:
            with self.subTest(name=name):
                digest=hashlib.sha256((HERE/name).read_bytes()).hexdigest()
                self.assertIn('"'+digest+'" "'+name+'"',launcher)

    def test_shell_syntax_and_no_robot_or_ha_control_commands(self):
        script=HERE/"run-stored-checkpoint-timeline.sh"
        result=subprocess.run(["bash","-n",str(script)],capture_output=True,
                              text=True,timeout=10,check=False)
        self.assertEqual(result.returncode,0,result.stderr)
        text=script.read_text(encoding="utf-8")
        for bad in ("vacuum.start","vacuum.return_to_base","ssh ",
                    "scp ","rsync ","map_restore","ha core restart",
                    "shell_command.","input_text.set_value","sudo ","eval ",
                    "curl | bash","mqtt.publish"):
            self.assertNotIn(bad,text)

if __name__=="__main__":
    unittest.main()
