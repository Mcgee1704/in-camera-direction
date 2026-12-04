# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp>=1.12,<2"]
# ///
"""Start the editing tools on stdio in a trusted, shared editing workspace."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile

from mcp.server.fastmcp import FastMCP
from export_quality import verify_export
from revise_cut import revision_context


ROOT = Path(__file__).resolve().parents[1]
server = FastMCP("In-Camera Direction")


def run_edit(*arguments: str, input_text: str | None = None) -> str:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/video_script_injection.py"), *arguments],
        capture_output=True, text=True, input=input_text,
    )
    if result.returncode:
        raise ValueError(result.stderr.strip()[-2000:] or "The editing command failed.")
    return result.stdout.strip().splitlines()[-1]


@server.prompt()
def direction_editor() -> str:
    """Load the portable editor role and skill for this session."""
    role = (ROOT / "agents/direction-editor.md").read_text(encoding="utf-8")
    skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    return role + "\n\n" + skill


@server.tool()
def inspect_footage(source: str, output: str) -> str:
    """Inventory a footage folder and sample frames. Return the inventory path in a fresh directory."""
    return run_edit("inspect", source, "--output", output, "--hash")


@server.tool()
def first_cut(source: str, output: str, transcripts: str | None = None,
              editorial_plan: str | None = None, opening: str = "direction on",
              closing: str = "back to filming", expect_direction: list[str] | None = None,
              stitched: list[str] | None = None, observations: dict[str, str] | None = None) -> str:
    """Render a verified preview into a fresh directory. Supply shared paths to transcripts and source-time decisions."""
    args = ["first-cut", source, "--output", output, "--hash", "--opening", opening, "--closing", closing]
    if transcripts:
        args.extend(["--transcripts", transcripts])
    if editorial_plan:
        args.extend(["--editorial-plan", editorial_plan])
    for clip in expect_direction or []:
        args.extend(["--expect-direction", clip])
    for clip in stitched or []:
        args.extend(["--stitched", clip])
    for clip, observation_file in (observations or {}).items():
        args.extend(["--observations", clip, observation_file])
    return run_edit(*args)


@server.tool()
def get_revision_context(base: str) -> dict:
    """Return segment numbers, source and film times, and a parent timeline fingerprint."""
    return revision_context(Path(base))


@server.tool()
def revise_cut(base: str, changes: str | dict, output: str) -> str:
    """Render a revision. Pass version 1 changes as a JSON object or a path on the server. Return the review path."""
    if isinstance(changes, dict):
        return run_edit("revise-cut", base, "--changes-stdin", "--output", output, input_text=json.dumps(changes))
    return run_edit("revise-cut", base, "--changes", changes, "--output", output)


@server.tool()
def export_reviewed_cut(plan: str, output: str, size: str, fps: int) -> dict:
    """Render a reviewed soundtrack plan, then decode and verify the MP4. Use a fresh output directory."""
    folder = Path(output).resolve()
    folder.mkdir(parents=True, exist_ok=False)
    movie = folder / "final.mp4"
    report = folder / "export-check.json"
    timeline = movie.with_suffix(".timeline.json")
    with tempfile.TemporaryDirectory(prefix=".render-", dir=folder) as staging:
        candidate = Path(staging) / movie.name
        run_edit("render", plan, "--check-direction-audio", "--timeline", "--size", size,
                 "--fps", str(fps), "--output", str(candidate))
        timeline.hardlink_to(candidate.with_suffix(".timeline.json"))
        duration = json.loads(timeline.read_text(encoding="utf-8"))["duration_seconds"]
        measurements = verify_export(candidate, size=tuple(map(int, size.lower().split("x"))),
                                     fps=fps, duration=duration)
        measurements["source"] = str(movie)
        with report.open("x", encoding="utf-8") as file:
            json.dump(measurements, file, indent=2, allow_nan=False)
            file.write("\n")
        if measurements["status"] != "passed":
            raise ValueError(f"Export verification failed. Inspect {report}")
        movie.hardlink_to(candidate)
    return {"movie": str(movie), "timeline": str(timeline), "technical_review": str(report),
            "status": "passed"}


if __name__ == "__main__":
    server.run(transport="stdio")
