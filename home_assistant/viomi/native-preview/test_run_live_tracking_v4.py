"""V4 source-integrity checks for user's opt-in SHA-pinned shell launcher."""
from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess
import unittest

HERE=Path(__file__).parent

class LiveV4LauncherTests(unittest.TestCase):
    def test_exact_pins_match_all_reviewed_python_files(self):
        launcher=(HERE/"run-live-tracking-v4.sh").read_text(encoding="utf-8")
        self.assertIn("set -euo pipefail",launcher)
        self.assertIn("sha256sum -c -",launcher)
        self.assertIn('REF="e70d39652e22e0470b39c981d71726e23e59b5e8"',launcher)
        files=(
            "install_live_tracking_v4_owner.py",
            "patch_live_tracking_card.py",
            "patch_live_tracking_v2.py",
            "patch_live_tracking_v3.py",
            "patch_live_tracking_v4.py",
            "install_standard_markdown_dashboard.py",
        )
        for name in files:
            with self.subTest(name=name):
                digest=hashlib.sha256((HERE/name).read_bytes()).hexdigest()
                self.assertIn('"'+digest+'" "'+name+'"',launcher)
        self.assertIn('python3 -I "$DIR/install_live_tracking_v4_owner.py" --self-test',launcher)
        self.assertIn('python3 -I "$DIR/install_live_tracking_v4_owner.py"\n',launcher)
        self.assertIn('python3 -I "$DIR/install_live_tracking_v4_owner.py" --apply',launcher)

    def test_bash_syntax_and_no_robot_commands(self):
        script=HERE/"run-live-tracking-v4.sh"
        result=subprocess.run(["bash","-n",str(script)],capture_output=True,
                              text=True,timeout=10,check=False)
        self.assertEqual(result.returncode,0,result.stderr)
        content=script.read_text(encoding="utf-8")
        for banned in ("vacuum.start","vacuum.return_to_base","set_map",
                       "shell_command.maintenance_bridge_manage",
                       "curl | bash","sudo ","eval ","ha core restart"):
            self.assertNotIn(banned,content)

if __name__=="__main__":
    unittest.main()
