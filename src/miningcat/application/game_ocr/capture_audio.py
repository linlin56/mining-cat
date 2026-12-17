"""The sound of each capture's line, for the card creator: the recording around the capture (seconds before and after
it), cut out of the ring once the line is over, with where its voice probably is."""

import io
import wave
from dataclasses import dataclass

import numpy as np

from miningcat.domain.audio.voice import line_span, voiced_spans
from miningcat.infrastructure.capture.audio import AudioRing

# The recording kept around a capture: the line is in there, said before the key was pressed, or after its text appeared.
BEFORE_S = 15.0
AFTER_S = 15.0
# The page replays the last 20 captures: older ones lose their sound.
KEEP = 20
# A clip never louder than this (-80 dBFS) has no sound at all: a muted input sends zeros, a quiet microphone more.
SILENT_PEAK = 1e-4


@dataclass
class _Clip:
    at: float
    appeared: bool
    end: float  # The clip ends at this clock time, AFTER_S after `at` or earlier (see add()).
    start: float = 0.0  # This is the clock time of its first sample, once cut.
    samples: np.ndarray | None = None  # This is what was cut out of the ring, up to `read_to`.
    read_to: float | None = None  # The samples go up to this clock time, which is `end` once the line is over.
    span: tuple[float, float] = (0.0, 0.0)  # This is where the line is in the clip, in seconds.

    @property
    def over(self) -> bool:
        return self.read_to is not None and self.read_to >= self.end


class CaptureAudio:
    """The clips of the last KEEP captures, by capture id. Only used from the capture server's event loop."""

    def __init__(self, ring: AudioRing):
        self._ring = ring
        self._clips: dict[str, _Clip] = {}

    def add(self, capture_id: str, at: float, appeared: bool) -> list[dict]:
        """A new capture, whose line was said at `at` (see CaptureResult). The previous lines are over: their clips end
        when this one started, and are cut. Returns their info()."""
        cut = []
        for previous_id, clip in self._clips.items():
            if not clip.over:
                clip.end = min(clip.end, max(at, clip.at))
                cut.append(previous_id)
        self._clips[capture_id] = _Clip(at=at, appeared=appeared, end=at + AFTER_S)
        while len(self._clips) > KEEP:
            del self._clips[next(iter(self._clips))]
        return [self.cut(previous_id) for previous_id in cut]

    def add_line(self, line_id: str, at: float, end: float | None) -> None:
        """A line whose text appeared at `at`, gone at `end` (None: still there). Other lines go on: unlike captures, they
        are added when a word of them is looked up, in any order."""
        if line_id not in self._clips:
            self._clips[line_id] = _Clip(at=at, appeared=True, end=at + AFTER_S)
            while len(self._clips) > KEEP:
                del self._clips[next(iter(self._clips))]
        self.end_line(line_id, end)

    def end_line(self, line_id: str, end: float | None) -> None:
        clip = self._clips.get(line_id)
        if clip is not None and end is not None and not clip.over:
            clip.end = min(clip.end, max(end, clip.at))

    def due(self) -> list[str]:
        """Captures whose line is over, but whose clip isn't cut up to its end yet."""
        now = self._ring.now()
        return [capture_id for capture_id, clip in self._clips.items() if not clip.over and clip.end <= now]

    def cut(self, capture_id: str) -> dict | None:
        """Cuts the capture's clip out of the ring, and tells it: {id, duration, start, end}, the line's span in the clip
        (s). A clip whose line isn't over yet (a card is being made while it's said) ends now, and is cut again, longer,
        on the next calls. None for a capture too old, unknown, or without any sound.
        "silent": true too, once, when the line is over and its whole clip is silent (a muted input...)."""
        clip = self._clips.get(capture_id)
        if clip is None:
            return None
        silent = False
        if not clip.over:
            clip.read_to = min(clip.end, self._ring.now())
            clip.start, clip.samples = self._ring.read(clip.at - BEFORE_S, clip.read_to)
            duration = len(clip.samples) / self._ring.rate
            clip.span = line_span(
                voiced_spans(clip.samples, self._ring.rate), clip.at - clip.start, clip.appeared, duration
            )
            silent = clip.over and not np.any(np.abs(clip.samples) > SILENT_PEAK)
        if not len(clip.samples):
            return None
        info = {
            "id": capture_id,
            "duration": round(len(clip.samples) / self._ring.rate, 3),
            "start": round(clip.span[0], 3),
            "end": round(clip.span[1], 3),
        }
        return {**info, "silent": True} if silent else info

    def wav(self, capture_id: str, start: float, end: float) -> bytes | None:
        """A span of the capture's clip (s, from its start) as 16-bit WAV. None for a capture too old, or unknown."""
        if self.cut(capture_id) is None:
            return None
        clip = self._clips[capture_id]
        rate = self._ring.rate
        first = max(0, round(start * rate))
        last = min(len(clip.samples), max(first, round(end * rate)))
        pcm = (np.clip(clip.samples[first:last], -1.0, 1.0) * 32767).astype("<i2")
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(rate)
            out.writeframes(pcm.tobytes())
        return buffer.getvalue()
