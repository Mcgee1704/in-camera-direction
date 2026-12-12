import math
import shutil
import subprocess
import unittest

from scripts import visual_masks


WIDTH, HEIGHT, FPS = 160, 96, 12
PIXELS = WIDTH * HEIGHT
FRAME_BYTES = PIXELS * 3 // 2
STRIPES = (
    "nullsrc=s=160x96:r=12:d=1,"
    "geq=lum='if(lt(mod(X,8),4),220,30)':"
    "cb='if(lt(mod(X,4),2),110,150)':cr='if(lt(mod(X,4),2),150,110)'"
)
NEUTRAL = "color=c=gray:s=160x96:r=12:d=1"
RECT = {"type": "region_blur", "rect": [0.25, 0.25, 0.5, 0.5], "radius": 6}


def compile_mask(effect, **overrides):
    options = dict(width=WIDTH, height=HEIGHT, index=0)
    return visual_masks.compile_visual_mask(effect, **(options | overrides))


def render(effects, source=STRIPES, output_format="rawvideo"):
    chain = [compile_mask(effect, index=index) for index, effect in enumerate(effects)]
    command = [
        "ffmpeg", "-v", "error", "-copyts", "-filter_threads", "1",
        "-f", "lavfi", "-i", source,
    ]
    if chain:
        command += ["-vf", ",".join(chain)]
    return subprocess.check_output([
        *command, "-pix_fmt", "yuv420p", "-c:v", "rawvideo", "-threads", "1",
        "-fps_mode", "passthrough", "-f", output_format, "-",
    ])


def pixel(data, x, y):
    return data[y * WIDTH + x]


class ValidationTests(unittest.TestCase):
    def test_blur_only_accepts_bounded_numeric_rectangles_and_options(self):
        for overrides in (
            {"rect": "0:0:iw:ih"}, {"rect": [0, 0, 1]}, {"rect": [0, 0, 0, 1]},
            {"rect": [0.5, 0, 0.75, 1]}, {"rect": [0, -0.1, 0.25, 1]},
            {"rect": [0, 0, math.nan, 1]}, {"rect": [0, True, 0.5, 0.5]},
            {"rect": [0, 0, 0.00001, 0.00001]}, {"radius": 33}, {"radius": 2.5},
            {"radius": True}, {"feather": 0.5}, {"feather": math.inf},
            {"filter": "negate"},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                compile_mask(RECT | overrides)

    def test_feather_requires_pixels_for_a_visible_interior(self):
        narrow = RECT | {"rect": [0.25, 0.25, 0.5, 2 / HEIGHT]}
        with self.assertRaisesRegex(ValueError, "four pixels"):
            compile_mask(narrow)
        self.assertTrue(compile_mask(narrow | {"feather": 0}))

    def test_vignette_rejects_non_numeric_fields_or_expressions(self):
        for options in ({"strength": -0.1}, {"strength": math.inf},
                        {"x": "w/2;negate"}, {"y": 2}, {"mode": "backward"}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                compile_mask({"type": "vignette"} | options)

    def test_validates_operation_and_metadata(self):
        for effect in (None, {}, {"type": ["region_blur"]}, {"type": "raw"}):
            with self.subTest(effect=effect), self.assertRaises(ValueError):
                compile_mask(effect)
        for settings in ({"width": 159}, {"height": True}, {"index": -1},
                         {"index": "0];negate"}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                compile_mask(RECT, **settings)


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
class RenderTests(unittest.TestCase):
    def test_rectangular_blur_softens_detail_and_leaves_outside_pixels_intact(self):
        base, blurred = render([]), render([RECT])
        self.assertEqual(len(blurred), FRAME_BYTES * FPS)
        for y in range(HEIGHT):
            row = y * WIDTH
            if 24 <= y < 72:
                self.assertEqual(blurred[row:row + 40], base[row:row + 40])
                self.assertEqual(blurred[row + 120:row + WIDTH],
                                 base[row + 120:row + WIDTH])
            else:
                self.assertEqual(blurred[row:row + WIDTH], base[row:row + WIDTH])
        self.assertLess(pixel(blurred, 80, 48), pixel(base, 80, 48) - 60)
        self.assertGreater(pixel(blurred, 84, 48), pixel(base, 84, 48) + 60)
        for plane in (PIXELS, PIXELS + PIXELS // 4):
            self.assertEqual(blurred[plane], base[plane])
            center = plane + (48 // 2) * (WIDTH // 2) + 80 // 2
            self.assertGreater(abs(blurred[center] - base[center]), 10)

    def test_blur_feather_eases_from_unchanged_boundary_to_full_blur(self):
        base = render([])
        feathered = render([RECT | {"feather": 0.25}])
        hard = render([RECT | {"feather": 0}])
        self.assertEqual(pixel(feathered, 80, 24), pixel(base, 80, 24))
        self.assertLess(pixel(hard, 80, 24), pixel(base, 80, 24) - 60)
        boundary, transition, interior = [pixel(feathered, 80, y) for y in (24, 30, 42)]
        self.assertGreater(boundary, transition + 15)
        self.assertGreater(transition, interior + 15)
        self.assertEqual(interior, pixel(hard, 80, 42))

    def test_multiple_graph_fragments_compose_and_preserve_nonzero_timestamps(self):
        left = RECT | {"rect": [0.05, 0.15, 0.3, 0.7]}
        right = RECT | {"rect": [0.65, 0.15, 0.3, 0.7]}
        blurred = render([left, right])
        base = render([])
        for x in (32, 128):
            self.assertLess(pixel(blurred, x, 48), pixel(base, x, 48) - 60)
        self.assertEqual(pixel(blurred, 80, 48), pixel(base, 80, 48))
        source = STRIPES + ",setpts=PTS+3"
        timing = [
            [line.rsplit(",", 1)[0] for line in
             render(effects, source, "framehash").decode().splitlines()]
            for effects in ([], [left, {"type": "vignette"}, right])
        ]
        self.assertEqual(timing[1], timing[0])

    def test_vignette_protects_its_focus_and_gradually_darkens_edges(self):
        base = render([], NEUTRAL)
        centered = render([{"type": "vignette", "strength": 0.8}], NEUTRAL)
        right = render([{"type": "vignette", "strength": 0.8, "x": 0.75}], NEUTRAL)
        self.assertAlmostEqual(pixel(centered, 80, 48), pixel(base, 80, 48), delta=2)
        self.assertGreater(pixel(centered, 80, 48), pixel(centered, 125, 48) + 5)
        self.assertGreater(pixel(centered, 125, 48), pixel(centered, 157, 48) + 5)
        self.assertGreater(pixel(right, 120, 48), pixel(right, 40, 48) + 20)
        self.assertEqual(render([{"type": "vignette", "strength": 0}], NEUTRAL), base)

    def test_off_center_vignette_keeps_the_full_frame_visible(self):
        effect = {"type": "vignette", "strength": 0.28, "x": 0.54, "y": 0.48}
        base = render([], NEUTRAL)
        masked = render([effect], NEUTRAL)
        self.assertEqual(len(masked), len(base))
        for x, y in ((0, 0), (0, HEIGHT - 1), (WIDTH - 1, 0), (WIDTH - 1, HEIGHT - 1)):
            self.assertGreater(pixel(masked, x, y), 0.8 * pixel(base, x, y))
        self.assertEqual(render([effect | {"strength": 0}], NEUTRAL), base)


if __name__ == "__main__":
    unittest.main()
