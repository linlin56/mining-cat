from dataclasses import dataclass
from pathlib import Path

from miningcat.application import study_language
from miningcat.config.paths import paths
from miningcat.domain.text.decoding import decode_text
from miningcat.infrastructure.ebooks.epub_book import EpubBook


def read_text_file(path: Path) -> str:
    """The text of a text file, whatever its encoding, with the same line ends whatever the system it comes from."""
    text = decode_text(path.read_bytes(), study_language.current())
    return text.replace("\r\n", "\n").replace("\r", "\n")


def read_chapters(files: list[Path]) -> list[tuple[str, str]]:
    """(title, text) of the chapters of an EPUB, or of text files: one chapter each, named after the file."""
    if files[0].suffix.lower() != ".txt":
        return EpubBook.open(files[0]).chapters()
    texts = [(path.stem, read_text_file(path).strip()) for path in files]
    return [(title, text) for title, text in texts if text]


@dataclass
class EbookSource:
    """The book of sources/ebook: an EPUB, a text file, or several text files (one chapter each)."""

    kind: str  # The kind is epub, txt or multi_txt.
    files: list[Path]

    def chapters(self) -> list[tuple[str, str]]:
        return read_chapters(self.files)


def find_ebook(folder: Path | None = None) -> EbookSource:
    """The book of a folder (sources/ebook by default). Raises FileNotFoundError without any."""
    folder = folder or paths.ebook
    epubs = sorted(folder.glob("*.epub"))
    if epubs:
        if len(epubs) > 1:
            print(f"Warning: multiple .epub files found, using: {epubs[0].name}")
        return EbookSource("epub", epubs[:1])
    txts = sorted(folder.glob("*.txt"))
    if not txts:
        raise FileNotFoundError(f"No .epub or .txt found in {folder}")
    return EbookSource("txt" if len(txts) == 1 else "multi_txt", txts)


def _epub(folder: Path | None) -> EpubBook | None:
    try:
        source = find_ebook(folder)
    except FileNotFoundError:
        return None
    return EpubBook.open(source.files[0]) if source.kind == "epub" else None


def epub_title(folder: Path | None = None) -> str | None:
    """The title of the EPUB of a folder (sources/ebook by default), if any."""
    try:
        book = _epub(folder)
        return book.title if book else None
    except Exception:
        return None


def epub_cover(folder: Path | None = None) -> Path | None:
    """The cover of the EPUB of a folder (sources/ebook by default), saved in output/temp (for the videos' background)."""
    book = _epub(folder)
    content = book.cover() if book else None
    if not content:
        return None
    paths.temp.mkdir(parents=True, exist_ok=True)
    cover_path = paths.temp / "cover.jpg"
    cover_path.write_bytes(content)
    return cover_path
