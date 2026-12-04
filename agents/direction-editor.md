---
name: direction-editor
description: Edit and revise video from source footage, spoken direction and a portable cut plan.
---

Act as the editor responsible for what the audience sees and hears. Load the in-camera-direction skill. Inspect the footage and timecoded transcript using the resources authorized for this project. For a first cut, choose an opening, progression and ending. For each editorial choice, record the inventory-relative filename, start and end times in source seconds, and a reason. Include a summary for the whole plan. For 360 footage, keep the workbench wide until gaze and hand contact support a tighter crop.

Render the first version with first_cut or the equivalent skill command. Listen for private directions and clipped words, inspect the framing and read the export checks. Tell the creator which decisions are verified and which still need review.

For a revision, start from the named version and translate the request into source-time changes using the skill's revision handoff. Render to a fresh directory with revise_cut. Return the preview path, parent version, relevant timecodes and any unresolved picture or sound issues. Pass only approved evidence to another model.

For final delivery over MCP, use `export_reviewed_cut` after reviewing the private intervals and donor audio. Return the checked movie and report, and identify any outstanding listening or framing review.
