"""Where a file of an audiobook is in its book: the part of the book's text it reads.

What a file reads is told by a transcription of its beginning and of its end.
A transcription is found in the book's text by the pieces of a few characters they share.
It may differ a little from the book (a word misheard, a narrator's introduction), but most of its pieces are in the
book, all at about the same distance from where they are in the transcription: the distance most of them agree on
tells where it is.
Texts are normalized as sentence_search.normalize does (no spaces nor punctuation)."""

from collections import Counter, defaultdict

from miningcat.domain.languages.tags import is_no_space

# Length of the pieces compared: a few characters of Chinese or Japanese, a word or two of the other languages.
PIECE_NO_SPACE = 4
PIECE_SPACED = 8
# Pieces more frequent than this in the book (a name, a common phrase) don't tell where a transcription is.
MAX_OCCURRENCES = 8
# Pieces whose distance is within this many characters agree (a transcription drifts from the book a little).
BUCKET = 48
# Share of the transcription's pieces that must agree for it to be found in the book.
MIN_SHARE = 0.12
MIN_PIECES = 3


def piece_length(language: str) -> int:
    return PIECE_NO_SPACE if is_no_space(language) else PIECE_SPACED


class BookText:
    """A book's normalized text, with where each of its pieces is."""

    def __init__(self, text: str, language: str):
        self.text = text
        self.n = piece_length(language)
        self._at: dict[str, list[int]] = defaultdict(list)
        for i in range(len(text) - self.n + 1):
            self._at[text[i : i + self.n]].append(i)

    def locate(self, heard: str, after: int = 0) -> tuple[int, int] | None:
        """The part of the book (first, last character + 1) a transcription is, at `after` or later; None when it
        isn't in the book."""
        n = self.n
        pieces = [(j, heard[j : j + n]) for j in range(len(heard) - n + 1)]
        if not pieces:
            return None
        votes: Counter[int] = Counter()
        hits: list[tuple[int, int]] = []  # (distance, position in the book)
        for j, piece in pieces:
            at = self._at.get(piece)
            if not at or len(at) > MAX_OCCURRENCES:
                continue
            for pos in at:
                if pos >= after:
                    distance = pos - j
                    votes[distance // BUCKET] += 1
                    hits.append((distance, pos))
        if not votes:
            return None
        # the best bucket, with its neighbours (a distance near a bucket's edge)
        best = max(votes, key=lambda b: (votes[b - 1] + votes[b] + votes[b + 1], -b))
        agreeing = [pos for distance, pos in hits if best - 1 <= distance // BUCKET <= best + 1]
        if len(agreeing) < max(MIN_PIECES, MIN_SHARE * len(pieces)):
            return None
        return min(agreeing), max(agreeing) + n
