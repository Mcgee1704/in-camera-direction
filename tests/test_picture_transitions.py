import json
import math
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import picture_transitions


FPS = 12
WIDTH, HEIGHT = 96, 54
SAMPLE_RATE = 48_000
FRAME_BYTES = WIDTH * HEIGHT * 3


def join(index, kind="dissolve", duration=0.25):
    return {"after_segment": index, "type": kind, "duration": duration}


class ValidationTests(unittest.TestCase):
    def test_accepts_unsorted_join_subset_and_keeps_boundary_order(self):
        joins = picture_transitions.validate_picture_joins(
            [1, 1, 1, 1], FPS, [join(2, "wipe_left"), join(0)],
        )
        self.assertEqual([item.after_segment for item in joins], [0, 2])
        self.assertEqual([item.frames for item in joins], [3, 3])

    def test_rejects_malformed_transition_descriptions(self):
        for joins in (
            {}, None, [join(False)], [join(3)], [join(0), join(0)],
            [join(0, "fade;negate")], [join(0, "dissolve", True)],
            [join(0, duration=math.nan)], [join(0, duration=2.1)],
            [join(0, duration=0.08)], [join(0) | {"raw": "fade"}],
        ):
            with self.subTest(joins=joins), self.assertRaises(ValueError):
                picture_transitions.validate_picture_joins([1, 1, 1], FPS, joins)

    def test_rejects_join_that_consumes_either_adjacent_segment(self):
        for durations in ([0.25, 1], [1, 0.25]):
            with self.subTest(durations=durations), self.assertRaises(ValueError):
                picture_transitions.validate_picture_joins(durations, FPS, [join(0)])

    def test_rejects_adjacent_joins_overlapping_inside_middle_segment(self):
        with self.assertRaisesRegex(ValueError, "overlap.*segment"):
            picture_transitions.validate_picture_joins(
                [1, 5 / FPS, 1], FPS, [join(0), join(1)],
            )


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
class RenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.work.cleanup)
        cls.folder = Path(cls.work.name)
        cls.pieces = []
        test_specs = (("red", 0.1), ("blue", 0.2), ("lime", -0.2), ("white", 0.3))
        for index, (color, level) in enumerate(test_specs):
            output = cls.folder / f"{index}.mkv"
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                f"color=c={color}:s={WIDTH}x{HEIGHT}:r={FPS}:d=1",
                "-f", "lavfi", "-i", f"aevalsrc={level}|{level}:s={SAMPLE_RATE}:d=1",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", output,
            ], check=True)
            cls.pieces.append(output)

    def test_dissolve_and_wipe_with_hard_cut_between_keep_picture_and_audio_aligned(self):
        output = self.folder / "nonadjacent.mkv"
        picture_transitions.render_picture_joins(
            self.pieces, [1] * 4, FPS,
            [join(0, duration=4 / FPS), join(2, "wipe_left")], output,
        )
        video = self.read_video(output)
        self.assertEqual(len(video), 41)
        red, green, blue = self.pixel(video[10])
        self.assertTrue(90 < red < 160 and green < 25 and 90 < blue < 160)
        self.assertGreater(self.pixel(video[19])[2], 220)
        self.assertGreater(self.pixel(video[20])[1], 220)
        self.assertLess(self.pixel(video[20])[0], 25)
        left = self.pixel(video[30], x=4)
        right = self.pixel(video[30], x=WIDTH - 5)
        self.assertGreater(abs(left[0] - right[0]), 190)

        pcm = self.read_audio(output)
        self.assertEqual(len(pcm) // 4, 41 * SAMPLE_RATE // FPS)
        self.assertAlmostEqual(self.sample(pcm, 8), 3276, delta=16)
        self.assertAlmostEqual(self.sample(pcm, 10), 4915, delta=16)
        self.assertAlmostEqual(self.sample(pcm, 12), 6554, delta=16)
        self.assertAlmostEqual(self.sample(pcm, 20), -6554, delta=16)
        self.assertAlmostEqual(self.sample(pcm, 30.5), 1638, delta=16)
        self.assertAlmostEqual(self.sample(pcm, 32), 9830, delta=16)

    def test_withheld_outgoing_audio_cannot_enter_export_through_crossfade(self):
        # The two originals differ only in the outgoing quarter-second overlap.
        changed = self.folder / "marked-tail.mkv"
        subprocess.run([
            "ffmpeg", "-v", "error", "-i", self.pieces[0], "-f", "lavfi", "-i",
            f"aevalsrc='if(lt(n,36000),0.1,-0.5)':s={SAMPLE_RATE}:d=1:c=stereo",
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "pcm_s16le", changed,
        ], check=True)
        boundary = 36000 * 4
        baseline = self.read_audio(self.pieces[0])
        marked = self.read_audio(changed)
        self.assertEqual(baseline[:boundary], marked[:boundary])
        self.assertNotEqual(baseline[boundary:], marked[boundary:])
        cli = Path(__file__).resolve().parents[1] / "scripts/video_script_injection.py"
        for protected in (False, True):
            rendered = []
            for source in (self.pieces[0], changed):
                plan = {
                    "version": 1,
                    "clips": {"a": {"file": str(source), "mute": [[.75, 1]] if protected else []},
                              "b": {"file": str(self.pieces[1]), "mute": []}},
                    "segments": [{"clip": clip, "start": 0, "end": 1} for clip in ("a", "b")],
                    "picture_joins": [join(0)],
                }
                path = self.folder / f"privacy-{protected}-{source.stem}.json"
                path.write_text(json.dumps(plan))
                output = path.with_suffix(".mp4")
                subprocess.run([sys.executable, cli, "render", path, "--size", f"{WIDTH}x{HEIGHT}",
                                "--fps", str(FPS), "--output", output], check=True, stdout=subprocess.DEVNULL)
                rendered.append(self.read_audio(output))
            if protected:
                self.assertEqual(*rendered)
                self.assertGreater(self.sample(rendered[0], 11), 1000)
            else:
                self.assertNotEqual(rendered[0][boundary:SAMPLE_RATE * 4], rendered[1][boundary:SAMPLE_RATE * 4])

    def test_hard_cut_fades_between_overlaps_dip_to_silence_at_the_correct_sample(self):
        output = self.folder / "mixed.mkv"
        joins = [join(0), join(2)]
        picture_transitions.render_picture_joins(
            self.pieces, [1] * 4, FPS, joins, output,
            audio_joins=[{"after_segment": 1, "fade": 0.1}],
        )
        pcm = self.read_audio(output)
        boundary = 84_000  # two full seconds minus the first three-frame overlap
        for sample, expected in [(boundary - 4800, 6554), (boundary - 2400, 3277),
                                 (boundary - 1, 0), (boundary, 0), (boundary + 2400, -3277)]:
            self.assertAlmostEqual(struct.unpack_from("<h", pcm, sample * 4)[0], expected, delta=8)
        self.assertEqual(len(pcm) // 4, 168_000)
        for fades in ([{"after_segment": 0, "fade": 0.1}], [{"after_segment": 1, "fade": 0.5}]):
            with self.assertRaisesRegex(ValueError, "overlap"):
                picture_transitions.render_picture_joins(
                    self.pieces, [1, 0.6, 1, 1], FPS, joins, self.folder / "conflict.mkv",
                    audio_joins=fades,
                )

    def test_adjacent_joins_shorten_by_the_sum_of_their_overlaps(self):
        output = self.folder / "adjacent.mkv"
        picture_transitions.render_picture_joins(
            self.pieces[:3], [1] * 3, FPS,
            [join(0), join(1, "wipe_down", duration=4 / FPS)], output,
        )
        self.assertEqual(len(self.read_video(output)), 29)
        self.assertEqual(len(self.read_audio(output)) // 4, 29 * SAMPLE_RATE // FPS)

    def test_fractional_audio_samples_follow_the_cumulative_picture_clock(self):
        fps = 29
        piece = self.folder / "nondivisor.mkv"
        subprocess.run([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i",
            f"color=c=red:s={WIDTH}x{HEIGHT}:r={fps}",
            "-f", "lavfi", "-i", f"aevalsrc=0.1|0.1:s={SAMPLE_RATE}",
            "-t", f"{7 / fps:.9f}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "pcm_s16le", piece,
        ], check=True)
        output = self.folder / "joined-nondivisor.mkv"
        picture_transitions.render_picture_joins(
            [piece] * 4, [7 / fps] * 4, fps,
            [join(0, duration=3 / fps), join(2, duration=3 / fps)], output,
        )
        self.assertEqual(len(self.read_video(output)), 22)
        self.assertEqual(len(self.read_audio(output)) // 4, 36_414)

    @staticmethod
    def read_video(path):
        data = subprocess.check_output([
            "ffmpeg", "-v", "error", "-i", path, "-map", "0:v:0",
            "-pix_fmt", "rgb24", "-threads", "1", "-f", "rawvideo", "-",
        ])
        return [data[offset:offset + FRAME_BYTES]
                for offset in range(0, len(data), FRAME_BYTES)]

    @staticmethod
    def pixel(frame, x=WIDTH // 2, y=HEIGHT // 2):
        index = (y * WIDTH + x) * 3
        return tuple(frame[index:index + 3])

    @staticmethod
    def read_audio(path):
        return subprocess.check_output([
            "ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0", "-f", "s16le", "-",
        ])

    @staticmethod
    def sample(data, frame):
        sample = round(frame * SAMPLE_RATE / FPS)
        return struct.unpack_from("<h", data, sample * 4)[0]


if __name__ == "__main__":
    unittest.main()
