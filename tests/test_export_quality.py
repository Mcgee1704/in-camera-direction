import argparse
import contextlib
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.export_quality import add_verify_command, verify_export


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class ExportQualityTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.source = Path(temporary.name) / "export.mp4"

    def make_export(self, picture, audio, metadata=()):
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", picture,
            "-f", "lavfi", "-i", audio, "-t", "1.5", "-c:v", "libx264",
            "-c:a", "aac", "-movflags", "+faststart", *metadata, str(self.source),
        ], check=True)

    def test_silent_black_static_export_is_a_success_with_observations(self):
        self.make_export("color=black:s=80x48:r=20", "anullsrc=r=48000:cl=stereo")
        report = verify_export(self.source, size=(80, 48), fps=20, duration=1.5)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["decode"]["status"], "passed")
        audio = report["measurements"]["audio"]
        self.assertTrue(audio["digital_silence"])
        self.assertIsNone(audio["rms_dbfs"])
        self.assertIsNone(audio["sample_peak_dbfs"])
        self.assertEqual({issue["code"] for issue in report["warnings"]},
                         {"audio_silence", "black_picture", "still_picture"})

    def test_moving_audible_export_reports_levels_without_false_observations(self):
        self.make_export("testsrc2=s=80x48:r=20", "sine=r=48000:f=500",
                         ("-metadata", "title=freeze_start: 0"))
        report = verify_export(self.source)
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["warnings"], [])
        audio = report["measurements"]["audio"]
        self.assertIs(audio["digital_silence"], False)
        self.assertLess(audio["rms_dbfs"], audio["sample_peak_dbfs"])
        self.assertLess(audio["sample_peak_dbfs"], 0)
        self.assertEqual(report["thresholds"]["true_peak_dbfs"]["status"], "not_measured")

    def test_cli_mismatch_reports_json_and_exits_nonzero(self):
        self.make_export("testsrc2=s=80x48:r=20", "sine=r=48000:f=500")
        parser = argparse.ArgumentParser()
        add_verify_command(parser.add_subparsers(required=True))
        arguments = parser.parse_args([
            "verify-export", str(self.source), "--size", "82x48", "--fps", "30",
            "--duration", "2.0", "--duration-tolerance", "0.01",
        ])
        output = io.StringIO()
        with contextlib.redirect_stdout(output), self.assertRaises(SystemExit) as failure:
            arguments.handler(arguments)
        self.assertNotEqual(failure.exception.code, 0)
        report = json.loads(output.getvalue())
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["decode"]["status"], "passed")
        self.assertEqual({issue["field"] for issue in report["errors"]}, {"size", "fps", "duration"})

    def test_border_samples_distinguish_diagonal_edges_from_letterbox(self):
        for slope in (True, False):
            with self.subTest(slope=slope):
                edge = "8+X/12" if slope else "12"
                self.make_export(f"nullsrc=s=128x72:r=20,geq=lum='if(lt(Y,{edge}),16,180)':cb=128:cr=128",
                                 "sine=r=48000:f=500")
                report = verify_export(self.source, check_borders=True)
                self.assertEqual(report["status"], "passed")
                checks = report["thresholds"]["slanted_black_border"]
                self.assertEqual(len(checks["sampled_seconds"]), 8)
                warnings = [w for w in report["warnings"] if w["code"] == "slanted_black_border"]
                self.assertEqual([w["count"] for w in warnings], [8] if slope else [])
                self.source.unlink()

    def test_horizontal_bars_require_two_edges_around_visible_picture(self):
        for condition, expected in (("lt(Y,8)+gte(Y,64)", True), ("lt(Y,8)", False), ("1", False)):
            with self.subTest(condition=condition):
                self.make_export(f"nullsrc=s=128x72:r=20,geq=lum='if({condition},16,180)':cb=128:cr=128",
                                 "sine=r=48000:f=500")
                report = verify_export(self.source, check_borders=True)
                hits = [w["count"] for w in report["warnings"] if w["code"] == "horizontal_black_bars"]
                self.assertEqual(hits, [8] if expected else [])
                self.assertEqual(report["status"], "passed")
                self.source.unlink()

    def test_planned_nonblack_still_only_triggers_still_observation(self):
        self.make_export("color=red:s=80x48:r=20", "sine=r=48000:f=500")
        report = verify_export(self.source)
        self.assertEqual(report["status"], "passed")
        self.assertEqual({issue["code"] for issue in report["warnings"]}, {"still_picture"})

    def test_unavailable_detectors_do_not_replace_full_decoding(self):
        self.make_export("color=black:s=80x48:r=20", "anullsrc=r=48000:cl=stereo")
        with patch("scripts.export_quality._available_filters", return_value=set()):
            report = verify_export(self.source)
        self.assertEqual(report["decode"]["status"], "passed")
        self.assertEqual(report["thresholds"]["black_picture"]["status"], "unsupported")
        self.assertEqual(report["thresholds"]["audio_levels"]["status"], "unsupported")
        self.assertIsNone(report["measurements"]["audio"]["digital_silence"])

    def test_truncated_faststart_video_fails_full_decode(self):
        self.make_export("testsrc2=s=80x48:r=20", "sine=r=48000:f=500")
        content = self.source.read_bytes()
        self.source.write_bytes(content[:len(content) // 2])
        report = verify_export(self.source)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["decode"]["status"], "failed")
        self.assertEqual(report["errors"][0]["code"], "decode_failed")
