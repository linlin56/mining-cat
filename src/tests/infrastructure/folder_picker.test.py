import subprocess
from pathlib import Path

import pytest

from miningcat.infrastructure.system import desktop
from miningcat.infrastructure.system.desktop import FolderPickerError, pick_folder


class FakeRun:
    def __init__(self, stdout="", returncode=0, error=None, stderr=""):
        self.stdout, self.returncode, self.error, self.stderr = stdout, returncode, error, stderr
        self.commands = []

    def __call__(self, command, **kwargs):
        self.commands.append(command)
        if self.error:
            raise self.error
        return subprocess.CompletedProcess(command, self.returncode, self.stdout, self.stderr)


def test_the_folder_chosen_on_macos():
    run = FakeRun("/Users/me/Pictures/Shots/\n")
    assert pick_folder('Pick "it"', "Darwin", run) == Path("/Users/me/Pictures/Shots")
    command = run.commands[0]
    assert command[:2] == ["osascript", "-e"]
    assert 'choose folder with prompt "Pick \\"it\\""' in command[2]


def test_the_folder_chosen_on_windows():
    run = FakeRun("C:\\Users\\me\\Pictures\r\n")
    assert pick_folder("Pick it's folder", "Windows", run) == Path("C:\\Users\\me\\Pictures")
    command = run.commands[0]
    assert command[:4] == ["powershell", "-NoProfile", "-STA", "-Command"]
    assert "FolderBrowserDialog" in command[4]
    assert "'Pick it''s folder'" in command[4]


def test_linux_uses_zenity_else_kdialog(monkeypatch):
    run = FakeRun("/home/me/shots\n")
    monkeypatch.setattr(desktop.shutil, "which", lambda name: name == "zenity")
    assert pick_folder("Pick", "Linux", run) == Path("/home/me/shots")
    assert run.commands[-1][:3] == ["zenity", "--file-selection", "--directory"]
    monkeypatch.setattr(desktop.shutil, "which", lambda name: name == "kdialog")
    pick_folder("Pick", "Linux", run)
    assert run.commands[-1][:2] == ["kdialog", "--getexistingdirectory"]


def test_linux_without_a_folder_picker(monkeypatch):
    monkeypatch.setattr(desktop.shutil, "which", lambda name: None)
    with pytest.raises(FolderPickerError, match="zenity"):
        pick_folder("Pick", "Linux", FakeRun())


def test_cancelling_chooses_nothing(monkeypatch):
    cancelled = FakeRun("", returncode=1, stderr="execution error: User canceled. (-128)")
    assert pick_folder("Pick", "Darwin", cancelled) is None
    assert pick_folder("Pick", "Windows", FakeRun("")) is None
    monkeypatch.setattr(desktop.shutil, "which", lambda name: name == "zenity")
    assert pick_folder("Pick", "Linux", FakeRun("", returncode=1)) is None


def test_a_picker_that_fails_is_not_a_cancel(monkeypatch):
    denied = FakeRun("", returncode=1, stderr="Not authorized to send Apple events. (-1743)")
    with pytest.raises(FolderPickerError, match="Not authorized"):
        pick_folder("Pick", "Darwin", denied)
    monkeypatch.setattr(desktop.shutil, "which", lambda name: name == "zenity")
    with pytest.raises(FolderPickerError, match="code 5"):
        pick_folder("Pick", "Linux", FakeRun("", returncode=5))


def test_a_picker_that_cant_run_is_explained():
    with pytest.raises(FolderPickerError, match="couldn't open"):
        pick_folder("Pick", "Darwin", FakeRun(error=FileNotFoundError("osascript")))
