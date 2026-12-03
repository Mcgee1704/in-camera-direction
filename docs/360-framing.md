# How 360° reframing works

A full 360° recording stores views in every direction around the camera. Reframing gives the audience one view at a time. On a walk through town, that can mean starting on the path, then turning and looking up to reveal a clock tower.

[Try the interactive viewfinder](https://mcgee1704.github.io/in-camera-direction/) to turn the virtual camera and see the outline of its view move across the panorama.

## From the panorama to a flat shot

![Diagram showing how directions on a sphere map to an equirectangular panorama and how rays through a flat viewport sample that panorama.](../assets/360-science/sphere-to-view.png)

A stitched equirectangular frame stores longitude across its width and latitude down its height. A full panorama spans 360° horizontally and 180° vertically. If the stored image is cropped, use the full panorama dimensions and the crop offset to locate its pixels on the sphere. [Google Photo Sphere metadata](https://developers.google.com/streetview/spherical-metadata)

Imagine a pinhole camera at the center of the sphere. For each pixel in its flat output, trace a ray through the image plane, rotate it into the panorama's coordinates, and interpolate the color where that ray lands. This back-projects a pixel into a direction. The color lookup supplies the image value along that direction. FFmpeg's `v360` filter provides equirectangular-to-flat conversion with yaw, pitch, roll, and field-of-view controls. [OpenCV pinhole model](https://docs.opencv.org/4.x/d9/d0c/group__calib3d.html), [FFmpeg `v360` documentation](https://www.ffmpeg.org/ffmpeg-filters.html#v360)

<details>
<summary>Coordinate conventions and sampling equations</summary>

Use camera axes $x$ right, $y$ up, and $z$ forward. The panorama midpoint is yaw 0°, pitch 0°. Positive yaw turns right and positive pitch looks up. These angles are relative to the panorama. Compass heading requires a separate orientation reference. Angles in the equations are in radians.

For output size $w \times h$ and horizontal and vertical fields of view $H$ and $V$ (each between 0 and 180°), the focal lengths in pixels and the ray through the center of the zero-indexed output pixel $(i,j)$ are

$$
\begin{aligned}
f_x &= \frac{w}{2\tan(H/2)},\qquad f_y = \frac{h}{2\tan(V/2)}, \\
\mathbf{r} &= \left(\frac{i+0.5-w/2}{f_x},\ \frac{h/2-j-0.5}{f_y},\ 1\right).
\end{aligned}
$$

For yaw $\psi$, pitch $\theta$, and zero roll, the rotated camera's right, up, and forward directions in panorama coordinates are

$$
\begin{aligned}
\mathbf{R} &= (\cos\psi,\,0,\,-\sin\psi), \\
\mathbf{U} &= (-\sin\psi\sin\theta,\,\cos\theta,\,-\cos\psi\sin\theta), \\
\mathbf{F} &= (\sin\psi\cos\theta,\,\sin\theta,\,\cos\psi\cos\theta).
\end{aligned}
$$

With roll, rotate the right and up directions about the forward axis before mapping the ray. Use $(x,y,z)=r_x\mathbf{R}+r_y\mathbf{U}+r_z\mathbf{F}$ and a full panorama of $W_p \times H_p$ pixels. The sampling coordinates, in the convention that integer indices are pixel centers, are

$$
\begin{aligned}
\lambda &= \operatorname{atan2}(x,z), & \phi &= \operatorname{atan2}\!\left(y,\sqrt{x^2+z^2}\right), \\
u &= W_p\left(\tfrac12+\tfrac{\lambda}{2\pi}\right)-\tfrac12, & v &= H_p\left(\tfrac12-\tfrac{\phi}{\pi}\right)-\tfrac12.
\end{aligned}
$$

Wrap horizontal samples across the ±180° seam, including both neighbors when interpolating across it. Clamp vertical samples to the first and last rows for a simple sampler. Longitude is undefined at either exact pole, so choose a consistent longitude there. Near a pole, many neighboring panorama columns describe directions close together on the sphere. This is why the panorama stretches there.

</details>

## Turning, zooming and moving

![A synthetic viewport turns from a path to a clock tower, finishing at yaw +65 degrees and pitch +14 degrees.](../assets/360-science/view-reveal.gif)

The synthetic reveal above ends at yaw +65° and pitch +14°. It samples one panorama while the viewing direction changes. A narrower field of view covers fewer degrees, so the tower fills more of the frame.

![The view widens and the clock tower gets smaller while the viewing direction and position stay fixed.](../assets/360-science/fov-without-moving.gif)

A physical move changes the camera position. A nearby railing can slide across the tower and uncover a part of it the camera previously couldn't see. That relative motion is parallax. It can be present in footage filmed while walking. Within a single panorama, rotating the viewport or changing its field of view samples rays from the same center, so neither reveals surfaces hidden from that position. [OpenCV projection and camera pose](https://docs.opencv.org/4.x/d9/d0c/group__calib3d.html)

## What should the audience look at?

![A tree and clock tower fit the head direction. The spoken clue about a clock favors the tower.](../assets/360-science/choosing-a-target.png)

A viewport's center ray starts at the 360° camera. Eye gaze starts at the person's eyes and may diverge from their head direction. A gaze or pointing ray suggests a region of the scene. The object at the other end still has to be identified. Nearby objects at different depths can lie along the same ray, and the difference between the person's and camera's positions matters most for nearby subjects. Gaze360 estimates 3D gaze direction with uncertainty. Its reported errors increase when the eyes are distant or occluded. [Kellnhofer et al., Gaze360, ICCV 2019](https://openaccess.thecvf.com/content_ICCV_2019/papers/Kellnhofer_Gaze360_Physically_Unconstrained_Gaze_Estimation_in_the_Wild_ICCV_2019_paper.pdf)

For the edit, “show the clock tower after I finish speaking” gives both a subject and a timing cue. “Look over there” depends more on what a pointing gesture, a sustained head turn, or visible eye direction suggests around that moment. A camera tilt or hold supplies another clue if it brings a plausible target into view. Walking, stabilization, a passing distraction, or someone looking at one object while talking about another can weaken those clues. When credible candidates remain, keep the target open for creator review. These are proposed ways to interpret footage.

## What to measure on a real walk

- Have the creator mark the intended subject and reveal time on the source timeline. Have a second reviewer independently mark the target direction on the stitched frame at selected timestamps. Keep disagreements visible and distinguish “no intended subject” from “unclear in the recording.”
- For a centered shot, measure the angular error between the reference target ray and the rendered view's center ray using $\arccos(\operatorname{clamp}(\mathbf{a}\cdot\mathbf{b},-1,1))$ for unit rays. For an intentionally off-center shot, use the ray through the agreed placement in the viewport. Record degrees at each annotated frame.
- For timing, agree on what makes the target readable, then measure when the rendered reveal first meets that criterion. Record the signed difference from the creator's marked reveal time in seconds, along with missed or wrong reveals.
- Include two nearby landmarks, an off-camera or occluded face, speech and gesture that disagree, and ordinary camera movement with no direction. Include a target crossing the panorama seam. Check which cases are resolved, which remain open, and which pick the wrong subject.

These are planned measurements for the [first field test](../FIELD-TEST.md). The illustrations are synthetic and can be rebuilt with the [illustration script](../scripts/illustrate_360_framing.py) using NumPy, Pillow and DejaVu Sans.
