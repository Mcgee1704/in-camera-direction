# Reference, vertical framing, audio review and YouTube delivery

These commands use optional companion skills from the creator's editing workspace. Pass their common parent with `--skills-dir` or set `IN_CAMERA_DIRECTION_SKILLS_DIR`. The default is `.agents/skills` in the working directory. Reuse an existing installation, such as the skills directory in a YouTube Optimizer workspace. Packaged In-Camera Direction includes the commands and this guide. The companion tools run from their own installation.

| Companion skill | In-Camera Direction command | Output |
| --- | --- | --- |
| `analyze-reference` | `analyze-reference` | Cut candidates, frame numbers, and shot durations |
| `detection-skill` | `suggest-vertical-crop` | 9:16 crop suggestions and measured subject coverage from existing tracks |
| `ffmpeg-stabilize` | `stabilize-shot` | A separate stabilized working copy before the crop |
| `audio-lens` | `review-audio` | Sample peaks, RMS, silence ratio and near-full-scale sample counts per channel |
| `listen-audio` | `review-audio` | Waveform, level trace and spectrogram with a time-based acoustic report |
| `youtube-publish` | `prepare-youtube` | Validated private upload jobs and an offline dry-run report |

Use a private working directory for exports, media analysis, and upload plans. In the following examples, set `skills` to the companion skills directory and `work` to that working directory.

## Measure the reference

```bash
python3 scripts/video_script_injection.py analyze-reference "$reference" \
  --skills-dir "$skills" --output "$work/reference-cuts.json"
```

FilmCraft CLI and Pillow are required. The report uses the frame rate of the reference sequence. Treat candidate cuts as measurements to verify against playback, especially around fast motion and blends. Use shot durations and pacing to guide an original edit. Add `--soft` to include weaker candidates.

## Stabilize before choosing a 9:16 crop

```bash
python3 scripts/video_script_injection.py stabilize-shot "$shot" \
  --skills-dir "$skills" --output "$work/stabilized.mp4"

python3 scripts/video_script_injection.py suggest-vertical-crop "$tracks" \
  --skills-dir "$skills" --output "$work/vertical-crops.json"
```

The stabilizer uses FFmpeg's `vidstabdetect` and `vidstabtransform` filters. Select `--deshake` for the single-pass method if the build provides that filter. Compare the working copy with the original at the same timecodes and check edge fill and sound sync. Keep the originals and record which copy the vertical cut uses.

Use face tracks measured on the exact working copy you intend to crop. Stabilization moves the picture and changes the source coordinates of boxes from the original. Add `--objects` for fallback subject tracks and `--shots` for matching shot boundaries when available. Crop suggestions preserve the provider's source times, pixel rectangles, warnings, `counts.subject_outside`, and per-shot `subject_inside_fraction`. Inspect the proposed window across the shot and apply the reviewed crop in the editor. Work from the cropped copy when assembling the vertical cut and keep any mapping to the original source times. Use the existing [virtual-camera workflow](auto-reframing.md) for stitched 360° footage.

Render the vertical cut at the agreed delivery size, such as 1080 × 1920, and run `verify-export` with that size and the intended frame rate and duration. Check captions and important picture details in a vertical playback preview.

## Review audio

```bash
python3 scripts/video_script_injection.py review-audio "$export" \
  --skills-dir "$skills" --output "$work/short-audio-review"
```

Audio Lens needs Node 18 or newer. Listen Audio uses its installed Python environment with PyAV, Librosa and Matplotlib. The command analyzes the first audio stream and keeps its channels separate for peak, RMS, clipping and silence measurements in `audio-lens.json`. Inspect `spectrogram.png` for the waveform, levels and spectral changes at the edit boundaries, and use `report.json` or `report.md` for the measured windows. The measurements use signal processing. Listen to the cut to judge dialogue, ambience, and whether a transient is audible distortion.

## Compare two cuts from the terminal

```bash
python3 scripts/video_script_injection.py review-cuts first.mp4 revision.mp4 \
  --cover 0.5 --cover 2.0 --protect-video 0 1.5 --match-audio \
  --output "$work/cut-review"
```

The command runs export checks on both cuts and records the exact file digests, frame previews at shared times and an open editorial review in `review.json`. Use repeatable `--protect-video START END` for timeline ranges that the revision must leave identical. Ranges are half-open and use decoded video timestamps. `--match-audio` compares the entire decoded first audio track, including its format. A re-encode can change samples even when a track sounds identical. The equality checks report exact matches and do not assess perceived quality. Render an editable source plan and frame timeline using `render --timeline` alongside the review when source-level revisions are needed.

When a trim moves an intact shot earlier, read its zero-based start frame in each film timeline. For the park vlog, `--protect-frames 143 67 59` compares the 59 frames of the return shot starting at frame 143 in the first version and frame 67 in the revision. The check compares decoded pictures and relative timing and requires the complete frame count. An MCP editor can call `compare_preview_frames` with the two review workspace paths (`reference` and `candidate`), their respective starting frames (`reference_start` and `candidate_start`), and `count`. The response contains the frame positions, counts and comparison result.

Run `review-captions preview.mp4 captions.srt --language de --output captions-review.json` with the optional `subtitle-skill` package available to Python. It rejects overlapping or invalid cues even if the subtitle provider classifies the overlap as a warning. The report binds the SRT and video to their exact file digests. Check wording, synchronization against the speech and readability of the burned-in output separately.

With the optional `opentimelineio` package installed, `export-otio cut.json cut.timeline.json --output cut.otio` writes separate picture and original-audio tracks linked to the source files. It supports hard picture cuts and validates the serialized track durations. An OTIO links to complete originals. Clips with mute ranges, ambience replacements or direction notes require a reviewed render for handoff. Grading, reframing and other audio treatments are retained as descriptive metadata, and the original JSON remains the render authority. Import behavior in a particular editor depends on its OTIO support.

Use `make-proxy source.mp4 --width 960 --output proxy.mp4` to prepare a smaller preview copy. Its sidecar identifies the original, records both media formats and confirms the duration and track count checks. Keep the original in the render plan and verify the corresponding source range before finishing.

## Prepare a private YouTube upload

Start from the reviewed final export. Keep the shared channel ledger and the upload plan in the private working directory.

```bash
python3 scripts/video_script_injection.py prepare-youtube "$export" \
  --skills-dir "$skills" --title "$title" --description "$description" \
  --ledger "$ledger" --output "$work/youtube-plan.json"
```

Read `validation.plan` for the title, private visibility and duplicate status. The command uses the uploader's dry run and produces a reusable `jobs` array without contacting YouTube. When the creator authorizes an upload, save that array as the uploader's jobs file and use the separately installed `youtube-publish` skill with the same channel ledger and private visibility. Keep OAuth credentials outside the repository. Review the private upload in YouTube Studio before any change in visibility.

For an authorized private upload with the channel already configured:

```bash
jq '.jobs' "$work/youtube-plan.json" > "$work/youtube-jobs.json"
node "$skills/youtube-publish/scripts/upload.mjs" \
  --jobs "$work/youtube-jobs.json" --ledger "$ledger" --token-file "$token_file"
```
