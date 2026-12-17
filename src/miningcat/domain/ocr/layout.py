from dataclasses import dataclass, field

# A line taller than this ratio of its width is a vertical column, and a single character is about square.
VERTICAL_RATIO = 1.3
# Two lines of a block are at most this gap apart, relative to their thickness (column width or line height).
MAX_GAP_RATIO = 0.9
# The thickness (font size) of two lines of a block may differ by this factor at most, as for a bold or ruby line.
MAX_SIZE_RATIO = 1.7
# Two lines of a block overlap along the writing direction by at least this share of the shorter one.
MIN_OVERLAP_RATIO = 0.2


@dataclass
class Line:
    text: str
    left: float  # Coordinates are in pixels from the top-left corner.
    top: float
    width: float
    height: float

    @property
    def orientation(self) -> str:
        if self.height > self.width * VERTICAL_RATIO:
            return "vertical"
        if self.width > self.height * VERTICAL_RATIO:
            return "horizontal"
        return "square"

    @property
    def thickness(self) -> float:
        return (
            self.width
            if self.orientation == "vertical"
            else self.height
            if self.orientation == "horizontal"
            else min(self.width, self.height)
        )


@dataclass
class Block:
    lines: list[Line] = field(default_factory=list)
    vertical: bool = False

    @property
    def box(self) -> tuple[float, float, float, float]:
        left = min(line.left for line in self.lines)
        top = min(line.top for line in self.lines)
        right = max(line.left + line.width for line in self.lines)
        bottom = max(line.top + line.height for line in self.lines)
        return left, top, right - left, bottom - top


def _overlap(first_start: float, first_end: float, second_start: float, second_end: float) -> float:
    return min(first_end, second_end) - max(first_start, second_start)


def _direction(first: Line, second: Line) -> str | None:
    """The direction two lines are written in when they can be in the same block, else None."""
    kinds = {first.orientation, second.orientation} - {"square"}
    if len(kinds) > 1:
        return None
    return kinds.pop() if kinds else "either"


def _same_block(first: Line, second: Line) -> bool:
    direction = _direction(first, second)
    if direction is None:
        return False
    first_thickness, second_thickness = first.thickness, second.thickness
    if max(first_thickness, second_thickness) > MAX_SIZE_RATIO * min(first_thickness, second_thickness):
        return False
    thick = max(first_thickness, second_thickness)
    checks = ("vertical", "horizontal") if direction == "either" else (direction,)
    for checked_direction in checks:
        if checked_direction == "vertical":
            # Columns of a block stand side by side and share part of their height.
            gap = -_overlap(first.left, first.left + first.width, second.left, second.left + second.width)
            along = _overlap(first.top, first.top + first.height, second.top, second.top + second.height)
            shorter = min(first.height, second.height)
        else:
            gap = -_overlap(first.top, first.top + first.height, second.top, second.top + second.height)
            along = _overlap(first.left, first.left + first.width, second.left, second.left + second.width)
            shorter = min(first.width, second.width)
        if gap <= MAX_GAP_RATIO * thick and along >= MIN_OVERLAP_RATIO * shorter:
            return True
    return False


def group_lines(lines: list[Line], right_to_left: bool = True) -> list[Block]:
    """Blocks of the page in reading order. `right_to_left`: manga order (columns and blocks read from the right)."""
    lines = [line for line in lines if line.text.strip() and line.width > 0 and line.height > 0]
    parent = list(range(len(lines)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for first_index in range(len(lines)):
        for second_index in range(first_index + 1, len(lines)):
            if _same_block(lines[first_index], lines[second_index]):
                parent[find(first_index)] = find(second_index)

    groups: dict[int, list[Line]] = {}
    for index, line in enumerate(lines):
        groups.setdefault(find(index), []).append(line)

    blocks = []
    for members in groups.values():
        vertical = any(line.orientation == "vertical" for line in members) or (
            len(members) > 1 and all(line.orientation == "square" for line in members) and _columns(members)
        )
        if vertical:
            members.sort(
                key=lambda line: -(line.left + line.width / 2) if right_to_left else line.left + line.width / 2
            )
        else:
            members.sort(key=lambda line: (line.top + line.height / 2, line.left))
        blocks.append(Block(lines=members, vertical=vertical))
    return sort_blocks(blocks, right_to_left)


def _columns(lines: list[Line]) -> bool:
    """Square lines (one character each) stacked side by side rather than one under the other."""
    centres_x = [line.left + line.width / 2 for line in lines]
    centres_y = [line.top + line.height / 2 for line in lines]
    return max(centres_x) - min(centres_x) > max(centres_y) - min(centres_y)


def sort_blocks(blocks: list[Block], right_to_left: bool) -> list[Block]:
    """Reading order: rows of blocks from the top (blocks whose tops are close share a row), each row from the
    right in manga, from the left otherwise."""
    if not blocks:
        return []
    heights = sorted(block.box[3] for block in blocks)
    row_height = heights[len(heights) // 2] / 2  # Blocks share a row within half the median block height.
    ordered = sorted(blocks, key=lambda block: block.box[1])
    rows: list[list[Block]] = []
    for block in ordered:
        if rows and block.box[1] - rows[-1][0].box[1] <= row_height:
            rows[-1].append(block)
        else:
            rows.append([block])
    result = []
    for row in rows:
        row.sort(key=lambda block: -(block.box[0] + block.box[2]) if right_to_left else block.box[0])
        result.extend(row)
    return result


def block_text(block: Block, no_space: bool) -> str:
    separator = "" if no_space else " "
    return separator.join(line.text.strip() for line in block.lines)


def to_json(blocks: list[Block], width: int, height: int, no_space: bool) -> list[dict]:
    """Blocks with their boxes as fractions of the page (the viewer scales them to the page as shown)."""

    def frac(left, top, box_width, box_height):
        return [
            round(left / width, 5),
            round(top / height, 5),
            round(box_width / width, 5),
            round(box_height / height, 5),
        ]

    return [
        {
            "box": frac(*block.box),
            "vertical": block.vertical,
            "text": block_text(block, no_space),
            "lines": [
                {"text": line.text.strip(), "box": frac(line.left, line.top, line.width, line.height)}
                for line in block.lines
            ],
        }
        for block in blocks
    ]
