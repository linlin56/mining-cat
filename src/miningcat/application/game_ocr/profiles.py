"""The profiles of the video game capture, one per game: what it captures (source, window, areas), how, and in which
language. The one in use (GameOcrSettings.profile) follows its changes: GameOcrSettings.save() keeps it up to date."""

import uuid

from miningcat.application.game_ocr.settings import GameOcrSettings
from miningcat.config.paths import paths
from miningcat.infrastructure.files.json_files import read_json, write_json

NAME_MAX = 80


class ProfileError(ValueError):
    pass


def _load() -> dict[str, dict]:
    data = read_json(paths.game_profiles, {})
    if not isinstance(data, dict):
        return {}
    return {
        key: profile
        for key, profile in data.items()
        if isinstance(profile, dict)
        and isinstance(profile.get("name"), str)
        and isinstance(profile.get("settings"), dict)
    }


def _get(profiles: dict[str, dict], profile_id: str) -> dict:
    if profile_id not in profiles:
        raise ProfileError("This profile doesn't exist any more.")
    return profiles[profile_id]


def _valid_name(profiles: dict[str, dict], name, own_id: str | None = None) -> str:
    name = " ".join(str(name or "").split())
    if not name:
        raise ProfileError("Give the profile a name.")
    if len(name) > NAME_MAX:
        raise ProfileError(f"A profile's name has at most {NAME_MAX} characters.")
    if any(profile["name"].casefold() == name.casefold() for key, profile in profiles.items() if key != own_id):
        raise ProfileError(f"There's already a profile named “{name}”.")
    return name


def listing() -> list[dict]:
    """[{id, name}], by name."""
    return sorted(
        ({"id": key, "name": stored["name"]} for key, stored in _load().items()),
        key=lambda profile: profile["name"].casefold(),
    )


def create(name, settings: GameOcrSettings) -> GameOcrSettings:
    """A new profile, of the current settings, in use from then on."""
    profiles = _load()
    name = _valid_name(profiles, name)
    profile_id = uuid.uuid4().hex[:12]
    profiles[profile_id] = {"name": name, "settings": {}}
    write_json(paths.game_profiles, profiles)
    if settings.profile:  # A copy of another game's profile keeps that game's Source name and names replaced.
        settings.source_name = ""
        settings.replacements = {}
    settings.profile = profile_id
    settings.source_name = settings.source_name or name
    settings.save()
    return settings


def settings_of(profile_id: str, current: GameOcrSettings) -> GameOcrSettings:
    """The settings of a profile: `current`'s keys, the same in every game."""
    settings = GameOcrSettings.from_dict(_get(_load(), profile_id)["settings"])
    settings.hotkey, settings.freeze_hotkey = current.hotkey, current.freeze_hotkey
    settings.profile = profile_id
    return settings


def rename(profile_id: str, name) -> None:
    profiles = _load()
    _get(profiles, profile_id)["name"] = _valid_name(profiles, name, profile_id)
    write_json(paths.game_profiles, profiles)


def delete(profile_id: str) -> None:
    profiles = _load()
    _get(profiles, profile_id)
    del profiles[profile_id]
    write_json(paths.game_profiles, profiles)
    settings = GameOcrSettings.load()
    if settings.profile == profile_id:  # What it captures stays selected, without a profile.
        settings.profile = ""
        settings.save()
