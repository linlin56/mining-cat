Chapters = list[tuple[str, str]]


class SelectionError(ValueError):
    pass


def select_chapters(chapters: Chapters, range_str: str | None = None, chapters_str: str | None = None) -> Chapters:
    """The chapters picked with a range ("4-9") or a list ("3,4,5"), numbered from 1. All of them by default."""
    if range_str:
        try:
            first, last = range_str.split("-")
            return chapters[int(first) - 1 : int(last)]
        except ValueError, IndexError:
            raise SelectionError(f"invalid --range: {range_str!r}  (expected format: A-B)")
    if chapters_str:
        try:
            indices = [int(number) - 1 for number in chapters_str.split(",")]
        except ValueError:
            raise SelectionError(f"invalid --chapters: {chapters_str!r}")
        return [chapters[index] for index in indices if 0 <= index < len(chapters)]
    return chapters
