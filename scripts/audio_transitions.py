"""Short audio fades at picture cuts, with sample-exact joined duration."""

import subprocess
import tempfile
import wave
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

if __package__:
    from .audio_finish import (
        CHANNELS, CHUNK_FRAMES, FRAME_WIDTH, MAX_WAV_FRAMES, SAMPLE_RATE, SAMPLE_WIDTH,
    )
else:
    from audio_finish import (
        CHANNELS, CHUNK_FRAMES, FRAME_WIDTH, MAX_WAV_FRAMES, SAMPLE_RATE, SAMPLE_WIDTH,
    )


@dataclass(frozen=True)
class SegmentAudio:
    frames: int
    fade_in: int = 0
    fade_out: int = 0

    def edge_filters(self):
        """Return fades for an already aligned and padded 48 kHz segment."""
        filters = []
        if self.fade_in:
            filters.append(f"afade=t=in:ss=0:ns={self.fade_in - 1}")
        if self.fade_out:
            first = self.frames - self.fade_out
            filters.append(f"afade=t=out:ss={first}:ns={self.fade_out - 1}")
        return filters


def validate_audio_joins(durations, joins):
    """Return one sample-counted audio job per segment in picture order.

    A join specifies a zero-based `after_segment` and the duration in seconds
    of each linear fade around the cut. Unlisted joins retain a hard audio cut.
    """
    if not isinstance(durations, (list, tuple)) or not durations:
        raise ValueError("audio joins require segment durations")
    if not isinstance(joins, list):
        raise ValueError("audio_joins must be a list")
    frame_counts = []
    elapsed = Decimal(0)
    position = 0
    for duration in durations:
        if type(duration) not in (int, float) or not 0 < duration <= MAX_WAV_FRAMES / SAMPLE_RATE:
            raise ValueError("audio segment duration must be positive and fit in a PCM WAV")
        elapsed += Decimal(str(duration))
        end = round(elapsed * SAMPLE_RATE)
        if end > MAX_WAV_FRAMES or end == position:
            raise ValueError("audio output must fit in a PCM WAV with at least one sample per segment")
        frame_counts.append(end - position)
        position = end

    fades = {}
    for join in joins:
        if not isinstance(join, dict) or join.keys() != {"after_segment", "fade"}:
            raise ValueError("audio join requires after_segment and fade")
        index, fade = join["after_segment"], join["fade"]
        if type(index) is not int or not 0 <= index < len(durations) - 1:
            raise ValueError("after_segment must identify a segment followed by another segment")
        if index in fades:
            raise ValueError("audio join after_segment must be unique")
        if type(fade) not in (int, float) or not 0 <= fade <= 0.5:
            raise ValueError("audio join fade must be a number from 0 to 0.5 seconds")
        samples = round(Decimal(str(fade)) * SAMPLE_RATE)
        if fade and samples < 2:
            raise ValueError("positive audio join fades must span at least two samples")
        fades[index] = samples

    segments = []
    for index, frames in enumerate(frame_counts):
        before, after = fades.get(index - 1, 0), fades.get(index, 0)
        if before + after > frames:
            raise ValueError(f"audio join fades exceed segment {index} or overlap within it")
        segments.append(SegmentAudio(frames, before, after))
    return tuple(segments)


def _append_segment(source, segment, track):
    filters = [
        f"aresample={SAMPLE_RATE}:async=1:first_pts=0",
        f"apad=whole_len={segment.frames}",
        f"atrim=end_sample={segment.frames}",
        *segment.edge_filters(),
    ]
    command = [
        "ffmpeg", "-v", "error", "-nostdin", "-xerror",
        "-protocol_whitelist", "file", "-i", str(source),
        "-map", "0:a:0", "-af", ",".join(filters), "-ac", str(CHANNELS),
        "-c:a", "pcm_s16le", "-f", "s16le", "pipe:1",
    ]
    written = 0
    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        while chunk := process.stdout.read(CHUNK_FRAMES * FRAME_WIDTH):
            track.writeframesraw(chunk)
            written += len(chunk)
        status = process.wait()
    if status:
        raise subprocess.CalledProcessError(status, command)
    if written != segment.frames * FRAME_WIDTH:
        raise ValueError(f"could not read the planned audio length from {source}")


def join_audio(sources: list[Path], durations: list[float], joins: list[dict], output: Path, *, storage=None) -> None:
    """Write joined stereo WAV from rendered segments with one audio stream each."""
    segments = validate_audio_joins(durations, joins)
    if len(sources) != len(segments):
        raise ValueError("supply one audio source per segment")
    if any(source.resolve() == output.resolve() for source in sources):
        raise ValueError("joined audio output must be separate from input segments")
    total_frames = sum(segment.frames for segment in segments)
    if storage:
        storage.check(total_frames * FRAME_WIDTH + 44)
    with tempfile.TemporaryDirectory(prefix=".audio-join-", dir=output.parent) as directory:
        temporary = Path(directory) / "joined.wav"
        with wave.open(str(temporary), "wb") as track:
            track.setnchannels(CHANNELS)
            track.setsampwidth(SAMPLE_WIDTH)
            track.setframerate(SAMPLE_RATE)
            track.setnframes(total_frames)
            for source, segment in zip(sources, segments):
                _append_segment(source, segment, track)
        temporary.replace(output)
