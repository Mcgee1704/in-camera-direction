"""Print a synthetic planning brief or verify a provider's raw JSON reply by rendering it."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

CLI = Path(__file__).resolve().parents[1] / "scripts/video_script_injection.py"
REQUEST = "Den zweiten Take bitte nur noch vier statt acht Prozent vergrößern. Den Einstieg so lassen."
BRIEF = """You are editing two consecutive shots of one second each at 24 fps.
Shot 0 is the opening. Shot 1 is the return. Each has the ordered effects
[{"type":"crop","zoom":1.08}]. The creator asks:
%s
Return a raw JSON object with only segment_updates, an array of changed shots.
Use the zero-based parent shot index in "from" and the entire ordered list in
"effects" for each changed shot. A crop's zoom is its magnification factor.
The receiver supplies version, request and parent fingerprints. No commentary.""" % REQUEST


def run(*args):
    subprocess.run([sys.executable, CLI, *args], check=True, stdout=subprocess.DEVNULL)


def film_digest(movie, stream):
    return subprocess.check_output(["ffmpeg", "-v", "error", "-i", movie, "-map", stream,
                                    "-f", "hash", "-hash", "sha256", "-"]).decode().strip()


def check(reply, work):
    if not isinstance(reply, dict) or set(reply) != {"segment_updates"}:
        raise ValueError("Expected one JSON object containing only segment_updates.")
    source = work / "material"
    source.mkdir()
    for i, pattern in enumerate(("testsrc2", "smptebars")):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"{pattern}=size=320x180:rate=24",
                        "-f", "lavfi", "-i", f"sine=frequency={300 + i * 200}:sample_rate=48000",
                        "-t", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        source / f"{i}.mp4"], check=True)
    # Both test clips contain generated tones and no speech.
    inventory = work / "inventory"
    run("inspect", source, "--output", inventory, "--frames-per-clip", "0")
    words = work / "words"
    words.mkdir()
    for row in json.loads((inventory / "inventory.json").read_bytes())["sources"]:
        (words / (row["clip"] + ".json")).write_text('{"words":[]}', encoding="utf-8")
    run("first-cut", source, "--transcripts", words, "--size", "320x180", "--fps", "24", "--hash", "--output", work / "first")

    def revise(parent, name, updates):
        target = work / name
        context = json.loads(subprocess.check_output([sys.executable, CLI, "revision-context", parent,
                                                      "--include-film-hash"]))
        changes = {k: v for k, v in context.items() if k.startswith("parent_")}
        changes.update(version=1, request=REQUEST if name != "parent" else "Enlarge both shots by 8%.",
                       segment_updates=updates)
        path = work / (name + ".json")
        path.write_text(json.dumps(changes), encoding="utf-8")
        run("revise-cut", parent, "--changes", path, "--output", target)
        return target

    def crop(index, zoom):
        return {"from": index, "effects": [{"type": "crop", "zoom": zoom}]}

    parent = revise(work / "first", "parent", [crop(0, 1.08), crop(1, 1.08)])
    reference = revise(parent, "reference", [crop(1, 1.04)])
    candidate = revise(parent, "candidate", reply["segment_updates"])
    plan = json.loads((candidate / "preview-plan.json").read_bytes())
    expected = json.loads((reference / "preview-plan.json").read_bytes())
    def selection(plan):
        return [(s["clip"], s["start"], s["end"]) for s in plan["segments"]]

    if selection(plan) != selection(expected):
        raise ValueError("The revision changes the source selection or timing.")
    for stream in ("0:v:0", "0:a:0"):
        if film_digest(candidate / "preview.mp4", stream) != film_digest(reference / "preview.mp4", stream):
            raise ValueError(f"The revised stream {stream} differs from the intended cut.")
    timeline = json.loads((candidate / "preview.timeline.json").read_bytes())
    if timeline["frame_count"] != 48:
        raise ValueError("The revised film must retain both one-second shots.")
    return {"frames": 48, "reference_picture_and_audio_match": True,
            "film_sha256": hashlib.sha256((candidate / "preview.mp4").read_bytes()).hexdigest()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reply", nargs="?", type=Path, help="Unedited JSON reply. Omit to print the brief.")
    args = parser.parse_args()
    if args.reply is None:
        print(BRIEF)
    else:
        with tempfile.TemporaryDirectory() as directory:
            print(json.dumps(check(json.loads(args.reply.read_bytes()), Path(directory)), indent=2))
