import json

import pytest

from miningcat.application import i18n


@pytest.fixture
def translation_files(tmp_path, monkeypatch):
    """Small translation files: French misses a key and leaves another empty, so its coverage is partial."""
    (tmp_path / "en.json").write_text(json.dumps({"a": "A", "b": {"c": "C", "d": "D"}}), encoding="utf-8")
    (tmp_path / "fr.json").write_text(json.dumps({"a": "Un", "b": {"c": ""}}), encoding="utf-8")
    monkeypatch.setattr(i18n, "TRANSLATIONS_DIR", tmp_path)
    monkeypatch.setattr(i18n, "_cache", {})
    monkeypatch.setattr(i18n, "_flat_cache", {})


def test_coverage_counts_the_keys_really_translated(translation_files):
    assert i18n.coverage("en") == 100
    # "b.c" is empty and "b.d" is missing: only "a" counts, one of the three English keys.
    assert i18n.coverage("fr") == 33


def test_describe_languages_lists_the_files_with_their_coverage(translation_files):
    assert i18n.describe_languages() == [
        {"code": "en", "name": "English", "coverage": 100},
        {"code": "fr", "name": "Français", "coverage": 33},
    ]
