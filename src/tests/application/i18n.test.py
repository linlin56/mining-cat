import ast
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from miningcat.application import i18n, user_preferences
from miningcat.application.converter.modes import ConversionMode
from miningcat.domain.languages import Language
from miningcat.interfaces.web.errors import TITLES

PACKAGE = Path(i18n.__file__).parents[1]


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


def _messages(language: str) -> dict[str, str]:
    path = i18n.TRANSLATIONS_DIR / f"{language}.json"
    return json.loads(path.read_text(encoding="utf-8"))["messages"]


def _texts_of_the_code() -> set[str]:
    """Every string of the Python code, its f-string expressions written {}."""
    texts = set()
    for path in PACKAGE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.JoinedStr):
                texts.add("".join(part.value if isinstance(part, ast.Constant) else "{}" for part in node.values))
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                texts.add(node.value)
    return texts


def test_the_messages_are_the_ones_the_server_gives():
    """A message changed in the code without its translation would be shown in English again."""
    texts = _texts_of_the_code()
    # The steps' statuses are made from their labels.
    steps = [step.label.split(" - ") for mode in ConversionMode for step in mode.steps] + [
        ["Step 3.5", "Character conversion"]
    ]
    texts |= {"Step {} - {}…"} | {label for _, label in steps}
    # The voices are named "Name - Place, female".
    voices = [voice.label.split(" - ", 1)[1] for language in Language for voice in language.profile.voices]
    texts |= {"{} - {}, female", "{} - {}, male"} | {re.sub(r", (fe)?male$", "", voice) for voice in voices}
    assert [text for text in _messages("en").values() if re.sub(r"\{\w+\}", "{}", text) not in texts] == []
    assert {label for _, label in steps} <= set(_messages("en").values())


def _errors_of_the_code() -> dict[str, str]:
    """{message: file} of the errors shown in the pages' dialogs."""
    shown = {error.__name__ for error in TITLES} | {"UserError", "AnkiUnavailable", "MediaUnavailable"}
    found = {}
    for path in PACKAGE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and node.exc.args):
                continue
            name = ast.unparse(node.exc.func).split(".")[-1]
            text = node.exc.args[1 if name == "UserError" else 0]
            if name in shown and isinstance(text, ast.JoinedStr):
                parts = [part.value if isinstance(part, ast.Constant) else "{}" for part in text.values]
                found["".join(parts)] = path.relative_to(PACKAGE).as_posix()
            elif name in shown and isinstance(text, ast.Constant):
                found[text.value] = path.relative_to(PACKAGE).as_posix()
    return found


def test_the_errors_of_the_dialogs_are_translated():
    known = {re.sub(r"\{\w+\}", "{}", text) for text in _messages("en").values()}
    # Only a page asking for something wrong gives these ones, and the capture's rare failures quote the system.
    technical = re.compile(
        r"Unknown |Invalid |No such |Expected |No thumbnail|No component |One character|This computer can't"
    )
    missing = {
        text: file
        for text, file in _errors_of_the_code().items()
        if text not in known and not technical.match(text) and "/capture/" not in file and re.search("[a-z]{3}", text)
    }
    assert missing == {}


def test_a_translated_message_keeps_its_placeholders():
    english, french = _messages("en"), _messages("fr")
    assert english.keys() == french.keys()
    for key, text in english.items():
        assert sorted(re.findall(r"\{\w+\}", text)) == sorted(re.findall(r"\{\w+\}", french[key])), key


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js runs the script of the pages")
@pytest.mark.parametrize("language", ["en", "fr"])
def test_the_pages_translate_the_messages_of_the_server(language):
    user_preferences.save_preferences({"ui_language": language})
    refused = "Couldn't download https://a.b/x.mp3 (offline): the card will be sent at the next sync."
    expected = {
        "Step 2/3 - Audio + subtitles…": "Étape 2/3 - Audio et sous-titres…",
        "The voice couldn't be generated: Edge returned no audio.": "La voix n'a pas pu être générée : Edge n'a envoyé aucun son.",
        "The voice couldn't be generated: $& {reason}": "La voix n'a pas pu être générée : $& {reason}",
        f"No card could be exported. {refused}": "Aucune carte n'a pu être exportée. Impossible de télécharger https://a.b/x.mp3 "
        "(offline) : la carte sera envoyée à la prochaine synchronisation.",
        "A rare error.": "A rare error.",
        "Terminé": "Terminé",
        "": "",
    }
    script = (PACKAGE / "interfaces/web/static/i18n.js").read_text(encoding="utf-8")
    run = (
        f"globalThis.window = {{ MiningCatI18nData: {json.dumps(i18n.page_data())} }};"
        "globalThis.document = { documentElement: {} };"
        f"{script}\nconsole.log(JSON.stringify({json.dumps(list(expected))}.map(window.MiningCatI18n.message)));"
    )
    result = subprocess.run(["node", "-"], input=run, capture_output=True, text=True, encoding="utf-8", check=True)
    assert json.loads(result.stdout) == list(expected.values() if language == "fr" else expected)
