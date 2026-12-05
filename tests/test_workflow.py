from array import array
import json
import math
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

    def test_unmatched_closing_marker_bounds_the_uncertain_prefix(self):
        notes = vsi.find_notes(transcript("earlier", "end", "cue", "left", "end",
                                          "maybe", "private", "end", "public"), "cue", "end")
        self.assertEqual([(n["status"], n["start"], n["end"]) for n in notes],
                         [("missing_open", 0, .5), ("closed", .5, 1.25), ("missing_open", 1.25, 2)])
        self.assertEqual(notes[-1]["text"], "")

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


    def test_missing_end_marker_infers_resumption_after_a_pause(self):
        data = transcript(
            "Regie", "an.", "Halte", "den", "Turm", "mittig.",
            "Und", "hier", "geht", "unser", "Spaziergang", "weiter.",
        )
        for word in data["words"][6:]:
            word["start"] += 0.5
            word["end"] += 0.5
        notes = vsi.find_notes(data, "Regie an", "Film ab")
        self.assertEqual(notes, [{
            "start": 0.0, "end": 1.5, "text": "Halte den Turm mittig.",
            "status": "inferred", "resumes_at": 2.0,
        }])

    def test_resumption_phrase_inside_a_single_instruction_stays_open(self):
        data = transcript(
            "Regie", "an.", "Sag", "dann:", "Und", "hier", "geht",
            "unser", "Spaziergang", "weiter.",
        )
        for word in data["words"][4:]:
            word["start"] += 0.5
            word["end"] += 0.5
        self.assertEqual(vsi.find_notes(data, "Regie an", "Film ab")[0]["status"], "unclosed")

    def test_exact_closing_marker_takes_priority_over_a_possible_resumption(self):
        data = transcript(
            "Regie", "an.", "Halte", "den", "Turm", "mittig.",
            "Und", "hier", "geht", "unser", "Spaziergang", "weiter.",
            "Film", "ab.",
        )
        for word in data["words"][6:]:
            word["start"] += 0.5
            word["end"] += 0.5
        self.assertEqual(vsi.find_notes(data, "Regie an", "Film ab")[0]["status"], "closed")

    def test_marker_tail_extends_to_a_nearby_measured_pause(self):
        self.assertAlmostEqual(vsi.mute_end(7.45, [(7.55, 7.96)], 9.0), 7.63)

    def test_marker_tail_is_not_extended_if_there_is_no_nearby_pause(self):
        self.assertEqual(vsi.mute_end(7.45, [(8.0, 8.5)], 9.0), 7.45)

    def test_inferred_tail_stops_before_the_resume_word(self):
        self.assertAlmostEqual(vsi.mute_end(6.51, [(6.56, 6.80)], 9.0, resumes_at=6.60), 6.60)

    def test_marker_tail_never_passes_the_next_sound_in_a_short_pause(self):
        self.assertAlmostEqual(vsi.mute_end(7.45, [(7.47, 7.55)], 9.0), 7.535)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class RenderTests(unittest.TestCase):
    def test_long_microphone_preroll_uses_first_matroska_video_packet(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            source = folder / "interview.mkv"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=24:d=1",
                            "-f", "lavfi", "-i", "sine=r=48000:d=7", "-vf", "setpts=PTS+6/TB",
                            "-fps_mode", "passthrough", "-c:v", "libx264", "-c:a", "pcm_s16le", source], check=True)
            duration, video, _ = vsi.probe_media(source)
            self.assertAlmostEqual(duration, 7, places=2)
            self.assertAlmostEqual(video["start_offset_seconds"], 6, places=2)
            plan, movie = folder / "plan.json", folder / "cut.mp4"
            plan.write_text(json.dumps({"version": 1, "delivery": {"output_size": [160, 90], "fps": 24},
                "clips": {"a": {"file": source.name, "mute": [[5.25, 6]]}},
                "segments": [{"clip": "a", "start": 5.5, "end": 6.5}]}))
            subprocess.run([sys.executable, CLI, "render", plan, "--output", movie], check=True)
            frames = subprocess.check_output(["ffmpeg", "-v", "error", "-i", movie, "-an", "-pix_fmt", "gray",
                                              "-f", "rawvideo", "-"])
            pixels = 160 * 90
            self.assertEqual(len(frames), 24 * pixels)
            self.assertLessEqual(max(frames[:12 * pixels]), 3)
            self.assertGreater(max(frames[12 * pixels:13 * pixels]), 128)
            samples = array("h", subprocess.check_output(["ffmpeg", "-v", "error", "-i", movie, "-vn",
                            "-ac", "1", "-ar", "48000", "-f", "s16le", "-"]))
            self.assertEqual(max(map(abs, samples[2400:21600])), 0)
            self.assertGreater(max(map(abs, samples[26400:45600])), 1000)

    def test_audio_before_first_picture_survives_trim_and_fractional_split(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            source = folder / "late.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=24:d=1",
                            "-f", "lavfi", "-i", "sine=r=48000:d=1.5", "-vf", "setpts=PTS+0.5/TB",
                            "-fps_mode", "passthrough", "-c:v", "libx264", "-c:a", "aac", source], check=True)
            def samples(path):
                return array("h", subprocess.check_output(["ffmpeg", "-v", "error", "-i", path,
                             "-vn", "-ac", "1", "-ar", "48000", "-f", "s16le", "-"]))

            original = samples(source)
            for label, edges in [("single", [.13, 1.38]), ("split", [.13, .342, 1.38])]:
                with self.subTest(label=label):
                    plan, movie = folder / f"{label}.json", folder / f"{label}.mp4"
                    plan.write_text(json.dumps({"version": 1, "delivery": {"output_size": [160, 90], "fps": 24},
                        "clips": {"a": {"file": source.name, "mute": [[.33, .43]]}}, "segments": [
                            {"clip": "a", "start": a, "end": b} for a, b in zip(edges, edges[1:])]}))
                    subprocess.run([sys.executable, CLI, "render", plan, "--output", movie], check=True)
                    pixels = subprocess.check_output(["ffmpeg", "-v", "error", "-i", movie, "-an",
                                                       "-pix_fmt", "gray", "-f", "rawvideo", "-"])
                    frame = 160 * 90
                    self.assertEqual(len(pixels), 30 * frame)
                    self.assertLessEqual(max(pixels[:9 * frame]), 3)
                    self.assertGreater(max(pixels[9 * frame:10 * frame]), 128)
                    rendered = samples(movie)
                    self.assertLessEqual(max(map(abs, rendered[11040:12960])), 8)
                    for i in (2400, 28800):
                        a = original[6240 + i:6240 + i + 4800]
                        b = rendered[i:i + 4800]
                        norm = math.sqrt(sum(v * v for v in a) * sum(v * v for v in b))
                        self.assertGreater(sum(v * w for v, w in zip(a, b)) / norm, .99)

    def test_off_grid_tail_starts_on_cut_and_reaches_end_of_file(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            source = folder / "take.mkv"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=24:d=2",
                            "-f", "lavfi", "-i", "sine=r=48000:d=2", "-c:v", "libx264",
                            "-c:a", "pcm_s16le", source], check=True)
            plan = folder / "edit.json"
            plan.write_text(json.dumps({"version": 1, "delivery": {"output_size": [160, 90], "fps": 24},
                                        "clips": {"a": {"file": source.name, "mute": []}}, "segments": [
                                            {"clip": "a", "start": 0, "end": 1},
                                            {"clip": "a", "start": 1.8, "end": 2}]}))
            movie = folder / "film.mp4"
            subprocess.run([sys.executable, CLI, "render", plan, "--output", movie], check=True)
            info = json.loads(subprocess.check_output([
                "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames", "-show_streams",
                "-show_entries", "stream=time_base,avg_frame_rate:frame=pts", "-of", "json", movie]))
            stream, = info["streams"]
            self.assertEqual(stream["avg_frame_rate"], "24/1")
            numerator, denominator = map(int, stream["time_base"].split("/"))
            self.assertEqual([frame["pts"] * numerator * 24 for frame in info["frames"]],
                             [i * denominator for i in range(29)])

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
                    "-metadata:s:v:0", "handler_name=private-camera-marker",
                    "-metadata", "comment=private-operator-marker", "-c:v", "libx264", str(path),
                ], check=True)
                self.assertIn(b"private-camera-marker", path.read_bytes())
            plan, output = folder / "plan.json", folder / "cut.mp4"
            subprocess.run([
                sys.executable, str(CLI), "prepare", "--output", str(plan),
                "--clip", str(first), "-", "--clip", str(second), "-",
            ], check=True)
            edit = json.loads(plan.read_text())
            edit["delivery"] = {"version": 1, "output_size": [160, 90], "fps": 25}
            edit["segments"].reverse()
            plan.write_text(json.dumps(edit))
            subprocess.run([
                sys.executable, str(CLI), "render", str(plan), "--output", str(output),
                "--size", "160x90", "--fps", "25",
            ], check=True)
            self.assertNotIn(b"private-camera-marker", output.read_bytes())
            self.assertNotIn(b"private-operator-marker", output.read_bytes())
            for position, channel in [(0.25, 2), (1.25, 0)]:
                rgb = subprocess.check_output([
                    "ffmpeg", "-v", "error", "-ss", str(position), "-i", str(output),
                    "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
                ])
                self.assertGreater(rgb[channel], 200)
                self.assertLess(rgb[2 - channel], 20)
