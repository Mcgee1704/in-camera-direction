import json
import unittest

from scripts.edit_timeline import build_edit_timeline, frame_sources


def plan_for(*segments, **options):
    return {
        "version": 1,
        "clips": {
            "A": {"file": "/private/source.mkv", "direction_notes": ["private speech"], "mute": []},
            "B": {"file": "/private/second.mkv", "mute": []},
        },
        "segments": [{"clip": clip, "start": start, "end": end} for clip, start, end in segments],
        **options,
    }


class EditTimelineTests(unittest.TestCase):
    def test_rendered_frame_sources_on_both_sides_of_a_dissolve(self):
        plan = {"version": 1, "clips": {"sensitive-name": {"mute": []}}, "segments": [
            {"clip": "sensitive-name", "start": 2, "end": 3},
            {"clip": "sensitive-name", "start": 5, "end": 6}],
            "picture_joins": [{"after_segment": 0, "type": "dissolve", "duration": .5}]}
        timeline = build_edit_timeline(plan, [24, 24], 24)
        for frame, owners in [(11, [0]), (12, [0, 1]), (23, [0, 1]), (24, [1])]:
            result = frame_sources(timeline, frame)
            self.assertEqual([s["from"] for s in result["contributors"]], owners)
            self.assertNotIn("sensitive-name", json.dumps(result))
        middle = frame_sources(timeline, 18)
        self.assertEqual(middle["picture"], "dissolve")
        self.assertEqual(middle["contributors"], [
            {"from": 0, "piece_frame": 18, "nominal_source_seconds": [2.75, 2+19/24]},
            {"from": 1, "piece_frame": 6, "nominal_source_seconds": [5.25, 5+7/24]}])
        self.assertIsNone(frame_sources({}, 0))

    def test_hard_cuts_and_repeated_clip_keep_distinct_source_spans(self):
        plan = plan_for(("A", 2, 3), ("B", 5, 6), ("A", 7, 8))
        timeline = build_edit_timeline(plan, [10, 10, 10], 10, final_frame_count=30)
        self.assertEqual(timeline["frame_count"], 30)
        self.assertEqual(timeline["duration_seconds"], 3)
        self.assertEqual([row["end_frame"] for row in timeline["ranges"]], [10, 20, 30])
        self.assertEqual([row["start_frame"] for row in timeline["ranges"]], [0, 10, 20])
        self.assertEqual([row["owners"][0]["clip"] for row in timeline["ranges"]], ["A", "B", "A"])
        self.assertEqual([row["owners"][0]["segment_index"] for row in timeline["ranges"]], [0, 1, 2])
        self.assertEqual([row["owners"][0]["source_range"] for row in timeline["ranges"]],
                         [[2, 3], [5, 6], [7, 8]])
        self.assertEqual([row["audio"]["type"] for row in timeline["joins"]], ["cut", "cut"])
        self.assertNotIn("/private", json.dumps(timeline))
        self.assertNotIn("private speech", json.dumps(timeline))

    def test_picture_overlap_maps_both_owners_and_uses_measured_counts(self):
        plan = plan_for(("A", 2, 3), ("B", 5, 6), ("A", 7, 8),
                        picture_joins=[{"after_segment": 0, "type": "wipe_left", "duration": 0.26}])
        timeline = build_edit_timeline(plan, [9, 10, 10], 10, final_frame_count=26)
        rows = timeline["ranges"]
        self.assertEqual([(row["start_frame"], row["end_frame"], row["picture"]) for row in rows],
                         [(0, 6, "single"), (6, 9, "wipe_left"), (9, 16, "single"), (16, 26, "single")])
        self.assertEqual(rows[1]["owners"], [
            {"segment_index": 0, "clip": "A", "piece_frames": [6, 9], "source_range": [2.6, 2.9]},
            {"segment_index": 1, "clip": "B", "piece_frames": [0, 3], "source_range": [5, 5.3]},
        ])
        self.assertEqual(timeline["joins"][0]["audio"]["type"], "crossfade")

    def test_consecutive_overlaps_can_touch_without_three_source_owners(self):
        plan = plan_for(("A", 0, 1), ("B", 0, 0.6), ("A", 3, 4), picture_joins=[
            {"after_segment": 1, "type": "dissolve", "duration": 0.3},
            {"after_segment": 0, "type": "wipe_right", "duration": 0.3},
        ])
        rows = build_edit_timeline(plan, [10, 6, 10], 10)["ranges"]
        self.assertEqual([(row["start_frame"], row["end_frame"], len(row["owners"])) for row in rows],
                         [(0, 7, 1), (7, 10, 2), (10, 13, 2), (13, 20, 1)])

    def test_audio_treatment_does_not_change_the_picture_ranges(self):
        plan = plan_for(("A", 1, 3), ("B", 0, 2), audio_joins=[{"after_segment": 0, "fade": 0.025}])
        plan["clips"]["A"]["mute"] = [[0.5, 1.2], [1.5, 1.6]]
        plan["clips"]["A"]["ambience"] = [{"start": 1.4, "end": 1.7, "donor_start": 3.2, "fade": 0.1}]
        plan["segments"][0]["audio"] = {"gain_db": 2}
        timeline = build_edit_timeline(plan, [20, 20], 10, source_has_audio=[True, False])
        self.assertEqual(timeline["frame_count"], 40)
        self.assertEqual(timeline["joins"][0]["picture"], "cut")
        self.assertEqual(timeline["joins"][0]["audio"], {"type": "edge_fades", "samples_per_side": 1200})
        self.assertEqual(timeline["segments"][0]["audio"], {
            "source": "original", "mute_source_ranges": [[1, 1.2]],
            "ambience_source_ranges": [[1.3, 1.8]], "tone": {"gain_db": 2},
        })
        self.assertEqual(timeline["segments"][1]["audio"]["source"], "synthetic_silence")

    def test_fractional_audio_boundary_can_precede_or_follow_the_picture_cut(self):
        plan = {"version": 1, "clips": {"A": {}}, "segments": [
            {"clip": "A", "start": 0, "end": .8}, {"clip": "A", "start": .8, "end": 1}]}
        timeline = build_edit_timeline(plan, [19, 5], 24, audio_lengths=[.8, .2])
        self.assertEqual(timeline["segments"][0]["audio"]["film_samples"], [0, 38400])
        self.assertEqual(timeline["segments"][1]["audio"]["film_samples"], [38400, 48000])
        self.assertEqual(timeline["joins"][0]["audio"]["at_sample"], 38400)
        self.assertEqual(timeline["joins"][0]["at_seconds"], 19 / 24)

    def test_effective_source_ranges_match_renderer_trim(self):
        plan = plan_for(("A", 4.0, 5.0001))
        timeline = build_edit_timeline(plan, [24], 24, source_ranges=[(4.0, 5.0)])
        self.assertEqual(timeline["segments"][0]["source_range"], [4, 5])
        self.assertEqual(timeline["ranges"][0]["owners"][0]["source_range"], [4, 5])

    def test_rejects_bad_frame_counts_and_final_count_mismatch(self):
        plan = plan_for(("A", 0, 1), ("B", 0, 1))
        for counts, final in (([10], None), ([10, 0], None), ([True, 10], None), ([10, 9.8], None),
                              ([10, 10], 19), ([10, 10], True)):
            with self.subTest(counts=counts, final=final), self.assertRaises(ValueError):
                build_edit_timeline(plan, counts, 10, final_frame_count=final)
        for fps in (0, 24.0, False):
            with self.subTest(fps=fps), self.assertRaises(ValueError):
                build_edit_timeline(plan, [10, 10], fps)

    def test_validates_overlap_against_actual_shorter_piece(self):
        plan = plan_for(("A", 0, 1), ("B", 0, 1),
                        picture_joins=[{"after_segment": 0, "type": "dissolve", "duration": 0.3}])
        with self.assertRaisesRegex(ValueError, "shorter"):
            build_edit_timeline(plan, [3, 10], 10)
