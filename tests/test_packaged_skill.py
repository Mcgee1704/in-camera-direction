"""Exercise the CLI as a recipient who only has the distributed ZIP."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from scripts.package_skill import SKILL, package


class PackagedSkillTests(unittest.TestCase):
    def test_redirected_package_inputs_are_rejected_before_zip_creation(self):
        for redirect_directory in (False, True):
            with self.subTest(directory=redirect_directory), tempfile.TemporaryDirectory() as work:
                root = Path(work).resolve()
                project = root / "project"
                project.mkdir()
                private = root / "private"
                private.mkdir()
                (private / "reframe_screw_contact.py").write_text("private fixture")
                examples = project / "examples"
                if redirect_directory:
                    examples.symlink_to(private, target_is_directory=True)
                else:
                    examples.mkdir()
                    (examples / "reframe_screw_contact.py").symlink_to(private / "reframe_screw_contact.py")
                archive = root / "skill.zip"
                with patch.multiple("scripts.package_skill", ROOT=project, DOCUMENTS=(), RUNTIME=()):
                    with self.assertRaisesRegex(ValueError, "examples/reframe_screw_contact.py"):
                        package(archive)
                self.assertFalse(archive.exists())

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
