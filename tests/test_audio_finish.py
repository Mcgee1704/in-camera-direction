import math
import shutil
import struct
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

from scripts.audio_finish import repair_track, tone_filters, validate_replacements


RATE = 48_000


def ambience(frame):
    return (
        round(1500 * math.sin(2 * math.pi * 240 * frame / RATE)),
        round(1100 * math.sin(2 * math.pi * 370 * frame / RATE)),
    )


class ReplacementValidationTests(unittest.TestCase):
    def test_conflicting_donor_or_repair_intervals_are_rejected(self):
        examples = [
            # The first donor encloses the shorter second donor and reaches the third repair.
            [{"start": .1, "end": .6, "donor_start": 1.0},
             {"start": .7, "end": .8, "donor_start": 1.1},
             {"start": 1.4, "end": 1.5, "donor_start": 1.8}],
            [{"start": .2, "end": .4, "donor_start": .3}],
            [{"start": .2, "end": .4, "donor_start": .5, "fade": .06}],
            [
                {"start": .2, "end": .4, "donor_start": .8},
                {"start": .85, "end": .95, "donor_start": .5},
            ],
            [
                {"start": .2, "end": .4, "donor_start": 1.0, "fade": .03},
                {"start": .43, "end": .6, "donor_start": 1.5, "fade": .02},
            ],
        ]
        for replacements in examples:
            with self.subTest(replacements=replacements):
                with self.assertRaisesRegex(ValueError, "overlap"):
                    validate_replacements(2.0, replacements)

    def test_invalid_times_and_keys_are_rejected(self):
        for changes in (
            {"start": False}, {"end": float("nan")}, {"start": .6},
            {"donor_start": -.1}, {"donor_start": 1.9}, {"fade": -.1},
            {"fade": .3}, {"donor_gain_db": True}, {"donor_gain_db": 13}, {"gain": 4}, {"end": "0.5"}, {"end": 10 ** 400},
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    validate_replacements(2.0, [
                        {"start": .25, "end": .5, "donor_start": 1.0} | changes,
                    ])


class ToneValidationTests(unittest.TestCase):
    def test_tone_controls_only_accept_bounded_numeric_values(self):
        examples = (
            None, {"gain_db": "-6"}, {"gain_db": "0,anull"}, {"gain_db": False},
            {"gain_db": 13}, {"gain_db": -31}, {"gain_db": 10 ** 400},
            {"highpass_hz": 19}, {"lowpass_hz": 24_000}, {"lowpass_hz": float("inf")},
            {"highpass_hz": 300, "lowpass_hz": 100}, {"filter": "silenceremove"},
        )
        for settings in examples:
            with self.subTest(settings=settings):
                with self.assertRaises(ValueError):
                    tone_filters(settings)
        self.assertEqual(tone_filters({}), ())


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
class RepairTrackTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.source = Path(temporary.name) / "original.wav"
        self.output = Path(temporary.name) / "repaired.wav"

    def write_source(self, frames):
        with wave.open(str(self.source), "wb") as track:
            track.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
            track.writeframes(b"".join(struct.pack("<hh", *frame) for frame in frames))

    def read_output(self):
        with wave.open(str(self.output), "rb") as track:
            self.assertEqual((track.getnchannels(), track.getsampwidth(), track.getframerate()),
                             (2, 2, RATE))
            return list(struct.iter_unpack("<hh", track.readframes(track.getnframes())))

    def test_fades_preserve_untouched_audio_and_exclude_every_note_sample(self):
        start, end, donor = RATE // 4, RATE // 2, RATE
        fade = RATE // 40
        frames = [ambience(frame) for frame in range(RATE * 2)]
        for frame in range(start, end):
            marker = round(20_000 * math.cos(2 * math.pi * 1234 * frame / RATE))
            frames[frame] = (frames[frame][0] + marker, frames[frame][1] + marker)
        self.write_source(frames)
        repair_track(self.source, 2.0, [
            {"start": .25, "end": .5, "donor_start": 1.0, "fade": .025},
        ], self.output)
        repaired = self.read_output()
        self.assertEqual(len(repaired), len(frames))
        self.assertEqual(repaired[:start - fade], frames[:start - fade])
        self.assertEqual(repaired[end + fade:], frames[end + fade:])
        self.assertNotEqual(repaired[start - fade:start], frames[start - fade:start])
        self.assertNotEqual(repaired[end:end + fade], frames[end:end + fade])
        self.assertEqual(repaired[start:end], frames[donor:donor + end - start])
        self.assertGreater(sum(abs(left) for left, _ in repaired[start:end]) / (end - start), 500)

    def test_two_repairs_read_the_same_original_room_tone(self):
        frames = [ambience(i) for i in range(RATE * 2)]
        self.write_source(frames)
        repairs = [{"start": start, "end": start + .25, "donor_start": 1, "fade": .025}
                   for start in (.25, .625)]
        repair_track(self.source, 2, repairs, self.output)
        repaired = self.read_output()
        donor = frames[RATE:RATE + RATE // 4]
        for repair in repairs:
            pos = round(repair["start"] * RATE)
            self.assertEqual(repaired[pos:pos + len(donor)], donor)
        self.assertEqual(repaired[RATE:RATE + len(donor)], donor)

    def test_donor_gain_also_scales_fades_and_leaves_original_level_intact(self):
        frames = [(1600, -800)] * RATE
        self.write_source(frames)
        repair_track(self.source, 1, [
            {"start": .25, "end": .5, "donor_start": .65, "fade": .01, "donor_gain_db": -6},
        ], self.output)
        output = self.read_output()
        scaled = tuple(round(x * 10 ** (-6 / 20)) for x in frames[0])
        self.assertEqual(output[RATE // 4:RATE // 2], [scaled] * (RATE // 4))
        self.assertEqual(output[:11520], frames[:11520])
        self.assertEqual(output[24480:], frames[24480:])
        for i in (11760, 24240):
            self.assertAlmostEqual(output[i][0], (1600 + scaled[0]) / 2, delta=2)

    def test_fractional_bounds_widen_to_contain_the_full_marked_span(self):
        frames = [ambience(frame) for frame in range(RATE)]
        self.write_source(frames)
        repair_track(self.source, 1.0, [
            {"start": (100.4 / RATE), "end": (199.6 / RATE), "donor_start": .5},
        ], self.output)
        repaired = self.read_output()
        self.assertEqual(repaired[:100], frames[:100])
        self.assertEqual(repaired[100:200], frames[RATE // 2:RATE // 2 + 100])
        self.assertEqual(repaired[200:], frames[200:])

    def test_donor_can_never_read_padding_beyond_decoded_audio(self):
        self.write_source([ambience(frame) for frame in range(RATE)])
        self.output.write_bytes(b"existing output")
        with self.assertRaisesRegex(ValueError, "decoded audio"):
            repair_track(self.source, 2.0, [
                {"start": .1, "end": .2, "donor_start": 1.0},
            ], self.output)
        self.assertEqual(self.output.read_bytes(), b"existing output")

    def test_silent_donor_is_rejected(self):
        frames = [ambience(frame) if frame < RATE // 2 else (0, 0)
                  for frame in range(RATE)]
        self.write_source(frames)
        with self.assertRaisesRegex(ValueError, "silent"):
            repair_track(self.source, 1.0, [
                {"start": .1, "end": .2, "donor_start": .75},
            ], self.output)
        self.assertFalse(self.output.exists())

    def test_short_audio_preserves_alignment_with_silence_only_at_the_tail(self):
        frames = [ambience(frame) for frame in range(RATE)]
        self.write_source(frames)
        repair_track(self.source, 1.5, [
            {"start": .1, "end": .2, "donor_start": .5},
        ], self.output)
        repaired = self.read_output()
        self.assertEqual(repaired[RATE:], [(0, 0)] * (RATE // 2))
        self.assertEqual(repaired[RATE // 5:RATE], frames[RATE // 5:])

    def test_audio_stream_start_offset_is_preserved_in_clip_time(self):
        frames = [ambience(frame) for frame in range(RATE)]
        self.write_source(frames)
        video = self.source.with_suffix(".mkv")
        subprocess.run([
            "ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i",
            "color=black:s=16x16:r=24:d=1.5", "-itsoffset", "0.25", "-i", str(self.source),
            "-c:v", "ffv1", "-c:a", "copy", str(video),
        ], check=True)
        repair_track(video, 1.5, [
            {"start": .5, "end": .6, "donor_start": .75},
        ], self.output)
        repaired = self.read_output()
        self.assertEqual(repaired[:RATE // 4], [(0, 0)] * (RATE // 4))
        self.assertEqual(repaired[RATE // 4:RATE // 2], frames[:RATE // 4])
        self.assertEqual(repaired[RATE // 2:RATE * 3 // 5], frames[RATE // 2:RATE * 3 // 5])
        self.assertEqual(repaired[RATE * 5 // 4:], [(0, 0)] * (RATE // 4))

    def test_range_gain_uses_source_time_and_exclusive_end_on_both_channels(self):
        self.write_source([(1000, -2000)] * 480)
        filters = tone_filters({"gain_ranges": [{"start": 2.002, "end": 2.006, "gain_db": -6}]}, start=2)
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(self.source), "-af", ",".join(filters),
                        str(self.output)], check=True)
        result = self.read_output()
        self.assertEqual(result, [(1000, -2000)] * 96 + [(501, -1002)] * 192 + [(1000, -2000)] * 192)

    def test_tone_filters_attenuate_out_of_band_sound_and_raise_midband_gain(self):
        frequencies = (100, 1_000, 8_000)
        signal = [round(sum(1_000 * math.sin(2 * math.pi * hz * frame / RATE)
                            for hz in frequencies)) for frame in range(RATE // 2)]
        self.write_source(list(zip(signal, signal)))
        filters = tone_filters({"gain_db": 6, "highpass_hz": 400, "lowpass_hz": 3_000})
        subprocess.run([
            "ffmpeg", "-v", "error", "-nostdin", "-i", str(self.source),
            "-af", ",".join(filters), str(self.output),
        ], check=True)
        repaired = self.read_output()
        self.assertEqual(len(repaired), len(signal))
        window_start, window_end = RATE // 5, RATE * 2 // 5
        amplitudes = []
        for hz in frequencies:
            projections = [sum(repaired[frame][0] * phase(2 * math.pi * hz * frame / RATE)
                               for frame in range(window_start, window_end))
                           for phase in (math.sin, math.cos)]
            amplitudes.append(2 * math.hypot(*projections) / (window_end - window_start))
        self.assertLess(amplitudes[0], 300)
        self.assertGreater(amplitudes[1], 1_800)
        self.assertLess(amplitudes[2], 300)
