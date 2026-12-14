import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "scripts" / "video_script_injection.py"


class HandoffPrivacyTests(unittest.TestCase):
    def test_source_links_cannot_bypass_protected_sound(self):
        cases = [
            ({"mute": [[5, 6]]}, {}),
            ({"ambience": [{"start": 2, "end": 3, "donor_start": 7}]}, {}),
            ({"direction_notes": [{"start": 5, "end": 6}]}, {}),
            ({}, {"mute_source_ranges": [[0, 1]]}),
            ({}, {"ambience_source_ranges": [[0, 1]]}),
        ]
        for clip, sound in cases:
            with self.subTest(clip=clip, sound=sound), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                plan = {"version": 1, "clips": {"a": clip}, "segments": [{"clip": "a"}]}
                measured = {"version": 1, "segments": [{"audio": sound}]}
                for name, value in [("plan", plan), ("timeline", measured)]:
                    (root / name).write_text(json.dumps(value))
                output = root / "transfer.otio"
                result = subprocess.run(
                    [sys.executable, CLI, "export-otio", root / "plan", root / "timeline",
                     "--output", output], capture_output=True, text=True,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("protected audio", result.stderr + result.stdout)
                self.assertFalse(output.exists())
