import os
from dataclasses import dataclass
from pathlib import Path

# config/ -> miningcat/ -> src/ -> project root
PROJECT_ROOT = Path(__file__).resolve().parents[3]
# The user's data, the only folder to take along when moving MiningCat (see ProjectPaths).
DATA_FOLDER = "my-data"
# The folders the versions before my-data/ kept at the project's root.
LEGACY_FOLDERS = ("sources", "output", "library", "user")
# Set by the tests (conftest.py), and so their subprocesses: the developer's own data stays where it is.
KEEP_LEGACY_DATA_ENV = "MININGCAT_KEEP_LEGACY_DATA"


@dataclass
class ProjectPaths:
    """Every folder and file MiningCat reads or writes, all under one root: the project's my-data/.

    `sources/` holds the user's inputs, `output/` what the converter makes (safe to clear), `library/` what the
    reader, the player and the dictionaries keep, `user/` the user's own settings. Tests point `root` to a temporary
    folder.
    """

    root: Path

    # Sources: the user's inputs

    @property
    def sources(self) -> Path:
        return self.root / "sources"

    @property
    def audiobook(self) -> Path:
        return self.sources / "audiobook"

    @property
    def ebook(self) -> Path:
        return self.sources / "ebook"

    @property
    def staging(self) -> Path:
        """Files uploaded from the browser, before a pipeline copies them where it needs them."""
        return self.sources / ".staging"

    @property
    def game_ocr_settings(self) -> Path:
        """The window and areas of the video game capture. Kept in sources/, so that "Clear output" keeps them."""
        return self.sources / "game_ocr.json"

    @property
    def game_profiles(self) -> Path:
        """The profiles of the video game capture, one per game (application/game_ocr/profiles.py)."""
        return self.sources / "game_profiles.json"

    # Output: what the converter makes

    @property
    def output(self) -> Path:
        return self.root / "output"

    @property
    def chapters_audio(self) -> Path:
        return self.output / "chapters_audio"

    @property
    def chapters_text(self) -> Path:
        return self.output / "chapters_text"

    @property
    def srt(self) -> Path:
        return self.output / "srt"

    @property
    def final(self) -> Path:
        return self.output / "final"

    @property
    def temp(self) -> Path:
        return self.output / "temp"

    @property
    def videos(self) -> Path:
        """Downloaded online videos."""
        return self.output / "videos"

    @property
    def ocr_frames(self) -> Path:
        """Scratch space for the frames of a video read by OCR."""
        return self.temp / "ocr_frames"

    @property
    def frequency(self) -> Path:
        """Word frequency and character lists."""
        return self.output / "frequency"

    # Library: what the reader, the player and the dictionaries keep

    @property
    def library(self) -> Path:
        return self.root / "library"

    @property
    def database(self) -> Path:
        return self.library / "miningcat.db"

    @property
    def books(self) -> Path:
        return self.library / "books"

    @property
    def comics(self) -> Path:
        return self.library / "comics"

    @property
    def library_videos(self) -> Path:
        return self.library / "videos"

    @property
    def card_media(self) -> Path:
        return self.library / "card_media"

    @property
    def card_exports(self) -> Path:
        return self.library / "exports"

    @property
    def translation_models(self) -> Path:
        """The translation models (NLLB-200), one folder each."""
        return self.library / "translation_models"

    def dictionary_media(self, dict_id: int) -> Path:
        return self.library / "dictionaries" / str(dict_id)

    @property
    def reader_settings(self) -> Path:
        return self.library / "reader_settings.json"

    @property
    def reader_folders(self) -> Path:
        return self.library / "reader_folders.json"

    @property
    def comic_settings(self) -> Path:
        return self.library / "comic_settings.json"

    @property
    def player_settings(self) -> Path:
        return self.library / "player_settings.json"

    # User: the user's own settings

    @property
    def user(self) -> Path:
        return self.root / "user"

    @property
    def user_config(self) -> Path:
        """The preferences of every page (Settings › User preferences): theme, highlight colours."""
        return self.user / "user-config.json"

    @property
    def secret_key(self) -> Path:
        """The key encrypting the secrets kept in the database (API keys), away from it: library/ alone doesn't give
        them."""
        return self.user / "secret.key"

    @property
    def airplay_identity(self) -> Path:
        """The AirPlay receiver's identity (its device id and pairing key): a phone that mirrored to MiningCat finds it
        back under the same name."""
        return self.user / "airplay.json"

    # References to files under the root

    def to_ref(self, path: Path) -> str:
        """A path relative to the root (my-data/), as the web GUI shows it."""
        return path.resolve().relative_to(self.root.resolve()).as_posix()


def move_legacy_data(root: Path = PROJECT_ROOT) -> list[str]:
    """Moves each of LEGACY_FOLDERS of `root` into root/my-data/, unless my-data/ already has one of that name (then both stay, and the user is told).
    A rename: instant, nothing copied.
    Returns the folders moved."""
    data = root / DATA_FOLDER
    moved = []
    for name in LEGACY_FOLDERS:
        old, new = root / name, data / name
        if not old.is_dir():
            continue
        if new.exists():
            print(f"{old} wasn't moved into {data}: it already has a {name} folder. Merge them by hand.")
            continue
        try:
            data.mkdir(exist_ok=True)
            old.rename(new)
        except OSError as exc:  # Windows: a file of it open in another program
            print(f"{old} couldn't be moved into {data} ({exc}): MiningCat will try again at the next launch.")
            continue
        moved.append(name)
    if moved:
        print(f"Your data ({', '.join(f'{name}/' for name in moved)}) is now in {data}.")
    return moved


# Here, and not in a launcher: every process of MiningCat reads this module before it touches a file of my-data/.
# A process that started elsewhere would otherwise make an empty my-data/library/, and the user's library would stay behind it.
if not os.environ.get(KEEP_LEGACY_DATA_ENV):
    move_legacy_data()

paths = ProjectPaths(PROJECT_ROOT / DATA_FOLDER)
