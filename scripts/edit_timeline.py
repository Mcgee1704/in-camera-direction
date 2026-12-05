"""Describe a rendered edit on its output frame clock without media paths."""

from decimal import Decimal
import math

if __package__:
    from .audio_finish import SAMPLE_RATE, tone_filters
    from .audio_transitions import validate_audio_joins
    from .picture_transitions import mixed_audio_segments, validate_picture_joins
else:
    from audio_finish import SAMPLE_RATE, tone_filters
    from audio_transitions import validate_audio_joins
    from picture_transitions import mixed_audio_segments, validate_picture_joins


def seconds(value):
    if type(value) not in (int, float) or not 0 <= value <= 2**31:
        raise ValueError("Timeline source times must be finite nonnegative numbers of seconds.")
    return Decimal(str(value))


def source_span(value):
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        raise ValueError("Timeline source ranges must have two timecodes.")
    start, end = map(seconds, value)
    if start >= end:
        raise ValueError("Timeline source ranges must have a positive duration.")
    return start, end


def output_range(start, end, fps):
    return {"start_frame": start, "end_frame": end,
            "start_seconds": start / fps, "end_seconds": end / fps}


def json_range(start, end):
    return [float(start), float(end)]


def clipped_ranges(ranges, start, end):
    return [json_range(max(start, first), min(end, last))
            for first, last in ranges if first < end and start < last]


def sample_range(start, end):
    return math.floor(start * SAMPLE_RATE), math.ceil(end * SAMPLE_RATE)


def segment_audio(clip, segment, start, end, has_audio):
    mute_ranges = [source_span(bounds) for bounds in clip.get("mute", [])]
    repairs = []
    ambience_ranges = []
    for repair in clip.get("ambience", []):
        first, last = source_span((repair["start"], repair["end"]))
        first_sample, last_sample = sample_range(first, last)
        fade_samples = round(seconds(repair.get("fade", 0)) * SAMPLE_RATE)
        repairs.append((first_sample, last_sample))
        ambience_ranges.append((Decimal(first_sample - fade_samples) / SAMPLE_RATE,
                                Decimal(last_sample + fade_samples) / SAMPLE_RATE))
    effective_mutes = []
    for first, last in mute_ranges:
        first_sample, last_sample = sample_range(first, last)
        if not any(left <= first_sample and last_sample <= right for left, right in repairs):
            effective_mutes.append((first, last))

    tone = segment.get("audio", {})
    tone_filters(tone)
    source = "unknown" if has_audio is None else "original" if has_audio else "synthetic_silence"
    return {
        "source": source,
        "mute_source_ranges": clipped_ranges(effective_mutes, start, end),
        "ambience_source_ranges": clipped_ranges(ambience_ranges, start, end),
        "tone": dict(tone),
    }


def piece_source_range(bounds, first, last, fps):
    start, end = bounds
    return json_range(min(end, start + Decimal(first) / fps), min(end, start + Decimal(last) / fps))


def range_owner(index, segment, first, last, source_ranges, fps):
    offset = segment["start_frame"]
    piece_first, piece_last = first - offset, last - offset
    # Map the CFR piece clock to the requested or effective source selection.
    # This locates an interval in the source timeline, not decoded source PTS.
    return {
        "segment_index": index,
        "clip": segment["clip"],
        "piece_frames": [piece_first, piece_last],
        "source_range": piece_source_range(source_ranges[index], piece_first, piece_last, fps),
    }


def frame_sources(timeline, frame):
    """Describe the picture on the measured film clock without disclosing clip names."""
    region = next((r for r in timeline.get("ranges", []) if r["start_frame"] <= frame < r["end_frame"]), None)
    if region is None:
        return None
    contributors = []
    for owner in region["owners"]:
        index = owner["segment_index"]
        shot = timeline["segments"][index]
        offset = frame - shot["start_frame"]
        bounds = piece_source_range(source_span(shot["source_range"]), offset, offset + 1, timeline["fps"])
        contributors.append({"from": index, "piece_frame": offset, "nominal_source_seconds": bounds})
    return {"picture": region["picture"], "contributors": contributors}


def build_edit_timeline(
    plan, frame_counts, fps, *, final_frame_count=None, source_ranges=None, source_has_audio=None, audio_lengths=None,
):
    """Build frame-authoritative, half-open breadcrumbs from measured piece sizes.

    Source-range boundaries describe the nominal CFR piece clock after seeking.
    Supply effective source_ranges clipped by the renderer and source_has_audio
    from the corresponding render jobs when available. final_frame_count
    validates the predicted count against a decoded final output.
    """
    if not isinstance(plan, dict) or type(plan.get("version")) is not int or plan["version"] != 1:
        raise ValueError("Expected a version 1 edit plan.")
    segments, clips = plan.get("segments"), plan.get("clips")
    if not isinstance(segments, list) or not segments or not isinstance(clips, dict):
        raise ValueError("Expected an edit plan with clips and at least one segment.")
    if type(fps) is not int or fps <= 0:
        raise ValueError("An edit timeline requires a positive integer frame rate.")
    if (not isinstance(frame_counts, (list, tuple)) or len(frame_counts) != len(segments) or
            any(type(count) is not int or not 1 <= count <= 2**31 for count in frame_counts)):
        raise ValueError("Supply one positive measured frame count per segment.")

    if source_ranges is not None and (
        not isinstance(source_ranges, (list, tuple)) or len(source_ranges) != len(segments)
    ):
        raise ValueError("Supply one effective source range per segment.")
    if source_has_audio is None:
        source_has_audio = [None] * len(segments)
    elif (not isinstance(source_has_audio, (list, tuple)) or len(source_has_audio) != len(segments) or
          any(type(flag) is not bool for flag in source_has_audio)):
        raise ValueError("Supply one source audio flag per segment.")

    picture_joins, audio_joins = plan.get("picture_joins", []), plan.get("audio_joins", [])
    if not isinstance(picture_joins, list) or not isinstance(audio_joins, list):
        raise ValueError("Picture and audio joins must be lists.")
    durations = [count / fps for count in frame_counts]
    picture = {join.after_segment: join
               for join in validate_picture_joins(durations, fps, picture_joins)} if picture_joins else {}
    if audio_lengths is not None and (len(audio_lengths) != len(segments) or picture_joins):
        raise ValueError("Provide one audio duration per segment of a hard picture cut.")
    audio = (validate_audio_joins(audio_lengths if audio_lengths is not None else durations, audio_joins)
             if audio_lengths is not None or audio_joins else ())
    if picture and audio_joins:
        audio = mixed_audio_segments(frame_counts, fps, picture.values(), audio_joins)
    audio_position = 0

    total = sum(frame_counts) - sum(join.frames for join in picture.values())
    if final_frame_count is not None and (type(final_frame_count) is not int or final_frame_count != total):
        raise ValueError(f"Final frame count {final_frame_count!r} does not match the timeline's {total} frames.")

    mapped_segments = []
    mapped_source = []
    cursor = 0
    for index, (segment, count, has_audio) in enumerate(zip(segments, frame_counts, source_has_audio)):
        clip_id = segment.get("clip") if isinstance(segment, dict) else None
        if not isinstance(clip_id, str) or not isinstance(clips.get(clip_id), dict):
            raise ValueError("Every timeline segment must reference a clip ID in the plan.")
        planned = source_span((segment.get("start"), segment.get("end")))
        start, end = source_span(source_ranges[index]) if source_ranges is not None else planned
        if start < planned[0] or end > planned[1]:
            raise ValueError("Effective source ranges must fit inside the planned source selections.")
        first = cursor - picture[index - 1].frames if index - 1 in picture else cursor
        cursor = first + count
        mapped_segments.append({
            **output_range(first, cursor, fps),
            "segment_index": index,
            "clip": clip_id,
            "source_range": json_range(start, end),
            "audio": segment_audio(clips[clip_id], segment, start, end, has_audio),
        })
        if audio_lengths is not None:
            next_position = audio_position + audio[index].frames
            mapped_segments[-1]["audio"]["film_samples"] = [audio_position, next_position]
            audio_position = next_position
        mapped_source.append((start, end))

    ranges = []
    joins = []
    for index, segment in enumerate(mapped_segments):
        previous_join = picture.get(index - 1)
        next_join = picture.get(index)
        start = segment["start_frame"] + (previous_join.frames if previous_join else 0)
        end = segment["end_frame"] - (next_join.frames if next_join else 0)
        if start < end:
            ranges.append({
                **output_range(start, end, fps), "picture": "single",
                "owners": [range_owner(index, segment, start, end, mapped_source, fps)],
            })
        if index == len(mapped_segments) - 1:
            continue
        if next_join:
            overlap = output_range(end, segment["end_frame"], fps)
            incoming = mapped_segments[index + 1]
            ranges.append({
                **overlap, "picture": next_join.type,
                "owners": [
                    range_owner(index, segment, end, overlap["end_frame"], mapped_source, fps),
                    range_owner(index + 1, incoming, end, overlap["end_frame"], mapped_source, fps),
                ],
            })
            joins.append({"after_segment": index, **overlap, "picture": next_join.type,
                          "audio": {"type": "crossfade"}})
        else:
            fade = audio[index].fade_out if audio else 0
            join_audio = {"type": "edge_fades", "samples_per_side": fade} if fade else {"type": "cut"}
            if audio_lengths is not None:
                join_audio["at_sample"] = segment["audio"]["film_samples"][1]
            joins.append({"after_segment": index, "at_frame": end, "at_seconds": end / fps,
                          "picture": "cut", "audio": join_audio})

    return {
        "version": 1,
        "fps": fps,
        "frame_count": total,
        "duration_seconds": total / fps,
        "source_clock": "nominal_seek_plus_piece_time",
        "audio_sample_rate": SAMPLE_RATE,
        "segments": mapped_segments,
        "ranges": ranges,
        "joins": joins,
    }
