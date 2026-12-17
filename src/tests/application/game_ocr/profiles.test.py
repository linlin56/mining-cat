import pytest

from miningcat.application.game_ocr import profiles
from miningcat.application.game_ocr.settings import GameOcrSettings
from miningcat.config.paths import paths


def _settings(**overrides) -> GameOcrSettings:
    values = dict(
        backend="macos",
        backend_state={"id": 7, "owner": "Game"},
        window_label="Game",
        screenshot_region=(0.0, 0.1, 1.0, 0.9),
        text_region=(0.0, 0.7, 1.0, 0.3),
        language="mandarin_tw",
    )
    return GameOcrSettings(**{**values, **overrides})


def test_each_profile_keeps_its_window_and_areas():
    first = profiles.create("Quest", _settings())
    second = profiles.create("Another", _settings(backend_state={"id": 8}, text_region=(0.0, 0.0, 1.0, 0.2)))
    assert [profile["name"] for profile in profiles.listing()] == ["Another", "Quest"]
    again = profiles.settings_of(first.profile, second)
    assert again == first
    assert again.text_region == (0.0, 0.7, 1.0, 0.3)
    assert again.source_name == "Quest"


def test_the_profile_in_use_follows_the_changes():
    settings = profiles.create("Quest", _settings())
    settings.backend_state = {"token": "next"}
    settings.save()
    assert profiles.settings_of(settings.profile, settings).backend_state == {"token": "next"}


def test_the_keys_are_the_same_in_every_profile():
    first = profiles.create("Quest", _settings(hotkey="F2"))
    again = profiles.settings_of(first.profile, GameOcrSettings(hotkey="F5", freeze_hotkey=""))
    assert (again.hotkey, again.freeze_hotkey) == ("F5", "")


def test_a_profile_copied_from_another_has_its_own_source_name():
    settings = profiles.create("Quest", _settings(source_name="Quest - Console"))
    assert settings.source_name == "Quest - Console"
    assert profiles.create("Other", settings).source_name == "Other"


@pytest.mark.parametrize("name", ["", "  ", None, "x" * 81, " quest "])
def test_invalid_names(name):
    profiles.create("Quest", _settings())
    with pytest.raises(profiles.ProfileError):
        profiles.create(name, _settings())


def test_rename():
    settings = profiles.create("Quest", _settings())
    profiles.rename(settings.profile, "QUEST 2")
    profiles.rename(settings.profile, "quest 2")  # This is its own name.
    assert profiles.listing() == [{"id": settings.profile, "name": "quest 2"}]


def test_delete_keeps_what_is_selected():
    settings = profiles.create("Quest", _settings())
    profiles.delete(settings.profile)
    loaded = GameOcrSettings.load()
    assert loaded.profile == "" and loaded.is_ready
    assert profiles.listing() == []
    with pytest.raises(profiles.ProfileError):
        profiles.delete(settings.profile)


@pytest.mark.parametrize("content", ["{broken", "[]", '{"a": 1, "b": {"name": 2}}'])
def test_a_damaged_file_has_no_profiles(content):
    paths.game_profiles.parent.mkdir(parents=True, exist_ok=True)
    paths.game_profiles.write_text(content, encoding="utf-8")
    assert profiles.listing() == []
    _settings(profile="a").save()
    assert paths.game_profiles.read_text(encoding="utf-8") == content


def test_a_renewed_window_is_renewed_in_the_profiles_that_share_it():
    first = profiles.create("Quest", _settings(backend_state={"token": "a"}))
    profiles.create("Elsewhere", _settings(backend_state={"token": "z"}))
    settings = profiles.create("Copy", profiles.settings_of(profiles.listing()[-1]["id"], first))
    settings.renew_window({"token": "b"})
    settings.save()
    states = {
        profile["name"]: profiles.settings_of(profile["id"], settings).backend_state for profile in profiles.listing()
    }
    assert states == {"Quest": {"token": "b"}, "Copy": {"token": "b"}, "Elsewhere": {"token": "z"}}


def test_each_profile_has_its_own_names_replaced():
    first = profiles.create("Quest", _settings(replacements={"小美": "她"}))
    assert first.replacements == {"小美": "她"}  # The names given before the first profile are its own.
    quest = first.profile
    other = profiles.create("Other", first)
    assert other.replacements == {}
    assert profiles.settings_of(quest, other).replacements == {"小美": "她"}
