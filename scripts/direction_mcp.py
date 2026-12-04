# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp>=1.12,<2"]
# ///
"""Start the editing tools on stdio in a trusted, shared editing workspace."""

import json
import os
from pathlib import Path
import subprocess
import sys

from mcp.server.fastmcp import FastMCP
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
              stitched: list[str] | None = None, observations: dict[str, str] | None = None,
              vision_model: str | None = None, interview_pair: list[str] | None = None) -> str:
    """Render a verified preview into a fresh directory. Supply shared paths to transcripts and source-time decisions."""
    args = ["first-cut", source, "--output", output, "--hash", "--opening", opening, "--closing", closing]
    if transcripts:
        args.extend(["--transcripts", transcripts])
    if editorial_plan:
        args.extend(["--editorial-plan", editorial_plan])
    for clip in expect_direction or []:
        args.extend(["--expect-direction", clip])
    if vision_model:
        args.extend(["--vision-model", vision_model])
    for clip in interview_pair or []:
        args.extend(["--interview-pair", clip])
    for clip in stitched or []:
        args.extend(["--stitched", clip])
    for clip, observation_file in (observations or {}).items():
        args.extend(["--observations", clip, observation_file])
    return run_edit(*args)


@server.tool()
def get_revision_context(base: str, include_camera: bool = False) -> dict:
    """Return source and film times. Optionally include camera geometry and the parent preview fingerprint."""
    return revision_context(Path(base), include_camera)


@server.tool()
def revise_cut(base: str, changes: str | dict, output: str) -> str:
    """Render a revision. Pass version 1 changes as a JSON object or a path on the server. Return the review path."""
    if isinstance(changes, dict):
        return run_edit("revise-cut", base, "--changes-stdin", "--output", output, input_text=json.dumps(changes))
    return run_edit("revise-cut", base, "--changes", changes, "--output", output)


@server.tool()
def revise_cut_from_voice(base: str, request_audio: str, output: str, local_model: str,
                          language: str | None = None, speech_model: str = "small") -> str:
    """Transcribe a recorded change request and render its revision into a fresh server workspace."""
    provider = os.environ.get("IN_CAMERA_DIRECTION_TRANSCRIBE_PROVIDER")
    if not provider or not Path(provider).is_absolute() or not Path(provider).is_file():
        raise ValueError("Configure IN_CAMERA_DIRECTION_TRANSCRIBE_PROVIDER with the absolute path "
                         "of the server's installed transcription provider.")
    args = ["revise-cut", base, "--request-audio", request_audio, "--local-model", local_model,
            "--transcribe-provider", provider, "--speech-model", speech_model, "--output", output]
    if language:
        args.extend(["--language", language])
    return run_edit(*args)


if __name__ == "__main__":
    server.run(transport="stdio")
