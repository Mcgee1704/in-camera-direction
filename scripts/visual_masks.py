"""Compile a local feathered blur and an attention-guiding vignette."""

import math


MASK_TYPES = frozenset({"region_blur", "vignette"})


def _number(value: object, field: str, minimum: float, maximum: float) -> float:
    if type(value) not in (int, float) or not minimum <= value <= maximum:
        raise ValueError(f"{field} must be a number from {minimum} to {maximum}")
    return float(value)


def _region(effect: dict[str, object], width: int, height: int) -> tuple[int, int, int, int]:
    rect = effect.get("rect")
    if not isinstance(rect, list) or len(rect) != 4:
        raise ValueError("rect must be a list of x, y, width, and height")
    x, y, w, h = (_number(value, "rect coordinate", 0, 1) for value in rect)
    if x + w > 1 + 1e-9 or y + h > 1 + 1e-9:
        raise ValueError("rect must fit entirely inside the output")
    if w * width < 2 - 1e-9 or h * height < 2 - 1e-9:
        raise ValueError("rect must cover at least two output pixels per side")
    # Expand to the nearest even boundaries for unshifted 4:2:0 chroma.
    left = 2 * math.floor(x * width / 2 + 1e-9)
    top = 2 * math.floor(y * height / 2 + 1e-9)
    right = min(width, 2 * math.ceil((x + w) * width / 2 - 1e-9))
    bottom = min(height, 2 * math.ceil((y + h) * height / 2 - 1e-9))
    return left, top, right - left, bottom - top


def _region_blur(effect: dict[str, object], width: int, height: int, index: int) -> str:
    if effect.keys() - {"type", "rect", "radius", "feather"}:
        raise ValueError("unexpected field on region_blur")
    radius = effect.get("radius")
    if type(radius) is not int or not 1 <= radius <= 32:
        raise ValueError("radius must be an integer from 1 to 32")
    feather = _number(effect.get("feather", 0.12), "feather", 0, 0.45)
    x, y, w, h = _region(effect, width, height)
    base, crop, blur = (f"vsi_mask_{index}_{suffix}" for suffix in ("base", "crop", "blur"))
    patch = f"crop=w={w}:h={h}:x={x}:y={y},avgblur=sizeX={radius}:sizeY={radius}"
    if feather:
        shorter_side = min(w, h)
        if shorter_side < 4:
            raise ValueError("feathered rect must rasterize to at least four pixels per side")
        distance = "min(min(X,W-1-X),min(Y,H-1-Y))"
        feather_width = min(shorter_side / 2 - 1, max(1.0, feather * shorter_side))
        ramp = f"st(0,clip({distance}/{feather_width:.6f},0,1))"
        # Feather from transparent to opaque using smoothstep and keep the
        # blurred pixel values intact in the color planes.
        alpha = f"{ramp};255*ld(0)*ld(0)*(3-2*ld(0))"
        patch += (",format=yuva420p,geq=i=nearest:lum='lum(X,Y)':"
                  f"cb='cb(X,Y)':cr='cr(X,Y)':a='{alpha}'")

    return (
        f"format=yuv420p,split=2[{base}][{crop}];"
        f"[{crop}]{patch}[{blur}];"
        f"[{base}][{blur}]overlay=x={x}:y={y}:eval=init:shortest=1"
    )


def compile_visual_mask(
    effect: object, *, width: int, height: int, index: int,
) -> str:
    """Return one FFmpeg graph fragment for an even-size, square-pixel SDR stream.

    Use the effect's position as the index. Comma-join this fragment with
    surrounding filters in the segment's existing single-input video graph.
    """
    if any(type(axis) is not int or not 2 <= axis <= 32766 or axis % 2
           for axis in (width, height)):
        raise ValueError("visual masks require even dimensions from 2 to 32766")
    if type(index) is not int or not 0 <= index <= 2**31 - 1:
        raise ValueError("visual masks require a nonnegative effect index")
    if not isinstance(effect, dict):
        raise ValueError("expected a visual mask object")
    kind = effect.get("type")
    if not isinstance(kind, str) or kind not in MASK_TYPES:
        raise ValueError("unknown or missing visual mask type")
    if kind == "region_blur":
        return _region_blur(effect, width, height, index)

    if effect.keys() - {"type", "strength", "x", "y"}:
        raise ValueError("unexpected field on vignette")
    strength = _number(effect.get("strength", 0.4), "strength", 0, 1)
    x = _number(effect.get("x", 0.5), "x", 0, 1)
    y = _number(effect.get("y", 0.5), "y", 0, 1)
    if strength == 0:
        return "null"
    vignette = f"vignette=angle={0.85 * strength:.8f}:dither=0"
    if x == y == 0.5:
        return vignette
    # FFmpeg blacks out points beyond its centered radius. Extend the canvas
    # so the requested focus is centered and the whole source is inside that radius.
    extra_width = 2 * math.ceil(abs(0.5 - x) * width)
    extra_height = 2 * math.ceil(abs(0.5 - y) * height)
    left = extra_width if x < 0.5 else 0
    top = extra_height if y < 0.5 else 0
    return (f"pad={width + extra_width}:{height + extra_height}:{left}:{top},"
            f"{vignette},crop={width}:{height}:{left}:{top}")
