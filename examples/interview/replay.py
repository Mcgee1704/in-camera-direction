# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp>=1.12,<2", "numpy>=1.24"]
# ///
"""Replay the reviewed TRAPPIST-1 interview edit from an existing NASA source file."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from direction_mcp import export_reviewed_cut

SOURCE_HASH = "1843053ab11870ed1b30f87abe46072e36efb0ec2ca0f5cf958e68a5c6a66f8f"
SOURCE_PAGE = "https://svs.gsfc.nasa.gov/12514/"


def cli(*args):
    return subprocess.check_output([sys.executable, SCRIPTS / "video_script_injection.py", *args])


def samples(path):
    data = subprocess.check_output(["ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0",
                                    "-ac", "1", "-ar", "48000", "-f", "s16le", "-"])
    return np.frombuffer(data, dtype="<i2").astype(float)


def compare_sound(original, movie, timeline, title_frames, answer_start_frame):
    segments = timeline["segments"]
    if len(segments) != 2 or segments[1]["start_frame"] != title_frames:
        raise ValueError("The question slate has the wrong duration")
    if timeline["frame_count"] != title_frames + 876 - answer_start_frame:
        raise ValueError("The exported interview has the wrong duration")
    shift = (title_frames - answer_start_frame) * 2000
    results = {}
    for label, start, end in (("laughter", 7.96, 8.96), ("answer", 9.13, 36.03)):
        first, last = round(start * 48000), round(end * 48000)
        pos = first + shift
        # Resolve sub-millisecond decoder rounding on a 100 ms anchor.
        anchor = original[first:first + 4800]
        window = movie[pos - 48:pos + 4800 + 48]
        lag = int(np.argmax(np.correlate(window, anchor, "valid"))) - 48
        actual = movie[pos + lag:last + shift + lag]
        score = float(np.corrcoef(original[first:last], actual)[0, 1])
        if not score >= .99 or abs(lag) >= 48:
            raise ValueError(f"{label} differs from the original sound")
        results[label] = {"lag_samples": lag, "correlation": score}
    return results


def replay(source, work):
    with source.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SOURCE_HASH:
            raise ValueError("Expected the archived NASA WebM specified in the README")
    work.mkdir(parents=True, exist_ok=False)
    material = work / "material"
    material.mkdir()
    clip = material / "Interview.mkv"
    subprocess.run(["ffmpeg", "-v", "error", "-ss", "50", "-t", "38", "-i", source,
                    "-map", "0:v:0", "-map", "0:a:0", "-vf", "fps=24,scale=640:360", "-c:v",
                    "libx264", "-preset", "veryfast", "-crf", "18", "-c:a", "pcm_s16le", "-ar",
                    "48000", clip], check=True)
    draft = work / "draft"
    cli("first-cut", material, "--editorial-plan", HERE / "plan.json", "--hash", "--size",
        "640x360", "--fps", "24", "--output", draft)
    plan = (draft / "preview-plan.json").read_bytes()
    clip_id, = json.loads(plan)["clips"]
    first = work / "Erstfassung"
    review = {clip_id: {"mute": [], "direction_review": {"approved": [[1.5, 36.5]]}}}
    export_reviewed_cut(str(draft), str(first), hashlib.sha256(plan).hexdigest(), review)
    context = json.loads(cli("revision-context", first, "--include-film-hash"))
    changes = {key: value for key, value in context.items() if key.startswith("parent_")}
    changes.update(version=1, request="Lass die Frage kurz lesbar stehen und steige kurz vor ihrem "
                   "Lachen ein. Die ganze Antwort soll bleiben.",
                   segments=[{"from": 0, "end": 4.5}, {"from": 1, "start": 7.666666667}])
    request = work / "changes.json"
    request.write_text(json.dumps(changes, ensure_ascii=False), encoding="utf-8")
    revised = work / "Revision"
    cli("revise-cut", first, "--changes", request, "--output", revised)
    original = samples(clip)
    report = {"source": SOURCE_PAGE, "source_sha256": SOURCE_HASH}
    for path, title, start in ((first, 117, 154), (revised, 72, 184)):
        info = json.loads((path / "review.json").read_bytes())
        if json.loads((path / info["technical_review"]).read_bytes())["status"] != "passed":
            raise ValueError(f"Technical verification failed in {path.name}")
        timeline = json.loads((path / info["timeline"]).read_bytes())
        report[path.name] = compare_sound(original, samples(path / info["preview"]), timeline, title, start)
    (work / "Pruefung.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("webm", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    replay(args.webm.resolve(), args.output.resolve())
