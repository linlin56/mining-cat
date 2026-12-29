"""Anki: its setup, the card queue, status sync and .apkg export."""

from flask import Blueprint, jsonify, request, send_file

from miningcat.application import activity, anki
from miningcat.application.anki import goals, reviews, writing, writing_stats
from miningcat.interfaces.web.errors import UserError
from miningcat.interfaces.web.jobs import current_state
from miningcat.interfaces.web.requests import json_body, study_language

bp = Blueprint("cards", __name__)


@bp.get("/api/anki/status")
def api_anki_status():
    return jsonify(anki.status())


# This gives today's reviews in the language's decks, the streak and the heatmap's days, for the home page.
# The streak goes to the Discord status too.
@bp.get("/api/anki/reviews")
def api_anki_reviews():
    summary = reviews.summary(study_language(request.args.get("language")))
    discord = current_state().discord
    if discord is not None and summary.get("connected"):
        discord.streak_changed(summary["streak"])
    elif discord is not None and not summary["linked"]:
        discord.streak_changed(0)
    return jsonify(summary)


# This gives the vocabulary goals of a language (Settings › Goals), and what it takes to reach them (the home page).
@bp.get("/api/goals")
def api_goals():
    return jsonify(goals=goals.get_goals(study_language(request.args.get("language"))))


@bp.post("/api/goals")
def api_add_goal():
    body = json_body()
    language = study_language(body.get("language"))
    goal = goals.add_goal(language, body.get("words"), body.get("by"))
    return jsonify(goal=goal, goals=goals.get_goals(language))


@bp.post("/api/goals/<int:goal_id>/delete")
def api_delete_goal(goal_id: int):
    language = study_language(json_body().get("language"))
    goals.delete_goal(language, goal_id)
    return jsonify(goals=goals.get_goals(language))


# With ?cached=1 this gives the last plan at once, which the home page shows before asking for a new one.
@bp.get("/api/goals/plan")
def api_goal_plan():
    language = study_language(request.args.get("language"))
    return jsonify(goals.cached_summary(language) if request.args.get("cached") else goals.summary(language))


@bp.get("/api/anki/config")
def api_anki_config():
    return jsonify(config=anki.get_config(), card_fields=anki.CARD_FIELDS, audio_formats=anki.AUDIO_FORMATS)


@bp.post("/api/anki/config")
def api_save_anki_config():
    return jsonify(config=anki.save_config(json_body()))


@bp.get("/api/anki/fields")
def api_anki_fields():
    model = request.args.get("model", "")
    language = request.args.get("language")
    fields = anki.model_fields(model)
    return jsonify(
        fields=fields, guess=anki.guess_field_templates(fields, study_language(language) if language else "")
    )


@bp.get("/api/anki/deck-fields")
def api_anki_deck_fields():
    """The fields of the notes of a deck, for the decks whose words' statuses are read."""
    return jsonify(fields=anki.deck_fields(request.args.get("deck", "")))


@bp.post("/api/anki/deck")
def api_anki_deck():
    """Creates MiningCat's deck of a language in Anki."""
    return jsonify(anki.create_deck(study_language(json_body().get("language"))))


@bp.post("/api/anki/note-type")
def api_anki_note_type():
    """Creates (or updates) MiningCat's note type in Anki."""
    return jsonify(anki.update_note_type(study_language(json_body().get("language"))))


@bp.get("/api/anki/writing")
def api_writing_cards():
    """The words that would get a writing card, and where these cards go."""
    return jsonify(writing.plan(study_language(request.args.get("language"))))


# This gives the words and the characters the user can write, for the home page.
@bp.get("/api/anki/writing/stats")
def api_writing_stats():
    return jsonify(writing_stats.summary(study_language(request.args.get("language"))))


# These choices are shown with Anki closed too, which the plan needs open.
@bp.get("/api/anki/writing/settings")
def api_writing_settings():
    return jsonify(writing.settings_of(study_language(request.args.get("language"))))


def _writing_choices() -> tuple[str, str, bool, bool]:
    body = json_body()
    language = study_language(body.get("language"))
    return language, str(body.get("deck") or ""), body.get("follow") is True, body.get("basic_hanja") is True


@bp.post("/api/anki/writing/settings")
def api_save_writing_settings():
    return jsonify(writing.save_settings(*_writing_choices()))


@bp.post("/api/anki/writing/install")
def api_install_writing_cards():
    return jsonify(writing.install(*_writing_choices()))


# The page sends the notes of the plan in batches, which gives it the progress.
@bp.post("/api/anki/writing/cards")
def api_add_writing_cards():
    body = json_body()
    note_ids = [int(note_id) for note_id in body.get("notes") or []]
    return jsonify(writing.add_cards(study_language(body.get("language")), note_ids))


@bp.post("/api/anki/sync")
def api_anki_sync():
    return jsonify(anki.sync())


# The home page's sync: the word statuses only, the waiting cards stay waiting. {"skipped": true} when one was just made.
@bp.post("/api/anki/auto-sync")
def api_anki_auto_sync():
    return jsonify(anki.auto_sync())


# The words whose Anki note was deleted: the user says which ones they know.
@bp.get("/api/anki/deleted-words")
def api_deleted_words():
    return jsonify(words=anki.deleted_words(study_language(request.args.get("language"))))


@bp.post("/api/anki/deleted-words")
def api_settle_deleted_words():
    body = json_body()
    language = study_language(body.get("language"))
    ids = lambda key: [str(card_id) for card_id in body.get(key) or []]
    anki.settle_deleted_words(language, ids("shown"), ids("known"))
    return jsonify(words=anki.deleted_words(language))


@bp.post("/api/cards")
def api_create_card():
    body = json_body()
    card = anki.create_card(
        study_language(body.get("language")),
        body.get("fields") or {},
        body.get("media") or {},
        str(body.get("tags") or ""),
        send=body.get("send", True) is not False,
        key_reading=str(body.get("key_reading") or ""),
    )
    activity.record_card(card, str(body.get("origin") or ""), body.get("recommended") is True)
    return jsonify(card=card)


@bp.get("/api/cards")
def api_cards():
    language = request.args.get("language")
    return jsonify(
        cards=anki.list_cards(
            request.args.get("status") or None, language=study_language(language) if language else None
        )
    )


# The side menu shows this count on every page, so the cards themselves are not read.
@bp.get("/api/cards/waiting")
def api_waiting_cards():
    return jsonify(count=anki.count_waiting(study_language(request.args.get("language"))))


@bp.post("/api/cards/<int:card_id>/send")
def api_send_card(card_id: int):
    return jsonify(card=anki.send_card(card_id))


@bp.post("/api/cards/send-pending")
def api_send_pending():
    language = json_body().get("language")
    return jsonify(anki.send_pending(study_language(language) if language else None))


@bp.post("/api/cards/<int:card_id>/delete")
def api_delete_card(card_id: int):
    anki.delete_card(card_id)
    return jsonify(deleted=True)


@bp.post("/api/cards/export")
def api_export_cards():
    body = json_body()
    ids = [int(card_id) for card_id in body.get("ids") or []]
    language = study_language(body["language"]) if body.get("language") and not ids else None
    export = anki.export_apkg(ids, language=language)
    response = send_file(
        export.path, as_attachment=True, download_name=export.path.name, mimetype="application/octet-stream"
    )
    # The answer is the file itself, so a header tells how many cards it lacks.
    response.headers["X-MiningCat-Left-Out"] = str(export.left_out)
    return response


@bp.get("/api/cards/media/<path:name>")
def api_card_media(name: str):
    base = anki.card_media_dir().resolve()
    path = (base / name).resolve()
    if not path.is_relative_to(base) or not path.is_file():
        raise UserError("Error", "No such file.", 404)
    return send_file(path)
