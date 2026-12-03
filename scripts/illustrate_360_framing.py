"""Generate the synthetic images in docs/360-framing.md (NumPy and Pillow)."""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

BG = "#101c25"
PANEL = "#172a35"
INK = "#eff6f8"
MUTED = "#b8cbd1"
TEAL = "#61e1cb"
GOLD = "#ffca75"
W, H = 1440, 720
FONT = Path("/usr/share/fonts/truetype/dejavu")
if not FONT.exists():
    FONT = Path("/usr/share/fonts/TTF")


def font(size, bold=False):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    filename = FONT / name
    return ImageFont.truetype(str(filename) if filename.is_file() else name, size)


def direction(yaw, pitch):
    return np.array([np.sin(yaw) * np.cos(pitch), np.sin(pitch),
                     np.cos(yaw) * np.cos(pitch)], dtype=float)


def basis(yaw, pitch):
    yaw, pitch = np.deg2rad([yaw, pitch])
    forward = direction(yaw, pitch)
    right = np.array([np.cos(yaw), 0, -np.sin(yaw)])
    up = np.cross(forward, right)
    return right, up, forward


def image_coordinates(ray):
    yaw = np.arctan2(ray[..., 0], ray[..., 2])
    pitch = np.arctan2(ray[..., 1], np.hypot(ray[..., 0], ray[..., 2]))
    return (yaw / (2 * np.pi) + .5) % 1, .5 - pitch / np.pi


def tower():
    art = Image.new("RGBA", (180, 400))
    d = ImageDraw.Draw(art)
    d.rectangle((25, 115, 156, 399), fill="#a97259")
    d.polygon([(98, 115), (156, 115), (156, 399), (98, 399)], fill="#82523f")
    for y in range(133, 400, 18):
        d.line((27, y, 153, y), fill="#b3826a", width=1)
    d.rectangle((54, 280, 101, 399), fill="#49382d")
    d.rectangle((18, 110, 163, 128), fill="#ebc297")
    d.polygon([(12, 114), (87, 12), (168, 114)], fill="#703c3c")
    d.polygon([(87, 12), (168, 114), (100, 114)], fill="#502d36")
    d.ellipse((41, 154, 123, 236), fill="#413c39")
    d.ellipse((47, 160, 117, 230), fill="#f3ddb0")
    for angle in np.linspace(0, 2 * np.pi, 12, endpoint=False):
        x, y = 82 + 28 * np.cos(angle), 195 + 28 * np.sin(angle)
        d.ellipse((x - 2, y - 2, x + 2, y + 2), fill="#413c39")
    d.line((82, 195, 91, 178), fill="#413c39", width=4)
    d.line((82, 195, 65, 195), fill="#413c39", width=4)
    return art


def tree():
    art = Image.new("RGBA", (150, 210))
    d = ImageDraw.Draw(art)
    d.polygon([(65, 207), (83, 207), (80, 84), (70, 83)], fill="#675141")
    for oval, color in [
        ((6, 43, 107, 138), "#375a48"),
        ((38, 13, 144, 120), "#3c6954"),
        ((18, 5, 121, 106), "#547858"),
        ((53, 49, 146, 132), "#456d51"),
        ((26, 22, 99, 86), "#65875d"),
    ]:
        d.ellipse(oval, fill=color)
    return art


def make_panorama():
    yaw = (np.arange(W) + .5) / W * 2 * np.pi - np.pi
    pitch = np.pi / 2 - (np.arange(H) + .5) / H * np.pi
    yy, pp = np.meshgrid(yaw, pitch)
    rays = np.stack((np.sin(yy) * np.cos(pp), np.sin(pp),
                     np.cos(yy) * np.cos(pp)), axis=-1)
    dy = rays[..., 1]
    sky = np.zeros_like(rays)
    for channel, (horizon, zenith) in enumerate(zip((220, 234, 224), (66, 122, 161))):
        sky[..., channel] = horizon + (zenith - horizon) * np.maximum(dy, 0) ** .42
    distance = -1.65 / np.minimum(dy, -.00002)
    ground_x, ground_z = rays[..., 0] * distance, rays[..., 2] * distance
    path = (np.abs(ground_x) < 1.45) | (np.abs(ground_z - 3.8) < .75)
    tile = (np.floor(ground_x * 1.9) + np.floor(ground_z * 1.9)) % 2
    fade = 1 - np.exp(-distance / 24)
    ground = np.zeros_like(rays)
    for channel, (pavement, grass) in enumerate(zip((177, 154, 126), (91, 117, 74))):
        ground[..., channel] = (np.where(path, pavement, grass) + 10 * tile) * (1 - fade) + (178, 191, 157)[channel] * fade
    rgb = np.where((dy < 0)[..., None], ground, sky)
    objects = [
        (-140, 13, 4.1, 5.2, tree()), (-116, 10, 4.2, 5.7, tree()),
        (-36, 11, 3.8, 5.1, tree()), (36, 8, 2.8, 4.3, tree()),
        (65, 9.5, 3.3, 5.9, tower()), (101, 8.5, 3.6, 5.0, tree()),
        (162, 8, 3.7, 5.1, tree()), (-171, 7, 4.0, 5.8, tree()),
        (-54, 5, 2.5, 4.1, tree()), (125, 6, 3.1, 4.5, tree()),
    ]
    for angle, depth, width, height, art in sorted(objects, key=lambda row: -row[1]):
        right, _, forward = basis(angle, 0)
        denom = rays @ forward
        travel = depth / np.maximum(denom, 1e-8)
        x = (rays @ right) * travel / width + .5
        y = 1 - (dy * travel + 1.65) / height
        keep = (denom > 0) & (x >= 0) & (x < 1) & (y >= 0) & (y < 1)
        rgba = np.asarray(art)[(y[keep] * art.height).astype(int),
                               (x[keep] * art.width).astype(int)]
        alpha = rgba[:, 3:4] / 255
        rgb[keep] = rgb[keep] * (1 - alpha) + rgba[:, :3] * alpha
    return np.uint8(np.clip(rgb, 0, 255))


def viewport_rays(u, v, yaw, pitch, fov, aspect):
    right, up, forward = basis(yaw, pitch)
    scale = np.tan(np.deg2rad(fov / 2))
    return forward + u[..., None] * scale * right + v[..., None] * (scale / aspect) * up


def render(pano, size, yaw, pitch, fov):
    width, height = size
    u, v = np.meshgrid((np.arange(width) + .5) * 2 / width - 1,
                       1 - (np.arange(height) + .5) * 2 / height)
    rays = viewport_rays(u, v, yaw, pitch, fov, width / height)
    s, t = image_coordinates(rays)
    x = s * W - .5
    y = np.clip(t * H - .5, 0, H - 1)
    i, j = np.floor(x).astype(int), np.floor(y).astype(int)
    a, b = (x - i)[..., None], (y - j)[..., None]
    top = pano[j, i % W] * (1 - a) + pano[j, (i + 1) % W] * a
    bottom = pano[np.minimum(j + 1, H - 1), i % W] * (1 - a) + pano[np.minimum(j + 1, H - 1), (i + 1) % W] * a
    return Image.fromarray(np.uint8(top * (1 - b) + bottom * b))


def panorama_strip(canvas, rect, pano, yaw, pitch, fov, aspect, labels=False):
    x, y, width, height = rect
    canvas.paste(Image.fromarray(pano).resize((width, height), Image.Resampling.LANCZOS), (x, y))
    d = ImageDraw.Draw(canvas)
    if labels:
        for i in range(1, 8):
            at_x = x + width * i / 8
            d.line((at_x, y, at_x, y + height), fill="#a4bdbe", width=1)
        for i in range(1, 4):
            at_y = y + height * i / 4
            d.line((x, at_y, x + width, at_y), fill="#a4bdbe", width=1)
    edge = np.linspace(-1, 1, 40)
    one = np.ones_like(edge)
    u = np.concatenate((edge, one, edge[::-1], -one, edge[:1]))
    v = np.concatenate((one, edge[::-1], -one, edge, one[:1]))
    s, t = image_coordinates(viewport_rays(u, v, yaw, pitch, fov, aspect))
    for k in range(len(s) - 1):
        if abs(s[k] - s[k + 1]) < .5:
            d.line((x + width*s[k], y + height*t[k], x + width*s[k+1], y + height*t[k+1]),
                   fill=GOLD, width=3)
    s, t = image_coordinates(direction(*np.deg2rad([yaw, pitch])))
    d.ellipse((x + width*s - 4, y + height*t - 4, x + width*s + 4, y + height*t + 4), fill=GOLD)


def label(d, xy, text, size=17, *, color=MUTED, bold=False):
    d.text(xy, text, fill=color, font=font(size, bold))


def heading(canvas, title, subtitle):
    d = ImageDraw.Draw(canvas)
    label(d, (28, 17), "IN-CAMERA DIRECTION   /   360° GEOMETRY", 13, color=TEAL, bold=True)
    label(d, (28, 41), title, 30, color=INK, bold=True)
    label(d, (29, 83), subtitle, 15)
    return d


def projection_figure(pano, directory):
    canvas = Image.new("RGB", (1040, 765), BG)
    d = heading(canvas, "From a sphere to a normal frame", "Synthetic scene  ·  Equirectangular image and perspective view of the same captured directions")
    d.rounded_rectangle((24, 126, 332, 504), 12, fill=PANEL)
    label(d, (45, 145), "01   DIRECTIONS ON A SPHERE", 14, color=TEAL, bold=True)
    cx, cy, radius = 174, 280, 94
    d.ellipse((cx-radius, cy-radius, cx+radius, cy+radius), fill="#264654", outline=MUTED, width=2)
    d.ellipse((cx-radius, cy-28, cx+radius, cy+28), outline="#6b909a", width=1)
    d.ellipse((cx-38, cy-radius, cx+38, cy+radius), outline="#6b909a", width=1)
    d.line((cx, cy, cx+78, cy-36), fill=GOLD, width=4)
    d.ellipse((cx-4, cy-4, cx+4, cy+4), fill=INK)
    d.ellipse((cx+74, cy-40, cx+82, cy-32), fill=GOLD)
    label(d, (45, 414), "One point records a viewing direction.", 13)
    d.rounded_rectangle((346, 126, 1016, 504), 12, fill=PANEL)
    label(d, (369, 145), "02   THE SPHERE UNWRAPPED", 14, color=TEAL, bold=True)
    panorama_strip(canvas, (408, 183, 546, 273), pano, 65, 14, 58, 16/9, True)
    label(d, (408, 469), "−180°", 12)
    label(d, (675, 469), "0°", 12)
    label(d, (914, 469), "+180°", 12)
    canvas.paste(render(pano, (352,198), 65,14,58), (24, 537))
    d.rounded_rectangle((398, 537, 1016, 735), 12, fill=PANEL)
    label(d, (424, 561), "03   THE VIRTUAL VIEW", 14, color=TEAL, bold=True)
    label(d, (424, 600), "Direction: yaw +65°, pitch +14°", 22, color=INK, bold=True)
    label(d, (424, 639), "The gold outline marks the sampled directions.", 17)
    label(d, (424, 672), "Horizontal field of view: 58°  ·  Output: 16:9", 15)
    canvas.save(directory / "sphere-to-view.png", optimize=True)


def choosing_figure(pano, directory):
    canvas = Image.new("RGB", (1040, 555), BG)
    d = heading(canvas, "A direction can contain several subjects", "Illustrative example  ·  The head turn narrows the area. Words and visible details resolve the target.")
    frame = render(pano, (624, 351), 53, 9, 87)
    canvas.paste(frame, (29, 124))
    d.rounded_rectangle((670, 124, 1012, 475), 12, fill=PANEL)
    label(d, (691, 150), "WHAT THE CLIP TELLS US", 16, color=TEAL, bold=True)
    label(d, (691, 191), "1  Head turns to the right.", 17, color=INK)
    label(d, (691, 225), "2  A tree and a tower fit.", 17, color=INK)
    label(d, (691, 259), "3  “Look at the clock up there.”", 16, color=INK)
    label(d, (691, 310), "TREE     Direction only", 15)
    label(d, (691, 345), "TOWER   Direction + visible clock", 15, color=GOLD, bold=True)
    label(d, (691, 402), "With only “over there,”", 15)
    label(d, (691, 428), "hold the wider composition.", 15)
    for text, source_yaw, source_pitch, color, y_margin in [
        ("TREE", 36, 13, INK, 42), ("CLOCK", 65, 9.5, GOLD, 0)
    ]:
        right, up, forward = basis(53, 9)
        ray = direction(*np.deg2rad([source_yaw, source_pitch]))
        scale = np.tan(np.deg2rad(87/2))
        u = (ray @ right) / (ray @ forward) / scale
        v = (ray @ up) / (ray @ forward) / (scale / (16/9))
        x, y = 29 + (u+1)*312, 124 + (1-v)*175.5
        d.line((x, y, x, y - 42 - y_margin), fill=color, width=3)
        d.ellipse((x-5,y-5,x+5,y+5), fill=color)
        d.rounded_rectangle((x-43,y-71-y_margin,x+43,y-40-y_margin), 6, fill=BG)
        d.text((x,y-56-y_margin), text, anchor="mm", fill=color, font=font(13, True))
    label(d, (29, 504), "The illustrated target choice uses evidence from the shot. It is not a measurement of eye gaze.", 16)
    canvas.save(directory / "choosing-a-target.png", optimize=True)


def animation_frame(pano, yaw, pitch, fov, reveal):
    canvas = Image.new("RGB", (760, 615), BG)
    d = heading(canvas, "Look from the path up to the clock" if reveal else "Open the view without moving the camera",
        "The gold outline marks sampled directions. Panorama overview compressed vertically.")
    panorama_strip(canvas, (28, 124, 704, 133), pano, yaw, pitch, fov, 16/9)
    canvas.paste(render(pano, (480,270), yaw, pitch, fov), (28, 282))
    d.rounded_rectangle((523,282,732,552), 12, fill=PANEL)
    label(d, (544, 303), "VIRTUAL CAMERA", 14, color=TEAL, bold=True)
    for i, (name, value) in enumerate((("YAW", yaw), ("PITCH", pitch), ("HORIZONTAL FOV", fov))):
        label(d, (544, 345 + i*63), name, 12, bold=True)
        label(d, (544, 363 + i*63), f"{value:+.0f}°" if i < 2 else f"{value:.0f}°",
              23, color=GOLD, bold=True)
    label(d, (28,575), "Synthetic illustration. View parameters are prescribed for this demo.", 14)
    return canvas


def make_gif(pano, directory, reveal):
    frames = []
    for step in np.linspace(0, 1, 29):
        ease = step*step*(3 - 2*step)
        parameters = (65*ease, 14*ease, 69 - 11*ease) if reveal else (65, 14, 47 + 40*ease)
        frame = animation_frame(pano, *parameters, reveal)
        frames.append(frame.quantize(colors=128, method=Image.Quantize.MEDIANCUT))
    frames[0].save(directory / ("view-reveal.gif" if reveal else "fov-without-moving.gif"),
                   save_all=True, append_images=frames[1:],
                   duration=[850] + [75]*27 + [1500], loop=0, optimize=True, disposal=2)


def main():
    global FONT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path,
                        default=Path(__file__).resolve().parents[1] / "assets" / "360-science")
    parser.add_argument("--font-directory", type=Path, default=FONT,
                        help="Directory containing DejaVu Sans regular and bold")
    args = parser.parse_args()
    FONT = args.font_directory
    args.output.mkdir(parents=True, exist_ok=True)
    # Centre ray and wrap-around checks for the coordinate convention.
    s, t = image_coordinates(viewport_rays(np.array(0), np.array(0), 65, 14, 58, 16/9))
    np.testing.assert_allclose((s, t), (.5 + 65/360, .5 - 14/180))
    np.testing.assert_allclose(image_coordinates(direction(np.pi, 0)),
                               image_coordinates(direction(-np.pi, 0)), atol=1e-12)
    pano = make_panorama()
    projection_figure(pano, args.output)
    choosing_figure(pano, args.output)
    make_gif(pano, args.output, True)
    make_gif(pano, args.output, False)


if __name__ == "__main__":
    main()
