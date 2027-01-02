"""The player: its library of videos, their subtitles, and what the card creator takes from them."""

import base64

from flask import Blueprint, jsonify, render_template, request, send_file

from miningcat.application import study_language as studied
from miningcat.application.library import videos
from miningcat.application.mining import comprehension
from miningcat.domain.languages import Language, language_key
from miningcat.infrastructure.downloads.registry import get_handler
from miningcat.interfaces.web.audio_clips import clip_json, requested_encoding
from miningcat.interfaces.web.requests import json_body

bp = Blueprint("player", __name__, url_prefix="/player")

# Matroska is served as WebM: browsers that play Matroska only recognise that type.
_MIMETYPES = {"mkv": "video/webm", "webm": "video/webm", "mov": "video/mp4", "m4v": "video/mp4", "mp4": "video/mp4"}


@bp.get("/")
@bp.get("/<video_id>")
def page(video_id: str | None = None):
    return render_template("player.html", gap_speeds=videos.GAP_SPEEDS, ranges=videos.RANGES)


# Only the videos of the language studied (and those of no known language yet) are in the library.
@bp.get("/api/videos")
def api_videos():
    study = studied.current()
    shown = [video for video in videos.list_videos() if not study or language_key(video["language"]) in (study, "")]
    return jsonify(
        videos=shown,
        downloads=videos.downloads(),
        extensions=list(videos.VIDEO_EXTENSIONS),
        subtitle_extensions=list(videos.SUBTITLE_EXTENSIONS),
    )


# The video is the request's body (not a form): it's written to the library as it arrives.
@bp.post("/api/videos")
def api_import():
    name = request.args.get("name") or ""
    # A video added while studying a language is in that language.
    study = studied.current()
    return jsonify(
        video=videos.import_stream(name, request.stream, language=studied.default_tag(study) if study else None)
    )


@bp.post("/api/videos/url")
def api_import_url():
    body = json_body()
    url = str(body.get("url") or "").strip()
    if not url:
        raise videos.VideoError("Enter a video URL.")
    try:
        get_handler(url)
    except ValueError:
        raise videos.VideoError("This site isn't supported: YouTube, Instagram (Reels) and Bilibili are.")
    try:
        language = Language.from_id(str(body.get("language"))) if body.get("language") else None
    except ValueError:
        raise videos.VideoError(f"Unknown language: {body.get('language')!r}")
    study = studied.current()
    return jsonify(job=videos.start_download(url, language, tag=studied.default_tag(study) if study else None))


@bp.post("/api/downloads/<job_id>/dismiss")
def api_dismiss_download(job_id: str):
    videos.dismiss_download(job_id)
    return jsonify(ok=True)


@bp.get("/api/videos/<video_id>")
def api_video(video_id: str):
    meta = videos.get_meta(video_id)
    return jsonify(
        video=meta,
        audio_tracks=videos.audio_tracks(meta),
        progress=videos.get_progress(video_id),
        prefs=videos.get_prefs(video_id),
    )


# This gives the share of the subtitle words the user knows, and its recommended i+1 lines (see application/mining/comprehension.py).
# Each subtitle line is a sentence, as in the subtitle list.
@bp.get("/api/videos/<video_id>/comprehension")
def api_comprehension(video_id: str):
    meta = videos.get_meta(video_id)
    prefs = videos.get_prefs(video_id)
    language = language_key(prefs.get("language") or meta.get("language") or studied.default_tag(studied.current()))
    tracks = {track["id"]: track for track in meta.get("tracks", [])}
    track_id = prefs.get("primary") if "primary" in prefs else next(iter(tracks), "")
    if not language or track_id not in tracks:
        return jsonify(comprehension=None)
    path = videos.video_folder(video_id) / "comprehension.json"
    lines = lambda: [cue["text"].replace("\n", " ") for cue in videos.cues(video_id, track_id)]
    return jsonify(
        comprehension=comprehension.cached(path, language, [track_id, tracks[track_id].get("sha")], lines, whole=True)
    )


@bp.get("/api/videos/<video_id>/file")
def api_file(video_id: str):
    path = videos.file_path(video_id)
    ext = path.suffix.lower().lstrip(".")
    return send_file(path, mimetype=_MIMETYPES.get(ext), conditional=True, max_age=0)


@bp.get("/api/videos/<video_id>/thumb")
def api_thumb(video_id: str):
    return send_file(videos.thumb_path(video_id), max_age=86400)


@bp.post("/api/videos/<video_id>/delete")
def api_delete(video_id: str):
    videos.delete_video(video_id)
    return jsonify(deleted=True)


# This prepares the video again after another audio track was chosen.
# A `level` ("remux", "encode") is given when the browser can't play what it got.
@bp.post("/api/videos/<video_id>/prepare")
def api_prepare(video_id: str):
    videos.start_prepare(video_id, json_body().get("level"))
    return jsonify(video=videos.get_meta(video_id))


@bp.get("/api/videos/<video_id>/subtitles/<track_id>")
def api_cues(video_id: str, track_id: str):
    return jsonify(cues=videos.cues(video_id, track_id, request.args.get("punctuation", "")))


@bp.post("/api/videos/<video_id>/subtitles")
def api_add_subtitles(video_id: str):
    added, errors = [], []
    for upload in request.files.getlist("files"):
        name = upload.filename or "subtitles"
        try:
            added.append(videos.add_subtitles(video_id, name, upload.read()))
        except videos.VideoError as exc:
            errors.append(f"{name}: {exc}")
    return jsonify(added=added, errors=errors, tracks=videos.get_meta(video_id).get("tracks", []))


# This translates a track into second subtitles in the background, to the language of the settings.
# The video's language is the one chosen in the player, else the one detected.
@bp.post("/api/videos/<video_id>/subtitles/<track_id>/translate")
def api_translate_subtitles(video_id: str, track_id: str):
    meta = videos.get_meta(video_id)
    language = language_key(
        videos.get_prefs(video_id).get("language") or meta.get("language") or studied.default_tag(studied.current())
    )
    return jsonify(translation=videos.start_translation(video_id, track_id, language))


@bp.get("/api/videos/<video_id>/translation")
def api_translation(video_id: str):
    return jsonify(
        translation=videos.translation_state(video_id),
        tracks=videos.get_meta(video_id).get("tracks", []),
        prefs=videos.get_prefs(video_id),
    )


# Auto-align: the track timed on the video's own subtitles (or on `reference`), saved in the prefs.
@bp.post("/api/videos/<video_id>/subtitles/<track_id>/align")
def api_align_subtitles(video_id: str, track_id: str):
    return jsonify(videos.align_track(video_id, track_id, str(json_body().get("reference") or "")))


@bp.post("/api/videos/<video_id>/subtitles/<track_id>/delete")
def api_remove_subtitles(video_id: str, track_id: str):
    return jsonify(tracks=videos.remove_subtitles(video_id, track_id), prefs=videos.get_prefs(video_id))


# A subtitle's audio in the cards' format, as a data URL for the card creator's "Sentence audio".
# With `exact`, the span chosen on the waveform, without the settings' margins; `format` "wav" for the waveform itself.
@bp.post("/api/videos/<video_id>/clip")
def api_clip(video_id: str):
    body = json_body()
    encoding = requested_encoding(body)
    data = videos.clip(video_id, body.get("start"), body.get("end"), exact=bool(body.get("exact")), encoding=encoding)
    return jsonify(clip_json(data, encoding))


# A screenshot for the card creator, as a data URL.
@bp.post("/api/videos/<video_id>/frame")
def api_frame(video_id: str):
    data = videos.frame(video_id, json_body().get("time"))
    return jsonify(data="data:image/jpeg;base64," + base64.b64encode(data).decode("ascii"), name="screenshot.jpg")


@bp.post("/api/videos/<video_id>/progress")
def api_progress(video_id: str):
    return jsonify(videos.save_progress(video_id, json_body().get("time")))


@bp.post("/api/videos/<video_id>/prefs")
def api_prefs(video_id: str):
    return jsonify(videos.save_prefs(video_id, json_body()))


@bp.get("/api/settings")
def api_get_settings():
    return jsonify(videos.get_settings())


@bp.post("/api/settings")
def api_save_settings():
    return jsonify(videos.save_settings(json_body()))
