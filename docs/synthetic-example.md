# A first cut from mixed source material

An illustrated walk combines a stitched 360° view with a simulated 320×180 shot. The edited view turns toward the clock tower, then makes a small, eased move on the low-resolution shot. Lifting the shadows and using a restrained crop keep the original detail visible.

![Reference framing on the left and the edited clock-tower view on the right](../assets/first-cut/comparison.png)

![Synchronized animation showing the fixed reference and the virtual camera easing towards the clock tower](../assets/first-cut/comparison.gif)

[Play the reference MP4](../assets/first-cut/reference.mp4) · [Play the edited MP4](../assets/first-cut/finished.mp4) · [Move the virtual camera yourself](https://mcgee1704.github.io/in-camera-direction/)

## Sound and verification

The sound bed uses two continuous tones at 230 and 310 Hz. A 920 Hz marker stands in for a spoken direction between 1.0 and 1.6 seconds. The edit replaces that span using sound from elsewhere in the same clip, with short blends at the boundaries. A 25 ms fade on each side of the final hard cut eases the audio join.

Measurements over the decoded 1.1–1.5 second interval give −20.0 and −28.0 dBFS for the two bed tones, to one decimal place in both exports. The marker measured −12.4 dBFS in the reference and below −130 dBFS in this edited render. The edited MP4 fully decodes at 480×270, 24 frames per second and 5.5 seconds. The stillness detector flags the initial illustrated hold at 0.0 seconds. A real overlapping voice, footsteps and traffic require a recorded test.

The image comes from the repository's [illustrated panorama](panorama.webp). The sample audio is generated as part of the example.

```bash
python3 examples/render_synthetic_walk.py /tmp/walk-comparison
python3 scripts/video_script_injection.py verify-export /tmp/walk-comparison/finished.mp4 --size 480x270 --fps 24 --duration 5.5
```

See the [render plan](render-plan.md) for the controls and the [framing explanation](360-framing.md) for the projection geometry.
