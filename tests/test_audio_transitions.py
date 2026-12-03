import shutil
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from scripts.audio_transitions import join_audio, validate_audio_joins


RATE = 48_000


class JoinValidationTests(unittest.TestCase):
    def test_exact_sample_clock_uses_cumulative_offsets(self):
        segments = validate_audio_joins([1 / 29] * 100, [])
        self.assertEqual(sum(segment.frames for segment in segments), round(100 * RATE / 29))

    def test_rejects_bad_join_fields_and_missing_or_overlapping_edges(self):
        for joins in (
            [{"after_segment": False, "fade": .01}],
            [{"after_segment": 1.0, "fade": .01}],
            [{"after_segment": 2, "fade": .01}],
            [{"after_segment": 0, "fade": .01, "extra": 1}],
            [{"after_segment": 0, "fade": "0.01"}],
            [{"after_segment": 0, "fade": float("inf")}],
            [{"after_segment": 0, "fade": .01}, {"after_segment": 0, "fade": .01}],
            [{"after_segment": 0, "fade": .04}, {"after_segment": 1, "fade": .03}],
        ):
            with self.subTest(joins=joins):
                with self.assertRaises(ValueError):
                    validate_audio_joins([.1, .05, .1], joins)


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
class JoinAudioTests(unittest.TestCase):
    def test_short_cut_edge_fades_preserve_timing_and_unaffected_samples(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            a, b, c = [root / f"{index}.wav" for index in range(3)]
            for source, value in ((a, 12_000), (b, -12_000), (c, 5_000)):
                with wave.open(str(source), "wb") as track:
                    track.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
                    track.writeframes(struct.pack("<hh", value, value) * RATE)
            output = root / "join.wav"
            join_audio([a, b, c], [.1, .2, .15], [{"after_segment": 0, "fade": .02}], output)
            with wave.open(str(output), "rb") as track:
                self.assertEqual(track.getframerate(), RATE)
                self.assertEqual(track.getnchannels(), 2)
                self.assertEqual(track.getnframes(), 21_600)
                signal = [left for left, _ in struct.iter_unpack("<hh", track.readframes(21_600))]
            self.assertEqual(signal[:3_840], [12_000] * 3_840)
            self.assertGreater(signal[4_320], 3_000)
            self.assertLess(signal[4_320], 9_000)
            self.assertEqual(signal[4_799:4_801], [0, 0])
            self.assertLess(signal[5_280], -3_000)
            self.assertGreater(signal[5_280], -9_000)
            self.assertEqual(signal[5_760:14_400], [-12_000] * 8_640)
            self.assertEqual(signal[14_400:], [5_000] * 7_200)
