# Keep a fact inside a spoken direction

This illustrated walk uses a synthetic German voice and a continuous noise bed. All three lines were mixed into one audio stream. The edit uses only that mixed stream and approved donor sound from later in the same clip.

| Source time | Speech | Edit |
| --- | --- | --- |
| 1.0–3.8 s | An instruction to show the tower | Replace with donor sound and start the virtual camera move |
| 3.8–7.6 s | A fact about family visits for Eid al-Fitr | Keep the original mixed audio |
| 7.6–10.1 s | An instruction to cut to the path | Replace with donor sound while the picture continues |

[Play the reference](../assets/mixed-direction/reference.mp4) · [Play the reviewed edit](../assets/mixed-direction/finished.mp4)

The output fully decoded at 480×270, 24 frames per second and 11.5 seconds. The technical report flagged stillness in the illustrated holds. Inside each spoken direction, audio RMS fell by about 13 dB while the background remained audible. The kept sentence measured −21.45 dBFS RMS in both decoded exports. The two removed speech spans had near-zero waveform correlation with the reference, while the kept span had correlation 1.0000 when rounded to four decimal places.

This fixture tests selection, replacement and continuity under known conditions. Recorded traffic and footsteps may change during a donor edit. A real person who stays in view during a removed line also needs a suitable cutaway or another 360° angle.

With Python, FFmpeg and eSpeak NG installed, reproduce the example in a new directory.

```bash
python3 examples/render_mixed_direction.py /tmp/mixed-direction
```

For a listening comparison, add `--compare-room-tone`. Play `muted-preview.mp4` and `finished.mp4` at the same volume. Both use the finished picture and retain the sentence about family visits. Compare the sound entering that sentence at 3.8 seconds and leaving it at 7.6 seconds. The muted preview drops the background during the two directions. The finished version fills those intervals with approved sound from the same recording.

See the [reviewed audio controls](render-plan.md#review-spoken-direction-before-rendering) and the [interactive 360° viewfinder](https://mcgee1704.github.io/in-camera-direction/).
