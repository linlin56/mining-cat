from dataclasses import dataclass
from pathlib import Path

# The parents go from config/ to miningcat/, src/ and the project root.
PROJECT_ROOT = Path(__file__).resolve().parents[3]
# The user's data, the only folder to take along when moving MiningCat (see ProjectPaths).
DATA_FOLDER = "my-data"
# The folders the versions before my-data/ kept at the project's root.
LEGACY_FOLDERS = ("sources", "output", "library", "user")


@dataclass
class ProjectPaths:
    """Every folder and file MiningCat reads or writes, all under one root: the project's my-data/.

    The versions before my-data/ kept its folders at the project's root (`legacy_root`).
    Until the launcher moves one into my-data/ (move_legacy_folders), MiningCat keeps using it where it is: a process can never start an empty library next to the user's.

    `sources/` holds the user's inputs, `output/` what the converter makes (safe to clear), `library/` what the
    reader, the player and the dictionaries keep, `user/` the user's own settings. Tests point `root` to a temporary
    folder.
    """

    root: Path
    legacy_root: Path | None = None

    def _folder(self, name: str) -> Path:
        """root/name, or legacy_root/name while that one is still there and root/name isn't."""
        if self.legacy_root is not None:
            legacy = self.legacy_root / name
            if legacy.is_dir() and not (self.root / name).exists():
                return legacy
        return self.root / name

    # This section holds the sources, the user's inputs.

    @property
    def sources(self) -> Path:
        return self._folder("sources")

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
    def job_sources(self) -> Path:
        """The files of the last conversion run by the GUI (audiobook/ and ebook/), apart from the user's own."""
        return self.staging / "job"

    @property
    def game_ocr_settings(self) -> Path:
        """The window and areas of the video game capture. Kept in sources/, so that "Clear output" keeps them."""
        return self.sources / "game_ocr.json"

    @property
    def game_profiles(self) -> Path:
        """The profiles of the video game capture, one per game (application/game_ocr/profiles.py)."""
        return self.sources / "game_profiles.json"

    # This section holds the output, what the converter makes.

    @property
    def output(self) -> Path:
        return self._folder("output")

    @property
    def chapters_audio(self) -> Path:
        return self.output / "chapters_audio"

    @property
    def earlier(self) -> Path:
        """The chapters of earlier conversions, one folder per conversion that replaced them."""
        return self.output / "earlier"

    @property
    def conversion(self) -> Path:
        """What the last conversion was made from (application/converter/earlier_output.py)."""
        return self.output / "conversion.json"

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

    # This section holds the library, what the reader, the player and the dictionaries keep.

    @property
    def library(self) -> Path:
        return self._folder("library")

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

    # This section holds the user's own settings.

    @property
    def user(self) -> Path:
        return self._folder("user")

    @property
    def user_config(self) -> Path:
        """The preferences of every page (Settings › Preferences): theme, highlight colours."""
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

    # This section turns files under the root into references.

    def to_ref(self, path: Path) -> str:
        """A path relative to the root (my-data/), or to legacy_root for a folder not moved yet, as the web GUI shows it."""
        path = path.resolve()
        if self.legacy_root is not None and not path.is_relative_to(self.root.resolve()):
            return path.relative_to(self.legacy_root.resolve()).as_posix()
        return path.relative_to(self.root.resolve()).as_posix()

    def from_ref(self, ref: str) -> Path:
        """The path of a reference made by to_ref (not checked: see uploads.resolve_ref)."""
        first, _, rest = ref.partition("/")
        folder = self._folder(first) if first in LEGACY_FOLDERS else self.root / first
        return folder / rest if rest else folder

    # This section holds the folders of the versions before my-data/.

    def legacy_folders(self) -> list[str]:
        """The folders of LEGACY_FOLDERS still at legacy_root."""
        if self.legacy_root is None:
            return []
        return [name for name in LEGACY_FOLDERS if (self.legacy_root / name).is_dir()]

    def move_legacy_folders(self) -> list[str]:
        """Moves each of legacy_folders() into the root, unless the root already has one of that name (then both stay, and the user is told).
        A rename: instant, nothing copied.
        A folder that can't move stays in use where it is, and the next launch tries again.
        Returns the folders moved."""
        moved = []
        for name in self.legacy_folders():
            old, new = self.legacy_root / name, self.root / name
            if new.exists():
                print(
                    f"WARNING: {old} wasn't moved into {self.root}, which already has a {name} folder: MiningCat uses {new}. Merge them by hand."
                )
                continue
            try:
                self.root.mkdir(exist_ok=True)
                old.rename(new)
            except OSError as exc:  # On Windows, one of its files may be open in another program.
                print(
                    f"{old} couldn't be moved into {self.root} ({exc}): MiningCat uses it where it is, and tries again at the next launch."
                )
                continue
            moved.append(name)
        if moved:
            print(f"Your data ({', '.join(f'{name}/' for name in moved)}) is now in {self.root}.")
        return moved


paths = ProjectPaths(PROJECT_ROOT / DATA_FOLDER, legacy_root=PROJECT_ROOT)
