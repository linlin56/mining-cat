import os
import subprocess
from pathlib import Path

import pytest

from miningcat.config.paths import LEGACY_FOLDERS, ProjectPaths
from miningcat.infrastructure.system import processes
from miningcat.interfaces.web import __main__ as web_main


@pytest.fixture
def project(tmp_path) -> ProjectPaths:
    """A project of a version before my-data/: its four folders at the root, each with a file."""
    for name in LEGACY_FOLDERS:
        (tmp_path / name).mkdir()
        (tmp_path / name / "file.txt").write_text(name)
    return ProjectPaths(tmp_path / "my-data", legacy_root=tmp_path)


def test_the_folders_not_moved_yet_are_used_where_they_are(project, tmp_path):
    """Nothing makes an empty my-data/library/ next to the user's library: the database is the one at the root."""
    assert project.database == tmp_path / "library" / "miningcat.db"
    assert project.staging == tmp_path / "sources" / ".staging"
    assert not (tmp_path / "my-data").exists()


def test_the_old_folders_move_into_my_data(project, tmp_path):
    """The four folders move into my-data/, with their files, and are used there."""
    assert project.move_legacy_folders() == list(LEGACY_FOLDERS)
    for name in LEGACY_FOLDERS:
        assert not (tmp_path / name).exists()
        assert (tmp_path / "my-data" / name / "file.txt").read_text() == name
    assert project.database == tmp_path / "my-data" / "library" / "miningcat.db"
    assert project.legacy_folders() == []


def test_a_folder_that_cant_move_stays_in_use_and_moves_later(project, tmp_path, monkeypatch):
    """Windows: a file of library/ open elsewhere. The others move, library/ is used where it is, the next launch moves it."""
    rename = Path.rename

    def locked(self, target):
        if self.name == "library":
            raise PermissionError("in use")
        return rename(self, target)

    monkeypatch.setattr(Path, "rename", locked)
    assert project.move_legacy_folders() == ["sources", "output", "user"]
    assert project.database == tmp_path / "library" / "miningcat.db"
    assert not (tmp_path / "my-data" / "library").exists()  # Nothing blocks the next try.
    monkeypatch.setattr(Path, "rename", rename)
    assert project.move_legacy_folders() == ["library"]
    assert project.database == tmp_path / "my-data" / "library" / "miningcat.db"


def test_a_folder_already_in_my_data_stays_apart(project, tmp_path, capsys):
    """my-data/ already has a library/: neither is touched (the user merges them), the others still move."""
    (tmp_path / "my-data/library").mkdir(parents=True)
    assert project.move_legacy_folders() == ["sources", "output", "user"]
    assert (tmp_path / "library/file.txt").read_text() == "library"
    assert project.library == tmp_path / "my-data" / "library"
    assert "Merge them by hand" in capsys.readouterr().out


def test_nothing_to_move(tmp_path):
    """A new install: nothing happens, my-data/ isn't even made."""
    project = ProjectPaths(tmp_path / "my-data", legacy_root=tmp_path)
    assert project.move_legacy_folders() == []
    assert not (tmp_path / "my-data").exists()
    assert project.database == tmp_path / "my-data" / "library" / "miningcat.db"


def test_refs_of_folders_not_moved_yet(project, tmp_path):
    """The browser's references are the same before and after the move, and lead to the file where it is."""
    upload = project.staging / "book.epub"
    assert project.to_ref(upload) == "sources/.staging/book.epub"
    assert project.from_ref("sources/.staging/book.epub") == tmp_path / "sources" / ".staging" / "book.epub"
    project.move_legacy_folders()
    assert project.to_ref(project.staging / "book.epub") == "sources/.staging/book.epub"
    assert project.from_ref("sources/.staging/book.epub") == tmp_path / "my-data" / "sources" / ".staging" / "book.epub"


def test_the_launcher_doesnt_move_while_another_miningcat_runs(project, tmp_path, monkeypatch, capsys):
    """A process on the old code would go on writing at the old place: the move waits for the next launch."""
    monkeypatch.setattr(web_main, "paths", project)
    monkeypatch.setattr(processes, "others_running", lambda: True)
    web_main.move_legacy_data()
    assert (tmp_path / "library").is_dir() and not (tmp_path / "my-data").exists()
    assert "at the next launch" in capsys.readouterr().out
    monkeypatch.setattr(processes, "others_running", lambda: False)
    web_main.move_legacy_data()
    assert (tmp_path / "my-data" / "library").is_dir() and not (tmp_path / "library").exists()


def test_other_miningcat_processes(monkeypatch):
    """Only the processes of the package count, this one and its parent aside."""
    listing = [
        (os.getpid(), os.getppid(), "python -m miningcat.interfaces.web --port 5050"),
        (os.getppid(), 1, "python -m miningcat.interfaces.web --port 5050"),
        (1, 0, "/sbin/launchd"),
        (2, 1, "code /Users/someone/mining-cat"),
    ]
    monkeypatch.setattr(processes, "_processes", lambda: listing)
    assert not processes.others_running()
    listing.append((3, 1, "python -m miningcat.interfaces.web.serve --port 5050"))
    assert processes.others_running()


def test_the_launchers_up_the_chain_dont_count(monkeypatch):
    """Windows: each update at launch starts the new launcher as a child of the old one, which waits; the grandparent isn't another MiningCat."""
    parent, grandparent = os.getppid(), 999_999
    listing = [
        (os.getpid(), parent, "python -m miningcat.interfaces.web --port 5050"),
        (parent, grandparent, "python -m miningcat.interfaces.web --port 5050"),
        (grandparent, 1, "python -m miningcat.interfaces.web --port 5050"),
    ]
    monkeypatch.setattr(processes, "_processes", lambda: listing)
    assert processes.others_running() is False


def test_other_processes_unknown(monkeypatch):
    """The system doesn't tell (no ps in a container): unknown, not "another one runs"."""

    def fails():
        raise FileNotFoundError("ps")

    monkeypatch.setattr(processes, "_processes", fails)
    assert processes.others_running() is None


def test_the_launcher_moves_when_the_processes_are_unknown(project, tmp_path, monkeypatch, capsys):
    """The port was free (main checked it first): the data moves, without telling that another MiningCat runs."""
    monkeypatch.setattr(web_main, "paths", project)
    monkeypatch.setattr(processes, "others_running", lambda: None)
    web_main.move_legacy_data()
    assert (tmp_path / "my-data" / "library").is_dir()
    assert "Another MiningCat" not in capsys.readouterr().out


def test_a_command_line_in_another_encoding(monkeypatch):
    """Windows' OEM code page (cp850's é): the listing reads anyway, the launcher doesn't stop."""

    def run(args, **kwargs):
        return subprocess.CompletedProcess(
            args, 0, stdout=b"12 1 python -m miningcat.interfaces.web\n13 1 C:\\Caf\x82\\app.exe\n"
        )

    monkeypatch.setattr(processes.subprocess, "run", run)
    assert [pid for pid, _, _ in processes._processes()] == [12, 13]


def test_the_processes_of_this_system():
    """The real listing finds this process (pytest) and its parent, so it parses."""
    assert (os.getpid(), os.getppid()) in {(pid, ppid) for pid, ppid, _ in processes._processes()}
