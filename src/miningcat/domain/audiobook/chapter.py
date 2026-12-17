from dataclasses import dataclass


@dataclass
class Chapter:
    """A chapter of an audiobook file (from its chapter markers)."""

    index: int
    title: str
    start_time: float
    end_time: float

    @property
    def duration(self) -> float:
        return self.end_time - self.start_time

    @property
    def start_str(self) -> str:
        return format_timestamp(self.start_time)

    @property
    def end_str(self) -> str:
        return format_timestamp(self.end_time)

    # The index keeps the file names of the chapters in their order.
    @property
    def slug(self) -> str:
        safe = "".join(character if character.isalnum() or character in " -_" else "_" for character in self.title)
        safe = safe.strip().replace(" ", "_")
        return f"{self.index:03d}_{safe}"


def format_timestamp(seconds: float) -> str:
    """3661.5 -> "01:01:01.500"."""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    remaining_seconds = seconds % 60
    return f"{hours:02d}:{minutes:02d}:{remaining_seconds:06.3f}"
