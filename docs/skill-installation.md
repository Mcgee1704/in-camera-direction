# Load In-Camera Direction

The package uses the open Agent Skills format. Install the same `in-camera-direction` folder, or upload its ZIP where the client accepts packaged skills. It includes the instructions and deterministic processing scripts. The decision files remain portable even when two environments have different tools. [Agent Skills specification](https://agentskills.io/specification)

| Client | Load the skill |
| --- | --- |
| Codex | Place the extracted folder in a project or user `.agents/skills/` directory and invoke `$in-camera-direction`. [Codex skills](https://learn.chatgpt.com/docs/build-skills) |
| Claude Code | Place the folder in `.claude/skills/`, then use `/in-camera-direction`. [Claude Code skills](https://code.claude.com/docs/en/skills) |
| Claude web and Cowork | Upload the ZIP that contains the named skill folder in Claude's Skills settings. [Claude skills](https://support.claude.com/en/articles/12512180-use-skills-in-claude) |
| Gemini CLI | Place the extracted folder in `.agents/skills/` or `.gemini/skills/` in the workspace. [Gemini CLI skills](https://geminicli.com/docs/cli/skills/) |
| Gemini Apps on the web | Upload the extracted folder containing `SKILL.md`, or the Gemini upload ZIP with `SKILL.md` at its root. [Gemini Apps skills](https://support.google.com/gemini/answer/17094296) |
| Other Agent Skills clients | Load the same folder using that client's skill installation mechanism. A regular chat can also use `SKILL.md` and the relevant handoff reference as instructions. [Agent Skills specification](https://agentskills.io/specification) |

## Verify project discovery

Open the project root in the client. In Gemini CLI, run `gemini skills list` and check for `in-camera-direction [Enabled]` with the expected project path. Project skills can be absent while the folder is untrusted. In Claude Code, look for the project command `/in-camera-direction`. In Codex, look for `$in-camera-direction` in the skill picker.

Project discovery of the packaged skill was verified with Codex CLI 0.174.0, Claude Code 2.1.335 and Gemini CLI 0.72.0. This check covers each client's skill registry. Web upload and provider-hosted execution require separate checks.

To test the packaged integration with an installed Claude Code client, run `uv run --with 'mcp>=1.12,<2' python tests/check_claude_client.py` from the repository. The check uses a temporary project and user configuration. It verifies skill and agent discovery and asks the client which editing tools it received over MCP. It finishes before submitting a provider request.

For Gemini CLI, run `uv run --with 'mcp>=1.12,<2' python tests/check_gemini_client.py`. Use `--gemini /absolute/path/to/gemini` if needed. In a temporary project, the check installs the ZIP, verifies that Gemini enabled its project skill, and connects to the packaged MCP server over stdio. This exercises the client integration without sending footage or an editing prompt.

To check an actual provider's editing decision, run `python tests/check_external_editor.py` from the repository. Give the printed two-shot brief to the selected hosted editor and save its raw JSON answer as `reply.json`. Run `python tests/check_external_editor.py reply.json` on the rendering machine. It generates synthetic pictures and tones, binds the reply to the parent cut, then compares source timing, all decoded pictures and both films’ decoded sound against a reference edit. Only the brief needs to leave the rendering machine. Keep the provider identity and raw answer with the result. A manually corrected answer is an assisted run.

### Tested handoff to Gemini in a browser

On 5 December 2026, Gemini received the two-shot brief above in a browser chat. Its JSON changed only shot 1 to 1.04×. The renderer at commit `cb70a89` produced all 48 expected pictures and the expected audio.

A second run used an illustrated German park vlog. The browser received the two shots’ source intervals, timed words and the archived transcription of a separate spoken revision request. Gemini chose source frame 76 as the new opening and retained the full return shot. The rendering assistant attached the parent fingerprints and rendered the returned edit. The 126-frame revision matched the reference MP4 byte for byte. The source videos and audio stayed on the rendering machine. This exercise tested a planning handoff through chat; native skill loading in the web client requires a separate check.

Render in an execution workspace with the footage, Python 3.11 or newer, FFmpeg with the `libx264` encoder, and ffprobe. For stitched 360° footage, FFmpeg also needs the `v360` filter. When a host only offers media interpretation and file generation, use the [editorial handoff](agent-handoff.md#hand-off-from-planning-only-environments) and render in a compatible workspace. Keep source media separate from the skill installation package.

## Editing agent and MCP tools

Use `agents/direction-editor.md` as the editor instructions in your assistant. In Claude Code, copy it into the project's `.claude/agents/` directory and select `direction-editor`. MCP clients with prompt support can load the same role and skill through the `direction_editor` prompt.

Start the stdio server on the machine that has FFmpeg, ffprobe and the shared editing workspace. Configure your MCP client to launch `uv` with these arguments, replacing the path with the installed skill location:

```json
{"command": "uv", "args": ["run", "--script", "/absolute/skill/scripts/direction_mcp.py"]}
```

For a shared user installation in `~/.agents/skills`, register the server with each CLI you use. Supply the actual absolute paths returned by your shell.

```bash
server="$HOME/.agents/skills/in-camera-direction/scripts/direction_mcp.py"
launcher="$(command -v uv)"
codex mcp add in-camera-direction -- "$launcher" run --script "$server"
claude mcp add --scope user --transport stdio in-camera-direction -- "$launcher" run --script "$server"
gemini mcp add --scope user --transport stdio in-camera-direction "$launcher" run --script "$server"
```

Check the registration with `codex mcp get in-camera-direction`, `claude mcp get in-camera-direction` or `gemini mcp list`. Claude reports connection status. Gemini CLI can list the skill as enabled while suppressing MCP servers in an untrusted folder. Verify the connection in an authorized workspace with the client's normal authentication configured. Gemini CLI discovers the shared user skill in `~/.agents/skills`; installing the same skill again in `~/.gemini/skills` produces a duplicate-name warning.

Connect a trusted client with access to the project files. Paths refer to the server's filesystem. The client can inspect the footage, write editorial decisions using the agent handoff, call `first_cut`, and pass a parent workspace and either a changes object or a changes file path to `revise_cut`. These filesystem operations return result paths. For a planning assistant, call `get_revision_context` to receive the timing-only handoff directly in the tool response. Share the corresponding files only within the creator's approved workspace. The ordinary skill CLI also works without the MCP dependency.

For a stitched 360 clip without projection metadata, pass its inventory-relative filename in `stitched`. To supply timecoded framing evidence, use `observations` to map that filename to a version 1 observations object or to its JSON path on the server. An assistant can send both the editorial plan and its observations inline in one call.


For an editing computer reserved for deterministic processing, create an empty file at `~/.config/in-camera-direction/no-local-ai`. The bundled CLI and the MCP commands it runs then reject local transcription, Ollama model options and local Kinocut planning before starting work. Supply timed words, framing observations and cut decisions from an authorized assistant. FFmpeg-based editing, playback excerpts and export checks continue to work. This setting applies to this skill.

For spoken revisions on a computer with local AI disabled, use the listening capability of the client or transcribe the approved voice note with a hosted speech service. Give the wording to the editing assistant together with the parent context. For example, a request to make a film quieter calls for `get_revision_context(include_sound=True)`. The assistant chooses a level relative to each shot’s current gain, records the choice in its handoff and calls `revise_cut` in a fresh workspace. Compare both versions at the same playback volume. See [the revision workflow](first-cut.md#ask-for-a-revision).

For the optional local speech and planning route on a computer authorized for local inference, configure the MCP server environment variable `IN_CAMERA_DIRECTION_TRANSCRIBE_PROVIDER` with the absolute path to the installed transcription provider used by the CLI. Its dependencies must be available to the server's Python interpreter. Call `revise_cut_from_voice` with the parent workspace (`base`), recording path (`request_audio`), fresh workspace (`output`), and installed Ollama revision model (`local_model`). Optionally set `language` and `speech_model`. The review workspace keeps the recognized feedback and the applied changes alongside the rendered revision.

For example, point the server variable at the installed video-cut skill’s `scripts/transcribe_local.py`. A tested server environment uses faster-whisper 1.2.1 with PyAV 15.1.0. With a local Whisper model directory, the transcription and the Ollama revision can both run offline.
