"""The Video game / Screen share source of the converter: the window and areas saved in sources/game_ocr.json (window
list, a fresh capture for the area picker), and the capture run as a job."""

import io
import threading

from flask import Blueprint, jsonify, request, send_file

from miningcat.application import i18n
from miningcat.application.converter import options
from miningcat.application.converter.jobs import Job
from miningcat.application.converter.progress import ProgressListener
from miningcat.application.game_ocr import line_audio, profiles
from miningcat.application.game_ocr.capture_process import GameCaptureProcess
from miningcat.application.game_ocr.session import crop_region, open_saved_window
from miningcat.application.game_ocr.settings import GameOcrSettings
from miningcat.domain.languages import Language
from miningcat.domain.ocr.regions import FULL_REGION, Region, valid_region
from miningcat.domain.text import name_replacements
from miningcat.infrastructure import capture
from miningcat.infrastructure.capture import android, webcam_audio
from miningcat.infrastructure.capture.airplay import NAME as AIRPLAY_NAME
from miningcat.infrastructure.capture.airplay import backend as airplay
from miningcat.infrastructure.capture.android import backend as android_backend
from miningcat.infrastructure.capture.android.adb import Adb
from miningcat.infrastructure.hotkeys import DEFAULT_HOTKEY, HOTKEYS
from miningcat.infrastructure.system import components, desktop
from miningcat.interfaces.game_page.address import page_url
from miningcat.interfaces.web.audio_clips import clip_json, requested_encoding
from miningcat.interfaces.web.errors import UserError
from miningcat.interfaces.web.jobs import AppState, JobBusyError, current_state
from miningcat.interfaces.web.requests import converter_language, json_body

bp = Blueprint("game", __name__, url_prefix="/api/game")

AREAS = ("screenshot", "text")
# The screenshots of a folder the areas are selected on: its newest ones, to browse.
PREVIEW_SHOTS = 12


def _error(message: str, status: int = 400) -> UserError:
    return UserError("Screen capture", message, status)


# Settings saved for another OS (file copied over?) can't be restored here: start from scratch.
def load_settings() -> GameOcrSettings:
    settings = GameOcrSettings.load()
    if settings.backend is not None and capture.source_info(settings.backend) is None:
        return GameOcrSettings()
    return settings


# The capture source asked for (a window backend or the webcams, see capture.sources()), the OS's windows by default.
def _source(source_id: str | None) -> capture.BackendInfo:
    info = (
        capture.source_info(source_id) if source_id else (capture.backend_info() or next(iter(capture.sources()), None))
    )
    if info is None:
        raise _error(f"Unknown capture source: {source_id!r}")
    return info


def _release_android(settings: GameOcrSettings) -> None:
    """Another source than Android selected: the device mirrored until now gets its screen and sound back."""
    if settings.backend != capture.ANDROID.id:
        android_backend.release()


def _check_unlocked() -> None:
    if current_state().game_capture is not None:
        raise _error("Stop the capture before changing the selection.", 409)


def _region(value) -> Region:
    try:
        return valid_region(value)
    except TypeError, ValueError:
        raise _error("The selected area is invalid.")


def describe(settings: GameOcrSettings) -> dict:
    return {
        "source": settings.backend,
        "window_label": settings.window_label,
        "has_window": settings.has_window,
        "screenshot_region": list(settings.screenshot_region) if settings.screenshot_region else None,
        "text_region": list(settings.text_region) if settings.text_region else None,
        "hotkey": settings.hotkey if settings.hotkey in HOTKEYS else DEFAULT_HOTKEY,
        "freeze_hotkey": settings.freeze_hotkey if settings.freeze_hotkey in HOTKEYS else "",
        "continuous": settings.continuous,
        "source_name": settings.source_name,
        "record_audio": settings.record_audio,
        # A camera's sound comes from an audio input, chosen with it (see webcam_audio.py).
        "audio_input": (settings.backend_state.get("audio") or {}).get("label")
        if settings.backend == capture.WEBCAM.id
        else None,
        # Where an Android device's sound plays while it's mirrored.
        "sound": settings.backend_state.get("sound") or android.SOUND_DEVICE
        if settings.backend == capture.ANDROID.id
        else None,
        "is_ready": settings.is_ready,
        "profile": settings.profile,
        # These are the names replaced in the lines, each with its replacement.
        "replacements": [
            {"name": name, "replacement": replacement} for name, replacement in settings.replacements.items()
        ],
        "language": settings.language,
        "convert": settings.convert,
    }


# The AirPlay receiver and the Android mirroring are components (components.py), offered by the panel before the device is picked.
_COMPONENTS = {capture.AIRPLAY.id: components.AIRPLAY, capture.ANDROID.id: components.ANDROID}

# The capture source labels shown in the panel, translated (the source ids stay the identifiers).
# Labels absent from this mapping (macOS, Windows, iPhone / iPad (AirPlay)) read the same in every language.
_SOURCE_LABEL_KEYS = {
    "Linux (Tested on Ubuntu, Wayland)": "tools_games.source_linux",
    "Webcam / capture card": "tools_games.source_webcam",
    "Android (via USB or Wi-Fi)": "tools_games.source_android",
    "Folder of screenshots": "tools_games.source_folder",
}


def _source_label(label: str) -> str:
    key = _SOURCE_LABEL_KEYS.get(label)
    return i18n.translate(key) if key else label


def _installed(source: capture.BackendInfo) -> bool:
    return source.id not in _COMPONENTS or components.installed(_COMPONENTS[source.id])


@bp.get("/state")
def api_state():
    info = capture.backend_info()
    sources = capture.sources()
    return jsonify(
        language_tag=current_state().game_language,
        supported=bool(sources),
        backend_label=_source_label(info.label) if info else i18n.translate("tools_games.not_supported_os"),
        sources=[
            {
                "id": source.id,
                "label": (
                    _source_label(source.label)
                    if source in capture.DEVICES
                    else i18n.translate("tools_games.source_window", label=_source_label(source.label))
                ),
                "webcam": source.id == capture.WEBCAM.id,
                "airplay": source.id == capture.AIRPLAY.id,
                "android": source.id == capture.ANDROID.id,
                "folder": source.id == capture.FOLDER.id,
                "records_audio": source.records_audio,
                "installed": _installed(source),
            }
            for source in sources
        ],
        hotkeys=list(HOTKEYS),
        # These are the pronouns offered to replace the names, by language id.
        pronouns={key: list(values) for key, values in name_replacements.PRONOUNS.items()},
        page_url=page_url(),
        running=current_state().game_capture is not None,
        settings=describe(load_settings()),
        profiles=profiles.listing(),
    )


# This lists the windows or cameras of the `source` query parameter.
# Cameras come with the audio inputs that can record their sound (`audio_inputs`), and the probable own one (`audio`).
# Backends with a system picker (Wayland portal) list no windows, since the OS asks the user on select.
@bp.get("/windows")
def api_windows():
    info = _source(request.args.get("source"))
    backend = capture.create_source(info.id)
    try:
        if backend.has_system_picker:
            return jsonify(system_picker=True, windows=[])
        if info.id == capture.ANDROID.id:
            return _android_windows(backend)
        windows = [{"id": listed.id, "label": listed.label} for listed in backend.list_windows()]
        if info.id != capture.WEBCAM.id:
            return jsonify(system_picker=False, windows=windows)
        inputs = backend.audio_inputs()
        for window in windows:
            match = webcam_audio.suggested(window["id"], window["label"], inputs)
            window["audio"] = match.id if match else None
    finally:
        backend.close()
    return jsonify(
        system_picker=False,
        windows=windows,
        audio_inputs=[{"id": audio_input.id, "label": audio_input.label} for audio_input in inputs],
    )


# This lists the Android devices with where their sound plays.
# When adb can't list them, its message comes with no device, and the dialog still opens to pair one over the Wi-Fi.
def _android_windows(backend: capture.CaptureBackend):
    settings = load_settings()
    sound = (
        settings.backend_state.get("sound") if settings.backend == capture.ANDROID.id else None
    ) or android.SOUND_DEVICE
    try:
        windows = [{"id": window.id, "label": window.label} for window in backend.list_windows()]
    except capture.CaptureError as exc:
        return jsonify(system_picker=False, windows=[], sound=sound, error=str(exc))
    return jsonify(system_picker=False, windows=windows, sound=sound)


# The body is {"source": capture source id, "id": window id from /windows, "leave_profile": for another game}.
# The id is ignored with a system picker, whose dialog blocks until the user answers.
@bp.post("/window")
def api_select_window():
    _check_unlocked()
    body = json_body()
    info = _source(body.get("source"))
    backend = capture.create_source(info.id)
    with backend:
        if backend.has_system_picker:
            backend.select_window()
        else:
            window_id = body.get("id")
            window = next((listed for listed in backend.list_windows() if listed.id == window_id), None)
            if window is None:
                raise _error("This window is gone: refresh the list and pick it again.")
            backend.select_window(window)
            if info.id == capture.WEBCAM.id and "audio" in body:
                backend.select_audio(body["audio"])
            if info.id == capture.ANDROID.id and "sound" in body:
                backend.select_sound(body["sound"])
        settings = load_settings()
        if body.get("leave_profile"):
            settings.leave_profile()
        settings.set_window(info.id, backend.state, backend.window_label)
        settings.save()
    _release_android(settings)
    return jsonify(settings=describe(settings))


# A folder of screenshots, asked for with the system's folder picker, on this computer (the request waits for the user).
# Body: {"leave_profile"}, as for /window.
# Answers {cancelled: true} when no folder was chosen.
@bp.post("/folder")
def api_select_folder():
    _check_unlocked()
    body = json_body()
    try:
        path = desktop.pick_folder("Folder of the screenshots to read")
    except desktop.FolderPickerError as exc:
        raise _error(str(exc))
    if path is None:
        return jsonify(cancelled=True, settings=describe(load_settings()))
    with capture.create_source(capture.FOLDER.id) as backend:
        backend.select_folder(str(path))
        settings = load_settings()
        if body.get("leave_profile"):
            settings.leave_profile()
        settings.set_window(capture.FOLDER.id, backend.state, backend.window_label)
        settings.save()
    _release_android(settings)
    return jsonify(settings=describe(settings))


# Grabs a fresh frame of the saved window for the area picker (several screenshots of a folder): the whole capture for the screenshot area, the screenshot area for the text area (which is relative to it).
@bp.post("/frame")
def api_frame():
    _check_unlocked()
    area = json_body().get("area")
    if area not in AREAS:
        raise _error(f"Unknown area: {area!r}")
    settings = load_settings()
    with open_saved_window(settings) as backend:
        frames = backend.grab_frames(PREVIEW_SHOTS)
    if area == "text":
        frames = [crop_region(frame, settings.screenshot_region) for frame in frames]
        region = settings.text_region
    else:
        region = settings.screenshot_region
    previews = current_state().game_frame
    previews["data"] = [_jpeg(frame) for frame in frames]
    previews["version"] += 1
    return jsonify(
        frames=[f"/api/game/frame/{index}.jpg?v={previews['version']}" for index in range(len(frames))],
        width=frames[0].width,
        height=frames[0].height,
        region=list(region or FULL_REGION),
        settings=describe(settings),
    )


def _jpeg(frame) -> bytes:
    buf = io.BytesIO()
    frame.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


@bp.get("/frame/<int:index>.jpg")
def api_frame_image(index: int):
    data = current_state().game_frame["data"]
    if index >= len(data):
        return jsonify(error="No frame captured yet"), 404
    return send_file(io.BytesIO(data[index]), mimetype="image/jpeg", max_age=0)


@bp.post("/area")
def api_area():
    _check_unlocked()
    body = json_body()
    area = body.get("area")
    if area not in AREAS:
        raise _error(f"Unknown area: {area!r}")
    region = _region(body.get("region"))
    settings = load_settings()
    if not settings.has_window:
        raise _error("Select the game window first.")
    if area == "screenshot":
        settings.set_screenshot_region(region)
    else:
        settings.text_region = region
    settings.save()
    return jsonify(settings=describe(settings))


# This sets how captures are triggered, by the capture key or when the text changes, and whether the sound is recorded.
# The choice is remembered for next time.
@bp.post("/trigger")
def api_trigger():
    _check_unlocked()
    body = json_body()
    settings = load_settings()
    if body.get("hotkey") in HOTKEYS:
        settings.hotkey = body["hotkey"]
    if body.get("freeze_hotkey") in ("", *HOTKEYS):
        settings.freeze_hotkey = body["freeze_hotkey"]
    if "continuous" in body:
        settings.continuous = bool(body["continuous"])
    if "record_audio" in body:
        settings.record_audio = bool(body["record_audio"])
    settings.save()
    return jsonify(settings=describe(settings))


# The names replaced in the lines: body {"replacements": [{"name", "replacement"}]}.
# Kept in the profile in use.
@bp.post("/replacements")
def api_replacements():
    _check_unlocked()
    settings = load_settings()
    settings.replacements = name_replacements.cleaned(json_body().get("replacements"))
    settings.save()
    return jsonify(settings=describe(settings))


# The card creator's Source field. Can change while capturing: the page reads it again when it gets the focus back.
@bp.post("/source-name")
def api_source_name():
    settings = load_settings()
    settings.source_name = str(json_body().get("source_name") or "").strip()
    settings.save()
    discord = current_state().discord
    if discord is not None:
        discord.game_renamed(settings.source_name)
    return jsonify(settings=describe(settings))


# The phone mirroring is asked again until there's one, since phones only list MiningCat while its AirPlay receiver runs.
# Started here rather than by the capture, it stays when the capture stops, and it stops with MiningCat.
@bp.post("/phone")
def api_phone():
    status = airplay.ensure_service()
    ready = bool(status.get("device") and status.get("frames")) and not status.get("idle")
    return jsonify(ready=ready, device=status.get("device"), receiver=AIRPLAY_NAME)


# This pairs an Android device over the Wi-Fi, with a body of {"address": its IP and port, "code": its 6-digit code}.
# Both come from Developer options › Wireless debugging › Pair device with pairing code.
@bp.post("/android/pair")
def api_android_pair():
    if not components.installed(components.ANDROID):
        raise _error("Install the Android component first (Settings › Components).")
    body = json_body()
    adb = Adb()  # Its errors are CaptureErrors, shown as they are (errors.py).
    adb.pair(str(body.get("address") or ""), str(body.get("code") or ""))
    adb.connect_paired()
    return jsonify(paired=True)


# This section handles the profiles, one per game, and each answer has the profiles and the settings.


def _profiles(settings: GameOcrSettings):
    discord = current_state().discord
    if discord is not None:
        discord.game_renamed(settings.source_name)
    return jsonify(profiles=profiles.listing(), settings=describe(settings))


# Body: {"name", "language", "convert"}: a profile of the current selection.
@bp.post("/profiles")
def api_create_profile():
    _check_unlocked()
    body = json_body()
    settings = load_settings()
    if body.get("language"):
        settings.language = converter_language(body["language"]).id
        settings.convert = str(body.get("convert") or "")
    try:
        return _profiles(profiles.create(body.get("name"), settings))
    except profiles.ProfileError as exc:
        raise _error(str(exc))


# Body: {"id"}, "" to go on without a profile (what it captures stays selected, its changes aren't kept in it any more).
@bp.post("/profiles/select")
def api_select_profile():
    _check_unlocked()
    profile_id = str(json_body().get("id") or "")
    settings = load_settings()
    if profile_id:
        try:
            settings = profiles.settings_of(profile_id, settings)
        except profiles.ProfileError as exc:
            raise _error(str(exc), 404)
        if settings.backend is not None and capture.source_info(settings.backend) is None:
            raise _error("This profile was made on another system: what it captures doesn't exist on this one.")
    settings.profile = profile_id
    settings.save()
    _release_android(settings)
    return _profiles(settings)


@bp.post("/profiles/rename")
def api_rename_profile():
    body = json_body()
    try:
        profiles.rename(str(body.get("id") or ""), body.get("name"))
    except profiles.ProfileError as exc:
        raise _error(str(exc))
    return _profiles(load_settings())


@bp.post("/profiles/delete")
def api_delete_profile():
    _check_unlocked()
    try:
        profiles.delete(str(json_body().get("id") or ""))
    except profiles.ProfileError as exc:
        raise _error(str(exc), 404)
    return _profiles(load_settings())


class GameCaptureJob(Job):
    """Runs `python -m miningcat game serve` until it exits (Stop button, or error), its output in the job's log."""

    kind = "game"

    def __init__(self, state: AppState, language: Language, process: GameCaptureProcess):
        self.state, self.language, self.process = state, language, process

    def run(self, listener: ProgressListener) -> None:
        exited = threading.Event()
        codes: list[int] = []

        def on_exit(returncode: int) -> None:
            codes.append(returncode)
            exited.set()

        try:
            # The /game/ page of MiningCat replaces the capture server's own page (opened by the web GUI).
            self.state.game_language = self.language.profile.tag
            self.state.game_capture = self.process
            self.process.start(listener.log, on_exit)
            listener.status("Capturing - the page opens in your browser", 100)
            exited.wait()
            listener.log(f"\nCapture stopped (code {codes[0]}).\n")
            listener.status("Capture stopped", 0)
        finally:
            self.state.game_capture = None
            self.state.game_language = None


@bp.post("/start")
def api_start():
    body = json_body()
    lang = converter_language(body.get("language"))
    settings = load_settings()
    if not capture.sources():
        raise UserError("Not supported", "Video game / screen share capture isn't supported on this OS yet.")
    if not settings.is_ready:
        raise UserError("Missing selection", "Select the game window and its text area first.")
    settings.language, settings.convert = lang.id, str(body.get("convert") or "")
    settings.save()
    state = current_state()
    process = GameCaptureProcess(
        lang,
        options.convert_target(body.get("convert"), lang),
        continuous=settings.continuous,
        hotkey=settings.hotkey if settings.hotkey in HOTKEYS else DEFAULT_HOTKEY,
        open_browser=False,
        record_audio=settings.record_audio,
        freeze_hotkey=settings.freeze_hotkey if settings.freeze_hotkey in HOTKEYS else "",
    )
    try:
        state.start_job(GameCaptureJob(state, lang, process))
    except JobBusyError as exc:
        raise UserError("Busy", str(exc), 409)
    return jsonify(started=True)


@bp.post("/stop")
def api_stop():
    process = current_state().game_capture
    if process is not None:
        threading.Thread(target=process.stop, daemon=True).start()
    return jsonify(stopping=process is not None)


def _capture_url() -> str:
    if current_state().game_capture is None:
        raise _error("The capture isn't running any more: its sound is gone.", 409)
    return page_url()


# The clip of a capture's line: {id, duration, start, end}, its line's span in it (s). A word of it was looked up.
@bp.post("/audio/<capture_id>/info")
def api_audio_info(capture_id: str):
    return jsonify(line_audio.info(_capture_url(), capture_id))


# A span of a capture's clip as a data URL for the card creator: in the cards' format, `format` "wav" for the waveform.
@bp.post("/audio/<capture_id>")
def api_audio(capture_id: str):
    body = json_body()
    encoding = requested_encoding(body)
    data = line_audio.clip(_capture_url(), capture_id, body.get("start"), body.get("end"), encoding)
    return jsonify(clip_json(data, encoding))
