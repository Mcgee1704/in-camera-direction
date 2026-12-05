import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.editorial_cut import scene_frames
from scripts.review_context import build_packet

CLI = Path(__file__).resolve().parents[1] / "scripts" / "video_script_injection.py"


class ReviewContextTests(unittest.TestCase):
    def test_review_packet_verifies_bound_transcript_before_export(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inventory, transcript, output = (root / name for name in ("inventory.json", "words.json", "packet.json"))
            source = {"clip": "demo", "status": "ready", "duration_seconds": 2, "frames": []}
            word = {"start": 0.1, "end": 0.5, "word": "sample"}
            transcript.write_text(json.dumps({"source_hash": "a" * 64, "words": [word]}))
            command = [sys.executable, CLI, "review-packet", inventory, "--clip", "demo",
                       "--start", "0", "--end", "1", "--task", "speech-boundary", "--hosted-only",
                       "--transcript", transcript, "--output", output]
            for expected, checksum in ((False, None), (False, "b" * 64), (True, "a" * 64)):
                if checksum:
                    source["sha256"] = checksum
                inventory.write_text(json.dumps({"version": 1, "sources": [source]}))
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertEqual(result.returncode == 0, expected, result.stderr)
                self.assertEqual(output.exists(), expected)
                if expected:
                    self.assertEqual(json.loads(output.read_text())["words"], [word])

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

    def test_delayed_picture_samples_report_decoded_frame_times(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            footage, evidence = root / "media", root / "evidence"
            footage.mkdir()
            source = footage / "interview.mkv"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x96:r=4:d=1.5",
                            "-f", "lavfi", "-i", "sine=d=2.5", "-vf", "setpts=PTS+1/TB",
                            "-fps_mode", "passthrough", "-c:v", "libx264", "-c:a", "pcm_s16le", source], check=True)
            subprocess.run([sys.executable, CLI, "inspect", footage, "--output", evidence, "--frames-per-clip", "2"],
                           check=True, capture_output=True)
            inventory = evidence / "inventory.json"
            row, = json.loads(inventory.read_bytes())["sources"]
            self.assertEqual(row["picture_start_seconds"], 1)
            self.assertEqual([f["requested_seconds"] for f in row["frames"]], [1.375, 2.125])
            self.assertEqual([f["seek_seconds"] for f in row["frames"]], [1.5, 2.25])
            for frame, index in zip(row["frames"], (2, 5)):
                reference = subprocess.check_output(["ffmpeg", "-v", "error", "-i", source, "-map", "0:v:0",
                    "-vf", f"select=eq(n\\,{index}),scale=384:384:force_original_aspect_ratio=decrease",
                    "-frames:v", "1", "-q:v", "4", "-c:v", "mjpeg", "-f", "image2pipe", "-"])
                self.assertEqual((evidence / frame["file"]).read_bytes(), reference)
            self.assertEqual(build_packet(inventory, row["clip"], 0, 1, "describe-shot")["frames"], [])
            self.assertEqual(scene_frames(root, row, source, 1.1, 1.2), [])
            frames = scene_frames(root, row, source, 1.1, 1.45)
            self.assertEqual([f["seek_seconds"] for f in frames], [1.25])

    def test_transport_stream_with_nonzero_origin_and_frame_gap(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            media, evidence = root / "media", root / "evidence"
            media.mkdir()
            source = media / "vlog.mts"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x96:r=25:d=2",
                            "-vf", "select='lt(n,12)+gte(n,32)'", "-fps_mode", "vfr", "-c:v", "libx264",
                            "-output_ts_offset", "10", "-f", "mpegts", source], check=True)
            subprocess.run([sys.executable, CLI, "inspect", media, "--output", evidence, "--frames-per-clip", "5"],
                           check=True, capture_output=True)
            row, = json.loads((evidence / "inventory.json").read_bytes())["sources"]
            self.assertEqual([f["seek_seconds"] for f in row["frames"]], [.2, 1.28, 1.4, 1.8])
            self.assertNotIn("missing_frame_seeks", row)
