"""Build bounded local context for the next editorial decision."""

import hashlib
import json
import math
import re
from pathlib import Path


ROUTES = {
    "media-check": ("deterministic", 0, 0),
    "describe-shot": ("small-local", 3, 1200),
    "speech-boundary": ("focused", 2, 2400),
    "ambiguous-direction": ("focused", 5, 2800),
    "subject-choice": ("focused", 5, 1600),
    "story-decision": ("focused", 5, 3600),
}


def local_ai_disabled():
    return (Path.home() / ".config" / "in-camera-direction" / "no-local-ai").exists()


def digest(document):
    encoded = json.dumps(document, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def read_document(path):
    return json.loads(path.read_text(encoding="utf-8"))


def finite_time(value):
    return type(value) in (float, int) and math.isfinite(value)


def selected_frames(frames, root, start, end, cap):
    if cap == 0:
        return []
    choices = sorted((item for item in frames
                      if finite_time(item.get("seek_seconds")) and start <= item["seek_seconds"] < end),
                     key=lambda item: item["seek_seconds"])
    if len(choices) > cap:
        choices = [choices[len(choices) * (2 * index + 1) // (2 * cap)]
                   for index in range(cap)]
    selected = []
    for item in choices:
        location = root / item["file"]
        if not location.resolve().is_relative_to(root) or not location.is_file():
            raise ValueError("An inventory frame is missing or escapes the evidence directory.")
        with location.open("rb") as stream:
            checksum = hashlib.file_digest(stream, "sha256").hexdigest()
        selected.append({"seek_seconds": item["seek_seconds"], "evidence_file": item["file"],
                         "sha256": checksum})
    return selected


def selected_words(document, start, end, limit, *, whole_words_only):
    choices = []
    used = 0
    truncated = False
    for word in document["words"]:
        first, last, content = word["start"], word["end"], word["word"]
        if not (finite_time(first) and finite_time(last) and 0 <= first <= last and isinstance(content, str)):
            raise ValueError("Expected finite timecodes and text for each transcript word.")
        if last <= start or first >= end:
            continue
        if whole_words_only and (first < start or last > end):
            truncated = True
            continue
        if used + len(content) + 1 > limit:
            truncated = True
            break
        used += len(content) + 1
        choices.append({"start": first, "end": last, "word": content})
    return choices, truncated


def build_packet(inventory, clip_id, start, end, task, transcript=None, *, hosted_only=False):
    if not (finite_time(start) and finite_time(end) and 0 <= start < end):
        raise ValueError("Choose a finite, non-empty source time range.")
    inventory = inventory.resolve()
    report = read_document(inventory)
    if report["version"] != 1:
        raise ValueError("Expected a version 1 inventory.")
    clip = next((row for row in report["sources"] if row.get("clip") == clip_id), None)
    if clip is None or clip["status"] != "ready":
        raise ValueError("Choose a ready clip ID from the inventory.")
    if end > clip["duration_seconds"]:
        raise ValueError("The review range exceeds the clip duration.")
    tier, cap, character_limit = ROUTES[task]
    if tier != "deterministic" and (hosted_only or local_ai_disabled()):
        tier = "hosted-routine" if tier == "small-local" else "hosted-focused"
    frames = selected_frames(clip["frames"], inventory.parent, start, end, cap)
    words, truncated = ([], False)
    if transcript is not None and character_limit:
        document = read_document(transcript)
        if "source_hash" in document:
            checksum = clip.get("sha256")
            if not isinstance(checksum, str) or not re.fullmatch(r"[a-f0-9]{64}", checksum):
                raise ValueError("This transcript needs a source identity. Rebuild the inventory with inspect --hash.")
            if document["source_hash"] != checksum:
                raise ValueError("Transcript source_hash does not match the selected inventory clip.")
        words, truncated = selected_words(document, start, end, character_limit,
                                          whole_words_only=tier.startswith("hosted-"))
    # File names, private creation metadata and unrelated speech stay in the local inventory.
    fields = ("duration_seconds", "picture_start_seconds", "encoded_size", "average_frame_rate", "video_codec",
              "display_rotation_degrees", "projection_metadata", "color")
    result = {
        "version": 1,
        "task": task,
        "recommended_tier": tier,
        "source": clip_id,
        "source_range": [start, end],
        "source_identity": {key: clip[key] for key in ("size_bytes", "modified_ns", "sha256") if key in clip},
        "technical": {key: clip[key] for key in fields if key in clip},
        "frames": frames,
        "words": words,
        "candidate_transcript_truncated": truncated,
        "budget": {"maximum_frames": cap, "maximum_characters": character_limit},
    }
    result["context_sha256"] = digest(result)
    return result


def review_packet(args):
    packet = build_packet(args.inventory, args.clip, args.start, args.end, args.task, args.transcript,
                          hosted_only=args.hosted_only)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(packet, file, ensure_ascii=True, indent=2)
        file.write("\n")
    print(args.output)


def add_review_command(commands):
    packet = commands.add_parser("review-packet", help="Select bounded evidence and recommend a model tier")
    packet.add_argument("inventory", type=Path)
    packet.add_argument("--clip", required=True, help="Clip ID from the inventory")
    packet.add_argument("--start", type=float, required=True)
    packet.add_argument("--end", type=float, required=True)
    packet.add_argument("--task", choices=ROUTES, required=True)
    packet.add_argument("--hosted-only", action="store_true",
                        help="Reserve model interpretation for a hosted assistant, including after transfer")
    packet.add_argument("--transcript", type=Path)
    packet.add_argument("--output", type=Path, required=True)
    packet.set_defaults(handler=review_packet)
