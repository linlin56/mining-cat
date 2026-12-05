import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from miningcat.config.paths import paths
from miningcat.domain.ocr.regions import Region
from miningcat.domain.text import name_replacements
from miningcat.infrastructure.files.json_files import read_json, write_json
from miningcat.infrastructure.hotkeys import DEFAULT_FREEZE_HOTKEY, DEFAULT_HOTKEY

# The keys are the user's habits: the same in every game.
_NOT_IN_PROFILES = ("profile", "hotkey", "freeze_hotkey")


# What the user picked, persisted between runs (and between the GUI and the `game serve` subprocess).
# Areas are normalized (x, y, w, h) fractions, like the hardsubs OCR region, so they survive window resizes and Retina scaling:
# - screenshot_region: relative to the captured frame. It's the image sent to the web page.
#   On GNOME/Wayland the portal frame is screen-sized with the window pasted on black, so this crops the window borders.
# - text_region: relative to the screenshot area. It's the only part that goes through OCR.
@dataclass
class GameOcrSettings:
    backend: str | None = None  # id of the backend `backend_state` belongs to (see capture.sources())
    backend_state: dict = field(default_factory=dict)
    window_label: str = ""
    screenshot_region: Region | None = None
    text_region: Region | None = None
    # How captures are triggered: the capture key (default), or continuously when the text changes.
    hotkey: str = DEFAULT_HOTKEY
    continuous: bool = False
    # Freezes the Live view and brings it to the front, then the game back ("": none).
    freeze_hotkey: str = DEFAULT_FREEZE_HOTKEY
    # The card creator's Source field ("Video game" when empty), e.g. the game and its console.
    source_name: str = ""
    # Record the window's sound, for the lines' audio on the cards (when the capture source can, see capture.BackendInfo).
    record_audio: bool = True
    # The language variant (Language's id) and conversion (its label in the GUI) of the last capture.
    language: str = ""
    convert: str = ""
    # The profile in use (see profiles.py), "" for none.
    profile: str = ""
    # Names replaced in the lines, each by its replacement: the game's characters by a pronoun (see name_replacements.py).
    # Kept with the profile, in the user's data: each user has their own.
    replacements: dict[str, str] = field(default_factory=dict)

    @property
    def has_window(self) -> bool:
        return self.backend is not None and bool(self.backend_state)

    @property
    def is_ready(self) -> bool:
        return self.has_window and self.text_region is not None

    # Saved areas belong to the previous window: a newly selected window starts from scratch.
    def set_window(self, backend: str, state: dict, label: str) -> None:
        self.backend, self.backend_state, self.window_label = backend, state, label
        self.screenshot_region = None
        self.text_region = None

    # The same window, restored: its state may have changed (a Wayland restore token is single-use), in the other
    # profiles of this window too (one made from another, or kept as it was when left).
    def renew_window(self, state: dict) -> None:
        old, self.backend_state = self.backend_state, state
        profiles = read_json(paths.game_profiles, None) if old != state else None
        if not isinstance(profiles, dict):
            return
        shared = [
            p["settings"]
            for p in profiles.values()
            if isinstance(p, dict)
            and isinstance(p.get("settings"), dict)
            and p["settings"].get("backend") == self.backend
            and p["settings"].get("backend_state") == old
        ]
        for settings in shared:
            settings["backend_state"] = state
        if shared:
            write_json(paths.game_profiles, profiles)

    # Another game than the profile's: what belongs to that game (its Source name, its names replaced) isn't kept.
    def leave_profile(self) -> None:
        self.profile = self.source_name = ""
        self.replacements = {}

    # The text area is relative to the screenshot area, so it can't be kept when the latter changes.
    def set_screenshot_region(self, region: Region) -> None:
        if region != self.screenshot_region:
            self.text_region = None
        self.screenshot_region = region

    # `path` defaults to sources/game_ocr.json.
    @classmethod
    def load(cls, path: Path | None = None) -> GameOcrSettings:
        path = path or paths.game_ocr_settings
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except OSError, json.JSONDecodeError:
            return cls()
        return cls.from_dict(data) if isinstance(data, dict) else cls()

    @classmethod
    def from_dict(cls, data: dict) -> GameOcrSettings:
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        for key in ("screenshot_region", "text_region"):
            if known.get(key) is not None:
                known[key] = tuple(known[key])
        if "replacements" in known:
            replacements = known["replacements"]
            pairs = replacements.items() if isinstance(replacements, dict) else ()
            # the same names as the GUI's, whatever the file holds: a name of spaces would remove every space
            known["replacements"] = name_replacements.cleaned(
                [{"name": k, "replacement": v} for k, v in pairs if isinstance(k, str) and isinstance(v, str)]
            )
        return cls(**known)

    # The profile in use follows: a Wayland window's restore token is single-use, the one before wouldn't work again.
    def save(self, path: Path | None = None) -> None:
        if path is None:
            self._save_profile()
        path = path or paths.game_ocr_settings
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")

    def _save_profile(self) -> None:
        profiles = read_json(paths.game_profiles, None) if self.profile else None
        if not isinstance(profiles, dict) or not isinstance(profiles.get(self.profile), dict):
            return
        profiles[self.profile]["settings"] = {k: v for k, v in asdict(self).items() if k not in _NOT_IN_PROFILES}
        write_json(paths.game_profiles, profiles)
