"""Frame-counted picture joins with matching sample-counted audio crossfades."""

import os
import subprocess
import tempfile
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

if __package__:
    from .audio_transitions import SegmentAudio, validate_audio_joins
    from .audio_finish import SAMPLE_RATE
else:
    from audio_transitions import SegmentAudio, validate_audio_joins
    from audio_finish import SAMPLE_RATE


_TRANSITIONS = {
    "dissolve": "fade",
    "wipe_left": "wipeleft",
    "wipe_right": "wiperight",
    "wipe_up": "wipeup",
    "wipe_down": "wipedown",
}
_MAX_DURATION = 2


@dataclass(frozen=True)
class PictureJoin:
    after_segment: int
    type: str
    frames: int


def _nearest_frame(seconds: float, fps: int) -> int:
    return int((Decimal(str(seconds)) * fps).to_integral_value(rounding=ROUND_HALF_UP))


def _frame_counts(durations: list[float] | tuple[float, ...], fps: int) -> tuple[int, ...]:
    if type(fps) is not int or not 1 <= fps <= 240:
        raise ValueError("picture joins require an integer output rate from 1 to 240 fps")
    if not isinstance(durations, (list, tuple)) or not durations:
        raise ValueError("picture joins require segment durations")
    counts = []
    for seconds in durations:
        if type(seconds) not in (int, float) or not 0 < seconds <= 2**31 / fps:
            raise ValueError("picture segment durations must be positive finite numbers")
        count = _nearest_frame(seconds, fps)
        if count < 1:
            raise ValueError("a picture segment must span at least one output frame")
        counts.append(count)
    return tuple(counts)


def validate_picture_joins(
    durations: list[float] | tuple[float, ...], fps: int, joins: object,
) -> tuple[PictureJoin, ...]:
    """Return requested joins in sequence order, with duration rounded to frames."""
    counts = _frame_counts(durations, fps)
    if not isinstance(joins, list):
        raise ValueError("picture_joins must be a list")
    result = {}
    for entry in joins:
        if not isinstance(entry, dict) or entry.keys() != {"after_segment", "type", "duration"}:
            raise ValueError("picture join requires after_segment, type, and duration")
        index = entry["after_segment"]
        if type(index) is not int or not 0 <= index < len(counts) - 1:
            raise ValueError("picture join must identify a segment followed by another segment")
        if index in result:
            raise ValueError("picture join after_segment must be unique")
        kind = entry["type"]
        if not isinstance(kind, str) or kind not in _TRANSITIONS:
            raise ValueError(f"picture join type must be one of {', '.join(_TRANSITIONS)}")
        seconds = entry["duration"]
        if type(seconds) not in (int, float) or not 0 < seconds <= _MAX_DURATION:
            raise ValueError(f"picture join duration must be positive and at most {_MAX_DURATION} seconds")
        frames = _nearest_frame(seconds, fps)
        if frames < 2:
            raise ValueError("picture join duration must span at least two output frames")
        if frames >= min(counts[index], counts[index + 1]):
            raise ValueError("picture join must be shorter than each of its adjacent segments")
        result[index] = PictureJoin(index, kind, frames)

    for index in range(1, len(counts) - 1):
        previous, following = result.get(index - 1), result.get(index)
        if previous and following and previous.frames + following.frames > counts[index]:
            raise ValueError(f"picture joins overlap inside segment {index}")
    return tuple(result[index] for index in sorted(result))


def _sample_position(frames: int, fps: int) -> int:
    # Round once per absolute timeline boundary, including overlaps.
    return (2 * frames * SAMPLE_RATE + fps) // (2 * fps)


def mixed_audio_segments(counts, fps, transitions, audio_joins):
    """Place hard-cut fades on the same absolute sample clock as the overlaps."""
    fades = validate_audio_joins([count / fps for count in counts], audio_joins)
    overlaps = {join.after_segment: join.frames for join in transitions}
    if any(entry["after_segment"] in overlaps for entry in audio_joins):
        raise ValueError("A picture overlap already crossfades audio at that boundary.")
    result = []
    end = 0
    for index, (count, fade) in enumerate(zip(counts, fades, strict=True)):
        start = end - overlaps.get(index - 1, 0)
        end = start + count
        first = _sample_position(start, fps)
        last = _sample_position(end, fps)
        clear_start = _sample_position(start + overlaps.get(index - 1, 0), fps)
        clear_end = _sample_position(end - overlaps.get(index, 0), fps)
        if fade.fade_in + fade.fade_out > clear_end - clear_start:
            raise ValueError(f"Audio fades overlap a transition inside segment {index}.")
        result.append(SegmentAudio(last - first, fade.fade_in, fade.fade_out))
    return tuple(result)


def _filtergraph(counts: tuple[int, ...], fps: int, joins: tuple[PictureJoin, ...], fades=()) -> str:
    by_index = {join.after_segment: join for join in joins}
    video_clock = f"settb=expr=1/{fps},setpts=N"
    audio_clock = f"asettb=expr=1/{SAMPLE_RATE},asetpts=N"
    filters = []
    video, audio = "v0", "a0"
    end = 0

    for index, count in enumerate(counts):
        join = by_index.get(index - 1)
        start = end - (join.frames if join else 0)
        new_end = start + count
        samples = _sample_position(new_end, fps) - _sample_position(start, fps)
        edge = "".join(f",{item}" for item in fades[index].edge_filters()) if fades else ""
        filters += [
            f"[{index}:v:0]trim=end_frame={count},format=yuv444p,{video_clock}[v{index}]",
            f"[{index}:a:0]aresample={SAMPLE_RATE}:async=1:first_pts=0,"
            f"aformat=sample_fmts=s16:channel_layouts=stereo,apad=whole_len={samples},"
            f"atrim=end_sample={samples}{edge},{audio_clock}[a{index}]",
        ]
        if index:
            if join:
                transition = _TRANSITIONS[join.type]
                overlap_samples = _sample_position(end, fps) - _sample_position(start, fps)
                picture_join = (f"xfade=transition={transition}:duration={join.frames / fps:.6f}:"
                                f"offset={start / fps:.6f}")
                audio_join = f"acrossfade=ns={overlap_samples}:o=1:c1=tri:c2=tri"
            else:
                picture_join = "concat=n=2:v=1:a=0"
                audio_join = "concat=n=2:v=0:a=1"
            filters += [
                f"[{video}][v{index}]{picture_join},{video_clock}[joinedv{index}]",
                f"[{audio}][a{index}]{audio_join},{audio_clock}[joineda{index}]",
            ]
            video, audio = f"joinedv{index}", f"joineda{index}"
        end = new_end
    filters += [f"[{video}]null[vout]", f"[{audio}]anull[aout]"]
    return ";".join(filters)


def render_picture_joins(
    pieces: list[Path], durations: list[float], fps: int, joins: object, output: Path, *, storage=None, audio_joins=None,
) -> None:
    """Render a sequence of normalized H.264/CFR and 48 kHz stereo PCM pieces.

    Supply measured rendered frame counts divided by fps as durations. The
    pieces are square-pixel, same-size, and begin on their segment clocks.
    Matroska retains PCM; MP4 encodes the joined audio to AAC.
    """
    transitions = validate_picture_joins(durations, fps, joins)
    counts = _frame_counts(durations, fps)
    if len(pieces) != len(counts):
        raise ValueError("supply one rendered piece per picture segment")
    if output.suffix.lower() not in (".mkv", ".mp4"):
        raise ValueError("picture join output must be MKV or MP4")
    if output.exists():
        raise ValueError(f"picture join output already exists: {output}")

    fades = mixed_audio_segments(counts, fps, transitions, audio_joins) if audio_joins else ()
    command = ["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-filter_complex_threads", "4"]
    for path in pieces:
        command += ["-protocol_whitelist", "file", "-i", str(path)]
    command += [
        "-filter_complex", _filtergraph(counts, fps, transitions, fades),
        "-map", "[vout]", "-map", "[aout]",
        "-map_metadata", "-1", "-map_metadata:s", "-1", "-map_chapters", "-1",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-preset", "fast", "-fps_mode", "passthrough",
    ]
    if output.suffix.lower() == ".mp4":
        command += ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]
    else:
        command += ["-c:a", "pcm_s16le"]
    with tempfile.TemporaryDirectory(prefix=".picture-join-", dir=output.parent) as directory:
        temporary = Path(directory) / output.name
        if storage:
            storage.run([*command, temporary])
        else:
            subprocess.run([*command, str(temporary)], check=True)
        os.link(temporary, output)
