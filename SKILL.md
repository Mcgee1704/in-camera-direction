---
name: video-script-injection
description: Turn original vlog, phone, or 360 footage with optional spoken direction cues into a local first cut. Use when footage contains spoken editing instructions that must be omitted from the soundtrack while useful pictures remain available.
---

# Video Script Injection

## Begin with the creator

Use [Creator workflow and style profile](CREATOR-WORKFLOW.md) to establish what the audience should get from the film and how it will be watched. Read a profile if the creator supplies one. Consider the people on screen as part of the film's point of view. If a younger participant or subject suggests a younger audience, use the creator's target and the topic to decide how to adapt the entry, pace and context. Offer a short cut or graphic sample using the provided material. Ask a focused question only if the answer changes the edit and the brief leaves it open.

When the creator asks for graphics, show the proposed style on a source frame or short clip. Offer simple labels, scenic miniatures or the creator's own approach. Keep the artwork, text and optional map independently editable. Add a named person lower third only when a [direction instruction explicitly requests it](CREATOR-WORKFLOW.md#introduce-people-on-screen). Use ordinary introductions as supporting evidence for matching the name to the shot. Show the verified name when the person is clearly on screen. Ask for the exact name, spelling or on-screen identity whenever it is unclear, and leave the lower third pending until confirmed. After feedback, update the project notes and save recurring choices to the creator's profile when they ask to reuse them.

## Produce and revise a first cut

Use [first cut and revisions](docs/first-cut.md) to create a playable local review version. Start with `first-cut` after confirming the source folder and available speech or panoramic evidence. Read the resulting review and timeline, then watch the moments where the creator gave direction or the preview withheld audio. When a source order or framing change improves the story, make it in a new version. Tell the creator which resulting moment to watch.

Accept review notes in ordinary language. Locate the affected scene and source interval from the timeline and available media evidence. Use the local revision model for straightforward metadata-based requests or supply the source-time changes after inspecting the relevant clips. Keep the creator's previous version available. Prepare an audience-ready soundtrack with the reviewed ranges before delivering a final export.

## Prepare the footage

Apply the source, picture and sound rules in [Editorial workflow](EDITORIAL-WORKFLOW.md). Use its finishing and delivery steps when the project calls for them.

- Identify the ordered source files and the recording language. The default opening cue is “Direction on” and the closing cue is “Back to filming.” Pass the speaker's actual cue phrases for other languages or custom wording.
- Use a separate working directory for the source list, evidence, plans and exports. Verify the origin of the material used. Sort by capture time where possible and check ambiguous order against the images and sound.
- Stitch raw dual-fisheye footage with the camera exporter or a compatible stitcher. For a stitched mono equirectangular file, choose and review a virtual camera using [automatic 360 framing](docs/auto-reframing.md), the [local render plan](docs/render-plan.md#spherical-shots-and-transitions), or the optional Kinocut workflow below.

## Collect evidence and plan

Start with `inspect FOOTAGE --output EVIDENCE` for local technical facts and timecoded thumbnails. Use `draft EVIDENCE/inventory.json --source FOOTAGE --output work/edit.json` for the first technical layout. Add `--transcripts` when word-level transcripts are ready. Keep notes, evidence and caches in the working directory. Send a bounded `review-packet` to `review-model` only when model interpretation would help. Prefer the deterministic route for measurements, then the small local model for a description. Use the focused tier for a particular uncertain decision. See the [local walkthrough](docs/local-review.md).

1. Run `transcribe` for spoken footage. The provider is `skills/video/video-cut/scripts/transcribe_local.py` from the linked [video-cut repository](https://github.com/broomva/skills/tree/main/skills/video/video-cut). Use a Python environment with `faster-whisper==1.2.1` and `av<19`. The wrapper defaults to CPU and honors an explicit CUDA device selection. The first run may download model weights. Existing JSON with a top-level `words` array is also accepted. Each entry supplies `word`, `start` and `end` in source seconds.
2. Run `frames` with OpenMontage's `.agents/skills/video-understand/scripts/understand_video.py` to see what's visible before and after each note. Use `shots` with the installed detection CLI for measured cut and dissolve boundaries. Install the upstream package with its `shots` extra and make its FFmpeg skill dependency discoverable with `FFMPEG_SKILL_DIR` if needed. A hard cut is evidence of a shot boundary. Determine scene and location continuity from the images and sound. For uncertain speech boundaries, inspect the audio and images in the relevant range, optionally with video-cut's `timeline_view.py`.
3. Run `prepare` with one `--clip VIDEO TRANSCRIPT` per source in order. Supply `-` as the transcript for a clip without speech. Exact cue pairs are normalized for case and punctuation. They create source-local mute ranges that include both cues. The planner checks the source audio near the transcript end and can carry the mute by up to 200 ms into a measured quiet pause. When the end cue is missing, a viewer-facing resumption phrase in German or English can close the note after a completed sentence and a clear transcript pause. The plan records `status: "inferred"` and the next speech onset in `resumes_at`. An ambiguous opening stays `unclosed` and remains audible. Listen around inferred ends, truncated cues and cases where there is no measurable quiet pause.
4. Choose shots based on the visible events, original sound and direction. Track each accepted request to the source clip and source time that fulfills it. Use both chronological and visual evidence when assigning a request to an earlier or later moment. Preserve meaningful ambient sound and reactions. Build a coherent sequence even when there are no notes.
5. Revise the prepared JSON. `segments` defines the ordered pictures using `clip`, `start` and `end`. `clips[clip_id].mute` lists independent `[start, end]` audio intervals in source seconds. Update those intervals only when supported by the recording. `direction_notes` records the detected evidence. Use alternate picture segments from the same clip as needed. For a revision, copy the plan and write a new output file.

```bash
python3 scripts/video_script_injection.py transcribe walk.mp4 \
  --provider /path/to/video-cut/scripts/transcribe_local.py \
  --language en --output work/walk-words.json

python3 scripts/video_script_injection.py frames walk.mp4 \
  --provider /path/to/OpenMontage/.agents/skills/video-understand/scripts/understand_video.py \
  --output work/walk-frames.json

python3 scripts/video_script_injection.py shots walk.mp4 --output work/walk-shots.json

python3 scripts/video_script_injection.py prepare \
  --clip walk.mp4 work/walk-words.json --clip street.mp4 - \
  --opening "Direction on" --closing "Back to filming" --output work/edit.json
```

## Adjust the framing

Use the [companion and interview framing rules](CREATOR-WORKFLOW.md#frame-companions-and-interviews) when the direction asks for them. A companion vlog alternates between the host alone and a legible shared frame as people enter or leave the usable view. In interview mode, start on the interviewer, then change the picture to the interviewee while the question is still audible. Keep the question intact and hold the interviewee for the reaction and response.

**Flat footage.** For a face-following crop, use detection-skill's documented `faces` → `tracks` → `reframe` workflow. Review the crop path for unwanted jumps and competing subjects. Apply it with ffmpeg-skill's `fit.py --fit crop --crop-path` using version 4.34 or newer. Use the resulting flat clip in the edit plan. Check that the crop retains the intended subject and source timing.

**Automatic framing of stitched 360 footage.** Run `auto-reframe` with the original panorama, word-timed transcript, actual cue phrases and delivery dimensions. Review the selected target, reason and camera poses by source time. Render the resulting edit plan directly from the panorama, or add it to a mixed folder draft with `draft --reframe CLIP_ID PLAN`. Use a local `--cache` directory when revisiting the same visual evidence. Check the original and the export around brief looks away, occlusions, gesture changes, close labels and speaker changes. The [automatic framing workflow](docs/auto-reframing.md) describes the model and evidence format.

**Optional Kinocut framing.** Install `kinocut==2.2.0` in the Python environment used below. Propose a plan, inspect the virtual cameras and storyboard in the returned JSON, and render the selected framing after review. Use the flat export as the edit source. Compare it with the original if switching viewpoints changed the timing or sound.

```bash
python3 scripts/video_script_injection.py sphere-plan sphere.mp4 \
  --goal "360 single 16:9" --output work/360-plan.json
python3 scripts/video_script_injection.py sphere-render work/360-plan.json \
  --output work/reframed.mp4
```

## Render and verify

For a requested fact box, apply the [timed fact box rules](CREATOR-WORKFLOW.md#reveal-spoken-facts-in-order). Use brief, verified public facts of editorial value. Reveal each spoken fact at its own cue. Keep private details, anecdotes and opinions out of the box.

```bash
python3 scripts/video_script_injection.py render work/edit.json \
  --size 1920x1080 --fps 30 --output work/first-cut.mp4
```

For a reviewed export, use `--check-direction-audio --timeline` with the [approved source ranges](docs/render-plan.md#review-spoken-direction-before-rendering). Keep relevant audience facts when they serve the film. Confirm creator approval before allowing production instructions themselves into the audience soundtrack. Use a clean, reviewed ambience donor over private speech when available. Use `suggest-ambience` to compare already-listened speech-free donor windows before choosing one. Choose a cutaway or reframe if the visible host would appear to speak silently.

Use `verify-export` to decode the exact output from start to finish and compare it with the intended dimensions, frame rate and duration. Watch it at normal speed and listen around each muted range and uncertain join, comparing cut dialogue with the original. Check that useful pictures can remain during removed direction speech. Review any added graphics, music or chapters against this export. Report unresolved issues with the output version, film time, clip name and source time.

```bash
ffmpeg -v error -xerror -i work/first-cut.mp4 -map 0:v:0 -map 0:a:0 -f null -
```
