"""Where a file of an audiobook is in its book: the part of the book's text it reads.

What a file reads is told by a transcription of its beginning and of its end.
A transcription is found in the book's text by the pieces of a few characters they share.
It may differ a little from the book (a word misheard, a narrator's introduction), but most of its pieces are in the
book, all at about the same distance from where they are in the transcription: the distance most of them agree on
tells where it is.
Texts are normalized as sentence_search.normalize does (no spaces nor punctuation)."""

from collections import Counter, defaultdict

from miningcat.domain.languages.tags import is_no_space

# A piece compared is a few characters of Chinese or Japanese, or a word or two of the other languages.
PIECE_NO_SPACE = 4
PIECE_SPACED = 8
# Pieces more frequent than this in the book, like a name or a common phrase, do not tell where a transcription is.
MAX_OCCURRENCES = 8
# A transcription drifts a little from the book, so distances within this many characters agree.
BUCKET = 48
# This share of the transcription's pieces must agree for it to be found in the book.
MIN_SHARE = 0.12
MIN_PIECES = 3


def piece_length(language: str) -> int:
    return PIECE_NO_SPACE if is_no_space(language) else PIECE_SPACED


class BookText:
    """A book's normalized text, with where each of its pieces is."""

    def __init__(self, text: str, language: str):
        self.text = text
        self.piece_size = piece_length(language)
        self._at: dict[str, list[int]] = defaultdict(list)
        for position in range(len(text) - self.piece_size + 1):
            self._at[text[position : position + self.piece_size]].append(position)

    def locate(self, heard: str, after: int = 0) -> tuple[int, int] | None:
        """The part of the book (first, last character + 1) a transcription is, at `after` or later; None when it
        isn't in the book."""
        piece_size = self.piece_size
        pieces = [(start, heard[start : start + piece_size]) for start in range(len(heard) - piece_size + 1)]
        if not pieces:
            return None
        votes: Counter[int] = Counter()
        hits: list[tuple[int, int]] = []  # Each hit is a distance and a position in the book.
        for start, piece in pieces:
            at = self._at.get(piece)
            if not at or len(at) > MAX_OCCURRENCES:
                continue
            for pos in at:
                if pos >= after:
                    distance = pos - start
                    votes[distance // BUCKET] += 1
                    hits.append((distance, pos))
        if not votes:
            return None
        # A distance near the edge of a bucket counts for its neighbours too.
        best = max(votes, key=lambda bucket: (votes[bucket - 1] + votes[bucket] + votes[bucket + 1], -bucket))
        agreeing = [pos for distance, pos in hits if best - 1 <= distance // BUCKET <= best + 1]
        if len(agreeing) < max(MIN_PIECES, MIN_SHARE * len(pieces)):
            return None
        return min(agreeing), max(agreeing) + piece_size
