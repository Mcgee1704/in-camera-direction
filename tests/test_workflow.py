import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import video_script_injection as vsi

CLI = Path(__file__).resolve().parents[1] / "scripts" / "video_script_injection.py"


def transcript(*tokens):
    return {"words": [
        {"word": token, "start": index / 4, "end": (index + 1) / 4}
        for index, token in enumerate(tokens)
    ]}


class DirectionTests(unittest.TestCase):
    def test_exact_markers_preserve_the_words_and_span(self):
        notes = vsi.find_notes(transcript(
            "Welcome.", "Direction", "on!", "Keep", "the", "tower.",
            "Back", "to", "filming!", "Hello."
        ), "direction on", "back to filming")
        self.assertEqual(notes, [
            {"start": 0.25, "end": 2.25, "text": "Keep the tower.", "status": "closed"},
        ])

    def test_later_start_does_not_close_an_unfinished_note(self):
        notes = vsi.find_notes(transcript(
            "Direction", "on", "Look", "up", "Direction", "on", "Show", "the", "cat",
            "Back", "to", "filming"
        ), "direction on", "back to filming")
        self.assertEqual([(n["status"], n["end"]) for n in notes],
                         [("unclosed", None), ("closed", 3.0)])

    def test_plain_vlog_has_no_direction_spans(self):
        self.assertEqual(vsi.find_notes(transcript("Welcome", "to", "town."),
                                       "direction on", "back to filming"), [])

    def test_custom_markers_match_case_and_punctuation(self):
        notes = vsi.find_notes(transcript("ROLL,", "NOTE.", "Bridge.", "CUT", "NOTE!"),
                               "roll note", "cut note")
        self.assertEqual(notes[0]["text"], "Bridge.")

    def test_markers_cannot_join_words_across_a_long_pause(self):
        data = {"words": [{"word": "Direction", "start": 0.0, "end": 0.3},
                          {"word": "on", "start": 4.0, "end": 4.2}]}
        self.assertEqual(vsi.find_notes(data, "direction on", "back to filming"), [])


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class RenderTests(unittest.TestCase):
    def test_cli_mutes_direction_audio_and_retains_picture(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            source, evidence, plan, output = (
                folder / name for name in ("source.mp4", "evidence.json", "plan.json", "cut.mp4")
            )
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=30:d=3",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=3",
                "-c:v", "libx264", "-c:a", "aac", str(source),
            ], check=True)
            data = transcript("Hi", "there", "friend", "today", "Direction", "on",
                              "Bridge", "Back", "to", "filming", "Welcome")
            evidence.write_text(json.dumps(data))
            subprocess.run([
                sys.executable, str(CLI), "prepare", "--output", str(plan),
                "--clip", str(source), str(evidence),
            ], check=True)
            subprocess.run([
                sys.executable, str(CLI), "render", str(plan), "--output", str(output),
                "--size", "160x90",
            ], check=True)
            duration = float(subprocess.check_output([
                "ffprobe", "-v", "error", "-show_entries", "stream=duration",
                "-select_streams", "v:0", "-of", "csv=p=0", str(output),
            ]))
            self.assertAlmostEqual(duration, 3.0, places=1)
            for start, is_silent in [(0.3, False), (1.3, True), (2.65, False)]:
                pcm = subprocess.check_output([
                    "ffmpeg", "-v", "error", "-ss", str(start), "-i", str(output),
                    "-t", "0.15", "-vn", "-f", "s16le", "-acodec", "pcm_s16le", "-",
                ])
                peak = max(abs(int.from_bytes(pcm[i:i + 2], "little", signed=True))
                           for i in range(0, len(pcm), 2))
                self.assertEqual(peak < 50, is_silent)

    def test_multi_clip_render_supports_silent_footage_and_new_shot_order(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            first, second = folder / "first.mp4", folder / "second.mp4"
            for path, color in [(first, "red"), (second, "blue")]:
                subprocess.run([
                    "ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color={color}:s=160x90:d=1",
                    "-c:v", "libx264", str(path),
                ], check=True)
            plan, output = folder / "plan.json", folder / "cut.mp4"
            subprocess.run([
                sys.executable, str(CLI), "prepare", "--output", str(plan),
                "--clip", str(first), "-", "--clip", str(second), "-",
            ], check=True)
            edit = json.loads(plan.read_text())
            edit["segments"].reverse()
            plan.write_text(json.dumps(edit))
            subprocess.run([
                sys.executable, str(CLI), "render", str(plan), "--output", str(output),
                "--size", "160x90", "--fps", "25",
            ], check=True)
            for position, channel in [(0.25, 2), (1.25, 0)]:
                rgb = subprocess.check_output([
                    "ffmpeg", "-v", "error", "-ss", str(position), "-i", str(output),
                    "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
                ])
                self.assertGreater(rgb[channel], 200)
                self.assertLess(rgb[2 - channel], 20)
