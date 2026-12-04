from array import array
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "scripts" / "video_script_injection.py"
RATE = 48000


def tone_level(samples, start, end, hz):
    window = samples[round(start * RATE):round(end * RATE)]
    phase = 2 * math.pi * hz / RATE
    sine = sum(value * math.sin(index * phase) for index, value in enumerate(window))
    cosine = sum(value * math.cos(index * phase) for index, value in enumerate(window))
    return math.hypot(sine, cosine) / len(window)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg needed")
class FinishingWorkflowTests(unittest.TestCase):
    def test_repairs_direction_audio_and_applies_picture_effect_without_shortening(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "synthetic.mp4"
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x96:r=24:d=4",
                 "-f", "lavfi", "-i", "aevalsrc='0.25*sin(2*PI*300*t)+"
                 "0.35*sin(2*PI*1000*t)*between(t,1,1.6)':s=48000:d=4",
                 "-c:v", "libx264", "-threads", "1", "-c:a", "aac", str(source)], check=True,
            )
            plan = {"version":1, "clips":{"fixture":{
                "file":source.name, "mute":[[1, 1.6]],
                "ambience":[{"start":1, "end":1.6, "donor_start":2.7, "fade":0.04}],
            }}, "segments":[
                {"clip":"fixture", "start":0.25, "end":2.25, "effects":[{"type":"look","preset":"mono"}]},
                {"clip":"fixture", "start":2.25, "end":3.25, "audio":{"gain_db":-2}},
            ], "audio_joins":[{"after_segment":0,"fade":0.04}]}
            plan_path = root / "plan.json"
            plan_path.write_text(json.dumps(plan))
            output = root / "result.mp4"
            command = [sys.executable, "-B", str(CLI), "render", str(plan_path), "--size", "160x96",
                       "--fps", "24", "--output", str(output)]
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            frame_count = subprocess.check_output(
                ["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames", "-show_entries",
                 "stream=nb_read_frames", "-of", "csv=p=0", str(output)], text=True,
            )
            self.assertEqual(int(frame_count), 72)
            samples = array("h", subprocess.check_output(
                ["ffmpeg", "-v", "error", "-i", str(output), "-vn", "-ac", "1", "-ar", str(RATE),
                 "-f", "s16le", "-"],))
            if sys.byteorder == "big":
                samples.byteswap()
            self.assertGreater(tone_level(samples, .82, 1.26, 300), 1500)
            self.assertLess(tone_level(samples, .82, 1.26, 1000), 40)
            self.assertGreater(tone_level(samples, 2.2, 2.7, 300), 1000)

            reviewed = dict(plan["clips"]["fixture"])
            del reviewed["mute"]
            reviewed["direction_notes"] = [{"start": 1, "end": 1.6, "status": "closed"}]
            reviewed["direction_review"] = {"approved": [[0, 1], [1.6, 4]]}
            reviewed_plan = {**plan, "clips": {"fixture": reviewed}}
            plan_path.write_text(json.dumps(reviewed_plan))
            checked = [*command[:-1], str(root / "reviewed.mp4"), "--check-direction-audio"]
            subprocess.run(checked, check=True, capture_output=True)
            del reviewed["ambience"]
            plan_path.write_text(json.dumps(reviewed_plan))
            checked[-2] = str(root / "unprotected.mp4")
            invalid = subprocess.run(checked, capture_output=True, text=True)
            self.assertIn("needs a full ambience replacement", invalid.stderr)
            self.assertFalse(Path(checked[-2]).exists())

            plan["clips"]["fixture"]["mute"].append([2.9,3.1])
            plan_path.write_text(json.dumps(plan))
            command[-1] = str(root / "rejected.mp4")
            invalid = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(invalid.returncode, 1)
            self.assertIn("outside every mute range", invalid.stderr)
            self.assertFalse(Path(command[-1]).exists())
