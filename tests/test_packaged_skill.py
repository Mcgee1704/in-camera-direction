"""Exercise the CLI as a recipient who only has the distributed ZIP."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from scripts.package_skill import SKILL, package


class PackagedSkillTests(unittest.TestCase):
    def test_both_layouts_expose_the_editing_and_companion_commands(self):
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
                self.assertTrue((skill / "docs/shorts-workflow.md").is_file())
                interview = skill / "examples/interview"
                self.assertEqual({entry.name for entry in interview.iterdir()},
                                 {"README.md", "replay.py", "plan.json", "spoken.json"})
                cli = skill / "scripts" / "video_script_injection.py"
                for command in ("first-cut", "revise-cut"):
                    result = subprocess.run(
                        [sys.executable, "-E", "-s", "-B", cli, command, "--help"],
                        cwd=root, capture_output=True, text=True, check=True,
                    )
                    self.assertIn("--reserve-mib", result.stdout)
                    if command == "first-cut":
                        self.assertIn("--hash", result.stdout)
                for command in ("analyze-reference", "suggest-vertical-crop", "stabilize-shot",
                                "review-audio", "prepare-youtube"):
                    result = subprocess.run(
                        [sys.executable, "-E", "-s", "-B", cli, command, "--help"],
                        cwd=root, capture_output=True, text=True, check=True,
                    )
                    self.assertIn("--skills-dir", result.stdout)
                result = subprocess.run(
                    [sys.executable, "-E", "-s", "-B", cli, "review-cuts", "--help"],
                    cwd=root, capture_output=True, text=True, check=True,
                )
                self.assertIn("--protect-video", result.stdout)
