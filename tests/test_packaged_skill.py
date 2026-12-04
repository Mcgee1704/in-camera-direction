"""Exercise the CLI as a recipient who only has the distributed ZIP."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from scripts.package_skill import SKILL, package


class PackagedSkillTests(unittest.TestCase):
    def test_both_layouts_expose_the_first_cut_and_revision_commands(self):
        for flat in (False, True):
            with self.subTest(flat=flat), tempfile.TemporaryDirectory() as work:
                root = Path(work)
                output = root / "skill.zip"
                package(output, flat=flat)
                with ZipFile(output) as archive:
                    archive.extractall(root)
                skill = root if flat else root / SKILL
                self.assertTrue((skill / "SKILL.md").is_file())
                self.assertTrue((skill / "agents/direction-editor.md").is_file())
                self.assertTrue((skill / "scripts/direction_mcp.py").is_file())
                cli = skill / "scripts" / "video_script_injection.py"
                for command in ("first-cut", "revise-cut"):
                    result = subprocess.run(
                        [sys.executable, "-E", "-s", "-B", cli, command, "--help"],
                        cwd=root, capture_output=True, text=True, check=True,
                    )
                    self.assertIn("--reserve-mib", result.stdout)
                    if command == "first-cut":
                        self.assertIn("--hash", result.stdout)
