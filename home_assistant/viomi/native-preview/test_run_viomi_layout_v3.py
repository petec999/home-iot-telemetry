"""Verify V3 operator launcher is pinned, shell-valid and refuses unreviewed code."""
from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess
import unittest

HERE=Path(__file__).parent

class GalleryV3LauncherTest(unittest.TestCase):
    def test_exact_pins_and_dry_run_before_apply(self):
        src=(HERE/"run-viomi-layout-v3.sh").read_text(encoding="utf-8")
        self.assertIn("set -euo pipefail",src)
        self.assertIn("sha256sum -c -",src)
        self.assertIn('REF="3d9ec944e906e9e3c67f8bd827a7566f5b2ade29"',src)
        for filename in ("upgrade_viomi_layout_v3.py",
                         "upgrade_viomi_maps_dashboard.py",
                         "install_standard_markdown_dashboard.py"):
            expected=hashlib.sha256((HERE/filename).read_bytes()).hexdigest()
            self.assertIn('"'+expected+'" "'+filename+'"',src)
        self.assertIn('python3 -I "$DIR/upgrade_viomi_layout_v3.py" --self-test',src)
        self.assertIn('python3 -I "$DIR/upgrade_viomi_layout_v3.py"\n',src)
        self.assertIn('python3 -I "$DIR/upgrade_viomi_layout_v3.py" --apply',src)
        self.assertIn('if [[ "\${1:-}" == "--apply" ]]'.replace("\\$","$"),src)

    def test_bash_syntax_and_no_robot_execution(self):
        file=HERE/"run-viomi-layout-v3.sh"
        result=subprocess.run(["bash","-n",str(file)],capture_output=True,
                              text=True,timeout=10,check=False)
        self.assertEqual(result.returncode,0,result.stderr)
        source=file.read_text(encoding="utf-8")
        for forbidden in ("vacuum.start","set_map","reboot","ha core restart",
                          "maintenance_bridge_exec","eval ", "sudo ", "bash -c"):
            self.assertNotIn(forbidden,source)

if __name__=="__main__":
    unittest.main()
