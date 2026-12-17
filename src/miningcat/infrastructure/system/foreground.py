"""The window (or app) the user is in, and going back to it: between the game and MiningCat's page. Where the OS has no
way to do it (Linux: Wayland doesn't let apps raise windows), foreground() is None and nothing is raised."""

import sys
from typing import Any

# Menus, the Dock...: their windows have another layer, or are tiny.
_MIN_HEIGHT = 50


def foreground() -> Any | None:
    """What has the focus now, for activate(): comparable, None when unknown."""
    try:
        if sys.platform == "darwin":
            return _macos_foreground()
        if sys.platform == "win32":
            return _user32().GetForegroundWindow() or None
    except Exception:
        pass
    return None


def activate(target: Any | None) -> bool:
    """Gives the focus back to a foreground() of before. False when it can't."""
    if target is None:
        return False
    try:
        if sys.platform == "darwin":
            return _macos_activate(target)
        if sys.platform == "win32":
            return _windows_activate(target)
    except Exception:
        pass
    return False


# From the windows' order: NSWorkspace only follows it in a process with a main run loop.
def _macos_foreground() -> int | None:
    import Quartz as quartz

    infos = (
        quartz.CGWindowListCopyWindowInfo(
            quartz.kCGWindowListOptionOnScreenOnly | quartz.kCGWindowListExcludeDesktopElements, quartz.kCGNullWindowID
        )
        or []
    )
    for info in infos:
        if info.get("kCGWindowLayer", 0) == 0 and (info.get("kCGWindowBounds") or {}).get("Height", 0) > _MIN_HEIGHT:
            return int(info["kCGWindowOwnerPID"])
    return None


def _macos_activate(pid: int) -> bool:
    from AppKit import NSApplicationActivateIgnoringOtherApps, NSRunningApplication

    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    return bool(app is not None and app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps))


def _user32():
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    return user32


# Windows only lets the process with the focus give it: this thread shares the input of the one that has it meanwhile.
def _windows_activate(hwnd: int) -> bool:
    import ctypes

    user32 = _user32()
    if not user32.IsWindow(hwnd):
        return False
    mine = ctypes.WinDLL("kernel32").GetCurrentThreadId()
    theirs = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
    attached = bool(theirs) and theirs != mine and user32.AttachThreadInput(mine, theirs, True)
    try:
        return bool(user32.SetForegroundWindow(hwnd))
    finally:
        if attached:
            user32.AttachThreadInput(mine, theirs, False)
