import importlib
import importlib.util
import sys
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from miningcat.domain.languages import Language
from miningcat.domain.text import taigi

# The preference letting MiningCat choose the engine (see _chain).
AUTO = "auto"


class OcrEngine:
    # `vertical`: comics and manga. On macOS, Apple Live Text reads vertical columns (Apple Vision skips them),
    # but only on the main thread of its process: see infrastructure/ocr/worker.py.
    # `preferred`: the engine chosen in Settings › Components (ENGINES), "auto" for the best one this computer has.
    def __init__(self, language: Language, vertical: bool = False, preferred: str = AUTO):
        self._language = language
        self._preferred = preferred
        profile = language.profile
        self._impl = _build_impl(
            profile.ocr_lang_apple, profile.ocr_lang_easyocr, vertical=vertical, preferred=preferred
        )
        self._latin_impl = None  # built at the first Latin line: see _reread_latin_lines

    @property
    def engine_name(self) -> str:
        """The engine reading, as the user knows it ("OneOCR")."""
        return getattr(self._impl, "readable_name", "") or type(self._impl).__name__

    # `image` is a file path or an in-memory PIL image (game / screen share OCR never touches the disk).
    # `drop_narrow_lines` is the hardsubs heuristic below: disable it when every line matters (e.g. a game dialog box).
    def read_text(self, image: Path | str | Image.Image, drop_narrow_lines: bool = True) -> str:
        # owocr's engines check `isinstance(img, Path)` internally : a plain str is rejected.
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
                text = line.text or "".join(w.text for w in line.words)
                b = line.bounding_box
                if text:
                    lines.append((text, b.left * width, b.top * height, b.width * width, b.height * height))
        return lines

    def _recognize(self, image: Path | Image.Image):
        success, result = self._impl(image)
        if success and self._language.profile.latin_ocr:
            self._reread_latin_lines(image, result)
        return success, result

    # A language also written in Latin letters (Taigi's Tâi-lô and POJ): the CJK model reads their letters but drops
    # every tone mark (and reads ó as 6), so its Latin lines are read again, cropped, by a Latin model.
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
                b = line.bounding_box
                # tone marks stand above the letters, sometimes outside the CJK model's box
                pad_x, pad_y = b.height * 0.5, b.height * 0.6
                box = (
                    max(0, (b.left - pad_x) * width),
                    max(0, (b.top - pad_y) * height),
                    min(width, (b.left + b.width + pad_x) * width),
                    min(height, (b.top + b.height + pad_y) * height),
                )
                success, latin = self._latin_impl(img.crop(tuple(round(v) for v in box)).convert("RGB"))
                reread = [l for p in latin.paragraphs for l in p.lines if l.text] if success else []
                if reread:
                    # the widest line: the crop may catch a bit of the lines around it
                    line.text = repair(max(reread, key=lambda l: l.bounding_box.width).text)
                else:
                    line.text = repair(line.text)


def _is_latin(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isascii() or "\u00c0" <= c <= "\u024f" for c in letters) * 2 > len(letters)


# Study language -> the fix of what its Latin model reads (look-alike tone marks...).
_LATIN_REPAIRS = {"nan": taigi.repair_ocr}


# owocr's engines MiningCat can use, by owocr's name (the value of the preference): label, systems (sys.platform's),
# the modules they need, and whether they send the image to a company's servers.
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
# What "auto" tries, best first: owocr's recommended local engines, those the OS has (Apple's, Windows') first, the
# light ones next, EasyOCR (PyTorch) last. The online engines are never chosen for the user.
AUTO_ORDER = {
    "darwin": ("alivetext", "avision", "screenai", "rapidocr", "easyocr"),
    "win32": ("oneocr", "screenai", "winrtocr", "rapidocr", "easyocr"),
    "linux": ("meikiocr", "rapidocr", "easyocr"),  # Linux has no OCR of its own: RapidOCR is in its base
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


def _chain(preferred: str, vertical: bool, latin: bool, japanese: bool) -> list[str]:
    """The engines to try, in order: the preferred one, then the automatic choice (never an online engine)."""
    auto = [
        name
        for name in AUTO_ORDER.get(_system(), AUTO_ORDER["linux"])
        if (name != "alivetext" or (vertical and not latin)) and (name != "meikiocr" or (japanese and not latin))
    ]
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


def _rapidocr_language(easyocr_language: str) -> str:
    """RapidOCR's (owocr's codes): one model for Chinese and Japanese, Korean's, else the Latin alphabet's."""
    return "zh" if easyocr_language in ("ch_tra", "ch_sim") else easyocr_language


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
        classes = {
            "screenai": "ChromeScreenAI",
            "meikiocr": "MeikiOCR",
            "glens": "GoogleLens",
            "bing": "Bing",
            "gvision": "GoogleVision",
        }
        return getattr(owocr_ocr, classes[name])()
    except Exception as exc:
        print(f"  {ENGINES[name][0]} can't start ({exc})")
        return None


# `latin`: a model for the Latin lines of a CJK language, which mustn't "correct" them into words of its language.
# `preferred`: an engine of ENGINES, or AUTO. A preferred engine that can't run gives way to the automatic choice.
def _build_impl(
    apple_language: str, easyocr_language: str, vertical: bool = False, latin: bool = False, preferred: str = AUTO
):
    chain = _chain(preferred, vertical, latin, japanese=easyocr_language == "ja")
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


# Workaround for an owocr upstream bug (owocr==1.26.8)
# AppleVision.__call__ uses `objc.autorelease_pool()`, but AppleVision._import_dependencies() only imports `Vision` into owocr.ocr's module globals, never `objc`
# it silently works only when another owocr class (AppleLiveText) happens to have imported `objc` first as a side effect of owocr's own CLI/config flow.
# Since we instantiate AppleVision directly, we import `objc` ourselves and inject it the same way.
def _ensure_owocr_objc_global() -> None:
    import owocr.ocr as owocr_ocr_module

    if not hasattr(owocr_ocr_module, "objc"):
        import objc

        owocr_ocr_module.objc = objc


# Frames can contain both the actual subtitle line and unrelated on-screen text
# (e.g. staff/credits during an intro)
# Usually, subs are close to the widest detected line (spanning most of the crop), while credit/name blocks are narrow side columns
# so lines much narrower than the widest one are dropped instead of blindly joining everything.
# This might drop some legitimate subs that are unusually short, but it's a cheap filter that works well in practice.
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


def _same_row(a: _Row, b: _Row) -> bool:
    """Two horizontal pieces side by side: they share most of their height, little of their width. Vertical columns
    (manga) never merge."""
    if a.width < a.bottom - a.top or b.width < b.bottom - b.top:
        return False
    vertical = min(a.bottom, b.bottom) - max(a.top, b.top)
    horizontal = min(a.right, b.right) - max(a.left, b.left)
    return vertical > 0.5 * min(a.bottom - a.top, b.bottom - b.top) and horizontal < 0.5 * min(a.width, b.width)


def _join(left: str, right: str) -> str:
    """Words of the Latin alphabet keep a space between them, CJK characters none."""
    space = left[-1:].isascii() and left[-1:].isalnum() and right[:1].isascii() and right[:1].isalnum()
    return left + (" " if space else "") + right


def _rows(lines, width: float, height: float) -> list[_Row]:
    rows: list[_Row] = []
    for row in sorted((_row(line, width, height) for line in lines), key=lambda r: r.left):
        same = next((r for r in rows if _same_row(r, row)), None)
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
    os.chmod(GOOGLE_VISION_CREDENTIALS, 0o600)  # a key saved before keeps its mode otherwise


def remove_google_vision_credentials() -> None:
    GOOGLE_VISION_CREDENTIALS.unlink(missing_ok=True)
