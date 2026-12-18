"""The audio of a book in the reader: the audio of a conversion (a sentence played, or cut for the card creator, a
chapter read along with it), or a voice reading the book aloud."""

from pathlib import Path

from flask import Blueprint, Response, jsonify, request, send_file

from miningcat.application import activity, anki
from miningcat.application.library import book_audio, book_audiobook, book_speech, books
from miningcat.domain.languages import language_key
from miningcat.interfaces.web.audio_clips import clip_json
from miningcat.interfaces.web.errors import UserError
from miningcat.interfaces.web.requests import json_body

bp = Blueprint("book_audio", __name__, url_prefix="/reader")


def _book_language(book_id: str) -> str:
    return language_key(books.get_prefs(book_id).get("language") or books.get_meta(book_id).get("language"))


def _chapter(value) -> int | None:
    return value if isinstance(value, int) else None


@bp.get("/api/books/<book_id>/audio")
def api_audio_info(book_id: str):
    return jsonify(audio=book_audio.info(book_id))


@bp.post("/api/books/<book_id>/audio/link")
def api_audio_link(book_id: str):
    return jsonify(audio=book_audio.attach_from_output(book_id))


# This section handles an audiobook added from the reader.


@bp.get("/api/books/<book_id>/audiobook")
def api_audiobook_info(book_id: str):
    return jsonify(addition=book_audiobook.addition(book_id), precision=book_audiobook.precisions(book_id))


# The audiobook's files (multipart "files", and "precision") are aligned on the book in the background.
# Their order follows the names they're sent with, their paths in a picked folder (CD1/01.mp3, CD2/01.mp3).
@bp.post("/api/books/<book_id>/audiobook")
def api_audiobook_add(book_id: str):
    folder = book_audiobook.upload_dir(book_id)
    try:
        files, rejected = [], []
        uploads = sorted(
            request.files.getlist("files"), key=lambda upload: book_audiobook.natural_key(upload.filename or "")
        )
        for upload in uploads:
            name = Path(upload.filename or "").name
            if not name or name.startswith(".") or not book_audiobook.is_audio(name):
                rejected.append(upload.filename or "?")
                continue
            path = folder / f"{len(files):03d}" / name  # Two files with the same name are both kept.
            path.parent.mkdir()
            upload.save(path)
            files.append(path)
        if not files:
            left_out = f" (left out: {', '.join(rejected)})" if rejected else ""
            raise UserError("Audio", f"No audio file: add the audiobook's MP3, M4A, M4B... files{left_out}.")
        started = book_audiobook.start(book_id, files, request.form.get("precision"))
    except BaseException:  # The book is free again after a cut upload or nothing to align.
        book_audiobook.abandon(book_id)
        raise
    return jsonify(addition=started, rejected=rejected)


@bp.post("/api/books/<book_id>/audiobook/cancel")
def api_audiobook_cancel(book_id: str):
    book_audiobook.cancel(book_id)
    return jsonify(addition=book_audiobook.addition(book_id))


@bp.post("/api/books/<book_id>/audio/delete")
def api_audio_delete(book_id: str):
    book_audio.remove(book_id)
    return jsonify(audio=None)


@bp.get("/api/books/<book_id>/audio/<int:track>")
def api_audio_track(book_id: str, track: int):
    activity.record("book_audio", _book_language(book_id), book_id, once=True)
    return send_file(book_audio.track_path(book_id, track), conditional=True, max_age=3600)


# Where a sentence is in the audio: {"track", "start", "end", "url"}, or {"found": false}.
@bp.post("/api/books/<book_id>/audio/find")
def api_audio_find(book_id: str):
    body = json_body()
    span = book_audio.find_sentence(
        book_id, str(body.get("sentence") or ""), _chapter(body.get("chapter")), _book_language(book_id)
    )
    if span is None:
        return jsonify(found=False)
    return jsonify(found=True, url=f"/reader/api/books/{book_id}/audio/{span['track']}", **span)


# The sentence's audio cut in the cards' format, as a data URL for the card creator's "Sentence audio".
@bp.post("/api/books/<book_id>/audio/clip")
def api_audio_clip(book_id: str):
    body = json_body()
    span = book_audio.find_sentence(
        book_id, str(body.get("sentence") or ""), _chapter(body.get("chapter")), _book_language(book_id)
    )
    if span is None:
        return jsonify(found=False)
    encoding = anki.card_audio()
    data = book_audio.clip(book_id, span["track"], span["start"], span["end"], encoding)
    return jsonify(found=True, **clip_json(data, encoding), **span)


# The time span of each sentence of a chapter in the audio, to read it along: {"spans": [{track, start, end} | null]}.
@bp.post("/api/books/<book_id>/audio/sync")
def api_audio_sync(book_id: str):
    body = json_body()
    sentences = [str(sentence) for sentence in body.get("sentences") or []]
    chapter = _chapter(body.get("chapter"))
    return jsonify(
        spans=book_audio.sync(book_id, chapter if chapter is not None else -1, sentences, _book_language(book_id))
    )


# This section handles a voice reading the book aloud.


@bp.get("/api/books/<book_id>/speech")
def api_speech_info(book_id: str):
    return jsonify(
        **book_speech.voices(_book_language(book_id)),
        stored=book_speech.stored(book_id),
        generation=book_speech.generation(book_id),
    )


# A sentence read by the voice, as MP3 (kept: the next time it's played at once).
@bp.post("/api/books/<book_id>/speech/sentence")
def api_speech_sentence(book_id: str):
    body = json_body()
    language = _book_language(book_id)
    speech = book_speech.sentence(book_id, language, str(body.get("voice") or ""), str(body.get("text") or ""))
    activity.record("book_audio", language, book_id, once=True)
    response = Response(speech.audio, mimetype="audio/mpeg")
    if speech.notice:
        response.headers["X-MiningCat-Notice"] = speech.notice
    return response


# The chapters given (all of them without any) read ahead of time, in the background.
@bp.post("/api/books/<book_id>/speech/generate")
def api_speech_generate(book_id: str):
    body = json_body()
    chapters = body.get("chapters")
    chapters = [chapter for chapter in chapters if isinstance(chapter, int)] if isinstance(chapters, list) else None
    return jsonify(
        generation=book_speech.generate(book_id, _book_language(book_id), str(body.get("voice") or ""), chapters)
    )


@bp.get("/api/books/<book_id>/speech/generate")
def api_speech_generation(book_id: str):
    return jsonify(generation=book_speech.generation(book_id), stored=book_speech.stored(book_id))


@bp.post("/api/books/<book_id>/speech/generate/cancel")
def api_speech_cancel(book_id: str):
    book_speech.cancel(book_id)
    return jsonify(generation=book_speech.generation(book_id))


@bp.post("/api/books/<book_id>/speech/delete")
def api_speech_delete(book_id: str):
    book_speech.remove(book_id)
    return jsonify(stored=book_speech.stored(book_id))
