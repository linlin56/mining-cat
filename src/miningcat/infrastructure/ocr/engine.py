import functools
import importlib
import importlib.util
import sys
import threading
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from miningcat.domain.languages import Language, language_key
from miningcat.domain.text import taigi

# The preference letting MiningCat choose the engine (see _chain).
AUTO = "auto"


class OcrEngine:
    # `vertical` is for comics and manga.
    # On macOS, Apple Live Text reads the vertical columns that Apple Vision skips.
    # Live Text only works on its process's main thread (see ocr/worker.py).
    # `preferred` is the engine chosen in Settings › Components (ENGINES), or "auto" for the best one this computer has.
    def __init__(self, language: Language, vertical: bool = False, preferred: str = AUTO):
        self._language = language
        self._preferred = preferred
        profile = language.profile
        self._impl = _build_impl(
            profile.ocr_lang_apple, profile.ocr_lang_easyocr, vertical=vertical, preferred=preferred
        )
        self._latin_impl = None  # It is built at the first Latin line (see _reread_latin_lines).

    @property
    def engine_name(self) -> str:
        """The engine reading, as the user knows it ("OneOCR")."""
        return getattr(self._impl, "readable_name", "") or type(self._impl).__name__

    # `image` is a file path or an in-memory PIL image (game / screen share OCR never touches the disk).
    # `drop_narrow_lines` is the hardsubs heuristic below: disable it when every line matters (e.g. a game dialog box).
    def read_text(self, image: Path | str | Image.Image, drop_narrow_lines: bool = True) -> str:
        # The engines of owocr check `isinstance(img, Path)` internally, so a plain str is rejected.
        if not isinstance(image, Image.Image):
            image = Path(image)
        success, result = self._recognize(image)
        if not success:
            return ""
        return _flatten_text(result, drop_narrow_lines=drop_narrow_lines)

    # Every line read, with its box in pixels (top-left origin): (text, x, y, width, height).
    def read_lines(self, image: Path | str | Image.Image) -> list[tuple[str, float, float, float, float]]:
        if not isinstance(image, Image.Image):
            image = Path(image)
        with Image.open(image) if isinstance(image, Path) else nullcontext(image) as img:
            width, height = img.size
            success, result = self._recognize(img)
        if not success:
            return []
        lines = []
        for paragraph in result.paragraphs:
            for line in paragraph.lines:
                text = line.text or "".join(word.text for word in line.words)
                line_box = line.bounding_box
                if text:
                    lines.append(
                        (
                            text,
                            line_box.left * width,
                            line_box.top * height,
                            line_box.width * width,
                            line_box.height * height,
                        )
                    )
        return lines

    def _recognize(self, image: Path | Image.Image):
        success, result = self._impl(image)
        if success and self._language.profile.latin_ocr:
            self._reread_latin_lines(image, result)
        return success, result

    # The CJK model drops every tone mark of a language also written in Latin letters, such as Taigi's Tâi-lô and POJ.
    # It also reads ó as 6, so its Latin lines are cropped and read again by a Latin model.
    def _reread_latin_lines(self, image: Path | Image.Image, result) -> None:
        lines = [line for paragraph in result.paragraphs for line in paragraph.lines if _is_latin(line.text or "")]
        if not lines:
            return
        if self._latin_impl is None:
            latin = self._language.profile.latin_ocr
            self._latin_impl = _build_impl(latin.apple, latin.easyocr, latin=True, preferred=self._preferred)
        repair = _LATIN_REPAIRS.get(self._language.profile.key, lambda text: text)
        with Image.open(image) if isinstance(image, Path) else nullcontext(image) as img:
            width, height = img.size
            for line in lines:
                line_box = line.bounding_box
                # Tone marks stand above the letters, sometimes outside the CJK model's box.
                pad_x, pad_y = line_box.height * 0.5, line_box.height * 0.6
                box = (
                    max(0, (line_box.left - pad_x) * width),
                    max(0, (line_box.top - pad_y) * height),
                    min(width, (line_box.left + line_box.width + pad_x) * width),
                    min(height, (line_box.top + line_box.height + pad_y) * height),
                )
                success, latin = self._latin_impl(
                    img.crop(tuple(round(coordinate) for coordinate in box)).convert("RGB")
                )
                reread = (
                    [
                        reread_line
                        for latin_paragraph in latin.paragraphs
                        for reread_line in latin_paragraph.lines
                        if reread_line.text
                    ]
                    if success
                    else []
                )
                if reread:
                    # The widest line is kept, since the crop may catch a bit of the lines around it.
                    line.text = repair(max(reread, key=lambda candidate: candidate.bounding_box.width).text)
                else:
                    line.text = repair(line.text)


def _is_latin(text: str) -> bool:
    letters = [character for character in text if character.isalpha()]
    return bool(letters) and sum(
        character.isascii() or "\u00c0" <= character <= "\u024f" for character in letters
    ) * 2 > len(letters)


# Study language -> the fix of what its Latin model reads (look-alike tone marks...).
_LATIN_REPAIRS = {"nan": taigi.repair_ocr}


# These are the owocr engines MiningCat can use, keyed by owocr's name, which is the preference's value.
# Each gives its label, its sys.platform systems, the modules it needs, and whether it sends images to a company's servers.
ENGINES = {
    "alivetext": ("Apple Live Text", ("darwin",), ("objc",), False),
    "avision": ("Apple Vision", ("darwin",), ("objc",), False),
    "oneocr": ("OneOCR (Windows' Snipping Tool)", ("win32",), ("oneocr",), False),
    # Not on Linux: owocr 1.26.8 downloads it as CIPD's screen-ai/linux-amd64, whose package is screen-ai/linux.
    "screenai": ("Chrome Screen AI", ("darwin", "win32"), ("google.protobuf",), False),
    "winrtocr": ("Windows OCR", ("win32",), ("winocrfix",), False),
    "rapidocr": ("RapidOCR", ("darwin", "win32", "linux"), ("rapidocr", "onnxruntime"), False),
    "meikiocr": ("meikiocr (Japanese)", ("darwin", "win32", "linux"), ("meikiocr",), False),
    "easyocr": ("EasyOCR", ("darwin", "win32", "linux"), ("easyocr",), False),
    "glens": ("Google Lens", ("darwin", "win32", "linux"), ("google.protobuf",), True),
    "bing": ("Bing", ("darwin", "win32", "linux"), ("curl_cffi",), True),
    "gvision": ("Google Cloud Vision", ("darwin", "win32", "linux"), ("google.cloud.vision",), True),
}
# This is what "auto" tries, best first: the OS's own engines (Apple's, Windows'), light ones next, and EasyOCR last.
# These are owocr's recommended local engines, and the online engines are never chosen for the user.
AUTO_ORDER = {
    "darwin": ("alivetext", "avision", "screenai", "rapidocr", "easyocr"),
    "win32": ("oneocr", "screenai", "winrtocr", "rapidocr", "easyocr"),
    "linux": ("meikiocr", "rapidocr", "easyocr"),  # Linux has no OCR of its own, so RapidOCR is in its base.
}
# The component installing an engine (infrastructure/system/components.py); the others come with the base.
ENGINE_COMPONENTS = {"rapidocr": "rapidocr", "meikiocr": "meikiocr", "easyocr": "easyocr", "gvision": "gvision"}
# Where owocr reads Google Cloud Vision's service account key.
GOOGLE_VISION_CREDENTIALS = Path.home() / ".config" / "google_vision.json"


def _system() -> str:
    return "linux" if sys.platform.startswith("linux") else sys.platform


def _importable(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except ImportError, ValueError:
        return False


def engine_installed(name: str) -> bool:
    """Whether an engine can run on this computer: its system, its packages (and Google Cloud Vision's key)."""
    _, systems, modules, _ = ENGINES[name]
    if _system() not in systems or not all(_importable(module) for module in modules):
        return False
    return name != "gvision" or GOOGLE_VISION_CREDENTIALS.exists()


def engines_status() -> list[dict]:
    """The engines of this computer's system, for Settings › Components."""
    auto = AUTO_ORDER.get(_system(), ())
    return [
        {
            "name": name,
            "label": label,
            "online": online,
            "installed": engine_installed(name),
            "component": ENGINE_COMPONENTS.get(name),
            "auto": name in auto,
        }
        for name, (label, systems, _, online) in ENGINES.items()
        if _system() in systems
    ]


@functools.cache
def _apple_languages() -> frozenset[str] | None:
    """The base languages Apple Vision reads on this Mac ("fr", "zh"...), None when it can't tell."""
    try:
        import Vision

        request = Vision.VNRecognizeTextRequest.alloc().init()
        request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
        languages, error = request.supportedRecognitionLanguagesAndReturnError_(None)
        if error is not None or languages is None:
            raise RuntimeError(error)
    except Exception as exc:
        print(f"  Apple Vision's languages unknown ({exc})")
        return None
    return frozenset(language_key(str(language)) for language in languages)


def _apple_reads(apple_language: str) -> bool:
    """Whether Apple's engines know the language, compared without the region (Apple has en-US for en-GB)."""
    if _system() != "darwin":
        return True
    languages = _apple_languages()
    return languages is None or language_key(apple_language) in languages


# `apple_reads`: Apple Vision without the language reads its text without its letters' marks (ř as r, ł as t).
# It is then tried last, since text without marks is better than no text when no other engine can start.
def _chain(preferred: str, vertical: bool, latin: bool, japanese: bool, apple_reads: bool = True) -> list[str]:
    """The engines to try, in order: the preferred one, then the automatic choice (never an online engine)."""
    auto = [
        name
        for name in AUTO_ORDER.get(_system(), AUTO_ORDER["linux"])
        if (name != "alivetext" or (vertical and not latin and apple_reads))
        and (name != "meikiocr" or (japanese and not latin))
    ]
    if not apple_reads and "avision" in auto:
        auto.remove("avision")
        auto.append("avision")
    if preferred in ENGINES:
        return [preferred] + [name for name in auto if name != preferred]
    return auto


# The regions writing each Chinese script, for Windows' tags without the script (zh-TW).
_CHINESE_REGIONS = {"Hant": ("TW", "HK", "MO"), "Hans": ("CN", "SG")}


def _winrt_languages() -> list[str]:
    """The OCR languages Windows has (its language packs': zh-Hant-TW, ja, en-US...), [] when it can't tell."""
    try:
        from winrt.windows.media.ocr import OcrEngine as WinOcrEngine

        return [language.language_tag for language in WinOcrEngine.available_recognizer_languages]
    except Exception:
        return []


def _winrt_language(apple_language: str, available: list[str]) -> str | None:
    """The tag of Windows' OCR language reading `apple_language`, None without its language pack: winocrfix checks it
    only when reading (an assert), owocr's engine says it's available all the same."""
    if apple_language in available:
        return apple_language
    base, _, rest = apple_language.partition("-")
    script = rest.split("-")[0] if base == "zh" else ""
    for tag in available:
        parts = tag.split("-")
        if parts[0] != base:
            continue
        if not script or parts[1:2] == [script] or (len(parts) == 2 and parts[1] in _CHINESE_REGIONS.get(script, ())):
            return tag
    return None


# The owocr library gives RapidOCR's East Slavic model to "ru" only, and its Latin model to any other code it doesn't know.
_RAPIDOCR_LANGUAGES = {"ch_tra": "zh", "ch_sim": "zh", "uk": "ru"}


def _rapidocr_language(easyocr_language: str) -> str:
    """RapidOCR's (owocr's codes): one model for Chinese and Japanese, Korean's, East Slavic, else the Latin alphabet's."""
    return _RAPIDOCR_LANGUAGES.get(easyocr_language, easyocr_language)


def _create(name: str, apple_language: str, easyocr_language: str, latin: bool):
    """The owocr engine `name`, None when it can't start (its error printed)."""
    try:
        if name == "alivetext":
            return _apple_live_text(apple_language)
        owocr_ocr = importlib.import_module("owocr.ocr")
        if name == "avision":
            _ensure_owocr_objc_global()
            return owocr_ocr.AppleVision(language=apple_language, config={"language_correction": not latin})
        if name == "winrtocr":
            language = _winrt_language(apple_language, _winrt_languages())
            if language is None:
                print(f"  Windows OCR has no {apple_language} (Settings › Time & language › Language: add it)")
                return None
            return owocr_ocr.WinRTOCR(config={}, language=language)
        if name == "rapidocr":
            return owocr_ocr.RapidOCR(config={}, language=_rapidocr_language(easyocr_language))
        if name == "easyocr":
            return owocr_ocr.EasyOCR(config={}, language=easyocr_language)
        if name == "oneocr":
            return owocr_ocr.OneOCR(config={})
        if name == "screenai":
            return _chrome_screen_ai(owocr_ocr.ChromeScreenAI)
        classes = {
            "meikiocr": "MeikiOCR",
            "glens": "GoogleLens",
            "bing": "Bing",
            "gvision": "GoogleVision",
        }
        return getattr(owocr_ocr, classes[name])()
    except Exception as exc:
        print(f"  {ENGINES[name][0]} can't start ({exc})")
        return None


# Chrome Screen AI's library aborts the whole process when it starts a second time, and it reads every language.
# Its first working engine is therefore kept for the process.
# The lock keeps two OCR sessions starting together (a game, a video) from starting it twice.
_screen_ai: object | None = None
_screen_ai_lock = threading.Lock()


def _chrome_screen_ai(engine_class: type) -> object:
    global _screen_ai
    with _screen_ai_lock:
        if _screen_ai is None:
            impl = engine_class()
            if not getattr(impl, "available", False):
                return impl
            _screen_ai = impl
        return _screen_ai


# `latin`: a model for the Latin lines of a CJK language, which mustn't "correct" them into words of its language.
# `preferred`: an engine of ENGINES, or AUTO. A preferred engine that can't run gives way to the automatic choice.
def _build_impl(
    apple_language: str, easyocr_language: str, vertical: bool = False, latin: bool = False, preferred: str = AUTO
):
    chain = _chain(
        preferred, vertical, latin, japanese=easyocr_language == "ja", apple_reads=_apple_reads(apple_language)
    )
    for name in chain:
        if not engine_installed(name):
            continue
        impl = _create(name, apple_language, easyocr_language, latin)
        if impl is not None and getattr(impl, "available", False):
            if name != chain[0]:
                print(f"  {ENGINES[chain[0]][0]} unavailable on this computer, using {ENGINES[name][0]}")
            return impl
    raise RuntimeError(
        "No usable OCR engine on this computer: install one in Settings › Components (RapidOCR is the lightest), "
        "or choose an online one."
    )


# Apple Live Text (VisionKit, macOS 13+): owocr expects its private classes to be loaded already.
def _apple_live_text(language: str):
    try:
        import objc

        objc.loadBundle("VisionKit", {}, bundle_path="/System/Library/Frameworks/VisionKit.framework")
        from owocr.ocr import AppleLiveText

        impl = AppleLiveText(language=language)
    except Exception as exc:
        print(f"  Apple Live Text unavailable ({exc}), falling back to Apple Vision")
        return None
    return impl if getattr(impl, "available", False) else None


# This works around an upstream bug of owocr 1.26.8.
# AppleVision.__call__ uses `objc.autorelease_pool()`, but AppleVision._import_dependencies() never imports `objc` into owocr.ocr.
# It only works when another owocr class (AppleLiveText) imported `objc` first, through owocr's own CLI and config flow.
# Since MiningCat instantiates AppleVision directly, it imports `objc` itself and injects it the same way.
def _ensure_owocr_objc_global() -> None:
    import owocr.ocr as owocr_ocr_module

    if not hasattr(owocr_ocr_module, "objc"):
        import objc

        owocr_ocr_module.objc = objc


# Frames can hold both the subtitle line and unrelated on-screen text, such as staff credits during an intro.
# Subtitles are usually close to the widest line, while credit and name blocks are narrow side columns.
# Lines much narrower than the widest one are therefore dropped instead of joining everything.
# This cheap filter might drop unusually short subtitles, but it works well in practice.
_MIN_WIDTH_RATIO_OF_WIDEST_LINE = 0.6


@dataclass
class _Row:
    """Lines of one row of text, left to right: some engines (RapidOCR) cut a line at its punctuation, the piece on
    the right a little higher sometimes."""

    text: str
    left: float
    right: float
    top: float
    bottom: float

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def center_y(self) -> float:
        return (self.top + self.bottom) / 2


def _row(line, width: float, height: float) -> _Row:
    """In pixels of an image `width` x `height`: owocr's boxes are fractions of each side."""
    box = line.bounding_box
    return _Row(
        line.text,
        (box.center_x - box.width / 2) * width,
        (box.center_x + box.width / 2) * width,
        (box.center_y - box.height / 2) * height,
        (box.center_y + box.height / 2) * height,
    )


def _same_row(first: _Row, second: _Row) -> bool:
    """Two horizontal pieces side by side: they share most of their height, little of their width. Vertical columns
    (manga) never merge."""
    if first.width < first.bottom - first.top or second.width < second.bottom - second.top:
        return False
    vertical = min(first.bottom, second.bottom) - max(first.top, second.top)
    horizontal = min(first.right, second.right) - max(first.left, second.left)
    return vertical > 0.5 * min(first.bottom - first.top, second.bottom - second.top) and horizontal < 0.5 * min(
        first.width, second.width
    )


def _join(left: str, right: str) -> str:
    """Words of the Latin alphabet keep a space between them, CJK characters none."""
    space = left[-1:].isascii() and left[-1:].isalnum() and right[:1].isascii() and right[:1].isalnum()
    return left + (" " if space else "") + right


def _rows(lines, width: float, height: float) -> list[_Row]:
    rows: list[_Row] = []
    for row in sorted((_row(line, width, height) for line in lines), key=lambda row_item: row_item.left):
        same = next((candidate for candidate in rows if _same_row(candidate, row)), None)
        if same is None:
            rows.append(row)
        else:
            same.text = _join(same.text, row.text)
            same.right = max(same.right, row.right)
            same.top, same.bottom = min(same.top, row.top), max(same.bottom, row.bottom)
    return rows


def _flatten_text(ocr_result, drop_narrow_lines: bool = True) -> str:
    lines = [line for paragraph in ocr_result.paragraphs for line in paragraph.lines if line.text]
    if not lines:
        return ""
    image = getattr(ocr_result, "image_properties", None)
    kept = _rows(lines, getattr(image, "width", 1) or 1, getattr(image, "height", 1) or 1)
    if drop_narrow_lines:
        max_width = max(row.width for row in kept)
        kept = [row for row in kept if row.width >= _MIN_WIDTH_RATIO_OF_WIDEST_LINE * max_width]
    kept.sort(key=lambda row: row.center_y)
    return "\n".join(row.text for row in kept)


class CredentialsError(ValueError):
    pass


def save_google_vision_credentials(data: bytes) -> None:
    """Keeps a Google Cloud service account key where owocr reads it (GOOGLE_VISION_CREDENTIALS), readable by the user
    alone. Raises CredentialsError when it isn't one."""
    import json
    import os

    try:
        key = json.loads(data.decode("utf-8"))
    except UnicodeDecodeError, ValueError:
        raise CredentialsError("This file isn't a JSON key.")
    if not isinstance(key, dict) or key.get("type") != "service_account" or "private_key" not in key:
        raise CredentialsError('This file isn\'t a Google Cloud service account key ("type": "service_account").')
    GOOGLE_VISION_CREDENTIALS.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(GOOGLE_VISION_CREDENTIALS, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as file:
        file.write(data)
    os.chmod(GOOGLE_VISION_CREDENTIALS, 0o600)  # A key saved before would otherwise keep its mode.


def remove_google_vision_credentials() -> None:
    GOOGLE_VISION_CREDENTIALS.unlink(missing_ok=True)
