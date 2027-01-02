"""Word statuses, script and reading settings, and texts split into words to colour them."""

import time

from flask import Blueprint, Response, jsonify, request

from miningcat.application.mining import dictionaries, preferences, segmentation, word_file, words
from miningcat.domain.languages import CHINESE_LANGUAGES, LANGUAGES
from miningcat.domain.words.forms import READING_SYSTEMS
from miningcat.interfaces.web.errors import UserError
from miningcat.interfaces.web.requests import json_body, study_language

bp = Blueprint("words", __name__)

# A long chapter is a few hundred thousand characters at most.
SEGMENT_MAX_CHARS = 2_000_000


@bp.get("/api/mining/languages")
def api_languages():
    counts = words.counts()
    # A language is studied once it has a dictionary or saved words, and only those get script settings.
    studied = set(counts) | {dictionary["language"] for dictionary in dictionaries.list_dictionaries()}
    return jsonify(
        languages=[
            {
                "id": language_id,
                "name": language_name,
                "chinese": language_id in CHINESE_LANGUAGES,
                "studied": language_id in studied,
            }
            for language_id, language_name in LANGUAGES.items()
        ],
        scripts={lang: preferences.chinese_script_preference(lang) for lang in CHINESE_LANGUAGES},
        readings={language: preferences.reading_system(language) for language in READING_SYSTEMS},
        stroke_orders={language: preferences.stroke_order(language) for language in preferences.STROKE_ORDERS},
        taiwan_readings=preferences.taiwan_readings(),
        counts=counts,
    )


@bp.post("/api/mining/script")
def api_script():
    body = json_body()
    preferences.set_chinese_script_preference(study_language(body.get("language")), str(body.get("script")))
    return jsonify(ok=True)


@bp.post("/api/mining/taiwan-readings")
def api_taiwan_readings():
    preferences.set_taiwan_readings(json_body().get("enabled") is True)
    return jsonify(ok=True)


@bp.post("/api/mining/reading")
def api_reading_system():
    body = json_body()
    preferences.set_reading_system(study_language(body.get("language")), str(body.get("system")))
    return jsonify(ok=True)


@bp.post("/api/mining/stroke-order")
def api_stroke_order():
    body = json_body()
    preferences.set_stroke_order(study_language(body.get("language")), str(body.get("standard")))
    return jsonify(ok=True)


@bp.post("/api/words/status")
def api_word_status():
    body = json_body()
    language = study_language(body.get("language"))
    status = body.get("status")
    result = words.set_status(
        language, body.get("expression", ""), body.get("reading", ""), None if status in (None, "new") else status
    )
    return jsonify(result)


@bp.get("/api/words")
def api_words():
    language = request.args.get("language")
    try:
        limit = int(request.args.get("limit", 500))
    except ValueError:
        raise UserError("Words", "The number of words must be a number.")
    return jsonify(
        words=words.list_words(
            study_language(language) if language else None,
            request.args.get("status") or None,
            limit=max(0, min(limit, 5000)),  # SQLite reads a negative limit as no limit.
            order=request.args.get("order") or "updated",
        )
    )


@bp.get("/api/words/export")
def api_export_words():
    language = study_language(request.args.get("language"))
    filename = f"miningcat_words_{language}_{time.strftime('%Y-%m-%d')}.csv"
    return Response(
        word_file.export_csv(language),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@bp.post("/api/words/import")
def api_import_words():
    text = json_body().get("text")
    if not isinstance(text, str):
        raise UserError("Error", "Expected a text.")
    return jsonify(word_file.import_csv(text))


@bp.post("/api/words/statuses")
def api_word_statuses():
    body = json_body()
    expressions = body.get("expressions") or []
    if not isinstance(expressions, list):
        raise UserError("Error", "Expected a list of words.")
    return jsonify(
        statuses=words.statuses_for(
            study_language(body.get("language")), [str(expression) for expression in expressions[:20000]]
        )
    )


@bp.post("/api/words/segment")
def api_segment():
    body = json_body()
    text = body.get("text")
    if not isinstance(text, str):
        raise UserError("Error", "Expected a text.")
    if len(text) > SEGMENT_MAX_CHARS:
        raise UserError("Error", f"Texts are limited to {SEGMENT_MAX_CHARS} characters.")
    return jsonify(segmentation.colour(study_language(body.get("language")), text))
