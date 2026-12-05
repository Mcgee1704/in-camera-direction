"""Verify local export decodability and report measured A/V observations."""

import json
import math
import os
import re
import subprocess
from collections import deque
from fractions import Fraction
from pathlib import Path


PROBE_LIMIT = 256 * 1024
LINE_LIMIT = 4096
EVENT_LIMIT = 12
FPS_TOLERANCE = 0.001
DETECTORS = {
    "black_picture": ("blackdetect", "blackdetect=d=0.5:pix_th=0.1:pic_th=0.98",
                      {"minimum_duration": 0.5, "pixel_threshold": 0.1,
                       "minimum_black_fraction": 0.98}),
    "still_picture": ("freezedetect", "freezedetect=n=-60dB:d=1",
                      {"minimum_duration": 1.0, "noise_db": -60}),
    "audio_silence": ("silencedetect", "silencedetect=n=-60dB:d=0.5",
                      {"minimum_duration": 0.5, "noise_dbfs": -60}),
    "audio_levels": ("astats", "astats=measure_perchannel=none:measure_overall=Peak_level+RMS_level",
                     {}),
}
EVENT_CODES = {
    "black_start": "black_picture",
    "freeze_start": "still_picture",
    "silence_start": "audio_silence",
}
EVENT = re.compile(
    r"\[(?:blackdetect|freezedetect|silencedetect)(?:@vsi_\w+)? @ [^\]]+\]"
    r"[^\r\n]*?\b(black_start|freeze_start|silence_start):\s*([-+\d.eE]+)"
)
LEVEL = re.compile(r"\[astats(?:@vsi_audio_levels)? @ [^\]]+\] (Peak|RMS) level dB:\s*(\S+)")
ERROR_LINE = re.compile(r"error|invalid|fail|corrupt|partial|not permitted|empty|missing", re.I)


def _bounded_output(command):
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT) as process:
        output = process.stdout.read(PROBE_LIMIT + 1)
        if len(output) > PROBE_LIMIT:
            process.kill()
            return None, "Media metadata exceeds the verification output limit"
        status = process.wait()
    return status, output.decode("utf-8", errors="replace")


def _positive_number(value):
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _fps(value):
    try:
        return _positive_number(Fraction(str(value)))
    except (ValueError, ZeroDivisionError, OverflowError):
        return None


def _probe(source):
    status, output = _bounded_output([
        "ffprobe", "-v", "error", "-protocol_whitelist", "file",
        "-show_entries", "stream=index,codec_type,width,height,avg_frame_rate,duration:"
        "stream_disposition=attached_pic:format=duration",
        "-of", "json", str(source),
    ])
    if status != 0:
        raise ValueError(output.strip()[:LINE_LIMIT] or "Could not read media metadata")
    try:
        return json.loads(output)
    except ValueError as error:
        raise ValueError("Could not parse media metadata") from error


def _available_filters():
    status, output = _bounded_output(["ffmpeg", "-hide_banner", "-filters"])
    if status != 0:
        return set()
    return set(re.findall(r"^\s*[TSC.]{2,3}\s+(\w+)\s+", output, flags=re.MULTILINE))


def _decode(source, streams, video_filters, audio_filters, observations):
    command = [
        "ffmpeg", "-hide_banner", "-nostats", "-loglevel", "repeat+info", "-nostdin", "-xerror",
        "-err_detect", "explode", "-protocol_whitelist", "file", "-i", str(source),
    ]
    for stream in streams:
        command.extend(["-map", f"0:{stream['index']}"])
    if video_filters:
        command.extend(["-filter:v:0", ",".join(video_filters)])
    if audio_filters:
        command.extend(["-filter:a:0", ",".join(audio_filters)])
    command.extend(["-abort_on", "empty_output+empty_output_stream", "-f", "null", "-"])
    diagnostics = deque(maxlen=8)
    levels = {}
    last_event = {}
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE) as process:
        while raw := process.stderr.readline(LINE_LIMIT):
            line = raw.decode("utf-8", errors="replace")
            event = EVENT.search(line)
            level = LEVEL.search(line)
            if event:
                timestamp = float(event[2])
                code = EVENT_CODES[event[1]]
                if math.isfinite(timestamp) and last_event.get(code) != timestamp:
                    last_event[code] = timestamp
                    observation = observations[code]
                    observation["count"] += 1
                    if len(observation["start_seconds"]) < EVENT_LIMIT:
                        observation["start_seconds"].append(timestamp)
            elif level:
                levels[level[1].lower()] = float(level[2])
            elif ERROR_LINE.search(line):
                diagnostics.append(line.strip())
        status = process.wait()
    return status, levels, list(diagnostics)


def _expectations(size, fps, duration, duration_tolerance):
    if size is not None and (
        not isinstance(size, (list, tuple)) or len(size) != 2
        or any(type(axis) is not int or axis <= 0 for axis in size)
    ):
        raise ValueError("size must contain positive integer width and height")
    expected_fps = _fps(fps)
    if fps is not None and expected_fps is None:
        raise ValueError("fps must be a positive number or fraction")
    expected_duration = _positive_number(duration)
    if duration is not None and (isinstance(duration, bool) or expected_duration is None):
        raise ValueError("duration must be a finite positive number")
    tolerance = _positive_number(duration_tolerance) if duration_tolerance else 0.0
    if type(duration_tolerance) not in (int, float) or tolerance is None:
        raise ValueError("duration tolerance must be a finite nonnegative number")
    return {
        "size": list(size) if size is not None else None,
        "fps": expected_fps,
        "duration": expected_duration,
        "duration_tolerance": tolerance,
        "fps_tolerance": FPS_TOLERANCE,
    }


def _check_specs(actual, expected, report):
    for field in ("size", "fps", "duration"):
        wanted = expected[field]
        measured = actual[field]
        if wanted is None:
            continue
        if measured is None:
            report["errors"].append({"code": "spec_unavailable", "field": field, "expected": wanted})
        elif (measured != wanted if field == "size"
              else abs(measured - wanted) > expected[f"{field}_tolerance"]):
            report["errors"].append({"code": "spec_mismatch", "field": field,
                                     "expected": wanted, "actual": measured})


def slanted_border(frame):
    """Look for a straight, sloping near-black boundary across half the picture width."""
    for rows in (range(36), range(71, 35, -1)):
        depths = []
        for x in range(8, 121, 8):
            depth = next((i for i, y in enumerate(rows) if frame[y * 128 + x] > 12), 36)
            depths.append(depth)
        for i in range(len(depths) - 7):
            section = depths[i:i + 8]
            delta = section[-1] - section[0]
            if min(section) < 1 or max(section) == 36 or abs(delta) < 3:
                continue
            if all(abs(depth - section[0] - delta * j / 7) <= 1 for j, depth in enumerate(section)):
                return True
    return False


def horizontal_black_bars(frame):
    """Recognize a pair of near-level black bands with visible picture between them."""
    edges = []
    for rows in (range(36), range(71, 35, -1)):
        depths = sorted(next((i for i, y in enumerate(rows) if frame[y * 128 + x] > 12), 36)
                        for x in range(4, 128, 8))
        # Allow one dark foreground object or bright corner among sixteen columns.
        if depths[1] < 2 or depths[-2] >= 36 or depths[-2] - depths[1] > 2:
            return False
        edges.append(depths[len(depths) // 2])
    return abs(edges[0] - edges[1]) <= 2


def check_picture_borders(source, video, duration, fps, report):
    hits = {"slanted_black_border": [], "horizontal_black_bars": []}
    sampled = []
    count = min(8, max(1, round(duration * fps)))
    for i in range(count):
        at = min(duration * (i + .5) / count, max(0, duration - 1 / fps))
        result = subprocess.run([
            "ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file", "-ss", str(at),
            "-i", str(source), "-map", f"0:{video['index']}", "-frames:v", "1",
            "-vf", "scale=128:72", "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1",
        ], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if result.returncode == 0 and len(result.stdout) == 128 * 72:
            sampled.append(at)
            if slanted_border(result.stdout):
                hits["slanted_black_border"].append(at)
            if horizontal_black_bars(result.stdout):
                hits["horizontal_black_bars"].append(at)
    for code, times in hits.items():
        report["thresholds"][code] = {
            "status": "active" if sampled else "unavailable", "requested_samples": count,
            "sampled_seconds": sampled, "sample_size": [128, 72], "maximum_black_level": 12,
        }
        if times:
            report["warnings"].append({"code": code, "count": len(times), "sample_seconds": times})


def verify_export(source, *, size=None, fps=None, duration=None, duration_tolerance=0.1, check_borders=False):
    """Decode all audio/video streams and measure the first playable video and audio track."""
    source = Path(source).resolve()
    expected = _expectations(size, fps, duration, duration_tolerance)
    report = {
        "version": 1, "source": str(source), "status": "failed", "expectations": expected,
        "errors": [], "warnings": [], "decode": {"status": "not_run"},
        "measurements": {}, "thresholds": {
            "true_peak_dbfs": {"status": "not_measured"},
            "loudness_lufs": {"status": "not_measured"},
        },
        "editorial_review": "not_run",
    }
    try:
        if not source.is_file():
            raise ValueError("Source must be a local media file")
        document = _probe(source)
    except (ValueError, OSError) as error:
        report["errors"].append({"code": "metadata_failed", "message": str(error)})
        return report

    streams = [stream for stream in document.get("streams", [])
               if stream["codec_type"] in ("audio", "video")]
    video = next((stream for stream in streams if stream["codec_type"] == "video"
                  and not stream.get("disposition", {}).get("attached_pic")), None)
    audio = next((stream for stream in streams if stream["codec_type"] == "audio"), None)
    if not (video or audio):
        report["errors"].append({"code": "no_media_streams"})
        return report

    width_height = [video.get("width"), video.get("height")] if video else None
    actual = {
        "size": width_height if width_height and all(width_height) else None,
        "fps": _fps(video.get("avg_frame_rate")) if video else None,
        "duration": _positive_number(document.get("format", {}).get("duration")),
    }
    report["measurements"].update(actual)
    report["measurements"]["video_stream"] = video["index"] if video else None
    _check_specs(actual, expected, report)
    if video:
        streams = [video, *(stream for stream in streams if stream is not video)]
    try:
        available = _available_filters()
        video_filters, audio_filters, observations = [], [], {}
        for code, (name, filters, threshold) in DETECTORS.items():
            measures_video = code in ("black_picture", "still_picture")
            track = video if measures_video else audio
            status = "active" if track and name in available else "unsupported" if track else "no_stream"
            report["thresholds"][code] = {"status": status, **threshold}
            if code != "audio_levels":
                observations[code] = {"count": 0, "start_seconds": []}
            if status == "active":
                target = video_filters if measures_video else audio_filters
                _, options = filters.split("=", 1)
                target.append(f"{name}@vsi_{code}={options}")
        status, levels, diagnostics = _decode(source, streams, video_filters, audio_filters, observations)
    except (OSError, ValueError) as error:
        status, levels, diagnostics = None, {}, [str(error)]
    report["decode"] = {"status": "passed" if status == 0 else "failed",
                        "streams": [stream["index"] for stream in streams]}
    if status != 0:
        report["errors"].append({"code": "decode_failed", "diagnostics": diagnostics})
        return report

    if check_borders:
        if video and actual["duration"] and actual["fps"]:
            check_picture_borders(source, video, actual["duration"], actual["fps"], report)
        else:
            for code in ("slanted_black_border", "horizontal_black_bars"):
                report["thresholds"][code] = {"status": "unavailable" if video else "no_stream"}

    peak, rms = levels.get("peak"), levels.get("rms")
    report["measurements"]["audio"] = {
        "stream": audio["index"] if audio else None,
        "digital_silence": peak == -math.inf if peak is not None else None,
        "sample_peak_dbfs": peak if peak is not None and math.isfinite(peak) else None,
        "rms_dbfs": rms if rms is not None and math.isfinite(rms) else None,
    }
    if report["thresholds"]["audio_levels"]["status"] == "active" and not all(
        level is not None and (math.isfinite(level) or level == -math.inf) for level in (peak, rms)
    ):
        report["thresholds"]["audio_levels"]["status"] = "unavailable"
    for code, observation in observations.items():
        if observation["count"]:
            report["warnings"].append({"code": code, **observation})
    report["status"] = "failed" if report["errors"] else "passed"
    return report


def _run_verify(args):
    size = None
    if args.size is not None:
        try:
            size = tuple(int(axis) for axis in args.size.lower().split("x"))
        except ValueError as error:
            raise ValueError("size must be WIDTHxHEIGHT") from error
    if args.relative_source and args.output is None:
        raise ValueError("--relative-source requires an output report path.")
    report = verify_export(args.source, size=size, fps=args.fps, duration=args.duration,
                           duration_tolerance=args.duration_tolerance, check_borders=args.check_borders)
    if args.relative_source:
        report["source"] = os.path.relpath(report["source"], args.output.parent.resolve())
    result = json.dumps(report, indent=2, allow_nan=False)
    if args.output is None:
        print(result)
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as file:
            file.write(result + "\n")
        print(args.output)
    if report["status"] == "failed":
        raise SystemExit(1)


def add_verify_command(commands):
    verify = commands.add_parser("verify-export", help="Decode and measure a local export")
    verify.add_argument("source", type=Path)
    verify.add_argument("--size", help="Expected encoded size as WIDTHxHEIGHT")
    verify.add_argument("--fps", help="Expected average frame rate as a number or fraction")
    verify.add_argument("--duration", type=float, help="Expected container duration in seconds")
    verify.add_argument("--duration-tolerance", type=float, default=0.1, help="Tolerance in seconds")
    verify.add_argument("--check-borders", action="store_true", help="Sample the picture for slanted borders and paired horizontal black bars")
    verify.add_argument("--output", type=Path, help="Write a new JSON report to this path")
    verify.add_argument("--relative-source", action="store_true",
                        help="Record the film path relative to the saved report for workspace transfer")
    verify.set_defaults(handler=_run_verify)
