import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.review_context import build_packet

CLI = Path(__file__).resolve().parents[1] / "scripts" / "video_script_injection.py"


class ReviewContextTests(unittest.TestCase):
    def test_selects_only_relevant_time_and_caps_input_for_model_tiers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            frames = []
            for index in range(13):
                filename = f"{index}.jpg"
                (root / filename).write_bytes(bytes([index]))
                frames.append({"seek_seconds": index, "file": filename})
            inventory = root / "inventory.json"
            inventory.write_text(json.dumps({"version": 1, "sources": [{
                "clip": "clip-demo", "status": "ready", "duration_seconds": 13,
                "frames": frames, "file": "/private/source.mov", "encoded_size": [220, 320],
            }]}))
            transcript = root / "words.json"
            transcript.write_text(json.dumps({"words": [
                {"start": 0.1, "end": 0.2, "word": "unrelated"},
                {"start": 3.1, "end": 3.6, "word": "bridge"},
                {"start": 4.1, "end": 4.8, "word": "z" * 2800},
            ]}))
            routine = build_packet(inventory, "clip-demo", 2, 10, "describe-shot", transcript)
            focused = build_packet(inventory, "clip-demo", 2, 10, "ambiguous-direction", transcript)
            local = build_packet(inventory, "clip-demo", 2, 10, "media-check", transcript)
            self.assertEqual((len(routine["frames"]), len(focused["frames"]), len(local["frames"])), (3, 5, 0))
            self.assertEqual([item["word"] for item in routine["words"]], ["bridge"])
            self.assertTrue(routine["candidate_transcript_truncated"])
            self.assertNotIn("/private", str(focused))
            self.assertNotEqual(routine["context_sha256"], focused["context_sha256"])
            self.assertEqual(routine, build_packet(inventory, "clip-demo", 2, 10, "describe-shot", transcript))
            (root / routine["frames"][0]["evidence_file"]).write_bytes(b"changed")
            self.assertNotEqual(routine["context_sha256"],
                                build_packet(inventory, "clip-demo", 2, 10, "describe-shot", transcript)["context_sha256"])


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg needed")
class InspectCommandTests(unittest.TestCase):
    def test_inventory_survives_broken_sources_and_writes_real_samples(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            footage = root / "media"
            footage.mkdir()
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x96:r=24:d=1",
                 "-threads", "1", "-c:v", "libx264", str(footage / "clip.mp4")], check=True,
            )
            (footage / "not-a-video.mp4").write_bytes(b"broken")
            (footage / "native.insv").write_bytes(b"needs stitching")
            (footage / "symlink.mp4").symlink_to(footage / "clip.mp4")
            evidence = root / "evidence"
            subprocess.run([sys.executable, "-B", str(CLI), "inspect", str(footage), "--output",
                            str(evidence), "--frames-per-clip", "2"], check=True, capture_output=True)
            data = json.loads((evidence / "inventory.json").read_text())
            self.assertEqual([row["status"] for row in data["sources"]], ["ready", "needs_stitching", "unreadable"])
            first = data["sources"][0]
            self.assertEqual(first["file"], "clip.mp4")
            self.assertEqual(first["encoded_size"], [160, 96])
            self.assertEqual([frame["seek_seconds"] for frame in first["frames"]], [0.25, 0.75])
            for frame in first["frames"]:
                self.assertEqual((evidence / frame["file"]).read_bytes()[:2], b"\xff\xd8")
