"""How close two OCR readings are: the same subtitle line read with a mistake or two is the same line."""

import difflib

TEXT_SIMILARITY_THRESHOLD = 0.85


def text_similarity(first: str, second: str) -> float:
    return difflib.SequenceMatcher(None, first, second).ratio()


# Near duplicates use an edit distance rather than a ratio, because one wrong character should count the same in a short line and a long one.
def levenshtein_distance(first: str, second: str) -> int:
    if first == second:
        return 0
    if not first:
        return len(second)
    if not second:
        return len(first)
    previous_row = list(range(len(second) + 1))
    for row_index, first_character in enumerate(first, 1):
        current_row = [row_index] + [0] * len(second)
        for column_index, second_character in enumerate(second, 1):
            cost = 0 if first_character == second_character else 1
            current_row[column_index] = min(
                previous_row[column_index] + 1,
                current_row[column_index - 1] + 1,
                previous_row[column_index - 1] + cost,
            )
        previous_row = current_row
    return previous_row[-1]


def is_near_duplicate(first: str, second: str, max_edits: int = 1) -> bool:
    return levenshtein_distance(first, second) <= max_edits
