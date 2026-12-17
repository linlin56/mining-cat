import signal
import threading
from collections.abc import Callable

from miningcat.infrastructure.hotkeys.base import Hotkey, HotkeyError

# This is shown when the user hasn't granted the Input Monitoring permission yet, or the hotkey can't be registered.
MACOS_PERMISSION_HINT = (
    "The capture key needs the Input Monitoring permission.\n"
    "Open System Settings > Privacy & Security > Input Monitoring, "
    "enable the app you launched MiningCat from (Terminal, iTerm2, VS Code...), then restart that app."
)

# These are virtual key codes (Carbon's kVK_F1 to kVK_F12).
# fmt: off
_MACOS_KEYCODES = {
    "F1": 122, "F2": 120, "F3": 99, "F4": 118, "F5": 96, "F6": 97,
    "F7": 98, "F8": 100, "F9": 101, "F10": 109, "F11": 103, "F12": 111,
}
# fmt: on


class MacOSHotkey(Hotkey):
    def __init__(self, key: str):
        super().__init__(key)
        import Quartz

        self._Quartz = Quartz
        self._keycode = _MACOS_KEYCODES[key]
        self._tap = None
        self._run_loop = None

    def start(self, on_press: Callable[[], None], capture_url: str) -> None:
        quartz = self._Quartz
        if not quartz.CGPreflightListenEventAccess():
            # Shows the system prompt the first time only.
            quartz.CGRequestListenEventAccess()
            raise HotkeyError(MACOS_PERMISSION_HINT)

        def callback(_proxy, event_type, event, _refcon):
            if event_type in (quartz.kCGEventTapDisabledByTimeout, quartz.kCGEventTapDisabledByUserInput):
                quartz.CGEventTapEnable(self._tap, True)  # The system disables slow taps, so this turns it back on.
            elif (
                event_type == quartz.kCGEventKeyDown
                and quartz.CGEventGetIntegerValueField(event, quartz.kCGKeyboardEventKeycode) == self._keycode
                and not quartz.CGEventGetIntegerValueField(event, quartz.kCGKeyboardEventAutorepeat)
            ):
                on_press()
            return event

        # Listen-only: the key still reaches the game.
        self._tap = quartz.CGEventTapCreate(
            quartz.kCGSessionEventTap,
            quartz.kCGHeadInsertEventTap,
            quartz.kCGEventTapOptionListenOnly,
            quartz.CGEventMaskBit(quartz.kCGEventKeyDown),
            callback,
            None,
        )
        if self._tap is None:
            raise HotkeyError(MACOS_PERMISSION_HINT)

        ready = threading.Event()

        def run():
            # SIGTERM and SIGINT are left to the main thread, since this run loop would keep them from the server's loop.
            # Otherwise the Stop button had to kill the process.
            signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT, signal.SIGTERM})
            self._run_loop = quartz.CFRunLoopGetCurrent()
            source = quartz.CFMachPortCreateRunLoopSource(None, self._tap, 0)
            quartz.CFRunLoopAddSource(self._run_loop, source, quartz.kCFRunLoopCommonModes)
            quartz.CGEventTapEnable(self._tap, True)
            ready.set()
            quartz.CFRunLoopRun()

        threading.Thread(target=run, daemon=True, name="game-ocr-hotkey").start()
        ready.wait(timeout=5)

    def stop(self) -> None:
        if self._run_loop is not None:
            self._Quartz.CFRunLoopStop(self._run_loop)
            self._run_loop = None
        if self._tap is not None:
            self._Quartz.CGEventTapEnable(self._tap, False)
            self._tap = None
