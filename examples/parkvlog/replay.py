"""Rebuild and check a recorded two-editor handoff using only the repository and FFmpeg."""

import argparse
from array import array
import hashlib
import json
import math
import re
from pathlib import Path
import shutil
import subprocess
import sys


FIXTURE = Path(__file__).resolve().parent
CLI = FIXTURE.parents[1] / "scripts/video_script_injection.py"


def read(path):
    return json.loads(path.read_bytes())


def run(*args):
    subprocess.run([sys.executable, CLI, *args], check=True)


def sound(path):
    data = subprocess.check_output(["ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0",
                                    "-ac", "1", "-ar", "48000", "-f", "s16le", "-"])
    samples = array("h", data)
    if sys.byteorder != "little":
        samples.byteswap()
    return samples


def correlation(a, b):
    if len(a) != len(b) or not a:
        raise ValueError("Missing dialogue samples")
    return sum(x * y for x, y in zip(a, b)) / math.sqrt(sum(x*x for x in a) * sum(y*y for y in b))


def pictures(path):
    result = subprocess.check_output(["ffmpeg", "-v", "error", "-i", path, "-map", "0:v:0",
                                     "-f", "framemd5", "-"], text=True)
    return [line.split(",")[-1].strip() for line in result.splitlines() if not line.startswith("#")]


def opening_similarity(first, revised):
    # The new entry starts a fresh encode, so decoded pictures can differ slightly.
    filters = ("[0:v]trim=start_frame=76:end_frame=143,setpts=PTS-STARTPTS[original];"
               "[1:v]trim=end_frame=67,setpts=PTS-STARTPTS[revision];"
               "[original][revision]ssim=stats_file=-")
    result = subprocess.check_output(["ffmpeg", "-v", "error", "-i", first, "-i", revised,
                                      "-filter_complex", filters, "-an", "-f", "null", "-"], text=True)
    scores = [float(value) for value in re.findall(r"\bAll:([0-9.]+)", result)]
    if len(scores) != 67 or min(scores) < 0.98:
        raise ValueError("The opening pictures differ from frames 76 through 142 of the reviewed cut")
    return min(scores)


def replay(work):
    feedback = read(FIXTURE / "feedback.json")
    decision = read(FIXTURE / "gemini.json")
    if hashlib.sha256((FIXTURE / "revision.wav").read_bytes()).hexdigest() != feedback["audio_sha256"]:
        raise ValueError("The archived transcript belongs to a different voice recording")
    if decision["request"] != feedback["text"]:
        raise ValueError("The editor decision belongs to a different request")

    work.mkdir(parents=True, exist_ok=False)
    material = work / "material"
    shutil.copytree(FIXTURE / "material", material)
    draft, first, final = (work / name for name in ("checked", "Erstfassung", "Revision"))
    run("first-cut", material, "--output", draft, "--transcripts", FIXTURE / "words",
        "--editorial-plan", FIXTURE / "audited.json", "--hash", "--size", "640x360", "--fps", "24")
    run("revise-cut", draft, "--changes", FIXTURE / "crop.json", "--output", first)
    context = json.loads(subprocess.check_output([sys.executable, CLI, "revision-context", first, "--include-film-hash"]))
    # Match the exact plan and timeline seen by the second editor. The codec build may change MP4 bytes.
    if (context["parent_preview_sha256"] != "e46aa0b91ed3500288f8db209bfe3c9367cd4c94df4e65245612599daad5516c"
            or context["parent_timeline_sha256"] != "47e3e7b6b3f34376c7d6cb164ab3df07a89d3e6464f1a5c14eb64706d35cb535"):
        raise ValueError("Rebuilt parent does not match the reviewed handoff")
    changes = {**decision, "version": 1, **{k: v for k, v in context.items() if k.startswith("parent_")}}
    request = work / "changes.json"
    request.write_text(json.dumps(changes, ensure_ascii=False), encoding="utf-8")
    run("revise-cut", first, "--changes", request, "--output", final)

    a, b = pictures(first / "preview.mp4"), pictures(final / "preview.mp4")
    if len(a) != 202 or len(b) != 126 or a[143:] != b[67:]:
        raise ValueError("The revision must preserve all 59 pictures of the return shot")
    opening_ssim = opening_similarity(first / "preview.mp4", final / "preview.mp4")
    for version in (first, final):
        if read(version / "export-check.json")["status"] != "passed":
            raise ValueError(f"Technical export check failed in {version.name}")
        if any(read(version / "review.json")["dialogue_review"].values()):
            raise ValueError(f"Dialogue boundary check requires review in {version.name}")
    movie = sound(final / "preview.mp4")
    scores = []
    for filename, source_frame, film_frame, length in [("C001.mp4", 76, 0, 67), ("C003.mp4", 0, 67, 59)]:
        # Compare the decoded dialogue against its own take away from the AAC join edges.
        original = sound(material / filename)
        start = source_frame * 2000
        offset = film_frame * 2000
        end = length * 2000 - 2400
        scores.append(correlation(original[start+2400:start+end], movie[offset+2400:offset+end]))
    if min(scores) < .99:
        raise ValueError(f"Revised dialogue differs from its source intervals: {scores}")
    report = {"first_frames": len(a), "revised_frames": len(b), "matching_return_frames": 59,
              "opening_frames_compared": 67, "minimum_opening_ssim": opening_ssim,
              "dialogue_correlations": scores, "editor": "Google Gemini (archived decision)"}
    (work / "Pruefung.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New render workspace")
    replay(parser.parse_args().output.resolve())
