"""The programs of the "android" component that aren't Python packages, downloaded to my-data/library/android/ at fixed
versions, each checked against its SHA-256:

- adb, from Google's platform-tools (its license doesn't let MiningCat ship it: it's downloaded from Google);
- scrcpy's server (Apache-2.0, https://github.com/Genymobile/scrcpy), sent to the device at each session. MiningCat
  speaks its protocol, which changes from one version to the next: SCRCPY_VERSION and scrcpy.py go together."""

import hashlib
import http.client as http_client
import io
import platform as machine
import shutil
import subprocess
import sys
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from miningcat.config.paths import paths
from miningcat.infrastructure import http

SCRCPY_VERSION = "5.0.1"
PLATFORM_TOOLS_VERSION = "37.0.3"


@dataclass(frozen=True)
class Download:
    url: str
    sha256: str


SERVER = Download(
    f"https://github.com/Genymobile/scrcpy/releases/download/v{SCRCPY_VERSION}/scrcpy-server-v{SCRCPY_VERSION}",
    "764eb6f79811d5211fe9df341120882ba9994c7a61b897d7bf3fb662e53bc536",
)

_PLATFORM_TOOLS = "https://dl.google.com/android/repository/platform-tools_r{version}-{system}.zip"
PLATFORM_TOOLS = {
    "darwin": Download(
        _PLATFORM_TOOLS.format(version=PLATFORM_TOOLS_VERSION, system="darwin"),
        "df21339b9371fef9b19264404338dc686f59a88a1dce634b963da344909001d6",
    ),
    "linux": Download(
        _PLATFORM_TOOLS.format(version=PLATFORM_TOOLS_VERSION, system="linux"),
        "214548146cadb2ca3508143d8a1d4be4c59de5bb837253e3ede89ed74cf450d1",
    ),
    "win32": Download(
        _PLATFORM_TOOLS.format(version=PLATFORM_TOOLS_VERSION, system="win"),
        "89d108360a3bf2924d3bea837239edaccc22fd6ff5befd3787c4348a9fe4f09d",
    ),
}
# What's kept of platform-tools: adb and what it loads (fastboot and the others aren't needed).
_KEPT = ("adb", "adb.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll", "lib64/")


class ToolsError(OSError):
    pass


def folder() -> Path:
    return paths.library / "android"


def adb_path() -> Path:
    return folder() / "platform-tools" / ("adb.exe" if sys.platform == "win32" else "adb")


def server_path() -> Path:
    return folder() / f"scrcpy-server-v{SCRCPY_VERSION}"


def _version_path() -> Path:
    """The platform-tools version installed (adb doesn't say it without being run)."""
    return folder() / "platform-tools" / "MININGCAT_VERSION"


def _adb_current() -> bool:
    return (
        adb_path().is_file()
        and _version_path().is_file()
        and _version_path().read_text(encoding="utf-8").strip() == PLATFORM_TOOLS_VERSION
    )


def installed() -> bool:
    """adb and the server at this version of MiningCat's: an update changing one downloads it again."""
    return _adb_current() and server_path().is_file()


def outdated() -> bool:
    """Installed before, but not at this version of MiningCat's (an update changed PLATFORM_TOOLS_VERSION or
    SCRCPY_VERSION)."""
    return adb_path().is_file() and not installed()


def _fetch(download: Download, log: Callable[[str], None]) -> bytes:
    log(f"Downloading {download.url}")
    try:
        data = http.download(download.url)
    except (OSError, http_client.HTTPException, ValueError) as exc:  # The server may be unreachable or cut off midway.
        raise ToolsError(f"{download.url} couldn't be downloaded ({exc}).") from exc
    digest = hashlib.sha256(data).hexdigest()
    if digest != download.sha256:
        raise ToolsError(f"{download.url} isn't the expected file (SHA-256 {digest}): not installed.")
    return data


def _extract_adb(archive: bytes, target: Path) -> None:
    with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
        for member in zipped.infolist():
            name = member.filename.removeprefix("platform-tools/")
            if member.is_dir() or not name.startswith(_KEPT):
                continue
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(zipped.read(member))
            if name in ("adb",):
                path.chmod(0o755)


def unsupported(platform: str | None = None) -> str | None:
    """Why adb can't run on this computer, None when it can."""
    system = platform or sys.platform
    if system not in PLATFORM_TOOLS:
        return f"adb isn't available for {system}."
    # Google's Linux adb is x86_64 only, while macOS's is universal and Windows on ARM runs the x86_64 one.
    if system == "linux" and machine.machine().lower() not in ("x86_64", "amd64"):
        return f"Google's adb doesn't run on {machine.machine()} Linux computers."
    return None


def supported() -> bool:
    return unsupported() is None


def install(log: Callable[[str], None] = print, platform: str | None = None) -> None:
    """Downloads what's missing. A previous version's server is replaced."""
    target = folder()
    if not _adb_current():
        reason = unsupported(platform)
        if reason:
            raise ToolsError(reason)
        # It is downloaded first so that the adb installed before keeps working if the download fails.
        archive = _fetch(PLATFORM_TOOLS[platform or sys.platform], log)
        tools = target / "platform-tools"
        _stop_server()
        shutil.rmtree(tools, ignore_errors=True)
        _extract_adb(archive, tools)
        _version_path().write_text(PLATFORM_TOOLS_VERSION, encoding="utf-8")
    target.mkdir(parents=True, exist_ok=True)
    if not server_path().is_file():
        server = _fetch(SERVER, log)
        for old in target.glob("scrcpy-server-v*"):
            old.unlink()
        server_path().write_bytes(server)
    log(f"adb {PLATFORM_TOOLS_VERSION} and scrcpy's server {SCRCPY_VERSION} are in {target}")


def _stop_server() -> None:
    """Stops the adb server started from these tools: Windows wouldn't delete or replace a running program."""
    if adb_path().is_file():
        try:
            subprocess.run([str(adb_path()), "kill-server"], capture_output=True, timeout=10)
        except OSError, subprocess.SubprocessError:
            pass


def remove() -> None:
    _stop_server()
    shutil.rmtree(folder(), ignore_errors=True)
