#!/usr/bin/env python3
"""Render a reproducible 360° edit comparison from the repository's synthetic scene."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "video_script_injection.py"


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", *map(str, args)], check=True)


def video_fixture(path, *, wide):
    # A quiet bed and a marked tone replace a spoken direction so the example needs
    # no voice model and the removed interval can be checked objectively.
    signal = ("0.10*sin(2*PI*230*t)+0.04*sin(2*PI*310*t)"
              "+0.24*sin(2*PI*920*t)*between(t,1.0,1.6)")
    picture = [] if wide else ["-vf", "v360=input=equirect:output=flat:yaw=65:pitch=14:h_fov=62:w=320:h=180"]
    ffmpeg("-f", "image2", "-framerate", "24", "-loop", "1",
           "-i", ROOT / "docs" / "panorama.webp",
           "-f", "lavfi", "-i", f"aevalsrc='{signal if wide else '0.1*sin(2*PI*230*t)'}':s=48000:d=5",
           *picture, "-t", "5", "-c:v", "libx264", "-threads", "2",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-map_metadata", "-1", path)


def edit_plan(finished):
    panorama = {"projection": "equirectangular", "yaw": 0, "pitch": 0, "hfov": 76}
    clips = {"park": {"file": "synthetic-360.mp4", "mute": []},
             "old_crop": {"file": "synthetic-low-resolution.mp4", "mute": []}}
    if finished:
        panorama["keyframes"] = [{"time": 0.9, "yaw": 0}, {"time": 3.5, "yaw": 65, "pitch": 14, "hfov": 57}]
        clips["park"]["mute"] = [[1.0, 1.6]]
        clips["park"]["ambience"] = [{"start": 1.0, "end": 1.6, "donor_start": 3.8, "fade": 0.08}]
    return {
        "version": 1,
        "clips": clips,
        "segments": [
            {"clip": "park", "start": 0.0, "end": 4.0, "reframe": panorama},
            {"clip": "old_crop", "start": 1.75, "end": 3.25,
             "effects": [{"type": "grade", "lift": 0.025, "contrast": 1.04, "saturation": 1.08},
                         {"type": "push_in", "zoom": 1.08}] if finished else []},
        ],
        "audio_joins": [{"after_segment": 0, "fade": 0.025}] if finished else [],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for all generated files")
    args = parser.parse_args()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(output.parent).free < 256 * 1024 ** 2:
        parser.error("Choose a destination with at least 256 MiB available.")
    output.mkdir()
    video_fixture(output / "synthetic-360.mp4", wide=True)
    video_fixture(output / "synthetic-low-resolution.mp4", wide=False)
    for name in ("reference", "finished"):
        plan = output / f"{name}.json"
        plan.write_text(json.dumps(edit_plan(name == "finished"), indent=2) + "\n")
        subprocess.run([sys.executable, "-B", str(CLI), "render", str(plan), "--size", "480x270",
                        "--fps", "24", "--output", str(output / f"{name}.mp4")], check=True)

    ffmpeg("-ss", "3.7", "-i", output / "reference.mp4", "-ss", "3.7", "-i", output / "finished.mp4",
           "-filter_complex", "hstack=inputs=2", "-frames:v", "1", "-update", "1", output / "comparison.png")
    ffmpeg("-i", output / "reference.mp4", "-i", output / "finished.mp4", "-an",
           "-filter_complex", "[0:v]scale=320:180[l];[1:v]scale=320:180[r];[l][r]hstack=inputs=2,fps=12",
           "-loop", "0", output / "comparison.gif")


if __name__ == "__main__":
    main()
