#!/usr/bin/env python3
"""Make a German direction and short fact test using local synthetic speech."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

from render_synthetic_walk import CLI, ROOT, ffmpeg


SENTENCES = {
    "intro": ("Regie: Zeig den Turm.", 1.125, 3.8),
    "fact": ("Zum Zuckerfest besuchen viele Familien einander.", 3.99, 7.6),
    "outro": ("Regie: Schnitt auf den Weg.", 7.7, 10.1),
}


def make_source(synthesizer, folder):
    speech = []
    filters = ["[1:a]lowpass=f=1700,volume=1.6[bed]"]
    for index, (name, (text, start, end)) in enumerate(SENTENCES.items(), start=2):
        voice = folder / f"{name}.wav"
        subprocess.run([synthesizer, "-v", "de", "-s", "150", "-w", str(voice), text],
                       check=True)
        duration = float(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(voice)], text=True,
        ))
        if start + duration > end:
            raise ValueError(f"{name} synthetic speech exceeds its marked interval")
        speech.extend(["-i", voice])
        filters.append(f"[{index}:a]aresample=48000,adelay={round(start * 1000)}[speech{index}]")
    filters.append("[bed][speech2][speech3][speech4]amix=inputs=4:normalize=0")
    ffmpeg("-loop", "1", "-framerate", "24", "-i", ROOT / "docs" / "panorama.webp",
           "-f", "lavfi", "-i", "anoisesrc=color=pink:amplitude=0.07:r=48000:d=17:seed=1904",
           *speech, "-filter_complex", ";".join(filters), "-t", "17", "-c:v", "libx264",
           "-threads", "2", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
           "-map_metadata", "-1", folder / "mixed-original.mp4")


def edit_plan(finished):
    clip = {"file": "mixed-original.mp4", "mute": []}
    segment = {
        "clip": "park", "start": 0, "end": 11.5,
        "reframe": {"projection": "equirectangular", "yaw": 0, "pitch": 0, "hfov": 76,
                    "keyframes": [{"time": 0.85, "yaw": 0},
                                  {"time": 3.55, "yaw": 65, "pitch": 14, "hfov": 66}]},
    }
    if finished:
        private = [[1, 3.8], [7.6, 10.1]]
        clip.update({
            "mute": private,
            "direction_notes": [{"start": 1, "end": 10.1, "status": "closed"}],
            "ambience": [{"start": 1, "end": 3.8, "donor_start": 10.35, "fade": 0.12},
                         {"start": 7.6, "end": 10.1, "donor_start": 14.1, "fade": 0.12}],
            "direction_review": {
                "approved": [[0, 1], [3.8, 7.6], [10.1, 17]],
                "notes": [{"index": 0, "decision": "mixed", "private": private}],
            },
        })
        segment["effects"] = [{"type": "vignette", "strength": 0.28, "x": 0.54, "y": 0.48}]
    return {"version": 1, "clips": {"park": clip}, "segments": [segment]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for all generated files")
    parser.add_argument("--synthesizer", default="espeak-ng", help="Path to a local eSpeak NG CLI")
    parser.add_argument("--compare-room-tone", action="store_true",
                        help="Also render the finished picture with the two private intervals muted")
    args = parser.parse_args()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(output.parent).free < 1100 * 1024 ** 2:
        parser.error("Choose a destination with at least 1100 MiB available.")
    output.mkdir()
    make_source(args.synthesizer, output)
    versions = ["reference", "finished"]
    if args.compare_room_tone:
        versions.append("muted-preview")
    for name in versions:
        path = output / f"{name}.json"
        plan = edit_plan(name != "reference")
        if name == "muted-preview":
            del plan["clips"]["park"]["ambience"]
        with path.open("x", encoding="utf-8") as file:
            json.dump(plan, file, indent=2)
            file.write("\n")
        flags = ["--check-direction-audio", "--timeline"] if name == "finished" else []
        subprocess.run([sys.executable, CLI, "render", path, "--size", "480x270",
                        "--fps", "24", "--output", output / f"{name}.mp4", *flags], check=True)
    subprocess.run([sys.executable, CLI, "verify-export", output / "finished.mp4",
                    "--size", "480x270", "--fps", "24", "--duration", "11.5",
                    "--output", output / "verify.json"], check=True)


if __name__ == "__main__":
    main()
