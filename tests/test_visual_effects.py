import math
import shutil
import subprocess
import unittest

from scripts import visual_effects


WIDTH, HEIGHT, FPS = 128, 72, 12
PIXELS = WIDTH * HEIGHT
FRAME_SIZE = PIXELS * 3 // 2
SOURCE = ("color=c=gray:s=128x72:r=12:d=1,"
          "drawbox=x=19:y=18:w=26:h=24:c=red:t=fill")


def compile_effects(effects, **overrides):
    settings = {"width": WIDTH, "height": HEIGHT, "fps": FPS, "duration": 1.0}
    return visual_effects.compile_effects(effects, **(settings | overrides))


def render(effects, *, source=SOURCE, output_format="rawvideo", **settings):
    filters = compile_effects(effects, **settings)
    command = ["ffmpeg", "-v", "error", "-copyts", "-filter_threads", "1",
               "-f", "lavfi", "-i", source]
    if filters:
        command += ["-vf", ",".join(filters)]
    return subprocess.check_output([
        *command, "-pix_fmt", "yuv420p", "-c:v", "rawvideo", "-threads", "1",
        "-fps_mode", "passthrough", "-f", output_format, "-",
    ])


class ValidationTests(unittest.TestCase):
    def test_empty_list_compiles_to_no_filters(self):
        self.assertEqual(compile_effects([]), [])

    def test_rejects_malformed_or_unbounded_operations(self):
        for effects in (
            None, {}, "hflip", ["hflip"], [{}], [{"type": []}],
            [{"type": "drawtext", "text": "raw"}],
            [{"type": "flip", "axis": "horizontal", "extras": 1}],
            [{"type": "blur", "radius": True}],
            [{"type": "blur", "radius": 9}],
            [{"type": "blur", "radius": 1.5}],
            [{"type": "directional_blur", "direction": "diagonal", "radius": 3}],
            [{"type": "grade", "brightness": "0.1,negate"}],
            [{"type": "grade", "brightness": math.nan}],
            [{"type": "grade", "brightness": math.inf}],
            [{"type": "grade", "contrast": 10 ** 400}],
            [{"type": "push_in", "zoom": 1.1, "x": -0.5}],
            [{"type": "look", "preset": "warm;negate"}],
            [{"type": "flip", "axis": "horizontal"}] * 9,
            [{"type": "push_in", "zoom": 1.1}] * 2,
        ):
            with self.subTest(effects=effects):
                with self.assertRaises(ValueError):
                    compile_effects(effects)

    def test_rejects_invalid_stream_metadata(self):
        for settings in ({"width": 127}, {"height": 0}, {"fps": True},
                         {"fps": 0}, {"fps": 12.5}, {"duration": math.inf},
                         {"duration": 0}):
            with self.subTest(settings=settings):
                with self.assertRaises(ValueError):
                    compile_effects([], **settings)


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required")
class RenderTests(unittest.TestCase):
    def test_static_crop_applies_the_same_lens_from_first_to_last_frame(self):
        view = {"zoom": 1.15, "x": 0.25, "y": 0.75}
        cropped = render([{"type": "crop", **view}])
        reference = render([{"type": "push_in", **view}])[-FRAME_SIZE:]
        self.assertNotEqual(reference, render([])[:FRAME_SIZE])
        self.assertEqual(cropped, reference * FPS)

    def test_push_in_preserves_frame_times_and_eases_into_a_closer_frame(self):
        edited = [{"type": "push_in", "zoom": 1.25, "x": 0, "y": 0}]
        source_frames = render([], output_format="framehash").decode().splitlines()
        edited_frames = render(edited, output_format="framehash").decode().splitlines()
        self.assertEqual([line for line in edited_frames if line.startswith("#")],
                         [line for line in source_frames if line.startswith("#")])
        self.assertEqual([line.rsplit(",", 1)[0] for line in edited_frames if not line.startswith("#")],
                         [line.rsplit(",", 1)[0] for line in source_frames if not line.startswith("#")])

        data = render(edited)
        # Integrate the rectangle's darkness to capture subpixel movement.
        darkness = [
            sum(max(0, 125 - pixel) for pixel in data[start:start + PIXELS])
            for start in range(0, len(data), FRAME_SIZE)
        ]
        self.assertEqual(len(darkness), FPS)
        self.assertEqual(data[:FRAME_SIZE], render([])[:FRAME_SIZE])
        self.assertGreater(darkness[-1], darkness[0] * 1.45)
        self.assertLess(darkness[1] - darkness[0], darkness[6] - darkness[5])
        self.assertLess(darkness[-1] - darkness[-2], darkness[6] - darkness[5])

    def test_push_in_preserves_a_delayed_video_start(self):
        source = SOURCE + ",setpts=PTS+3"
        effect = {"type": "push_in", "zoom": 1.15}
        timing = [
            [line.rsplit(",", 1)[0] for line in
             render(effects, source=source, output_format="framehash").decode().splitlines()
             if not line.startswith("#")]
            for effects in ([], [effect])
        ]
        self.assertEqual(timing[1], timing[0])

    def test_grade_lifts_dark_tones_more_than_light_tones(self):
        source = ("color=c=0x202020:s=128x72:r=12:d=1,"
                  "drawbox=x=64:y=0:w=64:h=72:c=0xc0c0c0:t=fill")
        base = render([], source=source)
        lifted = render([{"type": "grade", "lift": 0.1}], source=source)
        self.assertGreater(lifted[0] - base[0], lifted[100] - base[100] + 8)
        contrasted = render([{"type": "grade", "contrast": 1.15}], source=source)
        self.assertGreater(contrasted[100] - contrasted[0], base[100] - base[0])
        brightened = render([{"type": "grade", "brightness": 0.08}], source=source)
        self.assertGreater(brightened[0], base[0] + 10)

    def test_looks_alter_chroma(self):
        monochrome = render([{"type": "look", "preset": "mono"}])
        self.assertEqual(set(monochrome[PIXELS:FRAME_SIZE]), {128})
        desaturated = render([{"type": "grade", "saturation": 0}])
        self.assertEqual(set(desaturated[PIXELS:FRAME_SIZE]), {128})
        warm = render([{"type": "look", "preset": "warm"}])
        self.assertLess(warm[PIXELS], 128)
        self.assertGreater(warm[PIXELS + PIXELS // 4], 128)
        red_sample = PIXELS + PIXELS // 4 + 13 * (WIDTH // 2) + 13
        self.assertGreater(warm[red_sample], 210)

    def test_blur_and_directional_blur_soften_along_expected_axes(self):
        horizontal = render([{"type": "directional_blur", "radius": 5,
                              "direction": "horizontal"}])
        vertical = render([{"type": "directional_blur", "radius": 5,
                            "direction": "vertical"}])
        blur = render([{"type": "blur", "radius": 5}])
        base = render([])
        for x, y, directional, opposite in (
            (20, 33, horizontal, vertical), (30, 19, vertical, horizontal),
        ):
            pixel = y * WIDTH + x
            self.assertGreater(directional[pixel], base[pixel] + 5)
            self.assertEqual(opposite[pixel], base[pixel])
            self.assertGreater(blur[pixel], base[pixel] + 5)

    def test_flip_respects_effect_order(self):
        push = {"type": "push_in", "zoom": 1.25, "x": 0, "y": 0}
        flip = {"type": "flip", "axis": "horizontal"}
        push_then_flip = render([push, flip])
        flip_then_push = render([flip, push])
        self.assertEqual(push_then_flip[:FRAME_SIZE], flip_then_push[:FRAME_SIZE])
        self.assertNotEqual(push_then_flip[-FRAME_SIZE:], flip_then_push[-FRAME_SIZE:])


if __name__ == "__main__":
    unittest.main()
