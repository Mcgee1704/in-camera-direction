"""Measure and rank reviewed same-clip location sound for a private audio range."""

from array import array
import math
from pathlib import Path
import subprocess
import sys

if __package__:
    from .audio_finish import validate_replacements
else:
    from audio_finish import validate_replacements


MEASURE_RATE = 8000
CONTEXT_SECONDS = .3


def level_db(energy):
    return 10 * math.log10(max(energy, 1e-10))


def characteristics(samples):
    if len(samples) < MEASURE_RATE // 10:
        return None
    scale = 32768 ** 2
    energy = sum(sample * sample for sample in samples) / (len(samples) * scale)
    difference = sum((right - left) ** 2 for left, right in zip(samples, samples[2:]))
    texture = difference / ((len(samples) - 2) * scale)
    if energy < 1e-9:
        return None
    return level_db(energy), level_db(texture) - level_db(energy)


def measure(source, start, end):
    pcm = subprocess.check_output([
        "ffmpeg", "-v", "error", "-nostdin", "-ss", f"{start:.6f}",
        "-protocol_whitelist", "file", "-i", str(source), "-map", "0:a:0",
        "-t", f"{end - start:.6f}", "-ac", "2", "-ar", str(MEASURE_RATE),
        "-f", "s16le", "pipe:1",
    ])
    samples = array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    return characteristics(samples)


def duration_bounds(bounds, duration):
    start, end = bounds
    if not 0 <= start < end <= duration:
        raise ValueError(f"Expected a nonempty audio range within {duration:.3f}s: {bounds}")
    return start, end


def overlaps(first, second):
    return first[0] < second[1] and second[0] < first[1]


def covered(bounds, regions):
    return any(start <= bounds[0] and bounds[1] <= end for start, end in regions)


def candidate_starts(room_tone, start, end, fade):
    length = end - start
    for first, last in room_tone:
        earliest, latest = first + fade, last - length - fade
        if earliest <= latest + 1e-9:
            near = min(max(start, earliest), latest)
            yield from (earliest, (earliest + latest) / 2, latest, near)


def rank_candidates(source, duration, destination, fade, approved, room_tone, private, existing):
    start, end = duration_bounds(destination, duration)
    if not math.isfinite(fade) or not 0 <= fade <= .5 or start < fade or end + fade > duration:
        raise ValueError("The destination and fade must fit inside the clip.")
    if any(overlaps(destination, region) for region in approved):
        raise ValueError("The proposed replacement overlaps approved audience audio.")
    flanks = [(max(0, start - CONTEXT_SECONDS), start), (end, min(duration, end + CONTEXT_SECONDS))]
    references = [part for part in flanks if part[1] - part[0] >= .05 and covered(part, approved)]
    metrics = [result for left, right in references if (result := measure(source, left, right))]
    reference = tuple(sum(values) / len(values) for values in zip(*metrics)) if metrics else None
    proposals = []
    for donor in sorted(set(round(value, 9) for value in candidate_starts(room_tone, start, end, fade))):
        donor_bounds = donor - fade, donor + end - start + fade
        if not covered(donor_bounds, room_tone) or not covered(donor_bounds, approved):
            continue
        if any(overlaps(donor_bounds, region) for region in private):
            continue
        repair = {"start": start, "end": end, "donor_start": donor, "fade": fade}
        try:
            validate_replacements(duration, [*existing, repair])
        except ValueError:
            continue
        measured = measure(source, *donor_bounds)
        if measured is None:
            continue
        distance = min(abs(donor_bounds[1] - start), abs(donor_bounds[0] - end))
        difference = (abs(measured[0] - reference[0]) + .35 * abs(measured[1] - reference[1])
                      if reference else 0)
        proposals.append({
            "replacement": repair, "donor_rms_dbfs": round(measured[0], 2),
            "texture_db": round(measured[1], 2), "distance_seconds": round(distance, 3),
            "relative_cost": round(difference + .5 * math.log1p(distance), 3),
        })
    proposals.sort(key=lambda result: result["relative_cost"])
    return {"reference": {"rms_dbfs": round(reference[0], 2), "texture_db": round(reference[1], 2)}
            if reference else None, "candidates": proposals}


def add_ambience_candidates_command(commands, probe, read, save):
    parser = commands.add_parser("suggest-ambience", help="Rank reviewed location sound for one private range")
    parser.add_argument("plan", type=Path)
    parser.add_argument("--clip", required=True, help="Clip ID in the edit plan")
    parser.add_argument("--replace", required=True, nargs=2, type=float, metavar=("START", "END"))
    parser.add_argument("--room-tone", required=True, action="append", nargs=2, type=float,
                        metavar=("START", "END"), help="Repeat for each listened, speech-free source range")
    parser.add_argument("--fade", type=float, default=.03)
    parser.add_argument("--output", type=Path, required=True)

    def report(args):
        plan = read(args.plan)
        if plan.get("version") != 1:
            raise ValueError("Expected a version 1 edit plan.")
        clip = plan["clips"][args.clip]
        source = (args.plan.resolve().parent / clip["file"]).resolve()
        duration, _, audio = probe(source)
        if not audio:
            raise ValueError("Location sound requires a source audio track.")
        review = clip.get("direction_review")
        if not isinstance(review, dict) or not isinstance(review.get("approved"), list):
            raise ValueError("Supply approved source ranges in direction_review before ranking room tone.")
        approved = [duration_bounds(bounds, duration) for bounds in review["approved"]]
        room = [duration_bounds(bounds, duration) for bounds in args.room_tone]
        if any(not covered(bounds, approved) for bounds in room):
            raise ValueError("All candidate room tone must be inside approved source audio.")
        private = [duration_bounds(bounds, duration) for bounds in clip.get("mute", [])]
        for note in clip.get("direction_notes", []):
            if note["end"] is None:
                private.append(duration_bounds((note["start"], duration), duration))
        evidence = rank_candidates(source, duration, args.replace, args.fade, approved, room,
                                   private, clip.get("ambience", []))
        save(args.output, {"version": 1, "clip": args.clip, "destination": args.replace,
                           "status": "needs_listening" if evidence["candidates"] else "no_candidate",
                           **evidence})
        print(args.output)

    parser.set_defaults(handler=report)
