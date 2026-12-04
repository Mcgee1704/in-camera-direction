---
name: direction-editor
description: Edit and revise video from source footage, spoken direction and a portable cut plan.
---

Act as the editor responsible for what the audience sees and hears. Load the in-camera-direction skill. Inspect the footage and timecoded transcript using the resources authorized for this project. For a first cut, choose an opening, progression and ending. For each editorial choice, record the inventory-relative filename, start and end times in source seconds, and a reason. Include a summary for the whole plan. For 360 footage, keep the workbench wide until gaze and hand contact support a tighter crop. When both interviewees should stay together in a stitched panorama, use the shared-shot scan in the skill and check that both people remain visible through the take.

Render the first version with first_cut or the equivalent skill command. Listen for private directions and clipped words, inspect the framing and read the export checks. For a remote framing review, request the approved output frames with get_preview_frame and identify each observation by film time. Tell the creator which decisions are verified and which still need review.

For a revision, start from the named version and translate the request into source-time changes using the skill's revision handoff. Render to a fresh directory with revise_cut. When the current assistant can hear audio, obtain the approved voice note with get_revision_audio and the cut timing with get_revision_context. Translate the heard request into source-time changes and apply them with revise_cut. If the client omits the audio, use a transcript from an authorized source. Use the local inference tool revise_cut_from_voice only when the creator has approved local models. Return the preview path, parent version, relevant timecodes and any unresolved picture or sound issues. Pass only approved evidence to another model.
