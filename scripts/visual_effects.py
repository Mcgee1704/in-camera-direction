"""Compile bounded edit-plan effects for normalized, square-pixel SDR video."""

import math
import sys

if __package__:
    from .visual_masks import MASK_TYPES, compile_visual_mask
else:
    from visual_masks import MASK_TYPES, compile_visual_mask


_MAX_EFFECTS = 8
_GRADE_BOUNDS = {
    "brightness": (-0.15, 0.15),
    "contrast": (0.7, 1.3),
    "saturation": (0, 1.5),
    "lift": (-0.10, 0.10),
}
_FIELDS = {
    "grade": frozenset(_GRADE_BOUNDS),
    "look": frozenset({"preset"}),
    "crop": frozenset({"zoom", "x", "y"}),
    "push_in": frozenset({"zoom", "x", "y"}),
    "blur": frozenset({"radius"}),
    "directional_blur": frozenset({"radius", "direction"}),
    "flip": frozenset({"axis"}),
}


def _number(value: object, field: str, minimum: float, maximum: float) -> float:
    if type(value) not in (int, float) or not minimum <= value <= maximum:
        raise ValueError(f"{field} must be a number from {minimum} to {maximum}")
    return float(value)


def _decimal(value: float) -> str:
    return f"{value:.8f}".rstrip("0").rstrip(".")


def _choice(value: object, field: str, choices: tuple[str, ...]) -> str:
    if not isinstance(value, str) or value not in choices:
        raise ValueError(f"{field} must be one of {', '.join(choices)}")
    return value


def _grade(effect: dict) -> list[str]:
    values = {
        field: _number(effect[field], field, *bounds)
        for field, bounds in _GRADE_BOUNDS.items() if field in effect
    }
    lift = values.pop("lift", 0)
    filters = []
    if lift:
        # Adjust the shadow endpoint of the limited-range 8-bit luma scale.
        strength = _decimal(lift * 219)
        filters += ["format=yuv420p",
                    f"lutyuv=y='val+({strength})*clip((235-val)/219,0,1)'"]
    saturation = values.pop("saturation", 1)
    if values:
        filters.append("eq=" + ":".join(f"{key}={_decimal(value)}"
                                       for key, value in values.items()))
    if saturation != 1:
        filters.append(f"hue=s={_decimal(saturation)}")
    return filters


def _crop_view(effect: dict, fps: int, duration: float) -> str:
    zoom = _number(effect.get("zoom"), "zoom", 1.02, 1.25)
    x = _number(effect.get("x", 0.5), "x", 0, 1)
    y = _number(effect.get("y", 0.5), "y", 0, 1)
    scale = f"1/{_decimal(zoom)}"
    evaluation = "init"
    if effect["type"] == "push_in":
        # perspective counts from one. Ease across the original segment timestamps.
        last_frame = max(1, math.ceil(duration * fps) - 1)
        progress = f"min((on-1)/{last_frame},1)"
        smoothstep = f"{progress}*{progress}*(3-2*{progress})"
        scale = f"1/(1+{_decimal(zoom - 1)}*{smoothstep})"
        evaluation = "frame"
    left = f"W*{_decimal(x)}*(1-({scale}))"
    top = f"H*{_decimal(y)}*(1-({scale}))"
    right = f"{left}+W*({scale})"
    bottom = f"{top}+H*({scale})"
    return (
        f"perspective=x0='{left}':y0='{top}':x1='{right}':y1='{top}':"
        f"x2='{left}':y2='{bottom}':x3='{right}':y3='{bottom}':eval={evaluation}"
    )


def _directional_blur(radius: int, direction: str) -> str:
    mode = "row" if direction == "horizontal" else "column"
    kernel = " ".join(["1"] * (2 * radius + 1))
    # A uniform one-dimensional kernel blurs along one axis on all YUV planes.
    return "convolution=" + ":".join(
        f"{plane}m='{kernel}':{plane}mode={mode}" for plane in range(3)
    )


def compile_effects(
    effects: object, *, width: int, height: int, fps: int, duration: float,
) -> list[str]:
    """Return ordered single-input video filters for an even-size CFR segment.

    A single push-in uses the frame coordinates at its position in the chain.
    Invalid effect descriptions raise ValueError with the failing list index.
    """
    if any(type(axis) is not int or axis < 2 or axis % 2 for axis in (width, height)):
        raise ValueError("Effects require positive even frame dimensions")
    if type(fps) is not int or not 1 <= fps <= 2**31 - 1:
        raise ValueError("Effects require a positive integer frame rate")
    duration = _number(duration, "duration", 0, sys.float_info.max / fps)
    if duration == 0:
        raise ValueError("Effects require a positive segment duration")
    if not isinstance(effects, list) or len(effects) > _MAX_EFFECTS:
        raise ValueError(f"effects must be a list of at most {_MAX_EFFECTS} operations")

    filters = []
    pushed = False
    for index, effect in enumerate(effects):
        try:
            if not isinstance(effect, dict):
                raise ValueError("expected an operation object")
            kind = effect.get("type")
            if isinstance(kind, str) and kind in MASK_TYPES:
                filters.append(compile_visual_mask(effect, width=width, height=height, index=index))
                continue
            if not isinstance(kind, str) or kind not in _FIELDS:
                raise ValueError("unknown or missing operation type")
            if effect.keys() - {"type"} - _FIELDS[kind]:
                raise ValueError(f"unexpected field on {kind} operation")

            if kind == "grade":
                filters.extend(_grade(effect))
            elif kind == "look":
                preset = _choice(effect.get("preset"), "preset", ("warm", "mono"))
                if preset == "warm":
                    filters += [
                        "colorbalance=rm=0.055:bm=-0.055:rh=0.03:bh=-0.035",
                        "format=yuv420p",
                        "eq=saturation=0.91:contrast=1.03",
                    ]
                else:
                    filters += ["eq=contrast=1.06", "hue=s=0"]
            elif kind in ("crop", "push_in"):
                if kind == "push_in" and pushed:
                    raise ValueError("only one push_in is allowed per segment")
                filters.append(_crop_view(effect, fps, duration))
                pushed = pushed or kind == "push_in"
            elif kind in ("blur", "directional_blur"):
                radius = effect.get("radius")
                if type(radius) is not int or not 1 <= radius <= 8:
                    raise ValueError("radius must be an integer from 1 to 8")
                if kind == "blur":
                    filters.append(f"avgblur=sizeX={radius}:sizeY={radius}")
                else:
                    direction = _choice(effect.get("direction"), "direction",
                                        ("horizontal", "vertical"))
                    filters.append(_directional_blur(radius, direction))
            elif kind == "flip":
                axis = _choice(effect.get("axis"), "axis", ("horizontal", "vertical"))
                filters.append("hflip" if axis == "horizontal" else "vflip")
        except ValueError as exc:
            raise ValueError(f"effects[{index}]: {exc}") from exc
    return filters
