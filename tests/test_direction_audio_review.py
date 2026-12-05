import copy
import shutil
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from scripts.audio_finish import SAMPLE_RATE, repair_track
from scripts.direction_audio_review import validate_direction_audio_review


def plan_for(clip, segments=((0, 10),)):
    return {
        "version": 1,
        "clips": {"a": clip},
        "segments": [{"clip": "a", "start": start, "end": end} for start, end in segments],
    }


def check(plan, has_audio=True):
    validate_direction_audio_review(plan, {"a": 10}, {"a": has_audio})


class DirectionAudioReviewTests(unittest.TestCase):
    def test_exact_direction_repair_preserves_approved_original_audio(self):
        check(plan_for({
            "direction_notes": [{"status": "closed", "start": 2, "end": 4}],
            "mute": [[2, 4]],
            "ambience": [{"start": 2, "end": 4, "donor_start": 6, "fade": .05}],
            "direction_review": {"approved": [[0, 2], [4, 10]]},
        }))

    def test_mixed_note_preserves_approved_fact_between_two_private_ranges(self):
        clip = {
            "direction_notes": [{"status": "closed", "start": 2, "end": 4}],
            "mute": [[2, 2.5], [3.5, 4]],
            "ambience": [
                {"start": 2, "end": 2.5, "donor_start": 6, "fade": .025},
                {"start": 3.5, "end": 4, "donor_start": 7, "fade": .025},
            ],
            "direction_review": {
                "approved": [[0, 2], [2.5, 3.5], [4, 10]],
                "notes": [{"index": 0, "decision": "mixed", "private": [[2, 2.5], [3.5, 4]]}],
            },
        }
        check(plan_for(clip))
        invalid = copy.deepcopy(clip)
        invalid["mute"] = [[2, 4]]
        with self.assertRaisesRegex(ValueError, "Mute.*approved"):
            check(plan_for(invalid))
        invalid = copy.deepcopy(clip)
        invalid["direction_review"]["approved"][1][1] = 3.0
        with self.assertRaisesRegex(ValueError, "mixed.*classify"):
            check(plan_for(invalid))
        invalid = copy.deepcopy(clip)
        invalid["ambience"] = [{"start": 2, "end": 4, "donor_start": 6}]
        with self.assertRaisesRegex(ValueError, "Ambience.*approved"):
            check(plan_for(invalid))

    def test_missing_open_needs_review_only_up_to_detected_close(self):
        clip = {"direction_notes": [{"status": "missing_open", "start": 0, "end": 4}],
                "mute": [[0, 4]], "direction_review": {"approved": [[4, 10]]}}
        check(plan_for(clip, ((4, 10),)))
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            check(plan_for(clip, ((3.5, 6),)))

    def test_unclosed_or_inferred_note_can_only_be_cut_out_before_review(self):
        for note in (
            {"status": "unclosed", "start": 2, "end": None},
            {"status": "inferred", "start": 2, "end": 4, "resumes_at": 4.5},
        ):
            with self.subTest(note=note):
                clip = {"direction_notes": [note], "mute": [],
                        "direction_review": {"approved": [[0, 2]]}}
                check(plan_for(clip, ((0, 2),)))
                with self.assertRaisesRegex(ValueError, "Unresolved.*note 0"):
                    check(plan_for(clip, ((5, 6),)))

    def test_reviewed_unclosed_note_requires_end_and_full_ambience(self):
        clip = {
            "direction_notes": [{"status": "unclosed", "start": 2, "end": None}],
            "mute": [],
            "ambience": [{"start": 2, "end": 4, "donor_start": 6}],
            "direction_review": {
                "approved": [[0, 2], [4, 10]],
                "notes": [{"index": 0, "decision": "remove", "end": 4}],
            },
        }
        check(plan_for(clip))
        clip["direction_review"]["notes"][0].pop("end")
        with self.assertRaisesRegex(ValueError, "end"):
            check(plan_for(clip))

    def test_only_partially_repaired_muted_span_is_blocked_even_if_cut_shorter(self):
        clip = {
            "mute": [[2, 4]],
            "ambience": [{"start": 2, "end": 3, "donor_start": 6}],
            "direction_review": {"approved": [[0, 2], [4, 10]]},
        }
        with self.assertRaisesRegex(ValueError, "full ambience replacement"):
            check(plan_for(clip, ((0, 3),)))

    def test_donor_requires_approval_including_fade_handles(self):
        clip = {
            "mute": [[2, 4]],
            "ambience": [{"start": 2, "end": 4, "donor_start": 6, "fade": .05}],
            "direction_review": {"approved": [[0, 2], [4, 5], [6, 8]]},
        }
        with self.assertRaisesRegex(ValueError, "donor.*approved"):
            check(plan_for(clip, ((0, 5),)))

    def test_any_other_rendered_audio_must_have_explicit_approval(self):
        with self.assertRaisesRegex(ValueError, "direction_review"):
            check(plan_for({"mute": []}))
        with self.assertRaisesRegex(ValueError, "unapproved original audio"):
            check(plan_for({"direction_review": {"approved": [[0, 5], [6, 10]]}}))
        check(plan_for({"mute": []}), has_audio=False)

    def test_incomplete_or_duplicate_note_review_is_rejected(self):
        clip = {"direction_notes": [{"status": "closed", "start": 2, "end": 4}],
                "direction_review": {"approved": [[0, 2], [4, 10]], "notes": [
                    {"index": 0, "decision": "remove", "end": 3},
                ]}}
        with self.assertRaisesRegex(ValueError, "shorten"):
            check(plan_for(clip, ((0, 1),)))
        clip["direction_review"]["notes"] = [{"index": 0, "decision": "remove"}] * 2
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            check(plan_for(clip, ((0, 1),)))

    def test_keep_requires_creator_acknowledgement_and_full_note_approval(self):
        clip = {
            "direction_notes": [{"status": "closed", "start": 2, "end": 4}],
            "direction_review": {
                "approved": [[0, 10]],
                "notes": [{"index": 0, "decision": "keep", "approval": "creator"}],
            },
        }
        check(plan_for(clip))
        invalid = copy.deepcopy(clip)
        invalid["direction_review"]["notes"][0].pop("approval")
        with self.assertRaisesRegex(ValueError, "creator approval"):
            check(plan_for(invalid))
        invalid = copy.deepcopy(clip)
        invalid["direction_review"]["approved"] = [[0, 3]]
        with self.assertRaisesRegex(ValueError, "full.*approved"):
            check(plan_for(invalid, ((0, 3),)))
        invalid = copy.deepcopy(clip)
        invalid["mute"] = [[2, 4]]
        with self.assertRaisesRegex(ValueError, "Mute.*approved"):
            check(plan_for(invalid))

    def test_an_unclosed_keep_needs_an_explicit_reviewed_end(self):
        clip = {
            "direction_notes": [{"status": "unclosed", "start": 2, "end": None}],
            "direction_review": {
                "approved": [[0, 10]],
                "notes": [{"index": 0, "decision": "keep", "approval": "creator"}],
            },
        }
        with self.assertRaisesRegex(ValueError, "reviewed end"):
            check(plan_for(clip))
        clip["direction_review"]["notes"][0]["end"] = 4
        check(plan_for(clip))

    def test_adjacent_subsample_approvals_cover_the_shared_sample(self):
        check(plan_for({"direction_review": {"approved": [[0, 5.00001], [5.00001, 10]]}}))

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
    def test_mixed_note_repair_removes_private_markers_and_keeps_fact_samples(self):
        clip = {
            "direction_notes": [{"status": "closed", "start": 2, "end": 4}],
            "mute": [[2, 2.5], [3.5, 4]],
            "ambience": [
                {"start": 2, "end": 2.5, "donor_start": 6},
                {"start": 3.5, "end": 4, "donor_start": 7},
            ],
            "direction_review": {
                "approved": [[0, 2], [2.5, 3.5], [4, 10]],
                "notes": [{"index": 0, "decision": "mixed", "private": [[2, 2.5], [3.5, 4]]}],
            },
        }
        check(plan_for(clip))
        with tempfile.TemporaryDirectory() as work:
            source, output = (Path(work) / name for name in ("source.wav", "approved.wav"))
            ambience = struct.pack("<hh", 1_200, -1_200)
            private = struct.pack("<hh", 18_000, -18_000)
            fact = struct.pack("<hh", 7_000, -7_000)
            with wave.open(str(source), "wb") as track:
                track.setparams((2, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
                track.writeframes(ambience * (2 * SAMPLE_RATE) + private * (SAMPLE_RATE // 2)
                                  + fact * SAMPLE_RATE + private * (SAMPLE_RATE // 2)
                                  + ambience * (6 * SAMPLE_RATE))
            repair_track(source, 10, clip["ambience"], output)
            with wave.open(str(output), "rb") as track:
                track.setpos(2 * SAMPLE_RATE)
                self.assertEqual(track.readframes(SAMPLE_RATE // 2), ambience * (SAMPLE_RATE // 2))
                self.assertEqual(track.readframes(SAMPLE_RATE), fact * SAMPLE_RATE)
                self.assertEqual(track.readframes(SAMPLE_RATE // 2), ambience * (SAMPLE_RATE // 2))
