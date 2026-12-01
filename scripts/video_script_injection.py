#!/usr/bin/env python3
"""Find spoken direction ranges and render a local edit plan."""

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def run(*arguments):
    return subprocess.check_output([str(arg) for arg in arguments], text=True)


def media_info(path):
    if not path.is_file():
        raise ValueError(f"Media file does not exist: {path}")
    metadata = json.loads(run(
        "ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", path
    ))
    streams = metadata["streams"]
    video = next((stream for stream in streams
                  if stream["codec_type"] == "video"
                  and not stream.get("disposition", {}).get("attached_pic")), None)
    if video is None:
        raise ValueError(f"No video stream: {path}")
    duration = video.get("duration", metadata["format"].get("duration"))
    if duration in (None, "N/A"):
        duration = metadata["format"].get("duration", 0)
    duration = float(duration)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError(f"Invalid video duration: {path}")
    has_audio = any(stream["codec_type"] == "audio" for stream in streams)
    return duration, video["index"], has_audio


def tokens(text):
    return re.findall(r"[^\W_]+", text.casefold())


def timed_words(document):
    words = document["words"]
    if not isinstance(words, list):
        raise ValueError("Transcript needs a list of timed words")
    last_start = 0
    for word in words:
        start, end = float(word["start"]), float(word["end"])
        if not (math.isfinite(start) and math.isfinite(end) and last_start <= start <= end):
            raise ValueError("Transcript word times must be finite and ordered")
        last_start = start
        for token in tokens(word["word"]):
            yield token, start, end, word["word"].strip()


def marker_at(words, index, marker):
    group = words[index:index + len(marker)]
    return ([word[0] for word in group] == marker
            and all(right[1] - left[2] <= 0.8 for left, right in zip(group, group[1:])))


def note_text(words):
    # A source word can yield several normalized tokens, for example "wide-angle".
    original_words = dict.fromkeys((start, end, text) for _, start, end, text in words)
    return " ".join(text for _, _, text in original_words)


# Viewer-facing phrases in German and English. Require a completed sentence
# and a pause so an ordinary continuation of the direction stays ambiguous.
VLOG_RESUMPTION = re.compile(
    r"(?:(?:und|so|and) )?(?:"
    r"(?:hier|jetzt) geht (?:es|unser(?:e)? (?:spaziergang|tour|reise)|der vlog) weiter"
    r"|(?:schaut|seht) mal|wie ihr seht|(?:da vorne|hier) seht ihr|willkommen zurück"
    r"|(?:wir sind jetzt|jetzt sind wir)"
    r"|welcome back|as you can see|take a look|(?:now )?we are (?:back|at|here)"
    r"|(?:here|now) we (?:go|continue)"
    r")\b"
)


def note_without_closing_marker(words, opened, content, stop):
    for index in range(content + 1, stop):
        previous = words[index - 1]
        current = words[index]
        if current[1] - previous[2] < 0.35 or not previous[3].endswith((".", "!", "?")):
            continue
        if current[3].startswith(('"', "'", "„", "“", "‘", "»", "«")):
            continue
        following = " ".join(word[0] for word in words[index:min(index + 12, stop)])
        if VLOG_RESUMPTION.match(following):
            return {"start": opened, "end": previous[2],
                    "text": note_text(words[content:index]), "status": "inferred",
                    "resumes_at": current[1]}
    return {"start": opened, "end": None, "text": note_text(words[content:stop]),
            "status": "unclosed"}


def find_notes(document, opening, closing):
    start_marker, end_marker = tokens(opening), tokens(closing)
    if not start_marker or not end_marker or start_marker == end_marker:
        raise ValueError("Choose two distinct spoken markers")
    words = list(timed_words(document))
    notes = []
    opened = None
    content = 0
    index = 0
    while index < len(words):
        if marker_at(words, index, start_marker):
            if opened is not None:
                notes.append(note_without_closing_marker(words, opened, content, index))
            opened = words[index][1]
            index += len(start_marker)
            content = index
        elif opened is not None and marker_at(words, index, end_marker):
            end = words[index + len(end_marker) - 1][2]
            notes.append({"start": opened, "end": end,
                          "text": note_text(words[content:index]), "status": "closed"})
            opened = None
            index += len(end_marker)
        else:
            index += 1
    if opened is not None:
        notes.append(note_without_closing_marker(words, opened, content, len(words)))
    return notes


def save_new(path, document):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as file:
        json.dump(document, file, ensure_ascii=False, indent=2)
        file.write("\n")


def audio_pauses(source, duration):
    result = subprocess.run([
        "ffmpeg", "-hide_banner", "-nostdin", "-i", str(source), "-map", "0:a:0",
        "-af", "silencedetect=noise=-38dB:d=0.07", "-f", "null", "-",
    ], check=True, capture_output=True, text=True)
    pauses = []
    opened = None
    for kind, value in re.findall(r"silence_(start|end):\s*(-?\d+(?:\.\d+)?)", result.stderr):
        if kind == "start":
            opened = float(value)
        elif opened is not None:
            pauses.append((opened, float(value)))
            opened = None
    if opened is not None:
        pauses.append((opened, duration))
    return pauses


def mute_end(end, pauses, duration, resumes_at=None):
    if resumes_at is None:
        resumes_at = duration
    limit = min(duration, resumes_at, end + 0.20)
    for start, stop in pauses:
        if start > limit:
            break
        if stop > end and start < stop:
            # Give low-energy final consonants room inside the measured pause.
            point = min(start + 0.08, stop - 0.015, limit)
            if point > end and point >= start + 0.01:
                return round(point, 6)
    return min(end, duration)


def prepare(args):
    clips, segments = {}, []
    for index, (source, transcript) in enumerate(args.clip, 1):
        source = Path(source).resolve()
        duration, _, has_audio = media_info(source)
        notes = [] if transcript == "-" else find_notes(
            read_json(Path(transcript)), args.opening, args.closing
        )
        clip_id = f"clip-{index}"
        for note in notes:
            if note["start"] >= duration or (note["end"] is not None
                                             and note["end"] > duration + 0.1):
                raise ValueError(f"Transcript exceeds the video duration: {source}")
        resolved = [note for note in notes if note["end"] is not None]
        pauses = audio_pauses(source, duration) if has_audio and resolved else []
        clips[clip_id] = {
            "file": str(source),
            "direction_notes": notes,
            "mute": [[note["start"], mute_end(note["end"], pauses, duration,
                                              note.get("resumes_at"))]
                     for note in resolved],
        }
        segments.append({"clip": clip_id, "start": 0.0, "end": duration})
    save_new(args.output, {"version": 1, "clips": clips, "segments": segments})
    print(args.output)


def transcribe(args):
    source = args.source.resolve()
    target = args.output.resolve()
    if target.exists():
        raise ValueError(f"Output already exists: {target}")
    media_info(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vsi-transcript-", dir=target.parent) as work:
        command = [
            sys.executable, str(args.provider.resolve()), str(source),
            "--model", args.model, "--edit-dir", work,
        ]
        if args.language:
            command += ["--language", args.language]
        env = os.environ.copy()
        env.setdefault("CUDA_VISIBLE_DEVICES", "")
        subprocess.run(command, check=True, capture_output=True, text=True, env=env)
        document = read_json(Path(work) / "transcripts" / f"{source.stem}.json")
        list(timed_words(document))
        save_new(target, document)
    print(target)


def extract_frames(args):
    source = args.source.resolve()
    target = args.output.resolve()
    if target.exists() or args.max_frames < 1:
        raise ValueError("Choose a new output file and a positive frame limit")
    media_info(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="vsi-frames-", dir=target.parent))
    staged = work / source.name
    try:
        staged.symlink_to(source)
        provider_output = work / "report.json"
        subprocess.run([
            sys.executable, str(args.provider.resolve()), str(staged),
            "--no-transcribe", "--mode", args.mode, "--max-frames", str(args.max_frames),
            "--quiet", "--output", str(provider_output),
        ], check=True)
        document = read_json(provider_output)
        if not document.get("frames"):
            raise ValueError("OpenMontage produced no frames")
        provider_output.unlink()
        staged.unlink()
        document["video"] = str(source)
        save_new(target, document)
    except (OSError, ValueError, subprocess.CalledProcessError):
        shutil.rmtree(work)
        raise
    print(target)


def detect_shots(args):
    output = args.output.resolve()
    if output.exists():
        raise ValueError(f"Output already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vsi-shots-", dir=output.parent) as work:
        staged = Path(work) / "shots.json"
        subprocess.run([args.provider, "shots", str(args.source.resolve()),
                        "-o", str(staged), "--json"], check=True, stdout=subprocess.DEVNULL)
        save_new(output, read_json(staged))
    print(output)


def sphere_plan(args):
    from kinocut import Client

    source = args.source.resolve()
    if args.output.exists() or source.suffix.lower() != ".mp4":
        raise ValueError("Choose a new plan output and a stitched 360 MP4 source")
    media_info(source)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    board = Path(tempfile.mkdtemp(prefix="vsi-360-", dir=args.output.parent))
    try:
        plan = Client().propose_360_assembly(str(source), goal=args.goal,
                                             storyboard_dir=str(board), allow_cloud=False)
        if plan.get("artifact_kind") != "360_assembly_plan":
            raise ValueError(f"Kinocut could not propose a 360 assembly: {plan}")
        save_new(args.output, plan)
    except (OSError, ValueError, RuntimeError):
        shutil.rmtree(board)
        raise
    print(args.output)


def sphere_render(args):
    from kinocut import Client

    if args.output.suffix.lower() != ".mp4" or args.output.exists():
        raise ValueError("Choose a new .mp4 output")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    client = Client()
    plan = client.decide_360_assembly(read_json(args.plan), "approve")
    with tempfile.TemporaryDirectory(prefix="vsi-360-render-", dir=args.output.parent) as work:
        staged = Path(work) / "reframed.mp4"
        receipt = client.render_360_assembly(plan, str(staged))
        if not staged.is_file():
            raise ValueError(f"Kinocut could not render the 360 assembly: {receipt}")
        media_info(staged)
        os.link(staged, args.output)
    print(args.output)


def interval(bounds, duration):
    start, end = map(float, bounds)
    if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end <= duration + 0.001):
        raise ValueError(f"Invalid range {bounds!r} for {duration:.3f}-second clip")
    return start, min(end, duration)


def render_segment(source, output, start, end, stream, has_audio, mutes, size, fps):
    width, height = size
    length = end - start
    video = (
        f"fps={fps},scale={width}:{height}:force_original_aspect_ratio=decrease:"
        f"force_divisible_by=2,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    )
    command = ["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{start:.6f}", "-i", str(source)]
    if not has_audio:
        command += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    audio = ["aresample=48000", "aformat=channel_layouts=stereo", "apad"]
    overlaps = [
        f"(gte(t,{max(first - start, 0):.6f})*lt(t,{min(last - start, length):.6f}))"
        for first, last in mutes if first < end and start < last
    ]
    if overlaps:
        muted = "+".join(overlaps)
        channels = "|".join(f"if({muted},0,val({index}))" for index in range(2))
        audio.append(f"aeval=exprs='{channels}':c=same,aformat=channel_layouts=stereo")
    command += [
        "-map", f"0:{stream}", "-map", "0:a:0" if has_audio else "1:a:0",
        "-vf", video, "-af", ",".join(audio), "-t", f"{length:.6f}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "fast",
        "-c:a", "pcm_s16le", str(output),
    ]
    subprocess.run(command, check=True)


def render(args):
    if args.output.suffix.lower() != ".mp4":
        raise ValueError("Render output must have an .mp4 extension")
    if args.output.exists():
        raise ValueError(f"Output already exists: {args.output}")
    size = tuple(int(axis) for axis in args.size.lower().split("x"))
    if len(size) != 2 or any(axis < 2 or axis % 2 for axis in size) or args.fps < 1:
        raise ValueError("Use a positive frame rate and an even size such as 1920x1080")
    plan = read_json(args.plan)
    if plan["version"] != 1 or not plan["segments"]:
        raise ValueError("Expected a version 1 plan with at least one segment")
    clips = {}
    jobs = []
    for segment in plan["segments"]:
        clip_id = segment["clip"]
        if clip_id not in clips:
            clip = plan["clips"][clip_id]
            source = (args.plan.resolve().parent / clip["file"]).resolve()
            duration, stream, audio = media_info(source)
            mutes = [interval(bounds, duration) for bounds in clip["mute"]]
            clips[clip_id] = source, duration, stream, audio, mutes
        source, duration, stream, audio, mutes = clips[clip_id]
        start, end = interval((segment["start"], segment["end"]), duration)
        if end - start < 1 / args.fps:
            raise ValueError("An output segment must span at least one frame")
        jobs.append((source, start, end, stream, audio, mutes))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vsi-", dir=args.output.parent) as temp:
        folder = Path(temp)
        for index, (source, start, end, stream, audio, mutes) in enumerate(jobs):
            render_segment(source, folder / f"{index}.mkv", start, end, stream, audio,
                           mutes, size, args.fps)
        manifest = folder / "concat.txt"
        manifest.write_text("".join(f"file '{index}.mkv'\n" for index in range(len(jobs))),
                            encoding="utf-8")
        final = folder / "final.mp4"
        run("ffmpeg", "-v", "error", "-nostdin", "-f", "concat", "-safe", "1",
            "-i", manifest, "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", final)
        media_info(final)
        os.link(final, args.output)
    print(args.output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True)

    draft = commands.add_parser("prepare", help="Build an edit plan from word-timed transcripts")
    draft.add_argument("--clip", nargs=2, action="append", required=True,
                       metavar=("VIDEO", "TRANSCRIPT"),
                       help="Repeat in source order. Use - for a clip without speech.")
    draft.add_argument("--opening", default="direction on")
    draft.add_argument("--closing", default="back to filming")
    draft.add_argument("--output", type=Path, required=True)
    draft.set_defaults(handler=prepare)

    speech = commands.add_parser("transcribe", help="Run video-cut's local transcription")
    speech.add_argument("source", type=Path)
    speech.add_argument("--provider", type=Path, required=True,
                        help="Path to video-cut's transcribe_local.py")
    speech.add_argument("--language", help="Transcription language code")
    speech.add_argument("--model", default="small")
    speech.add_argument("--output", type=Path, required=True)
    speech.set_defaults(handler=transcribe)

    frames = commands.add_parser("frames", help="Collect timecoded images with OpenMontage")
    frames.add_argument("source", type=Path)
    frames.add_argument("--provider", type=Path, required=True,
                        help="Path to OpenMontage's understand_video.py")
    frames.add_argument("--mode", choices=("scene", "keyframe", "interval"), default="interval")
    frames.add_argument("--max-frames", type=int, default=24)
    frames.add_argument("--output", type=Path, required=True)
    frames.set_defaults(handler=extract_frames)

    shots = commands.add_parser("shots", help="Measure cuts and dissolves with detection-skill")
    shots.add_argument("source", type=Path)
    shots.add_argument("--provider", default="detection", help="Path to the detection CLI")
    shots.add_argument("--output", type=Path, required=True)
    shots.set_defaults(handler=detect_shots)

    sphere = commands.add_parser("sphere-plan", help="Propose virtual cameras with Kinocut")
    sphere.add_argument("source", type=Path)
    sphere.add_argument("--goal", default="360 single 16:9")
    sphere.add_argument("--output", type=Path, required=True)
    sphere.set_defaults(handler=sphere_plan)

    reframed = commands.add_parser("sphere-render", help="Render a reviewed Kinocut plan")
    reframed.add_argument("plan", type=Path)
    reframed.add_argument("--output", type=Path, required=True)
    reframed.set_defaults(handler=sphere_render)

    export = commands.add_parser("render", help="Render a version 1 edit plan to MP4")
    export.add_argument("plan", type=Path)
    export.add_argument("--size", default="1920x1080")
    export.add_argument("--fps", type=int, default=30)
    export.add_argument("--output", type=Path, required=True)
    export.set_defaults(handler=render)

    args = parser.parse_args()
    try:
        args.handler(args)
    except subprocess.CalledProcessError as error:
        parser.exit(1, f"Media command failed: {error.cmd[0]} (exit {error.returncode})\n"
                       + (error.stderr or ""))
    except (OSError, ValueError, KeyError, TypeError, ImportError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
