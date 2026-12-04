"""Verify the shipped MCP entry point using a client over real stdio."""

import asyncio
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
            prompt = await client.get_prompt("direction_editor")
            assert "Act as the editor" in prompt.messages[0].content.text
            result = await client.call_tool(
                "inspect_footage", {"source": str(root / "absent"), "output": str(root / "evidence")}
            )
            assert result.isError and not (root / "evidence").exists()


if __name__ == "__main__":
    asyncio.run(check())
