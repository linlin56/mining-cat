"""The portable release's updates (infrastructure/system/updates.py): GitHub's latest release, its update archive
checked and written in place, the packages that changed installed after."""

import hashlib
import io
import json
import sqlite3
import subprocess
import tarfile
from contextlib import closing

import pytest

from miningcat.infrastructure.system import updates

ARCHIVE_URL = "https://example.invalid/update.tar.gz"
SUMS_URL = "https://example.invalid/SHA256SUMS.txt"


def archive(files: dict[str, str]) -> bytes:
    """An update archive: MiningCat/ with `files`, and its MANIFEST.txt."""
    files = {**files, "MANIFEST.txt": "\n".join(sorted(files)) + "\n"}
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(f"MiningCat/{name}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def release_files(version: str, **extra: str) -> dict[str, str]:
    files = {
        "VERSION": version + "\n",
        "requirements/base.txt": "flask\n",
        "src/miningcat/a.py": "A = 1\n",
        "launchers/windows/MiningCat.bat": "bat",
        "launchers/macos/MiningCat.command": "command",
        "launchers/linux/MiningCat.sh": "sh",
    }
    return {**files, **extra}


class FakeGitHub:
    """GitHub's latest release, its checksums and its update archive."""

    def __init__(self):
        self.version = "0.1.0"
        self.files = release_files("0.1.0")
        self.notes = (
            "### Added\n- **Components.** Install Whisper from the settings.\n- Faster OCR\n\n---\n- download help"
        )
        self.bad_checksum = False
        self.error = None

    def data(self) -> bytes:
        return archive(self.files)

    def get(self, url, params=None, timeout=8):
        if self.error:
            raise self.error
        if url == updates.RELEASES_URL:
            name = updates.UPDATE_ASSET.format(version=self.version)
            return json.dumps(
                {
                    "tag_name": f"v{self.version}",
                    "body": self.notes,
                    "assets": [
                        {"name": name, "browser_download_url": ARCHIVE_URL},
                        {"name": "SHA256SUMS.txt", "browser_download_url": SUMS_URL},
                    ],
                }
            ).encode()
        assert url == SUMS_URL
        digest = "0" * 64 if self.bad_checksum else hashlib.sha256(self.data()).hexdigest()
        return f"{digest}  {updates.UPDATE_ASSET.format(version=self.version)}\n".encode()

    def download(self, url, timeout=300, progress=None):
        assert url == ARCHIVE_URL
        return self.data()


@pytest.fixture
def github(monkeypatch):
    fake = FakeGitHub()
    monkeypatch.setattr(updates.http, "get", fake.get)
    monkeypatch.setattr(updates.http, "download", fake.download)
    return fake


@pytest.fixture
def root(tmp_path, monkeypatch, github):
    """A portable MiningCat 0.1.0, with the user's files."""
    root = tmp_path / "MiningCat"
    for name, text in {**release_files("0.1.0"), "MANIFEST.txt": "\n".join(sorted(release_files("0.1.0")))}.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    (root / "my-data/library").mkdir(parents=True)
    with closing(sqlite3.connect(root / "my-data/library/miningcat.db")) as db:
        db.execute("CREATE TABLE words (word TEXT)")
        db.execute("INSERT INTO words VALUES ('the user''s words')")
        db.commit()
    monkeypatch.setattr(updates, "PROJECT_ROOT", root)
    return root


@pytest.fixture
def processes(monkeypatch):
    calls = []
    monkeypatch.setattr(
        updates.subprocess,
        "run",
        lambda command, *args, **kwargs: calls.append(command) or subprocess.CompletedProcess(command, 0),
    )
    return calls


def words(database) -> list[str]:
    with closing(sqlite3.connect(database)) as db:
        return [row[0] for row in db.execute("SELECT word FROM words")]


def test_the_last_database_backups_stay(root):
    (root / "my-data/library/backups").mkdir()
    (root / "my-data/library/backups/miningcat-mine.db").write_text("the user's own copy")
    for version in ("0.1.0", "0.2.0", "0.3.0", "0.4.0"):
        updates.backup_database(version)
    assert sorted(path.name for path in (root / "my-data/library/backups").iterdir()) == [
        "miningcat-0.2.0.db",
        "miningcat-0.3.0.db",
        "miningcat-0.4.0.db",
        "miningcat-mine.db",
    ]


def test_versions():
    assert updates.parse_version("v1.2.3") == (1, 2, 3)
    assert updates.newer("0.10.0", "0.9.9") and not updates.newer("0.1.0", "0.1.0") and not updates.newer("x", "0.1.0")
    with pytest.raises(ValueError):
        updates.parse_version("1.2")


def test_a_release_is_a_folder_with_a_version_and_no_git(root):
    assert updates.is_release() and updates.head() == "0.1.0" and updates.why_off() == ""
    (root / ".git").mkdir()
    assert not updates.is_release()


def test_the_latest_release_is_offered_with_its_changes(root, github):
    assert not updates.check().available
    github.version = "0.2.0"
    check = updates.check()
    assert check.available and check.release and (check.current, check.target) == ("0.1.0", "0.2.0")
    assert check.changes == ["Components", "Faster OCR"]
    assert check.to_dict()["target"] == "0.2.0" and check.to_dict()["release"]


def test_an_older_release_isnt_offered(root, github):
    github.version = "0.0.9"
    assert not updates.check().available


def test_no_release_yet_isnt_github_unreachable(root, github):
    import urllib.error

    github.error = urllib.error.HTTPError(updates.RELEASES_URL, 404, "Not Found", {}, None)
    assert updates.check().error == "GitHub knows no release of MiningCat."


def test_github_unreachable_is_an_error_not_an_exception(root, github):
    github.error = OSError("offline")
    check = updates.check()
    assert not check.available and "offline" in check.error


def test_the_update_writes_what_changed_and_keeps_the_users_files(root, github, processes):
    github.version = "0.2.0"
    github.files = release_files("0.2.0", **{"src/miningcat/b.py": "B = 2\n"})
    del github.files["src/miningcat/a.py"]
    result = updates.update(updates.check(), install=False)
    assert result.returncode == 0 and processes == []
    assert updates.current_version() == "0.2.0"
    assert (root / "src/miningcat/b.py").read_text() == "B = 2\n"
    assert not (root / "src/miningcat/a.py").exists()  # It is gone from the release.
    assert words(root / "my-data/library/miningcat.db") == ["the user's words"]
    assert words(root / "my-data/library/backups/miningcat-0.1.0.db") == ["the user's words"]  # It was backed up first.
    assert "src/miningcat/b.py" in (root / "MANIFEST.txt").read_text()
    # This system's launcher is at the root.
    launcher = {"Windows": "MiningCat.bat", "Darwin": "MiningCat.command"}.get(
        __import__("platform").system(), "MiningCat.sh"
    )
    assert (root / launcher).exists()
    # The packages are not reinstalled, since requirements/base.txt didn't change.
    assert updates.read_pending() == {
        "from": "0.1.0",
        "to": "0.2.0",
        "changed": sorted({"VERSION", "src/miningcat/b.py", launcher}),
    }
    assert updates.pending_install() == "0.1.0"


def test_the_packages_that_changed_are_installed_then_nothing_is_pending(root, github, processes, monkeypatch):
    monkeypatch.setattr(updates.components, "reinstall_commands", lambda changed, file: [])
    monkeypatch.setattr(updates, "engine_commands", lambda changed: [])
    github.version = "0.2.0"
    github.files = release_files("0.2.0", **{"requirements/base.txt": "flask\nnumpy\n"})
    updates.update(updates.check(), install=False)
    assert updates.install_since("0.1.0") == 0
    assert processes == updates.miningcat_commands({"requirements/base.txt"})
    assert updates.pending_install() == ""


def test_a_damaged_archive_changes_nothing(root, github):
    github.version, github.files = "0.2.0", release_files("0.2.0")
    github.bad_checksum = True
    with pytest.raises(updates.UpdateError, match="damaged"):
        updates.update(updates.check(), install=False)
    assert updates.current_version() == "0.1.0" and updates.pending_install() == ""


def test_a_failed_write_puts_the_previous_version_back(root, github, monkeypatch):
    github.version = "0.2.0"
    github.files = release_files("0.2.0", **{"src/miningcat/a.py": "A = 2\n", "src/miningcat/z.py": "Z\n"})
    replace = updates.os.replace
    written = []

    def failing_replace(src, dst):
        if written:
            raise OSError("disk full")
        written.append(dst)
        replace(src, dst)

    monkeypatch.setattr(updates.os, "replace", failing_replace)
    with pytest.raises(updates.UpdateError, match="put back"):
        updates.update(updates.check(), install=False)
    assert (root / "src/miningcat/a.py").read_text() == "A = 1\n"
    assert not (root / "src/miningcat/z.py").exists()
    assert updates.current_version() == "0.1.0" and updates.pending_install() == ""


@pytest.mark.parametrize(
    "name",
    ["my-data/library/miningcat.db", "library/miningcat.db", "../outside.txt", "/etc/passwd", "python/python.exe"],
)
def test_a_manifest_cant_reach_the_users_files(tmp_path, name):
    (tmp_path / "MANIFEST.txt").write_text(f"VERSION\n{name}\n")
    with pytest.raises(updates.UpdateError):
        updates.read_manifest(tmp_path / "MANIFEST.txt")


def test_a_makefile_change_without_install_lines_installs_nothing(root, github, processes):
    (root / "Makefile").write_text("gui:\n\t$(WEB)\n")
    (root / "MANIFEST.txt").write_text((root / "MANIFEST.txt").read_text() + "\nMakefile\n")
    github.version = "0.2.0"
    github.files = release_files("0.2.0", Makefile="# the GUI\ngui:\n\t$(WEB)\n")
    updates.update(updates.check(), install=False)
    assert "Makefile" not in updates.read_pending()["changed"]


def test_a_folder_the_release_no_longer_has_goes(root, github):
    (root / "koreader/miningcat.koplugin").mkdir(parents=True)
    (root / "koreader/miningcat.koplugin/main.lua").write_text("lua")
    (root / "MANIFEST.txt").write_text((root / "MANIFEST.txt").read_text() + "\nkoreader/miningcat.koplugin/main.lua\n")
    github.version, github.files = "0.2.0", release_files("0.2.0")
    updates.update(updates.check(), install=False)
    assert not (root / "koreader").exists() and (root / "my-data").exists()
