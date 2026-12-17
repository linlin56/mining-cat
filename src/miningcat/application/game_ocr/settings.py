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


# The user's choices persist between runs, and between the GUI and the `game serve` subprocess.
# Areas are normalized (x, y, w, h) fractions like the hardsubs OCR region, so they survive window resizes and Retina scaling.
# The screenshot region is relative to the captured frame, and it is the image sent to the web page.
# On GNOME and Wayland the portal frame is screen-sized with the window pasted on black, so this crops the window borders.
# The text region is relative to the screenshot area, and it is the only part that goes through OCR.
@dataclass
class GameOcrSettings:
    backend: str | None = None  # This is the id of the backend `backend_state` belongs to (see capture.sources()).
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

    # A restored window may have a new state, since a Wayland restore token is single-use.
    # The other profiles of this window get it too.
    def renew_window(self, state: dict) -> None:
        old, self.backend_state = self.backend_state, state
        profiles = read_json(paths.game_profiles, None) if old != state else None
        if not isinstance(profiles, dict):
            return
        shared = [
            profile["settings"]
            for profile in profiles.values()
            if isinstance(profile, dict)
            and isinstance(profile.get("settings"), dict)
            and profile["settings"].get("backend") == self.backend
            and profile["settings"].get("backend_state") == old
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
        known = {name: replacement for name, replacement in data.items() if name in cls.__dataclass_fields__}
        for key in ("screenshot_region", "text_region"):
            if known.get(key) is not None:
                known[key] = tuple(known[key])
        if "replacements" in known:
            replacements = known["replacements"]
            pairs = replacements.items() if isinstance(replacements, dict) else ()
            # Names are cleaned like the GUI's, because a name of spaces would remove every space.
            known["replacements"] = name_replacements.cleaned(
                [
                    {"name": name, "replacement": replacement}
                    for name, replacement in pairs
                    if isinstance(name, str) and isinstance(replacement, str)
                ]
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
        profiles[self.profile]["settings"] = {
            key: value for key, value in asdict(self).items() if key not in _NOT_IN_PROFILES
        }
        write_json(paths.game_profiles, profiles)
