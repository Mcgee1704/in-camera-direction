"""Check a packaged installation with Claude Code, without submitting a model request."""

import asyncio
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.package_skill import SKILL, package


async def control(client, subtype):
    request = {"type": "control_request", "request_id": subtype, "request": {"subtype": subtype}}
    client.stdin.write((json.dumps(request) + "\n").encode())
    await client.stdin.drain()
    while line := await client.stdout.readline():
        event = json.loads(line)
        reply = event.get("response", {})
        if event.get("type") == "control_response" and reply.get("request_id") == subtype:
            if reply.get("subtype") != "success":
                raise RuntimeError(f"Claude Code rejected {subtype}")
            return reply["response"]
    raise RuntimeError(f"Claude Code closed before answering {subtype}")


async def check(root):
    archive = root / "skill.zip"
    package(archive)
    skills = root / ".claude/skills"
    with ZipFile(archive) as bundle:
        bundle.extractall(skills)
    installed = skills / SKILL
    agents = root / ".claude/agents"
    agents.mkdir()
    shutil.copyfile(installed / "agents/direction-editor.md", agents / "direction-editor.md")
    config = root / "mcp.json"
    config.write_text(json.dumps({"mcpServers": {SKILL: {
        "command": sys.executable, "args": [str(installed / "scripts/direction_mcp.py")]
    }}}))
    home = root / "user-home"
    home.mkdir()
    env = {**os.environ, "HOME": str(home), "CLAUDE_CONFIG_DIR": str(home / ".claude")}
    client = await asyncio.create_subprocess_exec(
        "claude", "-p", "--agent", "direction-editor", "--setting-sources", "project",
        "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
        "--strict-mcp-config", "--mcp-config", str(config), "--no-session-persistence",
        cwd=root, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, limit=2**20)
    try:
        async with asyncio.timeout(45):
            init = await control(client, "initialize")
            for registry, name in [("commands", SKILL), ("agents", "direction-editor")]:
                if name not in {item["name"] for item in init[registry]}:
                    raise RuntimeError(f"Claude Code did not discover {name}")
            while True:
                state = await control(client, "mcp_status")
                server, = state["mcpServers"]
                if server["name"] != SKILL or server["status"] not in ("pending", "connected"):
                    raise RuntimeError(f"MCP connection to {SKILL}: {server['status']}")
                if server["status"] == "connected":
                    break
                await asyncio.sleep(.25)
            tools = {item["name"] for item in server["tools"]}
            required = {"inspect_footage", "get_source_catalog", "first_cut", "get_revision_audio",
                        "get_revision_context", "revise_cut", "export_reviewed_cut"}
            if required - tools:
                raise RuntimeError(f"Missing editing tools: {sorted(required - tools)}")
            print(f"Claude Code {init['claude_code_version']}: skill, editor agent and MCP connection verified")
    finally:
        client.stdin.close()
        try:
            await asyncio.wait_for(client.wait(), timeout=5)
        except TimeoutError:
            client.kill()
            await client.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        asyncio.run(check(Path(directory)))
