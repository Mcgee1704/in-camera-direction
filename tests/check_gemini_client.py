"""Verify project skill discovery and a stdio MCP connection in Gemini CLI."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.package_skill import SKILL, package


def check(gemini, root):
    project = root / "project"
    home = root / "user"
    home.mkdir()
    settings = project / ".gemini" / "settings.json"
    settings.parent.mkdir(parents=True)
    archive = root / "skill.zip"
    package(archive)
    skills = project / ".agents" / "skills"
    with ZipFile(archive) as bundle:
        bundle.extractall(skills)

    installed = skills / SKILL
    env = {"HOME": str(home), "PATH": os.environ["PATH"], "CI": "true", "NO_COLOR": "1",
           "GEMINI_CLI_NO_RELAUNCH": "1", "GEMINI_CLI_TRUST_WORKSPACE": "true"}

    def run(*args):
        result = subprocess.run([gemini, *args], cwd=project, env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=60, check=True)
        return result.stdout + result.stderr

    listing = run("skills", "list")
    if f"{SKILL} [Enabled]" not in listing or str(installed / "SKILL.md") not in listing:
        raise RuntimeError(f"Gemini CLI did not enable the packaged project skill: {listing}")
    server = installed / "scripts" / "direction_mcp.py"
    settings.write_text(json.dumps({"mcpServers": {SKILL: {
        "command": sys.executable, "args": [str(server)]}}}), encoding="utf-8")
    connections = run("mcp", "list")
    if not any(f"{SKILL}:" in line and str(server) in line and " - Connected" in line
               for line in connections.splitlines()):
        raise RuntimeError(f"Gemini CLI did not connect to the packaged server: {connections}")
    print(f"Gemini CLI {run('--version').strip()}: packaged skill enabled and MCP server connected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gemini", default="gemini", help="Gemini CLI executable")
    with tempfile.TemporaryDirectory() as directory:
        check(parser.parse_args().gemini, Path(directory))
