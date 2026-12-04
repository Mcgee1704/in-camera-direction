import json
from pathlib import Path
import tempfile
import unittest

from scripts.dialogue_edges import review_dialogue_edges


class DialogueEdgesTests(unittest.TestCase):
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
            right["audio"]["ambience_source_ranges"] = [[2, 2.5]]
            self.assertEqual(review()["possible_word_cuts"], [])
            (folder / "actor.json").unlink()
            self.assertEqual(review()["missing_transcripts"], ["actor"])
