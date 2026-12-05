"""Render a reproducible, silent worksite framing test from Typicaltrip's Screw-into-wood.ogg."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


SOURCE_SHA256 = "ac11015ccfd132e8e83224761463b148fdf4aab150c65ea9270e78d9c8021bcb"
CREDIT = """Excerpt of Screw-into-wood.ogg by Typicaltrip, licensed under CC BY 3.0.
https://commons.wikimedia.org/wiki/File:Screw-into-wood.ogg
https://creativecommons.org/licenses/by/3.0/
Changes: silent source seconds 2–10 projected into a synthetic panorama, reframed at 24 fps.
"""
CLI = Path(__file__).resolve().parents[1] / "scripts" / "video_script_injection.py"


def reviewed_windows():
    # Coordinates refer to the forward-facing 110-degree square perspective tile.
    area = {"id": "workpiece", "kind": "area", "tile": 0, "x": .5, "y": .5,
            "span": 92, "visibility": 1}
    contact = {"id": "bit-and-screw", "kind": "object", "tile": 0,
               "bbox": [.45, .26, .58, .70], "contact": 1, "tool_motion": 1, "visibility": 1}
    return [{"start": t, "end": t + 1, "targets": [area, contact] if t >= 4 else [area]}
            for t in range(8)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Original Ogg file from Wikimedia Commons")
    parser.add_argument("work", type=Path, help="New output directory")
    args = parser.parse_args()
    with args.source.open("rb") as original:
        if hashlib.file_digest(original, "sha256").hexdigest() != SOURCE_SHA256:
            parser.error("The observation coordinates require the original Screw-into-wood.ogg.")
    args.work.mkdir(parents=True, exist_ok=False)
    footage = args.work / "footage"
    footage.mkdir()
    (args.work / "ATTRIBUTION.txt").write_text(CREDIT, encoding="utf-8")
    source = footage / "projection.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-nostdin", "-i", args.source,
                    "-ss", "2", "-t", "8", "-an", "-vf",
                    "fps=24,v360=input=flat:output=e:ih_fov=110:iv_fov=110:w=1440:h=720",
                    "-pix_fmt", "yuv420p", source], check=True)
    evidence = args.work / "observations.json"
    evidence.write_text(json.dumps({"version": 1, "windows": reviewed_windows()}, indent=2), encoding="utf-8")
    first = args.work / "first"
    subprocess.run([sys.executable, CLI, "first-cut", footage, "--stitched", source.name,
                    "--observations", source.name, evidence, "--size", "480x480", "--fps", "24",
                    "--hash", "--output", first], check=True)
    (first / "ATTRIBUTION.txt").write_text(CREDIT, encoding="utf-8")
    print(first / "preview.mp4")


if __name__ == "__main__":
    main()
