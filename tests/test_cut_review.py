import json
from pathlib import Path
from scripts.cut_review import compare_picture_frames
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class CutReviewTests(unittest.TestCase):
    def test_detects_subframe_timing_change_in_variable_rate_footage(self):
        with tempfile.TemporaryDirectory() as directory:
            versions = []
            for delay_ms in (0, 5):
                path = Path(directory) / f"delay-{delay_ms}.mkv"
                subprocess.run([
                    "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=96x64:r=25:d=1",
                    "-vf", f"settb=1/1000,setpts='PTS+{delay_ms}*eq(N,14)'",
                    "-fps_mode", "passthrough", "-enc_time_base", "1:1000", "-c:v", "ffv1", str(path),
                ], check=True)
                versions.append(path)
            self.assertTrue(compare_picture_frames(*versions, 0, 0, 12)["identical"])
            result = compare_picture_frames(*versions, 0, 0, 25)
            self.assertEqual(result["frames"], [25, 25])
            self.assertFalse(result["identical"])

    def test_landscape_cover_fills_portrait_and_uses_crop_anchor(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "landscape.mkv"
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x64:r=24:d=1",
                "-f", "lavfi", "-i", "color=blue:s=64x64:r=24:d=1",
                "-filter_complex", "hstack", "-c:v", "ffv1", "-threads", "1", str(source),
            ], check=True)
            for name, anchor, at, channel in (("left", 0, .1, 0), ("right", 1, .1, 2), ("move", 0, .9, 2)):
                plan = root / f"{name}.json"
                output = root / f"{name}.mp4"
                segment = {"clip": "a", "start": 0, "end": 1, "fit": "cover", "crop_anchor": [anchor, .5]}
                if name == "move":
                    segment["crop_keyframes"] = [{"time": .75, "anchor": [1, .5]}]
                plan.write_text(json.dumps({"version": 1, "clips": {"a": {"file": source.name}},
                                            "segments": [segment]}))
                subprocess.run([
                    sys.executable, str(ROOT / "scripts/video_script_injection.py"), "render",
                    str(plan), "--size", "48x84", "--fps", "24", "--output", str(output),
                ], check=True, capture_output=True)
                pixels = subprocess.check_output([
                    "ffmpeg", "-v", "error", "-ss", str(at), "-i", str(output), "-frames:v", "1",
                    "-f", "rawvideo", "-pix_fmt", "rgb24", "-threads", "1", "-",
                ])
                for row in (0, 42, 83):
                    self.assertGreater(pixels[(row * 48 + 24) * 3 + channel], 180)

    def test_revision_requires_identical_protected_frames_and_audio(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, color in (("a", "blue"), ("b", "green")):
                subprocess.run([
                    "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x96:r=24:d=1",
                    "-f", "lavfi", "-i", f"color={color}:s=64x96:r=24:d=1",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=2",
                    "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
                    "-map", "[v]", "-map", "2:a", "-c:v", "ffv1", "-threads", "1",
                    "-c:a", "pcm_s16le", str(root / f"{name}.mkv"),
                ], check=True)
            for name, bounds, expected in (("protected", (0, 1), True), ("changed", (1, 2), False)):
                with self.subTest(name=name):
                    out = root / name
                    result = subprocess.run([
                        sys.executable, str(ROOT / "scripts/video_script_injection.py"), "review-cuts",
                        str(root / "a.mkv"), str(root / "b.mkv"), "--match-audio",
                        "--protect-video", *map(str, bounds), "--cover", "1.5", "--output", str(out),
                        "--protect-frames", "0", "6", "18",
                    ], capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0 if expected else 1, result.stderr)
                    report = json.loads((out / "review.json").read_text())
                    self.assertEqual(report["ok"], expected)
                    self.assertEqual(report["protected_picture"][0]["frames"], [24, 24])
                    self.assertTrue(report["protected_picture"][1]["identical"])
                    self.assertTrue(report["decoded_first_audio_identical"])
                    self.assertEqual(report["editorial_review"], "pending")
                    self.assertTrue((out / "A-cover-1.jpg").is_file())
