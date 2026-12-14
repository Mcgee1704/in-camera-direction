"""Export an editable OpenTimelineIO handoff from a rendered hard-cut plan."""

import json
import os
from pathlib import Path
import subprocess
import tempfile


def _make_proxy(args, save):
    source = args.source.resolve(strict=True)
    if source.suffix.lower() in {".insv", ".360", ".osv"}:
        raise ValueError("Stitch native panoramic media before making a projection-preserving proxy.")
    if args.width < 2 or args.width % 2:
        raise ValueError("Choose a positive even proxy width.")
    output = args.output.resolve()
    if output.suffix.lower() != ".mp4":
        raise ValueError("Choose an .mp4 proxy output.")
    report = output.with_suffix(".proxy.json")
    if os.path.lexists(args.output) or os.path.lexists(report):
        raise FileExistsError("Choose a new proxy output path.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vsi-proxy-", dir=output.parent) as work:
        staged = Path(work) / "proxy.mp4"
        subprocess.run([
            "ffmpeg", "-v", "error", "-nostdin", "-i", str(source),
            "-map", "0:v:0", "-map", "0:a?", "-vf", f"scale='min(iw,{args.width})':-2",
            "-fps_mode", "passthrough", "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
            "-c:a", "aac", "-map_metadata", "-1", "-map_metadata:s", "-1", "-map_chapters", "-1",
            "-movflags", "+faststart", str(staged),
        ], check=True)
        input_info, proxy_info = [_proxy_info(path) for path in (source, staged)]
        if abs(input_info["duration"] - proxy_info["duration"]) > .1:
            raise ValueError("Proxy video duration differs from the original by more than 100 ms.")
        if input_info["frames"] and proxy_info["frames"] and input_info["frames"] != proxy_info["frames"]:
            raise ValueError("Proxy frame count differs from the original.")
        if input_info["audio_tracks"] != proxy_info["audio_tracks"]:
            raise ValueError("The proxy did not preserve the number of audio tracks.")
        details = Path(work) / "proxy.json"
        save(details, {"source": str(source), "proxy": str(output), "source_info": input_info,
                       "proxy_info": proxy_info, "use_for_final_render": False})
        os.link(staged, output)
        try:
            os.link(details, report)
        except OSError:
            if output.samefile(staged):
                output.unlink()
            raise
    print(output)


def _proxy_info(path):
    data = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries",
        "stream=codec_type,width,height,avg_frame_rate,duration,nb_frames:format=duration", "-of", "json", str(path),
    ], text=True))
    video = next(stream for stream in data["streams"] if stream["codec_type"] == "video")
    return {"size": [video["width"], video["height"]], "fps": video["avg_frame_rate"],
            "duration": float(video.get("duration") or data["format"]["duration"]),
            "frames": int(video["nb_frames"]) if video.get("nb_frames", "").isdigit() else None,
            "audio_tracks": sum(stream["codec_type"] == "audio" for stream in data["streams"])}


def _export(args):
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    measured = json.loads(args.timeline.read_text(encoding="utf-8"))
    if plan.get("version") != 1 or measured.get("version") != 1:
        raise ValueError("Expected version 1 render plan and measured timeline.")
    if plan.get("picture_joins") or measured.get("joins") and any(
        join.get("picture") != "cut" for join in measured["joins"]
    ):
        raise ValueError("This handoff currently supports hard picture cuts.")
    if len(plan["segments"]) != len(measured["segments"]):
        raise ValueError("The render plan does not match the measured timeline.")

    # ExternalReference exposes the complete source, including audio outside the cut.
    for segment, mapped in zip(plan["segments"], measured["segments"]):
        clip = plan["clips"][segment["clip"]]
        audio = mapped["audio"]
        if (clip.get("mute") or clip.get("ambience") or clip.get("direction_notes")
                or audio.get("mute_source_ranges") or audio.get("ambience_source_ranges")):
            raise ValueError("This OTIO would link to original media containing protected audio. "
                             "Use the reviewed render for handoff.")

    try:
        import opentimelineio as otio
    except ImportError as error:
        raise ValueError("Install the optional opentimelineio package in the CLI Python environment.") from error

    fps = measured["fps"]
    timeline = otio.schema.Timeline(name=args.plan.stem)
    timeline.metadata["in_camera_direction"] = {
        "audio_joins": plan.get("audio_joins", []),
        "source_clock": measured["source_clock"],
    }
    video = otio.schema.Track(name="Picture", kind=otio.schema.TrackKind.Video)
    audio = otio.schema.Track(name="Original sound", kind=otio.schema.TrackKind.Audio)
    timeline.tracks.extend([video, audio])
    cursor = 0
    for index, (segment, mapped) in enumerate(zip(plan["segments"], measured["segments"])):
        if mapped["segment_index"] != index or mapped["clip"] != segment["clip"] or mapped["start_frame"] != cursor:
            raise ValueError(f"Timeline differs from the render plan at segment {index + 1}.")
        start, end = mapped["source_range"]
        if not segment["start"] <= start < end <= segment["end"]:
            raise ValueError(f"Measured source range is outside segment {index + 1}.")
        cursor = mapped["end_frame"]
        frames = cursor - mapped["start_frame"]
        if frames <= 0:
            raise ValueError(f"Timeline segment {index + 1} has no frames.")
        duration = otio.opentime.RationalTime(frames, fps)
        used = otio.opentime.TimeRange(otio.opentime.RationalTime(start * fps, fps), duration)
        clip = plan["clips"][segment["clip"]]
        source = (args.plan.resolve().parent / clip["file"]).resolve(strict=True)
        metadata = {key: value for key, value in segment.items() if key not in {"clip", "start", "end"}}
        video.append(otio.schema.Clip(
            name=source.name, source_range=used,
            media_reference=otio.schema.ExternalReference(target_url=source.as_uri()),
            metadata={"in_camera_direction": metadata},
        ))
        if mapped["audio"]["source"] == "original":
            audio.append(otio.schema.Clip(
                name=source.name, source_range=used,
                media_reference=otio.schema.ExternalReference(target_url=source.as_uri()),
                metadata={"in_camera_direction": {**mapped["audio"], "ambience": clip.get("ambience", [])}},
            ))
        else:
            audio.append(otio.schema.Gap(duration=duration))

    if cursor != measured["frame_count"]:
        raise ValueError("Measured picture duration does not match the segment lengths.")
    serialized = otio.adapters.write_to_string(timeline, adapter_name="otio_json")
    restored = otio.adapters.read_from_string(serialized, adapter_name="otio_json")
    if any(track.duration().rescaled_to(fps).value != cursor for track in restored.tracks):
        raise ValueError("The serialized timeline changed the duration of a track.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as file:
        file.write(serialized)
    print(args.output)


def add_timeline_handoff_command(commands, save):
    command = commands.add_parser("export-otio", help="Export an editable hard-cut picture and audio timeline")
    command.add_argument("plan", type=Path)
    command.add_argument("timeline", type=Path, help="Measured JSON from render --timeline")
    command.add_argument("--output", type=Path, required=True)
    command.set_defaults(handler=_export)
    proxy = commands.add_parser("make-proxy", help="Make a local preview copy without changing the original link")
    proxy.add_argument("source", type=Path)
    proxy.add_argument("--width", type=int, default=960)
    proxy.add_argument("--output", type=Path, required=True)
    proxy.set_defaults(handler=lambda args: _make_proxy(args, save))
