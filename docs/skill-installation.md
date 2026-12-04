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

Render in an execution workspace where the footage is available and Python 3.11, FFmpeg and ffprobe can run. When a host only offers media interpretation and file generation, use the [editorial handoff](agent-handoff.md#hand-off-from-planning-only-environments) and render in a compatible workspace. Keep source media separate from the skill installation package.
