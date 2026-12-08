"""Verify the user-run shell launcher executes exactly reviewed SHA-pinned files."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE=Path(__file__).parent

class OwnerLauncherTest(unittest.TestCase):
    def test_exact_pins_match_pinned_python_source_files(self):
        src=(HERE/"run-viomi-map-gallery-v2.sh").read_text()
        self.assertIn('set -euo pipefail',src)
        self.assertIn("sha256sum -c -",src)
        self.assertIn('REF="a5297ab77485034417a96dd34420cd3d93f9d7bd"',src)
        for file in ("install_standard_markdown_dashboard.py",
                     "upgrade_viomi_maps_dashboard.py"):
            digest=hashlib.sha256((HERE/file).read_bytes()).hexdigest()
            self.assertRegex(digest,r"^[0-9a-f]{64}$")
            self.assertIn('"'+digest+'"',src)
            self.assertIn('"'+file+'"',src)
        self.assertIn('python3 -I "$DIR/upgrade_viomi_maps_dashboard.py"',src)
        self.assertNotIn("curl ",src.split("if [[",1)[1])
    def test_actual_python_isolated_import_succeeds(self):
        # This is the exact Python -I invocation used by the owner launcher.
        # Before the fix it aborted before argparse: ModuleNotFoundError.
        executable=HERE/"upgrade_viomi_maps_dashboard.py"
        result=subprocess.run(
            [sys.executable,"-I",str(executable),"--help"],
            capture_output=True,text=True,timeout=12,check=False)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn("--apply",result.stdout)
        self.assertIn("--rollback",result.stdout)

    def test_tampered_isolated_companion_is_rejected(self):
        # Prove the fix does not simply put an arbitrary untrusted directory
        # on sys.path: the helper must retain the exact SHA-256 pin.
        with tempfile.TemporaryDirectory(prefix="viomi-isolated-import-") as d:
            root=Path(d)
            script=root/"upgrade_viomi_maps_dashboard.py"
            companion=root/"install_standard_markdown_dashboard.py"
            shutil.copyfile(HERE/script.name,script)
            shutil.copyfile(HERE/companion.name,companion)
            with companion.open("ab") as stream:
                stream.write(b"\\n#tampered\\n")
            result=subprocess.run(
                [sys.executable,"-I",str(script),"--help"],
                capture_output=True,text=True,timeout=12,check=False)
            self.assertNotEqual(result.returncode,0)
            self.assertIn("Verified companion SHA-256 mismatch",result.stderr)

    def test_only_dedicated_dashboard_and_no_robot_execution(self):
        s=(HERE/"run-viomi-map-gallery-v2.sh").read_text()
        for dangerous in ("vacuum.start","set_map","reboot","ha core restart",
                          "maintenance_bridge_exec","eval ", "sudo ", "bash -c"):
            self.assertNotIn(dangerous,s)
        self.assertIn("mktemp -d",s)
        self.assertIn('if [[ "\${1:-}" == "--apply" ]]'.replace("\\$","$"),s)

if __name__=="__main__":
    unittest.main()
