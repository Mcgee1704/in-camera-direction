"""Prepare local A/B cut reviews and verify protected media across revisions."""

import hashlib
import json
import math
from pathlib import Path
import subprocess

try:
    from .export_quality import verify_export
except ImportError:
    from export_quality import verify_export


def _ffmpeg(*arguments):
    return subprocess.check_output(
        ["ffmpeg", "-nostdin", "-v", "error", *map(str, arguments)], text=True,
    )


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _picture(source, start, end, *, frames=False, input_options=()):
    selection = f"start_frame={start}:end_frame={end}" if frames else f"start={start}:end={end}"
    return _ffmpeg(
        *input_options, "-i", source, "-map", "0:v:0", "-an",
        "-vf", f"trim={selection},setpts=PTS-STARTPTS,format=yuv444p16le",
        # A nominal frame-rate clock can round away small changes in presentation time.
        "-fps_mode", "passthrough", "-enc_time_base", "1:1000000",
        "-c:v", "rawvideo", "-threads", "1",
        "-f", "framehash", "-hash", "sha256", "-",
    )


def compare_picture_frames(first, second, a_start, b_start, count, *, input_options=()):
    if min(a_start, b_start) < 0 or count <= 0:
        raise ValueError("Choose nonnegative starting frames and a positive frame count.")
    a, b = (_picture(path, start, start + count, frames=True, input_options=input_options)
            for path, start in ((first, a_start), (second, b_start)))
    frames = [sum(line[:1].isdigit() for line in result.splitlines()) for result in (a, b)]
    return {"start_frames": [a_start, b_start], "requested_frames": count, "frames": frames,
            "identical": a == b and frames == [count, count]}


def _sound(source):
    return _ffmpeg(
        "-i", source, "-map", "0:a:0", "-vn", "-c:a", "pcm_s32le",
        "-f", "hash", "-hash", "sha256", "-",
    ).strip()


def _review(args, save):
    sources = [path.resolve(strict=True) for path in (args.a, args.b)]
    if sources[0] == sources[1] or not all(path.is_file() for path in sources):
        raise ValueError("Provide two different video files.")

    specs = [verify_export(path, check_borders=True) for path in sources]
    if any(report["measurements"].get("video_stream") is None for report in specs):
        raise ValueError("Both inputs require a decoded video stream.")
    duration = min((report["measurements"]["duration"] or 0) for report in specs)
    if any(not math.isfinite(at) or not 0 <= at < duration for at in args.cover):
        raise ValueError("Cover times must be inside both videos.")
    if any(not (0 <= start < end <= duration) for start, end in args.protect_video):
        raise ValueError("Protected picture ranges must be inside both videos.")
    protected = []
    for start, end in args.protect_video:
        first, second = (_picture(path, start, end) for path in sources)
        frames = [sum(line[:1].isdigit() for line in result.splitlines()) for result in (first, second)]
        protected.append({"start": start, "end": end, "frames": frames,
                          "identical": first == second and frames[0] > 0})

    for a, b, count in args.protect_frames:
        protected.append(compare_picture_frames(*sources, a, b, count))

    audio_identical = None
    if args.match_audio:
        streams = [json.loads(subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
             "stream=channels,channel_layout,sample_rate", "-of", "json", str(path)], text=True,
        ))["streams"] for path in sources]
        if not all(streams):
            raise ValueError("Audio comparison requires an audio track in both videos.")
        audio_identical = streams[0] == streams[1] and _sound(sources[0]) == _sound(sources[1])

    args.output.mkdir(parents=True, exist_ok=False)
    versions = []
    for label, source, spec in zip(("A", "B"), sources, specs):
        covers = []
        for index, at in enumerate(args.cover, 1):
            name = f"{label}-cover-{index}.jpg"
            _ffmpeg("-ss", at, "-i", source, "-map", "0:v:0", "-frames:v", 1,
                    "-vf", "scale=320:570:force_original_aspect_ratio=decrease", "-q:v", 2,
                    args.output / name)
            if not (args.output / name).is_file():
                raise ValueError(f"No decoded frame for {label} at {at:g} seconds.")
            covers.append({"time": at, "file": name})
        versions.append({"label": label, "file": str(source), "sha256": _digest(source),
                         "technical_review": spec, "covers": covers})

    passed = all(spec["status"] == "passed" for spec in specs) and all(
        span["identical"] for span in protected) and audio_identical is not False
    result = args.output / "review.json"
    save(result, {"version": 1, "ok": passed, "versions": versions,
                  "protected_picture": protected, "decoded_first_audio_identical": audio_identical,
                  "editorial_review": "pending"})
    print(result)
    if not passed:
        raise ValueError("A technical or protected-media check failed. See review.json.")


def _review_captions(args, save):
    try:
        from subtitle_skill.errors import SubtitleSkillError
        from subtitle_skill.formats.srt import parse_srt
        from subtitle_skill.validation import validate_document
    except ImportError as error:
        raise ValueError("Install the optional subtitle-skill in the CLI Python environment.") from error

    video = json.loads(subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=duration:format=duration", "-of", "json", str(args.video)], text=True,
    ))
    if not video.get("streams"):
        raise ValueError("Caption review requires a video stream.")
    duration = float(video["streams"][0].get("duration") or video["format"]["duration"])
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Video duration must be positive and finite.")
    count = None
    error = None
    try:
        document = parse_srt(args.captions.read_text(encoding="utf-8-sig"), language=args.language)
        count = len(document.cues)
        issues = [issue.to_dict() for issue in validate_document(document, video_duration=duration)]
    except SubtitleSkillError as failure:
        error = failure.to_dict()
        issues = error.get("details", [])
    ok = error is None and bool(count) and not any(issue["code"] == "CUE_OVERLAP" for issue in issues)
    save(args.output, {"ok": ok, "video_sha256": _digest(args.video), "srt_sha256": _digest(args.captions),
                       "video_duration": duration, "cue_count": count, "issues": issues, "error": error,
                       "wording_and_render_review": "pending"})
    print(args.output)
    if not ok:
        raise ValueError("Caption validation failed. See the review report.")


def add_cut_review_command(commands, save):
    command = commands.add_parser("review-cuts", help="Prepare a local A/B review with export and revision checks")
    command.add_argument("a", type=Path)
    command.add_argument("b", type=Path)
    command.add_argument("--cover", type=float, action="append", default=[], metavar="SECONDS")
    command.add_argument("--protect-video", type=float, nargs=2, action="append", default=[],
                         metavar=("START", "END"))
    command.add_argument("--match-audio", action="store_true", help="Require identical decoded first audio streams")
    command.add_argument("--protect-frames", type=int, nargs=3, action="append", default=[],
                         metavar=("A_START", "B_START", "COUNT"),
                         help="Compare a shot at different zero-based film frames in A and B")
    command.add_argument("--output", type=Path, required=True, help="New directory for the review")
    command.set_defaults(handler=lambda args: _review(args, save))
    captions = commands.add_parser("review-captions", help="Validate local SRT cues against a specific export")
    captions.add_argument("video", type=Path)
    captions.add_argument("captions", type=Path)
    captions.add_argument("--language", default="de")
    captions.add_argument("--output", type=Path, required=True)
    captions.set_defaults(handler=lambda args: _review_captions(args, save))
