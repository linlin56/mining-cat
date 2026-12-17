from dataclasses import dataclass


@dataclass
class Segment:
    """A subtitle: its number, its start and end in seconds, and its text."""

    index: int
    start: float
    end: float
    text: str

    # SRT writes times as HH:MM:SS,mmm.
    def _fmt(self, time: float) -> str:
        hours, remainder = divmod(time, 3600)
        minutes, seconds = divmod(remainder, 60)
        milliseconds = (seconds % 1) * 1000
        return f"{int(hours):02d}:{int(minutes):02d}:{int(seconds):02d},{int(milliseconds):03d}"

    def to_srt(self) -> str:
        return f"{self.index}\n{self._fmt(self.start)} --> {self._fmt(self.end)}\n{self.text}\n"


def format_srt(segments: list[Segment]) -> str:
    """The SRT file of some segments, numbered from 1."""
    for number, segment in enumerate(segments, 1):
        segment.index = number
    return "\n".join(segment.to_srt() for segment in segments)
