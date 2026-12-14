import json
from pathlib import Path
import tempfile
import unittest

from scripts.dialogue_edges import locate_dialogue, review_dialogue_edges


class DialogueEdgesTests(unittest.TestCase):
    def test_phrase_crossing_camera_cuts_repeated_with_muted_audio(self):
        def shot(start, end, at, **changes):
            audio = {"source": "original", "mute_source_ranges": [], "ambience_source_ranges": [],
                     "film_samples": [round(at * 48000), round((at + end - start) * 48000)], **changes}
            return {"clip": "a", "source_range": [start, end], "audio": audio}

        timeline = {"audio_sample_rate": 48000, "segments": [
            shot(4, 5, 0), shot(5, 6, 1), shot(4, 6, 2, mute_source_ranges=[[4.9, 5.1]]),
            shot(4, 6, 4, ambience_source_ranges=[[5, 5.25]]), shot(4, 6, 6)]}
        results = locate_dialogue(timeline, {"a": [(4.75, 5.25)]}, include_segments=True)
        self.assertEqual([item["film_seconds"] for item in results], [[.75, 1.25], [6.75, 7.25]])
        self.assertEqual([item["segment_indices"] for item in results], [[0, 1], [4]])
        edges = locate_dialogue(timeline, {"a": [(4.75, 5), (5, 5.25)]}, include_segments=True)
        self.assertEqual([item["segment_indices"] for item in edges[:2]], [[0], [1]])

    def test_ellipsis_before_omitted_reply_is_an_editorial_cue(self):
        audio = {"source": "original", "mute_source_ranges": [], "ambience_source_ranges": []}
        shot = {"clip": "actor", "source_range": [9, 15], "start_frame": 0, "end_frame": 180, "audio": audio}
        timeline = {"fps": 30, "segments": [shot], "joins": []}
        words = [{"word": "it's…", "start": 14.6, "end": 15}, {"word": "Fine.", "start": 16, "end": 16.4}]
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            (folder / "actor.json").touch()
            def review():
                return review_dialogue_edges(timeline, folder, lambda _: {"words": words})
            self.assertEqual(review()["possible_word_cuts"], [])
            self.assertEqual(review()["trailing_ellipsis"], [{"clip": "actor", "segment_index": 0,
                "output_frame": 180, "source_seconds": 15, "word_range": [14.6, 15]}])
            audio["mute_source_ranges"] = [[14, 15]]
            self.assertEqual(review()["trailing_ellipsis"], [])
            audio["mute_source_ranges"] = []
            shot.update(source_range=[9, 16.5], end_frame=225)
            self.assertEqual(review()["trailing_ellipsis"], [])

    def test_contiguous_cut_muted_side_and_frame_tolerance(self):
        def segment(start, end):
            return {"clip": "actor", "source_range": [start, end],
                    "start_frame": round(start * 24), "end_frame": round(end * 24),
                    "audio": {"source": "original", "mute_source_ranges": [], "ambience_source_ranges": []}}

        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            (folder / "actor.json").write_text(json.dumps({"words": [
                {"start": .99, "end": 1.4, "word": "first"},
                {"start": 1.8, "end": 2.2, "word": "private text"}]}))
            left, right = segment(1, 2), segment(2, 3)
            timeline = {"fps": 24, "segments": [left, right],
                        "joins": [{"after_segment": 0, "audio": {"type": "cut"}}]}

            def review():
                return review_dialogue_edges(timeline, folder, lambda p: json.loads(p.read_text()))

            self.assertEqual(review()["possible_word_cuts"], [])
            left["audio"]["mute_source_ranges"] = [[1.8, 2]]
            self.assertEqual(review()["possible_word_cuts"], [
                {"clip": "actor", "segment_index": 1, "edge": "start", "output_frame": 48,
                 "source_seconds": 2, "word_range": [1.8, 2.2]}])
            transcript = json.loads((folder / "actor.json").read_text())
            for method in ("sentence_interpolation", "word_alignment", "manual", "private production note"):
                transcript["word_timing_method"] = method
                (folder / "actor.json").write_text(json.dumps(transcript))
                finding, = review()["possible_word_cuts"]
                self.assertEqual(finding.get("word_timing_method"), None if method.startswith("private") else method)
            right["audio"]["ambience_source_ranges"] = [[2, 2.5]]
            self.assertEqual(review()["possible_word_cuts"], [])
            (folder / "actor.json").unlink()
            self.assertEqual(review()["missing_transcripts"], ["actor"])
