import json
from pathlib import Path
import tempfile
import unittest

from scripts.audio_comparison import compare_audio_protection


def workspace(root, name, clip, shots, digest="a" * 64, **decisions):
    path = root / name
    path.mkdir()
    plan = {"clips": {clip: decisions}, "segments": [{"clip": clip} for _ in shots]}
    segments = []
    cursor = 0
    for index, (start, end) in enumerate(shots):
        count = round((end - start) * 24)
        segments.append({"clip": clip, "segment_index": index, "source_range": [start, end],
                         "start_frame": cursor, "end_frame": cursor + count, "audio": {}})
        cursor += count
    for filename, document in (
        ("review.json", {"status": "preview_ready", "timeline": "timeline.json", "inventory": "inventory.json"}),
        ("preview-plan.json", plan),
        ("timeline.json", {"fps": 24, "segments": segments}),
        ("inventory.json", {"sources": [{"clip": clip, "status": "ready", "audio": [1], "duration_seconds": 8,
                                         "sha256": digest}]}),
    ):
        (path / filename).write_text(json.dumps(document))
    return path


class ProtectionComparisonTests(unittest.TestCase):
    def test_returning_outtake_checks_the_original_catalogued_mute(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old = workspace(root, "first", "opening", [(0, 3)])
            digest = "b" * 64
            inventory = old / "inventory.json"
            document = json.loads(inventory.read_bytes())
            document["sources"].append({**document["sources"][0], "clip": "outtake", "sha256": digest})
            inventory.write_text(json.dumps(document))
            catalog = old / "omitted-source-plans.json"
            catalog.write_text(json.dumps({"outtake": {"source_hash": digest, "mute": [[1, 2]]}}))
            child = workspace(root, "revision", "renamed", [(0.5, 2.5)], digest=digest)
            result = compare_audio_protection(old, child)
            self.assertEqual(result["unmatched_candidate_segments"], [])
            warning, = result["potential_exposures"]
            self.assertEqual(warning["film_samples"], [24000, 72000])
            catalog.write_text(json.dumps({"outtake": {"source_hash": "c" * 64, "mute": [[1, 2]]}}))
            with self.assertRaisesRegex(ValueError, "source inventory"):
                compare_audio_protection(old, child)

    def test_repeated_shots_expose_donor_audio_and_its_fade_but_hide_core(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            original = workspace(root, "reference", "a", [(0, 5)], mute=[[1.2, 1.3], [2.98, 3.02]])
            new = workspace(root, "candidate", "renamed", [(0.5, 2.5)] * 2,
                            mute=[[1, 2], [2, 2.1]], ambience=[{"start": 1, "end": 2, "donor_start": 3, "fade": .05}])
            result = compare_audio_protection(original, new)
            self.assertEqual(result["unmatched_candidate_segments"], [])
            warnings = result["potential_exposures"]
            self.assertEqual([w["use"] for w in warnings], ["room_tone"] * 2)
            self.assertEqual([w["destination_source_samples"] for w in warnings], [[47040, 48960]] * 2)
            self.assertEqual([w["film_samples"] for w in warnings], [[23040, 24960], [119040, 120960]])

    def test_replaced_audio_leaving_a_repair_becomes_audible_as_original(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            old = workspace(root, "old", "a", [(0, 5)], ambience=[{"start": 1, "end": 2, "donor_start": 6}])
            new = workspace(root, "new", "a", [(0, 3)], mute=[[1.25, 2]])
            warning, = compare_audio_protection(old, new)["potential_exposures"]
            self.assertEqual(warning["use"], "original")
            self.assertEqual(warning["film_samples"], [48000, 60000])
            other = workspace(root, "other", "a", [(0, 3)], digest="b" * 64)
            self.assertEqual(compare_audio_protection(old, other)["unmatched_candidate_segments"], [0])
