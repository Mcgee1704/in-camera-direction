"""Opt-in render preflight for explicitly reviewed audience audio."""

import math
from collections import defaultdict
from decimal import Decimal

if __package__:
    from .audio_finish import SAMPLE_RATE, validate_replacements
else:
    from audio_finish import SAMPLE_RATE, validate_replacements


def _time(value, label):
    if type(value) not in (int, float):
        raise ValueError(f"{label} must be a finite nonnegative number of seconds.")
    seconds = Decimal(str(value))
    if not seconds.is_finite() or seconds < 0:
        raise ValueError(f"{label} must be a finite nonnegative number of seconds.")
    return seconds


def _frames(start, end):
    """Include every sample potentially touched by a half-open source range."""
    return math.floor(start * SAMPLE_RATE), math.ceil(end * SAMPLE_RATE)


def _time_range(bounds, duration, label, *, tolerance=0):
    if not isinstance(bounds, (list, tuple)) or len(bounds) != 2:
        raise ValueError(f"{label} needs a start and end in source seconds.")
    start, end = (_time(value, label) for value in bounds)
    if not start < min(end, duration) or end > duration + tolerance:
        raise ValueError(f"{label} must be a nonempty range within the clip.")
    return start, min(end, duration)


def _ranges(entries, duration, label, *, approved=False, tolerance=0):
    if not isinstance(entries, list):
        raise ValueError(f"{label} ranges must be a list.")
    times = [_time_range(entry, duration, label, tolerance=tolerance) for entry in entries]
    if not approved:
        return [_frames(start, end) for start, end in times]

    frames = []
    for start, end in _merge(times):
        # A partial sample needs approval from both sides, except at the source's end.
        first = math.ceil(start * SAMPLE_RATE)
        last = math.ceil(end * SAMPLE_RATE) if end == duration else math.floor(end * SAMPLE_RATE)
        if first >= last:
            raise ValueError(f"{label} must contain at least one approved audio sample.")
        frames.append((first, last))
    return frames


def _merge(ranges):
    merged = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1]:
            merged[-1] = merged[-1][0], max(end, merged[-1][1])
        else:
            merged.append((start, end))
    return merged


def _covers(ranges, span):
    return any(start <= span[0] and span[1] <= end for start, end in ranges)


def _intersects(ranges, span):
    return any(start < span[1] and span[0] < end for start, end in ranges)


def _decisions(entries, note_count):
    if not isinstance(entries, list):
        raise ValueError("direction_review notes must be a list.")
    decisions = {}
    decision_fields = {"remove": set(), "mixed": {"private"}, "keep": {"approval"}}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Each direction review decision must be an object.")
        index, decision = entry.get("index"), entry.get("decision")
        if type(index) is not int or not 0 <= index < note_count:
            raise ValueError("A direction review decision must index a known note.")
        if index in decisions:
            raise ValueError(f"Duplicate decision for direction note {index}.")
        if not isinstance(decision, str) or decision not in decision_fields:
            raise ValueError(f"Direction note {index} must be marked remove, mixed, or keep.")
        if decision == "keep" and entry.get("approval") != "creator":
            raise ValueError(f"Direction note {index} can be kept only with explicit creator approval.")
        required = {"index", "decision"} | decision_fields[decision]
        if not required <= entry.keys() <= required | {"end"}:
            raise ValueError(f"Direction note {index} has missing or unknown {decision} decision fields.")
        decisions[index] = entry
    return decisions


def _note_ranges(notes, decisions, duration, approved, rendered):
    private = []
    for index, note in enumerate(notes):
        label = f"Direction note {index}"
        if not isinstance(note, dict) or note.get("status") not in ("closed", "inferred", "unclosed", "missing_open"):
            raise ValueError(f"{label} needs a closed, inferred, unclosed, or missing_open status.")
        status = note["status"]
        start = _time(note.get("start"), f"{label} start")
        if start >= duration:
            raise ValueError(f"{label} starts after the clip.")
        evidence_end = None
        if status != "unclosed":
            # prepare accepts transcript endpoints up to 100 ms beyond probed duration.
            found = _time(note.get("end"), f"{label} end")
            if not start < found <= duration + Decimal("0.1"):
                raise ValueError(f"{label} end exceeds the clip or precedes its start.")
            evidence_end = min(found, duration)
        elif note.get("end") is not None:
            raise ValueError(f"{label} has an end but is marked unclosed.")

        review = decisions.get(index)
        if status != "closed" and review is None:
            unresolved = _frames(start, evidence_end if status == "missing_open" else duration)
            if _intersects(rendered, unresolved):
                raise ValueError(f"Unresolved direction note {index} intersects a rendered range. Review it or cut it out.")
            private.append((label, unresolved))
            continue
        end = evidence_end
        if review and "end" in review:
            end = _time(review["end"], f"{label} reviewed end")
        if end is None or not start < end <= duration:
            raise ValueError(f"{label} needs a reviewed end within the clip.")
        if evidence_end is not None and end < evidence_end:
            raise ValueError(f"{label} review cannot shorten the detected note. Use a mixed decision to preserve audience audio.")
        span = _frames(start, end)
        if not review or review["decision"] == "remove":
            private.append((label, span))
            continue
        if review["decision"] == "keep":
            if not _covers(approved, span):
                raise ValueError(f"{label} can be kept only when its full range is approved.")
            continue
        parts = _merge(_ranges(review["private"], duration, f"{label} private"))
        if (not parts or any(not _covers([span], part) for part in parts) or _covers(parts, span)
                or not _covers(_merge([*parts, *approved]), span)):
            raise ValueError(f"{label} mixed decision must classify its full range as private or approved audio.")
        private.extend((label, part) for part in parts)
    return private


def _review_clip(clip, duration_value, segments):
    duration = _time(duration_value, "Clip duration")
    rendered = _merge(_ranges(segments, duration, "Rendered segment", tolerance=Decimal("0.001")))
    review = clip.get("direction_review")
    if not isinstance(review, dict) or not {"approved"} <= review.keys() <= {"approved", "notes"}:
        raise ValueError("Supply direction_review with approved source ranges and optional note decisions.")
    approved = _merge(_ranges(review["approved"], duration, "Approved audio", approved=True))
    notes = clip.get("direction_notes", [])
    if not isinstance(notes, list):
        raise ValueError("direction_notes must be a list.")
    decisions = _decisions(review.get("notes", []), len(notes))
    private = _note_ranges(notes, decisions, duration, approved, rendered)
    for mute in _ranges(clip.get("mute", []), duration, "Mute", tolerance=Decimal("0.001")):
        private.append(("Mute", mute))

    ambience = clip.get("ambience", [])
    repairs = validate_replacements(duration_value, ambience) if ambience != [] else ()
    used = [repair for repair in repairs
            if _intersects(rendered, (repair.start - repair.fade, repair.end + repair.fade))]
    cores = [(repair.start, repair.end) for repair in used]
    for label, span in private:
        if _intersects(approved, span):
            raise ValueError(f"{label} overlaps approved audio. Narrow the mute or review ranges.")
        if _intersects(rendered, span) and not _covers(cores, span):
            raise ValueError(f"{label} needs a full ambience replacement for its private range, or must be cut out.")
    for repair in used:
        if _intersects(approved, (repair.start, repair.end)):
            raise ValueError("Ambience replacement overlaps approved audio. Narrow the replacement.")
        donor = repair.donor_start - repair.fade, repair.donor_end + repair.fade
        if not _covers(approved, donor):
            raise ValueError("An ambience donor and its fades must be wholly within approved source audio.")
    output_audio = _merge([*approved, *cores])
    for span in rendered:
        if not _covers(output_audio, span):
            raise ValueError("A rendered range includes unapproved original audio. Approve the reviewed audio or cut it out.")


def validate_direction_audio_review(plan, clip_durations, has_audio):
    """Validate opt-in approval and replacement coverage using probed clip metadata.

    Both metadata mappings are keyed by clip ID. Approval ranges and note edits
    are timed on the original source. Creator approval is an explicit plan entry
    supplied by the editor.
    """
    selected = defaultdict(list)
    for segment in plan["segments"]:
        selected[segment["clip"]].append((segment["start"], segment["end"]))
    for clip_id, segments in selected.items():
        if has_audio[clip_id]:
            try:
                _review_clip(plan["clips"][clip_id], clip_durations[clip_id], segments)
            except ValueError as error:
                raise ValueError(f"Clip {clip_id}: {error}") from error
