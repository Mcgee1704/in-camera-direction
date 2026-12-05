import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


CLI = Path(__file__).resolve().parents[1] / "scripts" / "video_script_injection.py"


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg needed")
class LocationSoundTests(unittest.TestCase):
    def test_suggest_ranks_matching_room_tone_and_accepted_result_renders(self):
        def run(*arguments):
            return subprocess.run([sys.executable, "-B", CLI, *arguments],
                                  capture_output=True, text=True)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.mp4"
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=25:d=7",
                "-f", "lavfi", "-i",
                r"aevalsrc=0.07*sin(2*PI*230*t)+0.3*between(t\,5\,7)*sin(2*PI*1800*t):d=7,aformat=sample_fmts=s16",
                "-c:v", "libx264", "-c:a", "aac", source,
            ], check=True)
            plan = root / "cut.json"
            clip = {"file": source.name, "mute": [[1, 2]],
                    "direction_notes": [{"start": 1, "end": 2, "status": "closed"}],
                    "direction_review": {"approved": [[0, 1], [2, 7]]}}
            document = {"version": 1, "clips": {"clip": clip},
                        "segments": [{"clip": "clip", "start": 0, "end": 4}]}
            plan.write_text(json.dumps(document))
            report = root / "candidates.json"
            command = ("suggest-ambience", plan, "--clip", "clip", "--replace", "1", "2")
            result = run(*command, "--room-tone", "2.5", "4", "--room-tone", "5.4", "7", "--output", report)
            self.assertEqual(result.returncode, 0, result.stderr)
            evidence = json.loads(report.read_text())
            self.assertEqual(evidence["status"], "needs_listening")
            self.assertTrue(any(c["replacement"]["donor_start"] > 5 for c in evidence["candidates"]))
            self.assertLess(evidence["candidates"][0]["replacement"]["donor_start"], 4)
            self.assertNotIn("ambience", json.loads(plan.read_text())["clips"]["clip"])
            clip["ambience"] = [evidence["candidates"][0]["replacement"]]
            plan.write_text(json.dumps(document))
            result = run("render", plan, "--check-direction-audio", "--size", "160x90",
                         "--fps", "25", "--output", root / "cut.mp4")
            self.assertEqual(result.returncode, 0, result.stderr)
            result = run(*command, "--room-tone", ".75", "2.5", "--output", root / "bad.json")
            self.assertIn("inside approved source audio", result.stderr)
            short = root / "short.json"
            result = run(*command, "--room-tone", "2.5", "3.2", "--output", short)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(short.read_text())["status"], "no_candidate")

            # A second private cue has only the already-reviewed donor available.
            clip["mute"].append([4, 5])
            clip["direction_review"]["approved"] = [[0, 1], [2, 4], [5, 7]]
            donor = clip["ambience"][0]["donor_start"]
            plan.write_text(json.dumps(document))
            shared = root / "shared.json"
            result = run("suggest-ambience", plan, "--clip", "clip", "--replace", "4", "5",
                         "--room-tone", str(donor - .03), str(donor + 1.03), "--output", shared)
            self.assertEqual(result.returncode, 0, result.stderr)
            candidate = json.loads(shared.read_text())["candidates"][0]["replacement"]
            self.assertAlmostEqual(candidate["donor_start"], donor)
