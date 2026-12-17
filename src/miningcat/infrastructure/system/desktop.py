import os
import platform
import shutil
import subprocess
from pathlib import Path


def open_folder(path: Path) -> None:
    """Opens a folder (created if needed) in the system's file manager."""
    path.mkdir(parents=True, exist_ok=True)
    if platform.system() == "Windows":
        os.startfile(str(path))
    elif platform.system() == "Darwin":
        subprocess.run(["open", str(path)])
    else:
        subprocess.run(["xdg-open", str(path)])


class FolderPickerError(RuntimeError):
    pass


def _quoted(text: str, quote: str) -> str:
    return text.replace("\\", "\\\\").replace(quote, "\\" + quote)


def _folder_picker(title: str, system: str) -> list[str]:
    """The command that shows the system's folder picker, and prints the folder chosen (nothing when cancelled)."""
    if system == "Darwin":
        # The `activate` command brings the dialog in front of the browser.
        script = f'activate\nPOSIX path of (choose folder with prompt "{_quoted(title, chr(34))}")'
        return ["osascript", "-e", script]
    if system == "Windows":
        script = (
            "Add-Type -AssemblyName System.Windows.Forms;"
            "[Console]::OutputEncoding = [Text.Encoding]::UTF8;"
            "$owner = New-Object System.Windows.Forms.Form -Property @{TopMost = $true};"
            "$dialog = New-Object System.Windows.Forms.FolderBrowserDialog;"
            f"$dialog.Description = '{title.replace(chr(39), chr(39) * 2)}';"
            "if ($dialog.ShowDialog($owner) -eq 'OK') { $dialog.SelectedPath }"
        )
        return ["powershell", "-NoProfile", "-STA", "-Command", script]
    if shutil.which("zenity"):
        return ["zenity", "--file-selection", "--directory", f"--title={title}"]
    if shutil.which("kdialog"):
        return ["kdialog", "--getexistingdirectory", str(Path.home()), "--title", title]
    raise FolderPickerError("No folder picker found: install zenity (sudo apt install zenity).")


# The exit code of a cancelled picker: osascript's "User canceled" (-128) is told on stderr; zenity and kdialog exit with 1.
def _cancelled(command: list[str], returncode: int, stderr: str) -> bool:
    if command[0] == "osascript":
        return "-128" in stderr
    return command[0] in ("zenity", "kdialog") and returncode == 1


def pick_folder(title: str, system: str | None = None, run=subprocess.run) -> Path | None:
    """Asks the user for a folder with the system's own dialog, on this computer.

    None when they cancel.
    """
    command = _folder_picker(title, system or platform.system())
    try:
        result = run(command, capture_output=True, text=True, encoding="utf-8")
    except OSError as exc:
        raise FolderPickerError(f"The folder picker couldn't open: {exc}") from exc
    if result.returncode != 0 and not _cancelled(command, result.returncode, result.stderr or ""):
        message = (result.stderr or "").strip() or f"it ended with code {result.returncode}"
        raise FolderPickerError(f"The folder picker couldn't open: {message}")
    path = result.stdout.strip()
    return Path(path) if result.returncode == 0 and path else None
