"""Dictionaries: lookups, imports and settings, and the frequency lists of each language."""

import tempfile
from pathlib import Path

from flask import Blueprint, jsonify, request, send_file

from miningcat.application import activity
from miningcat.application import study_language as studied
from miningcat.application.mining import dictionaries, frequency, lookup, next_words, words
from miningcat.application.mining.dictionaries import recommended
from miningcat.domain.languages import LANGUAGES, same_family
from miningcat.domain.text.readings import reading_match
from miningcat.interfaces.web.errors import UserError
from miningcat.interfaces.web.requests import json_body, study_language

bp = Blueprint("dictionaries", __name__)


@bp.post("/api/dict/lookup")
def api_lookup():
    body = json_body()
    text = str(body.get("text") or "")[:200]
    language = study_language(body.get("language"))
    # A known reading (a CSV's pinyin column) picks the entry of that pronunciation (還 huán, not hái).
    wanted = str(body.get("reading") or "").strip()[:100]
    # An exact lookup takes the text selected in the page, giving an entry even when no dictionary has it.
    result = lookup.lookup_selection(language, text) if body.get("exact") else lookup.lookup(language, text)
    if result["entries"]:
        activity.record("lookup", language)
    ranker = frequency.Ranker(language)
    for entry in result["entries"]:
        entry["display_reading"] = words.display_reading(language, entry["expression"], entry.get("reading") or "")
        taiwan = entry.get("taiwan_reading")
        if taiwan and taiwan["replaced"]:  # The dictionaries' reading is struck through in the popup.
            taiwan["display_replaced"] = words.display_reading(language, entry["expression"], taiwan["replaced"])
        # This is the combined rank in the language's frequency lists, shown in the popup and the card creator.
        entry["frequency_rank"] = ranker.rank(entry["expression"], entry.get("form") or "")
        if wanted:
            entry["reading_match"] = reading_match(wanted, entry.get("reading") or "", language)
    result["frequency"] = ranker.frontier
    # This is what the popup shows of each dictionary, and what the card creator takes (Settings › Dictionaries).
    definitions = [found for entry in result["entries"] for found in entry.get("definitions") or ()]
    shown = dictionaries.displays({found["dict_id"] for found in definitions})
    for definition in definitions:
        definition["display"] = shown[definition["dict_id"]]
    return jsonify(result)


@bp.get("/api/dict/strokes")
def api_strokes():
    """The strokes a character's sheet draws: {"data", "credit"}, or {} without a stroke order for it."""
    character = request.args.get("character", "")
    if len(character) != 1:
        raise UserError("Stroke order", "One character, please.")
    return jsonify(lookup.stroke_order(study_language(request.args.get("language")), character) or {})


@bp.get("/api/frequency/lists")
def api_frequency_lists():
    language = study_language(request.args.get("language"))
    chosen = [ref["id"] for ref in frequency.references(language)]
    return jsonify(
        lists=frequency.lists(language),
        chosen=chosen,
        frontier=frequency.frontier(language),
        limit_base=frequency.LIMIT_BASE,
        limit_per_known_word=frequency.LIMIT_PER_KNOWN_WORD,
    )


@bp.get("/api/frequency/next")
def api_next_words():
    """The most frequent words of the language's frequency lists that the user doesn't have yet."""
    language = study_language(request.args.get("language"))
    try:
        count = int(request.args.get("count") or next_words.DEFAULT_COUNT)
    except ValueError:
        raise UserError("Next words", "The number of words must be a number.")
    return jsonify(next_words.next_words(language, count))


@bp.post("/api/frequency/list")
def api_choose_frequency_list():
    body = json_body()
    language = study_language(body.get("language"))
    try:
        # These lists are combined for the recommendations, and none recommends every i+1 sentence.
        frequency.choose(language, [int(list_id) for list_id in body.get("ids") or []])
    except (ValueError, TypeError) as exc:
        raise UserError("Frequency list", str(exc))
    return jsonify(frontier=frequency.frontier(language))


@bp.get("/api/dict")
def api_dictionaries():
    listed = dictionaries.list_dictionaries()
    shown = dictionaries.displays([dictionary["id"] for dictionary in listed])
    return jsonify(
        dictionaries=[{**dictionary, "display": shown[dictionary["id"]]} for dictionary in listed],
        parts=dictionaries.PARTS,
    )


# What the popup shows of a dictionary's definitions, and what the card creator puts in the card by default.
@bp.post("/api/dict/<int:dict_id>/display")
def api_dictionary_display(dict_id: int):
    body = json_body()
    return jsonify(display=dictionaries.set_display(dict_id, popup=body.get("popup"), card=body.get("card")))


@bp.post("/api/dict/import")
def api_import_dictionary():
    upload = request.files.get("file")
    if upload is None or not upload.filename:
        raise UserError("Error", "Choose a dictionary file (.zip), or a frequency list (.json, .txt).")
    # Dictionaries are imported for the language studied, unless the request names another.
    language = request.form.get("language") or studied.current() or ""
    if language and language not in LANGUAGES:
        raise UserError("Error", f"Unknown language: {language}")
    suffix = Path(upload.filename).suffix.lower()
    suffix = suffix if suffix in dictionaries.FREQUENCY_LIST_SUFFIXES else ".zip"
    tmp = Path(tempfile.mkstemp(suffix=suffix, prefix="miningcat-dict-")[1])
    upload.save(tmp)
    try:
        info = dictionaries.inspect(tmp, upload.filename)
    except dictionaries.DictionaryError:
        tmp.unlink(missing_ok=True)
        raise
    if language and info["language"] and not same_family(info["language"], language):
        tmp.unlink(missing_ok=True)
        found = LANGUAGES.get(info["language"], info["language"])
        raise UserError(
            "Wrong language",
            f"“{info['title']}” looks like a {found} dictionary, not a {LANGUAGES[language]} "
            f"one. To import it, choose {found} on the home page first.",
        )
    if not language and not info["language"]:
        tmp.unlink(missing_ok=True)
        raise UserError(
            "Error",
            f"Couldn't tell which language “{info['title']}” is for: choose it in the list and import it again.",
        )
    job = dictionaries.start_import(tmp, language, upload.filename)
    return jsonify(job=job, title=info["title"], language=language or info["language"])


@bp.get("/api/dict/recommended")
def api_recommended_dictionaries():
    """The dictionaries and frequency lists of the language that MiningCat installs in one click."""
    return jsonify(sources=recommended.sources(study_language(request.args.get("language"))))


@bp.post("/api/dict/recommended/install")
def api_install_recommended_dictionary():
    """Downloads and imports one of them in the background: the job is followed as an import's."""
    body = json_body()
    job = recommended.start_install(str(body.get("id") or ""), study_language(body.get("language")))
    return jsonify(job=job)


@bp.get("/api/dict/import/<job_id>")
def api_import_status(job_id: str):
    job = dictionaries.job_status(job_id)
    if job is None:
        raise UserError("Error", "Unknown import.", 404)
    return jsonify(job)


@bp.post("/api/dict/<int:dict_id>")
def api_update_dictionary(dict_id: int):
    body = json_body()
    return jsonify(
        dictionaries.update_dictionary(
            dict_id,
            enabled=body.get("enabled") if "enabled" in body else None,
            language=body.get("language") if "language" in body else None,
        )
    )


@bp.post("/api/dict/reorder")
def api_reorder_dictionaries():
    ids = json_body().get("ids")
    if not isinstance(ids, list):
        raise UserError("Error", "Expected a list of dictionary ids.")
    dictionaries.reorder([int(dictionary_id) for dictionary_id in ids])
    return jsonify(ok=True)


@bp.post("/api/dict/<int:dict_id>/delete")
def api_delete_dictionary(dict_id: int):
    dictionaries.delete_dictionary(dict_id)
    return jsonify(deleted=True)


@bp.get("/api/dict/<int:dict_id>/media/<path:ref>")
def api_dictionary_media(dict_id: int, ref: str):
    return send_file(dictionaries.media_path(dict_id, ref), max_age=86400)
