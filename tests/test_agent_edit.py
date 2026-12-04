"""Provider-neutral handoff must render without a model service."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.agent_edit import apply_agent_plan


CLI = Path(__file__).resolve().parents[1] / "scripts" / "video_script_injection.py"


class AgentPlanTests(unittest.TestCase):
    def test_rejects_source_paths_outside_the_inventory(self):
        plan = {"version": 1, "summary": "Cut", "choices": [
            {"file": "../private.mp4", "start": 0, "end": 1, "reason": "Unknown source"},
        ]}
        with self.assertRaisesRegex(ValueError, "from the footage inventory"):
            apply_agent_plan({"clips": {}, "segments": []}, {}, plan, 24)

    def test_does_not_trim_an_animated_view_without_explicit_replacement(self):
        clip = {"file": "panorama.mp4"}
        view = {"projection": "equirectangular", "keyframes": [{"time": 1, "yaw": 40}]}
        edit = {"clips": {"a": clip}, "segments": [
            {"clip": "a", "start": 0, "end": 2, "reframe": view},
        ]}
        rows = {"a": clip}
        plan = {"version": 1, "summary": "Cut", "choices": [
            {"file": "panorama.mp4", "start": .5, "end": 1.5, "reason": "Keep the central action"},
        ]}
        with self.assertRaisesRegex(ValueError, "cuts an animated view"):
            apply_agent_plan(edit, rows, plan, 24)
        plan["choices"][0]["reframe"] = {"yaw": 36}
        revised, _ = apply_agent_plan(edit, rows, plan, 24)
        self.assertEqual(revised["segments"][0]["reframe"], {"projection": "equirectangular", "yaw": 36})

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg needed")
    def test_external_agent_plan_and_panorama_observations_render(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            footage = root / "footage"
            footage.mkdir()
            for filename, size in (("normal.mp4", "160x90"), ("panorama.mp4", "320x160")):
                subprocess.run([
                    "ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s={size}:r=24:d=2",
                    "-an", "-c:v", "libx264", footage / filename,
                ], check=True)
            external = root / "agent.json"
            external.write_text(json.dumps({"version": 1, "summary": "Panorama, then a short detail.",
                "choices": [{"file": "panorama.mp4", "start": 0, "end": 2, "reason": "Establish the setting"},
                            {"file": "normal.mp4", "start": .5, "end": 1.5, "reason": "Keep one second"}]}))
            observations = root / "observations.json"
            observations.write_text(json.dumps({"version": 1, "windows": [{
                "start": 0, "end": 2, "targets": [
                    {"id": "bench", "kind": "area", "tile": 1, "x": .5, "y": .5,
                     "visibility": 1, "span": 45},
                ],
            }]}))
            workspace = root / "review"
            result = subprocess.run([
                sys.executable, "-B", CLI, "first-cut", footage, "--size", "160x90", "--fps", "24",
                "--editorial-plan", external, "--observations", "panorama.mp4", observations,
                "--stitched", "panorama.mp4", "--port", "1", "--output", workspace,
            ], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
            rendered = json.loads((workspace / "export-check.json").read_text())
            self.assertEqual(rendered["status"], "passed")
            self.assertAlmostEqual(rendered["measurements"]["duration"], 3.0)
            edit = json.loads((workspace / "edit.json").read_text())
            self.assertEqual(edit["segments"][0]["reframe"]["yaw"], 90)
            self.assertEqual(edit["segments"][1]["start"], .5)
            audit = json.loads((workspace / "editorial.json").read_text())
            self.assertEqual(audit["source"], "agent_plan")
            self.assertEqual([item["file"] for item in audit["selected"]], ["panorama.mp4", "normal.mp4"])
