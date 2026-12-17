"""A folder of screenshots: those of a console without a capture card, sent to the computer, or of any other device.

Each capture reads every image of the folder, once, in the order they were taken, then those arriving while it runs.
"""

from pathlib import Path

from PIL import Image

from miningcat.infrastructure.capture.base import CaptureBackend, CaptureError, WindowInfo

IMAGE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".webp", ".bmp"})


def _label(folder: Path) -> str:
    try:
        return "~/" + str(folder.relative_to(Path.home()))
    except ValueError:
        return str(folder)


def _load(path: Path) -> Image.Image:
    with Image.open(path) as image:
        return image.convert("RGB")


def _taken(path: Path) -> tuple[float, str]:
    """The order of the screenshots: when they were taken (their modification time), then their names."""
    try:
        return path.stat().st_mtime, path.name
    except OSError:
        return 0.0, path.name


# Picked with the system's folder picker (select_folder()), or as a WindowInfo whose `owner` is the path.
# Its state: {path}.
class FolderCapture(CaptureBackend):
    has_system_picker = False
    # Its images are screenshots, each captured once (next_shot()), not a live image to watch.
    takes_shots = True

    def __init__(self):
        self._folder: Path | None = None
        # The images read by this capture, and those waiting to be read (by when they were taken).
        # An image is known by its path, size and modification time: a file name written again is a new screenshot.
        self._read: set[tuple[Path, int, float]] = set()
        self._queue: list[tuple[Path, int, float]] = []
        # The size of the images not read yet, seen on the last look: an image is only read once it stopped growing (a copy, or a transfer, writes it a while).
        self._sizes: dict[Path, tuple[Path, int, float]] = {}
        self._current: Image.Image | None = None

    # This section implements CaptureBackend.

    def list_windows(self) -> list[WindowInfo]:
        return []  # Any folder works, since the system's folder picker asks for it.

    def select_window(self, window: WindowInfo | None = None) -> None:
        if window is None:
            raise CaptureError("Pick a folder first.")
        self.select_folder(window.owner)

    def select_folder(self, path: str) -> None:
        folder = Path(str(path or "").strip()).expanduser()
        if not str(path or "").strip() or not folder.is_dir():
            raise CaptureError(f"There's no folder at “{path}”.")
        self._open(folder.resolve())

    def restore(self, state: dict) -> None:
        folder = Path(str(state.get("path") or ""))
        if not state.get("path") or not folder.is_dir():
            raise CaptureError(f"The folder {folder} isn't there any more: select it again.")
        self._open(folder)

    def _open(self, folder: Path) -> None:
        self._folder = folder
        self._read, self._queue, self._sizes, self._current = set(), [], {}, None

    @property
    def state(self) -> dict:
        return {"path": str(self._folder)} if self._folder else {}

    @property
    def window_label(self) -> str:
        return _label(self._folder) if self._folder else ""

    # The screenshot read last, else the newest of the folder.
    def grab_frame(self) -> Image.Image:
        if self._current is not None:
            return self._current.copy()
        return self.grab_frames(1)[0]

    # The newest screenshots of the folder, in the order they were taken: to select the areas on.
    def grab_frames(self, count: int) -> list[Image.Image]:
        images = sorted(self._images(), key=_taken)[-count:]
        frames = []
        for path in images:
            try:
                frames.append(_load(path))
            except OSError:  # The file was not an image after all.
                continue
        if not frames:
            raise CaptureError(
                f"No screenshot in {self.window_label} yet: put some there, to select the areas on them."
            )
        return frames

    # This section reads the shots.

    def next_shot(self) -> Image.Image | None:
        """The next screenshot of the folder not read yet (by when it was taken), or None."""
        self._look()
        while self._queue:
            known = self._queue.pop(0)
            self._read.add(known)
            path = known[0]
            try:
                image = _load(path)
            except OSError:  # The file is gone meanwhile, or was not an image after all.
                continue
            self._current = image
            return image.copy()
        return None

    def _images(self) -> list[Path]:
        if self._folder is None:
            return []
        try:
            entries = list(self._folder.iterdir())
        except OSError as exc:
            raise CaptureError(f"Can't read the folder {self.window_label}: {exc}") from exc
        return [path for path in entries if path.suffix.lower() in IMAGE_SUFFIXES and not path.name.startswith(".")]

    def _look(self) -> None:
        queued = {path for path, _, _ in self._queue}
        sizes, ready = {}, []
        for path in self._images():
            if path in queued:
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            known = (path, stat.st_size, stat.st_mtime)
            if known in self._read:
                continue
            if stat.st_size and self._sizes.get(path) == known:
                ready.append(known)
            else:
                sizes[path] = known
        self._sizes = sizes
        self._queue.extend(sorted(ready, key=lambda known: (known[2], known[0].name)))
