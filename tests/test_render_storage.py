from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts.render_storage import MIB, RenderStorage


class RenderStorageTests(unittest.TestCase):
    def test_initial_reserve_blocks_before_child_starts(self):
        storage = RenderStorage(Path("."), 512)
        with patch("scripts.render_storage.shutil.disk_usage", return_value=SimpleNamespace(free=511 * MIB)):
            with patch("scripts.render_storage.subprocess.Popen") as popen:
                with self.assertRaisesRegex(ValueError, "protect disk space"):
                    storage.run(["ffmpeg"])
                popen.assert_not_called()

    def test_running_child_is_stopped_when_writing_enters_reserve(self):
        with tempfile.TemporaryDirectory() as directory:
            child = Path(directory) / "child.py"
            staged = Path(directory) / "staged"
            child.write_text("from pathlib import Path\nimport sys, time\n"
                             "time.sleep(2)\nPath(sys.argv[1]).touch()\n")
            storage = RenderStorage(Path(directory), 1)
            enough = SimpleNamespace(free=2 * MIB)
            low = SimpleNamespace(free=MIB - 1)
            with patch("scripts.render_storage.shutil.disk_usage", side_effect=[enough, low]):
                with self.assertRaisesRegex(ValueError, "protect disk space"):
                    storage.run([sys.executable, child, staged])
            self.assertFalse(staged.exists())

    def test_nonzero_child_exit_remains_visible(self):
        storage = RenderStorage(Path("."), 1)
        with self.assertRaises(subprocess.CalledProcessError) as error:
            storage.run([sys.executable, "-c", "raise SystemExit(4)"])
        self.assertEqual(error.exception.returncode, 4)
