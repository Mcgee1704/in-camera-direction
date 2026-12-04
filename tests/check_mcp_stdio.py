"""Verify the shipped MCP entry point using a client over real stdio."""

import asyncio
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch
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
            footage = root / "footage"
            footage.mkdir()
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=24:d=2",
                "-f", "lavfi", "-i", "sine=frequency=340:duration=2",
                "-c:v", "libx264", "-c:a", "aac", str(footage / "demo.mp4"),
            ], check=True)
            first = root / "first"
            subprocess.run([
                sys.executable, server.with_name("video_script_injection.py"), "first-cut", footage,
                "--size", "160x90", "--fps", "24", "--output", first,
            ], check=True, capture_output=True)
            context = await client.call_tool("get_revision_context", {"base": str(first)})
            changes = {"version": 1, "request": "Trim the opening half second.",
                       "parent_timeline_sha256": json.loads(context.content[0].text)["parent_timeline_sha256"],
                       "segments": [{"from": 0, "start": .5}]}
            revised = root / "revision"
            result = await client.call_tool("revise_cut", {"base": str(first), "changes": changes, "output": str(revised)})
            assert not result.isError, result.content
            assert json.loads((revised / "changes.json").read_text()) == changes
            assert json.loads((revised / "preview.timeline.json").read_text())["frame_count"] == 36
            rejected = root / "unreviewed"
            result = await client.call_tool("export_reviewed_cut", {
                "plan": str(revised / "edit.json"), "output": str(rejected), "size": "160x90", "fps": 24,
            })
            assert result.isError and not (rejected / "final.mp4").exists()
            reviewed = json.loads((revised / "edit.json").read_text())
            clip = next(iter(reviewed["clips"].values()))
            clip["direction_review"] = {"approved": [[0, 2]]}
            reviewed_path = revised / "reviewed.json"
            reviewed_path.write_text(json.dumps(reviewed))
            delivery = root / "delivery"
            result = await client.call_tool("export_reviewed_cut", {
                "plan": str(reviewed_path), "output": str(delivery), "size": "160x90", "fps": 24,
            })
            assert not result.isError, result.content
            receipt = json.loads(result.content[0].text)
            report = json.loads(Path(receipt["technical_review"]).read_text())
            assert receipt["status"] == report["decode"]["status"] == "passed"
            assert report["expectations"]["duration"] == 1.5
            assert Path(report["source"]) == Path(receipt["movie"])
            assert not list(delivery.glob(".render-*"))

            # Simulate damage after rendering so the actual verifier rejects the staged file.
            sys.path.insert(0, str(server.parent))
            import direction_mcp
            render = direction_mcp.run_edit
            def truncate_render(*args):
                result = render(*args)
                Path(args[-1]).write_bytes(b"truncated test fixture")
                return result

            damaged = root / "damaged"
            with patch.object(direction_mcp, "run_edit", truncate_render):
                try:
                    direction_mcp.export_reviewed_cut(str(reviewed_path), str(damaged), "160x90", 24)
                except ValueError as error:
                    assert "Export verification failed" in str(error)
                else:
                    raise AssertionError("Corrupt export was accepted")
            assert json.loads((damaged / "export-check.json").read_text())["status"] == "failed"
            assert {item.name for item in damaged.iterdir()} == {"export-check.json", "final.timeline.json"}
            prompt = await client.get_prompt("direction_editor")
            assert "Act as the editor" in prompt.messages[0].content.text
            result = await client.call_tool(
                "inspect_footage", {"source": str(root / "absent"), "output": str(root / "evidence")}
            )
            assert result.isError and not (root / "evidence").exists()


if __name__ == "__main__":
    asyncio.run(check())
