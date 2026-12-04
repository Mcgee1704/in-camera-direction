"""Verify the shipped MCP entry point using a client over real stdio."""

import asyncio
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.package_skill import SKILL, package


async def check():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        archive = root / "skill.zip"
        package(archive)
        with ZipFile(archive) as distribution:
            distribution.extractall(root)
        server = root / SKILL / "scripts/direction_mcp.py"
        process = StdioServerParameters(command=sys.executable, args=[str(server)])
        async with stdio_client(process) as streams, ClientSession(*streams) as client:
            await client.initialize()
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            assert {"inspect_footage", "first_cut", "revise_cut"} <= tools.keys()
            assert {"stitched", "observations"} <= tools["first_cut"].inputSchema["properties"].keys()
            assert "get_revision_context" in tools
            parent = root / "parent"
            parent.mkdir()
            (parent / "review.json").write_text(json.dumps({"status": "preview_ready", "timeline": "timeline.json"}))
            timeline = json.dumps({"segments": [{"clip": "private filename", "source_range": [1, 4],
                                  "start_seconds": 0, "end_seconds": 3, "note": "private direction"}]}).encode()
            (parent / "timeline.json").write_bytes(timeline)
            context = await client.call_tool("get_revision_context", {"base": str(parent)})
            assert not context.isError
            assert json.loads(context.content[0].text) == {
                "version": 1, "parent_timeline_sha256": hashlib.sha256(timeline).hexdigest(),
                "segments": [{"from": 0, "source": 0, "source_seconds": [1, 4], "film_seconds": [0, 3]}],
            }
            prompt = await client.get_prompt("direction_editor")
            assert "Act as the editor" in prompt.messages[0].content.text
            result = await client.call_tool(
                "inspect_footage", {"source": str(root / "absent"), "output": str(root / "evidence")}
            )
            assert result.isError and not (root / "evidence").exists()


if __name__ == "__main__":
    asyncio.run(check())
