"""Use optional local tools for reference, vertical, sound and delivery workflows."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def _file(path):
    path = path.expanduser().resolve()
    if not path.is_file():
        raise ValueError(f"Expected a local file: {path}")
    return path


def _output(path):
    path = path.expanduser().absolute()
    if path.exists() or path.is_symlink():
        raise FileExistsError(f"Output already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _provider(args, path):
    return _file(args.skills_dir / path)


def _json_command(*command, env=None):
    result = subprocess.run(command, check=True, text=True, stdout=subprocess.PIPE, env=env)
    return json.loads(result.stdout)


def _reference(args, save):
    source, output = _file(args.source), _output(args.output)
    extract = _provider(args, "analyze-reference/scripts/extract_frames.py")
    detect = _provider(args, "analyze-reference/scripts/detect_cuts.py")
    with tempfile.TemporaryDirectory(prefix="vsi-reference-", dir=output.parent) as directory:
        frames = Path(directory) / "frames"
        result = _json_command(sys.executable, "-B", extract, source, frames,
                               env={**os.environ, "TMPDIR": directory})
        if not result["frames"]:
            raise ValueError("Reference analysis requires a decoded picture sequence.")
        flags = ["--soft"] if args.soft else []
        report = _json_command(sys.executable, "-B", detect, frames, *flags)
    save(output, {"source": str(source), **report})
    print(output)


def _vertical(args, save):
    tracks, output = _file(args.tracks), _output(args.output)
    detection = _provider(args, "detection-skill/bin/detection")
    options = []
    for flag, path in (("--shots", args.shots), ("--objects", args.objects)):
        if path is not None:
            options.extend((flag, _file(path)))
    with tempfile.TemporaryDirectory(prefix="vsi-vertical-", dir=output.parent) as directory:
        report = _json_command(detection, "reframe", tracks, "--aspect", "9:16",
                               *options, "-o", Path(directory) / "crop.json", "--json")
    if report.get("schema") != "detection-skill/reframe@1" or not report.get("windows"):
        raise ValueError("Detection returned no usable crop windows.")
    save(output, report)
    print(output)


def _stabilize(args):
    source, output = _file(args.source), _output(args.output)
    if output.suffix.lower() != ".mp4":
        raise ValueError("Choose a new .mp4 output for the stabilized shot.")
    provider = _provider(args, "ffmpeg-stabilize/scripts/stabilize.py")
    method = ("deshake",) if args.deshake else ("stabilize", "--zoom", "auto")
    with tempfile.TemporaryDirectory(prefix="vsi-stabilize-", dir=output.parent) as directory:
        staged = Path(directory) / "stabilized.mp4"
        subprocess.run([sys.executable, "-B", provider, *method, "-i", source, "-o", staged],
                       check=True, text=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        os.link(staged, output)
    print(output)


def _sound(args, save):
    source, output = _file(args.source), _output(args.output)
    lens = _provider(args, "audio-lens/bin/audio-lens.js")
    listen = _provider(args, "listen-audio/scripts/listen.py")
    audio_python = listen.parent.parent / ".venv" / "bin" / "python"
    if not audio_python.is_file():
        audio_python = sys.executable
    probe = _json_command("ffprobe", "-v", "error", "-protocol_whitelist", "file",
                          "-select_streams", "a:0", "-show_entries", "stream=channels", "-of", "json", source)
    if not probe["streams"]:
        raise ValueError("Audio review requires an audio stream.")
    with tempfile.TemporaryDirectory(prefix="vsi-sound-", dir=output.parent) as directory:
        staged = Path(directory)
        wav = staged / "channel.wav"
        channels = []
        for channel in range(probe["streams"][0]["channels"]):
            subprocess.run([
                "ffmpeg", "-v", "error", "-nostdin", "-y", "-protocol_whitelist", "file", "-i", source,
                "-map", "0:a:0", "-af", f"pan=mono|c0=c{channel}", "-c:a", "pcm_f32le", wav,
            ], check=True)
            metrics = _json_command("node", lens, "analyze", wav, "--peak", "--rms", "--clips", "--silence-ratio")
            channels.append({"channel": channel + 1, **metrics})
        wav.unlink()
        save(staged / "audio-lens.json", {"source": str(source), "audio_stream": 0, "channels": channels})
        subprocess.run([audio_python, "-B", listen, source, "--out", "."],
                       cwd=staged, stdout=subprocess.DEVNULL, check=True)
        if not all((staged / name).is_file() for name in ("report.json", "report.md", "spectrogram.png")):
            raise ValueError("Listen Audio did not produce the complete acoustic report.")
        shutil.copytree(staged, output)
    print(output)


def _youtube(args, save):
    source, output = _file(args.source), _output(args.output)
    upload = _provider(args, "youtube-publish/scripts/upload.mjs")
    ledger = args.ledger.expanduser().absolute()
    jobs = [{"file": str(source), "title": args.title, "description": args.description, "privacy": "private"}]
    with tempfile.TemporaryDirectory(prefix="vsi-youtube-", dir=output.parent) as directory:
        manifest = Path(directory) / "jobs.json"
        save(manifest, jobs)
        result = _json_command("node", upload, "--jobs", manifest, "--ledger", ledger, "--dry-run")
    if result.get("ok") is not True or result.get("dryRun") is not True:
        raise ValueError("YouTube Publish did not confirm an offline dry run.")
    save(output, {"jobs": jobs, "validation": result})
    print(output)


def add_companion_commands(commands, save):
    def command(name, help_text, handler, *, input_name="source"):
        parser = commands.add_parser(name, help=help_text)
        parser.add_argument(input_name, type=Path)
        default = os.environ.get("IN_CAMERA_DIRECTION_SKILLS_DIR", ".agents/skills")
        parser.add_argument("--skills-dir", type=Path, default=Path(default),
                            help="Directory with the optional tool skills")
        parser.add_argument("--output", type=Path, required=True)
        parser.set_defaults(handler=handler)
        return parser

    reference = command("analyze-reference", "Measure cuts and shot lengths in a local reference video",
                        lambda args: _reference(args, save))
    reference.add_argument("--soft", action="store_true", help="Include weaker cut candidates")

    vertical = command("suggest-vertical-crop", "Propose 9:16 crop windows from existing face tracks",
                       lambda args: _vertical(args, save), input_name="tracks")
    vertical.add_argument("--shots", type=Path, help="Optional shot boundaries from the same source")
    vertical.add_argument("--objects", type=Path, help="Optional object tracks from the same source")

    stabilize = command("stabilize-shot", "Make a stabilized working copy before a vertical crop", _stabilize)
    stabilize.add_argument("--deshake", action="store_true", help="Use single-pass deshake instead of vid.stab")

    command("review-audio", "Measure audio per channel and produce a waveform and spectrogram",
            lambda args: _sound(args, save))

    youtube = command("prepare-youtube", "Validate a private YouTube upload plan offline",
                      lambda args: _youtube(args, save))
    youtube.add_argument("--title", required=True)
    youtube.add_argument("--description", default="")
    youtube.add_argument("--ledger", type=Path, required=True, help="Existing or intended channel upload ledger")
