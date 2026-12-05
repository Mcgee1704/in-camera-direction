"""Flag audible source edits that fall inside a transcribed word."""

from bisect import bisect_left, bisect_right
from collections import defaultdict


def word_timing_metadata(transcript):
    """Expose only recognized timing methods from an authorized transcript."""
    method = transcript.get("word_timing_method")
    if method in ("sentence_interpolation", "word_alignment", "manual"):
        return {"word_timing_method": method}
    return {}


def audible_edge(segment, side):
    audio = segment["audio"]
    if audio["source"] != "original":
        return False
    point = segment["source_range"][side]
    for first, last in (*audio["mute_source_ranges"], *audio["ambience_source_ranges"]):
        if (side == 0 and first <= point < last) or (side == 1 and first < point <= last):
            return False
    return True


def review_dialogue_edges(timeline, transcripts, read):
    segments = timeline["segments"]
    edges = defaultdict(list)
    continuous = set()
    for join in timeline["joins"]:
        i = join["after_segment"]
        left, right = segments[i:i + 2]
        if (join["audio"]["type"] == "cut" and left["clip"] == right["clip"]
                and abs(left["source_range"][1] - right["source_range"][0]) < 1e-6
                and audible_edge(left, 1) and audible_edge(right, 0)):
            continuous.update(((i, 1), (i + 1, 0)))
    for i, segment in enumerate(segments):
        for side, field in enumerate(("start_frame", "end_frame")):
            if (i, side) not in continuous and audible_edge(segment, side):
                edges[segment["clip"]].append((segment["source_range"][side], i, side, segment[field]))

    findings, trailing, missing = [], [], []
    tolerance = .5 / timeline["fps"]
    for clip, candidates in edges.items():
        path = transcripts / f"{clip}.json"
        if path.parent != transcripts or path.is_symlink() or not path.is_file():
            missing.append(clip)
            continue
        candidates.sort()
        times = [entry[0] for entry in candidates]
        transcript = read(path)
        timing = word_timing_metadata(transcript)
        words = transcript["words"]
        for index, word in enumerate(words):
            start, end = float(word["start"]), float(word["end"])
            first = bisect_right(times, start + tolerance)
            last = bisect_left(times, end - tolerance)
            for point, i, side, frame in candidates[first:last]:
                findings.append({"clip": clip, "segment_index": i, "edge": "end" if side else "start",
                                 "output_frame": frame, "source_seconds": point,
                                 "word_range": [start, end], **timing})
            # A cut on an ellipsis can leave a reply hanging even when every word is intact.
            if index + 1 == len(words) or not word["word"].rstrip().endswith(("…", "...")):
                continue
            next_start = float(words[index + 1]["start"])
            first = bisect_left(times, end - tolerance)
            last = bisect_left(times, next_start)
            for point, i, side, frame in candidates[first:last]:
                segment = segments[i]
                if not side or start < segment["source_range"][0] or end > point + tolerance:
                    continue
                audio = segment["audio"]
                if any(a < end and start < b for a, b in
                       (*audio["mute_source_ranges"], *audio["ambience_source_ranges"])):
                    continue
                trailing.append({"clip": clip, "segment_index": i, "output_frame": frame,
                                 "source_seconds": point, "word_range": [start, end], **timing})
    return {"possible_word_cuts": sorted(findings, key=lambda x: x["output_frame"]),
            "trailing_ellipsis": sorted(trailing, key=lambda x: x["output_frame"]),
            "missing_transcripts": sorted(missing)}

def locate_dialogue(timeline, matches):
    """Map whole source phrases through consecutive audible segments of the rendered cut."""
    groups = []
    for shot in timeline["segments"]:
        audio = shot["audio"]
        if audio["source"] != "original":
            continue
        first, last = shot["source_range"]
        if "film_samples" in audio:
            begin, end = (sample / timeline["audio_sample_rate"] for sample in audio["film_samples"])
        else:
            begin, end = shot["start_seconds"], shot["end_seconds"]
        last = min(last, first + end - begin)
        offset = begin - first
        spans = [*audio["mute_source_ranges"], *audio["ambience_source_ranges"]]
        for left, right in sorted(spans) + [(last, last)]:
            stop = min(left, last)
            if first < stop:
                if (groups and groups[-1][0] == shot["clip"]
                        and abs(groups[-1][2] - first) < 1e-8
                        and abs(groups[-1][3] - offset) < 1e-8):
                    groups[-1][2] = stop
                else:
                    groups.append([shot["clip"], first, stop, offset])
            first = max(first, right)
    found = []
    for clip, start, end, offset in groups:
        for first, last in matches.get(clip, []):
            if start <= first < last <= end + 1e-9:
                found.append({"clip": clip, "source_seconds": [first, last],
                              "film_seconds": [first + offset, last + offset]})
    return sorted(found, key=lambda item: item["film_seconds"])


def shared_phrase_locations(timeline, occurrences, approved, audio_identity):
    """Trace matching timed tokens across synchronous hard cuts on verified common audio."""
    shots = timeline["segments"]
    cuts = {join["after_segment"] for join in timeline["joins"] if join["audio"]["type"] == "cut"}
    result = []
    for index, opening in enumerate(shots):
        clip = opening["clip"]
        start, end = opening["source_range"]
        for phrase in occurrences.get(clip, ()):
            first, last = phrase[0][0], max(pair[1] for pair in phrase)
            if not start <= first < end < last:
                continue
            parts = []
            cursor = first
            for pos in range(index, len(shots)):
                shot = shots[pos]
                owner = shot["clip"]
                left, right = shot["source_range"]
                if pos > index and (pos - 1 not in cuts or abs(left - cursor) > 1e-8):
                    break
                stop = min(right, last)
                if cursor >= stop or phrase not in occurrences.get(owner, ()):
                    break
                if not any(a <= cursor < stop <= b for a, b in approved.get(owner, ())):
                    break
                audible = locate_dialogue({**timeline, "segments": [shot]}, {owner: [(cursor, stop)]})
                if not audible:
                    break
                part = audible[0]
                if parts and abs(parts[-1]["film_seconds"][1] - part["film_seconds"][0]) > 1e-8:
                    break
                parts.append(part)
                cursor = stop
                if cursor == last:
                    owners = {item["clip"] for item in parts}
                    if len(owners) > 1 and len({audio_identity(key) for key in owners}) == 1:
                        result.append({"source_parts": parts, "film_seconds": [
                            parts[0]["film_seconds"][0], parts[-1]["film_seconds"][1]]})
                    break
    return result
