import sys
from collections.abc import Callable

from miningcat.application.game_ocr.settings import GameOcrSettings
from miningcat.domain.languages import Language
from miningcat.infrastructure import capture
from miningcat.infrastructure.capture import CaptureBackend, CaptureError, WindowInfo


def choose_window(windows: list[WindowInfo], query: str | None, ask: Callable[[str], str] = input) -> WindowInfo:
    if not windows:
        raise CaptureError("No capturable window found: is the game open (and not minimized)?")
    if query:
        needle = query.lower()
        matches = [listed for listed in windows if needle in listed.label.lower()]
        if not matches:
            raise CaptureError(
                f"No window matches '{query}'. Open windows:\n" + "\n".join(f"  {listed.label}" for listed in windows)
            )
        return matches[0]
    for number, window in enumerate(windows, 1):
        print(f"  {number:2d}. {window.label}")
    while True:
        answer = ask(f"Window number [1-{len(windows)}]: ").strip()
        if answer.isdigit() and 1 <= int(answer) <= len(windows):
            return windows[int(answer) - 1]
        print("  Invalid choice.")


# This asks for the game window, through the OS dialog (Wayland portal) or from a list MiningCat prints.
# The `source_id` is the backend's id in capture.sources(), by default the OS's window backend.
def select_window(
    backend: CaptureBackend, settings: GameOcrSettings, query: str | None = None, source_id: str | None = None
) -> None:
    source_id = source_id or capture.backend_info().id
    if backend.has_system_picker:
        print("A system dialog will ask which window to share: pick the game window.", flush=True)
        backend.select_window()
    else:
        backend.select_window(choose_window(backend.list_windows(), query))
    settings.set_window(source_id, backend.state, backend.window_label)
    settings.save()
    kind = {capture.WEBCAM.id: "Camera", capture.ANDROID.id: "Device"}.get(source_id, "Window")
    print(f"{kind}: {settings.window_label}")
    if source_id == capture.WEBCAM.id:
        audio = getattr(backend, "audio_input", None)
        print(f"Sound:  {audio.label if audio else 'none found for this camera (the GUI picker can choose one)'}")


# Asks the user to select the screenshot and text areas, and saves them in the settings.
def select_areas(backend: CaptureBackend, settings: GameOcrSettings) -> bool:
    from miningcat.application.game_ocr.session import crop_region
    from miningcat.interfaces.cli.area_picker import SCREENSHOT_AREA_TITLE, TEXT_AREA_TITLE, pick_region

    frame = backend.grab_frame()
    screenshot_region = pick_region(frame, SCREENSHOT_AREA_TITLE, initial_region=settings.screenshot_region)
    if screenshot_region is None:
        return False
    settings.set_screenshot_region(screenshot_region)
    text_region = pick_region(
        crop_region(frame, screenshot_region),
        TEXT_AREA_TITLE,
        initial_region=settings.text_region,
    )
    if text_region is None:
        settings.save()
        return False
    settings.text_region = text_region
    settings.save()
    print(f"Screenshot area: {tuple(round(value, 3) for value in screenshot_region)}")
    print(f"Text area:       {tuple(round(value, 3) for value in text_region)}")
    return True


# `webcam`: capture a webcam / capture card instead of a window; `android`: an Android device (see capture/android/).
def setup(
    window_query: str | None = None, areas_only: bool = False, webcam: bool = False, android: bool = False
) -> None:
    from miningcat.application.game_ocr.session import open_saved_window

    settings = GameOcrSettings.load()
    info = capture.WEBCAM if webcam else capture.ANDROID if android else capture.backend_info()
    print(f"Capture backend: {info.label if info else sys.platform + ' (unsupported)'}")
    if areas_only:
        backend = open_saved_window(settings)
    else:
        backend = capture.create_source(info.id) if webcam or android else capture.create_backend()
    with backend:
        if not areas_only:
            select_window(backend, settings, window_query, info.id)
        if not select_areas(backend, settings):
            sys.exit("Selection cancelled.")
    print("Done. Now run: python -m miningcat game serve")


# This starts the recorder of the window's sound, or returns None when the source can't record it or it fails.
# The capture then goes on without the sound, and the log explains why.
def start_recorder(backend: CaptureBackend):
    try:
        recorder = backend.audio_recorder()
        if recorder is None:
            return None
        recorder.start()
    except Exception as exc:
        print(f"Sound:     not recorded ({exc})", flush=True)
        return None
    print("Sound:     recorded, for the lines' audio on the cards", flush=True)
    return recorder


def serve(
    language: Language,
    convert_target: str | None = None,
    port: int | None = None,
    auto: bool = False,
    hotkey: str | None = None,
    interval: float | None = None,
    join: bool = True,
    open_browser: bool = True,
    record_audio: bool = True,
    freeze_hotkey: str | None = None,
) -> None:
    from miningcat.application.game_ocr.capture_audio import CaptureAudio
    from miningcat.application.game_ocr.session import GameOcrSession, open_saved_window
    from miningcat.infrastructure.hotkeys import HotkeyError, create_hotkey
    from miningcat.interfaces.game_page import server

    settings = GameOcrSettings.load()
    if not settings.is_ready:
        sys.exit("No window or text area selected yet. Run first: python -m miningcat game setup")
    port = port or server.DEFAULT_PORT
    interval = interval or server.DEFAULT_INTERVAL_S

    backend = open_saved_window(settings)
    recorder = None
    try:
        print(f"Source:    {settings.window_label}")
        print(f"Language:  {language.profile.label}")
        print("Loading the OCR engine…", flush=True)
        session = GameOcrSession(backend, settings, language, convert_target=convert_target, join=join)
        # A folder's screenshots are read as they arrive.
        auto = auto or backend.takes_shots
        # Continuous capture replaces the capture key.
        key = None
        if not auto and hotkey:
            try:
                key = create_hotkey(hotkey)
            except HotkeyError as exc:
                print(f"[capture key] {exc}", flush=True)
        freeze_key = None
        if backend.takes_shots:  # There is no Live view to freeze, since the screenshots are all in the page.
            freeze_hotkey = None
        if freeze_hotkey and key is not None and freeze_hotkey == hotkey:
            print(f"[freeze key] {freeze_hotkey} is the capture key: choose another one.", flush=True)
        elif freeze_hotkey:
            try:
                freeze_key = create_hotkey(freeze_hotkey, action="freeze")
            except HotkeyError as exc:
                print(f"[freeze key] {exc}", flush=True)
        recorder = start_recorder(backend) if record_audio else None
        audio = CaptureAudio(recorder.ring) if recorder is not None else None
        # Its own audio keeps the lines looked up in the Live view from pushing the captures' clips out.
        live_audio = CaptureAudio(recorder.ring) if recorder is not None else None
        app = server.create_app(
            session,
            language,
            auto=auto,
            interval=interval,
            hotkey=key,
            port=port,
            audio=audio,
            live_audio=live_audio,
            freeze_hotkey=freeze_key,
        )
        print(f"Mode:      {_mode(backend.takes_shots, auto, interval, hotkey)}")
        print(f"Page:      {server.page_url(port)}")
        if not backend.takes_shots:  # There is nothing to capture by hand, since each screenshot is read once.
            print(f"Capture:   curl -X POST {server.page_url(port)}capture", flush=True)
        server.run(app, port=port, open_browser=open_browser)
    finally:
        if recorder is not None:
            recorder.close()
        backend.close()


def _mode(shots: bool, auto: bool, interval: float, hotkey: str | None) -> str:
    if shots:
        return f"each screenshot arriving in the folder (looked for every {interval} s)"
    return f"continuous, every {interval} s" if auto else f"capture key {hotkey or 'off'}"


def main(args) -> None:
    try:
        if args.game_command == "setup":
            setup(window_query=args.window, areas_only=args.areas_only, webcam=args.webcam, android=args.android)
        else:
            serve(
                language=Language.from_id(args.language),
                convert_target=args.convert_to,
                port=args.port,
                auto=args.continuous,
                hotkey=args.hotkey,
                interval=args.interval,
                join=not args.keep_line_breaks,
                open_browser=not args.no_browser,
                record_audio=not args.no_audio,
                freeze_hotkey=args.freeze_hotkey,
            )
    except CaptureError as exc:
        sys.exit(f"Error: {exc}")
