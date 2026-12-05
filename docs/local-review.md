# Review selected evidence with a local model

Use this model workflow only with permission to run inference on the device. If the creator excludes local AI, prepare the bounded evidence packet and follow the [hosted review handoff](model-switch.md). Technical media properties come from FFmpeg and ffprobe. A quick shot description can use three thumbnail frames or fewer. For a decision about a specific subject, pick the relevant time range and use a focused packet.

```bash
cli=scripts/video_script_injection.py
python3 "$cli" inspect footage --output work/evidence --frames-per-clip 5
# Copy the clip ID from work/evidence/inventory.json.
python3 "$cli" review-packet work/evidence/inventory.json \
  --clip CLIP_ID --start 0 --end 5.5 --task describe-shot --output work/shot.json
python3 "$cli" review-model work/shot.json --evidence-root work/evidence \
  --small-model APPROVED_VISION_MODEL --output work/shot-review.json --cache work/cache
```

With a compatible Ollama server on loopback, the example uses the approved installed vision model. For a focused task, such as `subject-choice`, pass `--focused-model APPROVED_FOCUSED_MODEL`. Both variants require vision capability for a packet with thumbnails. The tool uses locally installed models and keeps frame and text limits even when you choose a larger model. You can also use `media-check` with no model selection. [Ollama model variants](https://ollama.com/library/qwen3.5)

## Worked example

On the [illustrated walk](https://github.com/Mcgee1704/in-camera-direction/blob/main/docs/synthetic-example.md), the deterministic route used zero images and returned the inventory's media properties. The 0.8B route received three thumbnails and described the clock tower. It also guessed a precise time on the clock, which the illustration does not establish. The 4B route received five thumbnails and described how the path leads towards the tower and how the virtual camera then centers it. Both reports used zero transcript words. An unchanged repeat reused the 0.8B advisory from cache.

Confirm claims against the evidence before changing the edit. A model cannot establish gaze from an image without visible eye or head cues, confirm off-screen action or check speech that is absent from the selected input. Keep reports and the cache local if they describe private footage.
