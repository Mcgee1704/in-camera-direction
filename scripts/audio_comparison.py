"""Compare known source-audio restrictions between two rendered cut plans."""

from decimal import Decimal
import json
import math
from pathlib import Path

if __package__:
    from .audio_finish import SAMPLE_RATE, validate_replacements
    from .first_cut import merge_ranges
    from .folder_draft import check_source
    from .source_evidence import file_sha256
else:
    from audio_finish import SAMPLE_RATE, validate_replacements
    from first_cut import merge_ranges
    from folder_draft import check_source
    from source_evidence import file_sha256


def sample_span(bounds):
    first, last = (Decimal(str(n)) * SAMPLE_RATE for n in bounds)
    return math.floor(first), math.ceil(last)


def subtract(start, end, blocked):
    for first, last in blocked:
        if first >= end:
            break
        if start < first:
            yield start, first
        start = max(start, last)
        if start >= end:
            return
    if start < end:
        yield start, end


def audio_plan(workspace, *, include_omitted=False):
    review = json.loads((workspace / "review.json").read_bytes())
    if review.get("status") != "preview_ready":
        raise ValueError("Choose a verified first-cut, revision or reviewed export.")
    plan = json.loads((workspace / "preview-plan.json").read_bytes())
    timeline = json.loads((workspace / review["timeline"]).read_bytes())
    inventory_path = workspace / review["inventory"]
    inventory = json.loads(inventory_path.read_bytes())
    rows = {row["clip"]: row for row in inventory["sources"] if row["status"] == "ready"}
    for segment, shot in zip(plan["segments"], timeline["segments"], strict=True):
        if segment["clip"] != shot["clip"]:
            raise ValueError("The preview plan and timeline reference different footage.")
    clips = {}
    legacy = 0
    for clip_id, clip in plan["clips"].items():
        row = rows[clip_id]
        if not row.get("audio"):
            continue
        digest = clip.get("source_hash") or row.get("sha256")
        if row.get("sha256") and row["sha256"] != digest:
            raise ValueError("The plan and inventory identify different original audio.")
        if not digest:
            source, _ = check_source(row, (workspace / review["source_root"]).resolve())
            if source != (workspace / clip["file"]).resolve(strict=True):
                raise ValueError("The source path differs from the recorded inventory.")
            digest = file_sha256(source)
            legacy += 1
        mutes = [sample_span(bounds) for bounds in clip.get("mute", [])]
        repairs = validate_replacements(row["duration_seconds"], clip["ambience"]) if clip.get("ambience") else ()
        clips[clip_id] = digest, mutes, repairs
    catalog = inventory_path.with_name("omitted-source-plans.json")
    if include_omitted and catalog.is_file():
        for clip_id, record in json.loads(catalog.read_bytes()).items():
            if clip_id in plan["clips"] or not record.get("mute"):
                continue
            row = rows.get(clip_id)
            if not row or not row.get("sha256") or record.get("source_hash") != row["sha256"]:
                raise ValueError("An omitted sound restriction does not match the source inventory.")
            if row.get("audio"):
                clips[clip_id] = row["sha256"], [sample_span(bounds) for bounds in record["mute"]], ()
    return timeline, clips, legacy


def compare_audio_protection(reference: Path, candidate: Path):
    """Locate planned reuse of muted or replaced original samples, including donors."""
    _, old, old_legacy = audio_plan(reference, include_omitted=True)
    timeline, new, new_legacy = audio_plan(candidate)
    protected = {}
    for digest, mutes, repairs in old.values():
        spans = protected.setdefault(digest, [])
        spans.extend(mutes)
        spans.extend((r.start, r.end) for r in repairs)
    protected = {digest: merge_ranges(spans) for digest, spans in protected.items()}
    findings, unmatched = [], []
    for shot in timeline["segments"]:
        index, clip_id = shot["segment_index"], shot["clip"]
        if clip_id not in new:
            continue
        digest, mutes, repairs = new[clip_id]
        if digest not in protected:
            unmatched.append(index)
            continue
        start, end = sample_span(shot["source_range"])
        film = shot["audio"].get("film_samples")
        if film is None:
            fps = timeline["fps"]
            film = [(2 * shot[key] * SAMPLE_RATE + fps) // (2 * fps) for key in ("start_frame", "end_frame")]
        end = min(end, start + film[1] - film[0])
        cores = [[r.start, r.end] for r in repairs]
        # A mute inside an ambience core is replaced by that donor.
        effective = merge_ranges((a, b) for a, b in mutes if not any(x <= a and b <= y for x, y in cores))
        direct = merge_ranges([*effective, *cores])
        paths = [(a, b, 0, "original") for a, b in subtract(start, end, direct)]
        for r in repairs:
            lo, hi = max(start, r.start - r.fade), min(end, r.end + r.fade)
            if lo < hi:
                paths.extend((a, b, r.donor_start - r.start, "room_tone")
                             for a, b in subtract(lo, hi, effective))
        for a, b, offset, use in paths:
            for x, y in protected[digest]:
                lo, hi = max(a + offset, x), min(b + offset, y)
                if lo < hi:
                    findings.append({"segment": index, "use": use, "protected_source_samples": [lo, hi],
                                     "film_samples": [film[0] + lo - offset - start, film[0] + hi - offset - start],
                                     "destination_source_samples": [lo - offset, hi - offset]})
    return {"sample_rate": SAMPLE_RATE, "potential_exposures": findings,
            "unmatched_candidate_segments": unmatched,
            "legacy_identity": {"reference_clips": old_legacy, "candidate_clips": new_legacy}}
