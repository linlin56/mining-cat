import difflib
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path

from miningcat.config.app_info import GITHUB_URL
from miningcat.config.paths import DATA_FOLDER, PROJECT_ROOT, ProjectPaths
from miningcat.config.runtime import SRC_DIR, module_command
from miningcat.infrastructure import http
from miningcat.infrastructure.system import components, pip

REPOSITORY = GITHUB_URL.removeprefix("https://github.com/")
BRANCH = "main"
WORKFLOW = "actions.yml"  # This workflow in .github/workflows/ runs the tests on every push.
# The newest run of the CI that passed, on a commit pushed to main.
RUNS_URL = f"https://api.github.com/repos/{REPOSITORY}/actions/workflows/{WORKFLOW}/runs"
RUNS_PARAMS = {"branch": BRANCH, "event": "push", "status": "success", "per_page": "1"}
API_TIMEOUT_S = 5
FETCH_TIMEOUT_S = 30
# The changes shown by the home page, newest first.
MAX_CHANGES = 20
# Installed apart, with --no-deps: same as the Makefile's.
OWOCR_REQUIREMENT = "owocr>=1.26.8"
ENGINE_INSTALL = "src/miningcat/infrastructure/speech/engine_install.py"
TRANSLATION_INSTALL = "src/miningcat/infrastructure/translation/install.py"
COMPONENTS_INSTALL = "src/miningcat/infrastructure/system/components.py"
# These files tell how the packages are installed, besides the requirements.
# Only their lines that install something count, so a new Makefile target or a comment installs nothing again.
INSTALL_FILES = {"Makefile", ENGINE_INSTALL, TRANSLATION_INSTALL, COMPONENTS_INSTALL}

# The portable release (no .git, a VERSION file) updates to GitHub's latest release.
# Its update archive holds the code only, without Python, FFmpeg or components.
# Changed files replace the old ones in place, then only packages whose requirements changed are installed again.
# MANIFEST.txt lists the files the release owns, and a file it no longer lists is removed.
# Nothing else in the folder is touched (my-data/, python/).
VERSION_FILE = "VERSION"
MANIFEST_FILE = "MANIFEST.txt"
RELEASES_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
UPDATE_ASSET = "MiningCat-{version}-update.tar.gz"
CHECKSUMS_ASSET = "SHA256SUMS.txt"
DOWNLOAD_TIMEOUT_S = 120
# An update is unpacked here, with the files it replaced kept so they can be put back if it fails.
# Its pending.json records what changed, so the next launch installs the changed packages until they are in.
UPDATE_DIR = ".update"
PENDING_FILE = "pending.json"
# An update never writes these, whatever its manifest says.
# The folders sources/, output/, library/ and user/ hold older versions' data until the next launch moves it to my-data/ (config/paths.py).
KEPT = {
    DATA_FOLDER,
    "sources",
    "output",
    "library",
    "user",
    "python",
    "ffmpeg",
    ".venv",
    ".venv-omnivoice",
    ".git",
    UPDATE_DIR,
}
# The launchers of each system, in the release; the one of this system is copied to the root.
LAUNCHERS = "launchers"
# Before an update writes its files, it copies the library's database to my-data/library/backups, keeping the last DATABASE_BACKUPS.
# The database holds the user's progress, and the new version may migrate it.
DATABASE_BACKUPS = 3
_INSTALL_LINE = re.compile(r"^[+-](?![+-]).*(REQUIREMENT|requirements|pip|torch|owocr)", re.M)


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class UpdateCheck:
    """Where the clone stands: its commit, the commit to update to, and the subjects of the commits between them.
    `off`: why the clone can't update on its own; `error`: why the look for an update failed this time (offline...).
    No update with either."""

    current: str = ""
    target: str = ""
    changes: list[str] = field(default_factory=list)
    commits: int = 0
    off: str = ""
    error: str = ""
    # The portable release's: versions instead of commits, and where its update archive is.
    release: bool = False
    asset_url: str = ""
    checksums_url: str = ""

    @property
    def available(self) -> bool:
        if self.off or self.error:
            return False
        return newer(self.target, self.current) if self.release else self.commits > 0

    def short(self, ref: str) -> str:
        """A version as is, a commit's 7 first characters."""
        return ref if self.release else ref[:7]

    def to_dict(self) -> dict:
        return {
            "available": self.available,
            "current": self.short(self.current),
            "target": self.short(self.target),
            "commits": self.commits,
            "changes": self.changes,
            "off": self.off,
            "error": self.error,
            "release": self.release,
        }


@dataclass(frozen=True)
class UpdateResult:
    """`returncode`: the install of the packages' (0 when it went well, or had nothing to install)."""

    commits: int
    returncode: int = 0


def _git(*args: str, timeout: float | None = 10) -> subprocess.CompletedProcess:
    """Raises UpdateError when git can't run or takes too long."""
    try:
        # GIT_TERMINAL_PROMPT=0: a remote asking for a password fails instead of waiting for it.
        return subprocess.run(
            ["git", *args],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
    except subprocess.TimeoutExpired:
        raise UpdateError(f"git {args[0]} took more than {timeout:g} s.")
    except OSError as exc:
        raise UpdateError(f"git can't run: {exc}")


def _git_out(*args: str, timeout: float | None = 10) -> str:
    done = _git(*args, timeout=timeout)
    if done.returncode != 0:
        raise UpdateError(f"git {args[0]} failed: {(done.stderr or done.stdout).strip()}")
    return done.stdout.strip()


def _is_repository(url: str) -> bool:
    """Whether a remote's URL is MiningCat's GitHub repository (https or ssh, with or without .git)."""
    return (
        re.search(rf"^(https://|ssh://git@|git@)github\.com[:/]{re.escape(REPOSITORY)}(\.git)?/?$", url.strip(), re.I)
        is not None
    )


def _local_changes() -> bool:
    """Changes to the files git follows (the code). Untracked files don't count: a fast-forward keeps them."""
    return bool(_git_out("status", "--porcelain", "--untracked-files=no"))


def why_off() -> str:
    """Why the clone can't update on its own, "" when it can. Raises UpdateError when git fails."""
    if is_release():
        if not os.access(PROJECT_ROOT, os.W_OK):
            return f"MiningCat's folder can't be written ({PROJECT_ROOT}): move it to a folder of yours to update it."
        return ""
    if not (PROJECT_ROOT / ".git").exists():
        return "MiningCat wasn't installed with git clone: download the new version again to update."
    if shutil.which("git") is None:
        return "git isn't installed (or not in the PATH)."
    try:
        branch = _git_out("rev-parse", "--abbrev-ref", "HEAD")
        if branch != BRANCH:
            return f"The clone is on the branch {branch}, not {BRANCH}: update it with git."
        if not _is_repository(_git_out("remote", "get-url", "origin")):
            return f"The clone's origin isn't {GITHUB_URL}: update it with git."
        if _local_changes():
            return "The code has local changes (git status): update it with git."
    except UpdateError as exc:  # This tells what failed this time, not why updates are off.
        raise UpdateError(f"git doesn't answer: {exc}")
    return ""


def latest_passing_commit() -> str:
    """The newest commit of main whose CI passed, from GitHub."""
    try:
        runs = json.loads(http.get(RUNS_URL, RUNS_PARAMS, timeout=API_TIMEOUT_S)).get("workflow_runs") or []
    except (
        OSError,
        ValueError,
    ) as exc:  # URLError and HTTPError are OSErrors, and ValueError means the answer isn't JSON.
        raise UpdateError(f"GitHub can't be reached: {exc}")
    if not runs or not runs[0].get("head_sha"):
        raise UpdateError("GitHub knows no commit of main whose tests passed.")
    return runs[0]["head_sha"]


def check() -> UpdateCheck:
    """Whether a newer commit of main passed the CI. Only a fast-forward counts: a clone ahead of it (local commits,
    or a commit pulled before its tests were done) waits for the next one."""
    if is_release():
        return check_release()
    try:
        off = why_off()
        if off:
            return UpdateCheck(off=off)
        current = _git_out("rev-parse", "HEAD")
        target = latest_passing_commit()
        if target == current:
            return UpdateCheck(current, target)
        _git_out("fetch", "--quiet", "origin", BRANCH, timeout=FETCH_TIMEOUT_S)
        ancestor = _git("merge-base", "--is-ancestor", current, target).returncode
        if ancestor == 1:
            return UpdateCheck(current, target)
        if ancestor != 0:  # The commit is unknown, maybe after a rewrite of main, or git failed.
            raise UpdateError(f"git can't compare the code with {target[:7]}.")
        commits = int(_git_out("rev-list", "--count", f"{current}..{target}"))
        changes = _git_out("log", f"--max-count={MAX_CHANGES}", "--format=%s", f"{current}..{target}").splitlines()
    except (UpdateError, ValueError) as exc:
        return UpdateCheck(error=str(exc))
    return UpdateCheck(current, target, changes, commits)


def miningcat_commands(changed: set[str]) -> list[list[str]]:
    """The commands installing again MiningCat's base packages (requirements/base.txt, then owocr) when their requirements changed (`changed`: the files the update changed).
    PyTorch isn't in the base: the components bring it."""
    if not changed & {"requirements/base.txt", "Makefile"}:
        return []
    return [pip.install("-r", str(PROJECT_ROOT / "requirements/base.txt")), pip.install("--no-deps", OWOCR_REQUIREMENT)]


def engine_commands(changed: set[str]) -> list[list[str]]:
    """The commands installing again the packages of the optional engines and components already installed whose
    requirements changed: the components (components.py), speech (engine_install.py), translation
    (translation/install.py)."""
    # Imported here: the install of MiningCat's packages goes first (see install_since).
    from miningcat.infrastructure.speech import engine_install
    from miningcat.infrastructure.translation import install as translation_install

    engines = ENGINE_INSTALL in changed
    commands = components.reinstall_commands(changed, COMPONENTS_INSTALL in changed)
    # Taigi's engines are Qwen3-ASR's and more. Qwen3-ASR's former install (qwen-asr) had Taigi's packages too.
    if engine_install.installed(engine_install.TAIGI) or engine_install.legacy_qwen_asr():
        if engines or changed & {"requirements/qwen.txt", "requirements/taigi.txt"}:
            commands += engine_install.commands(engine_install.TAIGI)
    elif engine_install.installed(engine_install.QWEN) and (engines or "requirements/qwen.txt" in changed):
        commands += engine_install.commands(engine_install.QWEN)
    if engine_install.installed(engine_install.OMNIVOICE) and (engines or "requirements/omnivoice.txt" in changed):
        commands += engine_install.commands(engine_install.OMNIVOICE)
    # These are the translation models' engines, without Qwen3, which shares Qwen3-ASR's packages.
    for engine, requirements in translation_install.ENGINES.items():
        if changed & {requirements, TRANSLATION_INSTALL} and engine.available():
            commands += [
                command
                for command in translation_install.commands(next(iter(engine.MODELS)))
                if command not in commands
            ]
    return commands


def _changed_since(old: str) -> set[str]:
    """The files changed since the commit `old`; INSTALL_FILES only when what they install changed. For the release,
    those its update from the version `old` wrote down (pending.json)."""
    if is_release():
        pending = read_pending()
        if pending is None or pending.get("from") != old:
            raise UpdateError(f"No update from {old} to install the packages of")
        return set(pending.get("changed", []))
    changed = set(_git_out("diff", "--name-only", old, "HEAD").splitlines())
    for path in INSTALL_FILES & changed:
        if not _INSTALL_LINE.search(_git_out("diff", "--unified=0", old, "HEAD", "--", path)):
            changed.discard(path)
    return changed


def install_since(old: str) -> int:
    """Installs again the packages whose requirements changed since the commit `old`, pip's output going to this
    process's: MiningCat's, then the engines'. Returns the exit code of the first command that fails, else 0."""
    try:
        changed = _changed_since(old)
    except UpdateError as exc:
        print(f"{exc}: run make install." if not is_release() else f"{exc}.")
        return 1
    returncode = pip.run(miningcat_commands(changed)) or pip.run(engine_commands(changed)) or components.update_tools()
    if returncode == 0 and is_release():
        _pending_path().unlink(missing_ok=True)
    return returncode


def install_packages(old: str) -> int:
    """install_since(old) in a new process, with the code there is now. Returns its exit code."""
    try:
        return subprocess.run(
            module_command("miningcat.infrastructure.system.updates", old), cwd=SRC_DIR, check=False
        ).returncode
    except OSError as exc:
        print(f"The install of the packages can't start: {exc}")
        return 1


def head() -> str:
    """The commit of the clone, the version of the release. Raises UpdateError when git can't tell it."""
    if is_release():
        return current_version()
    return _git_out("rev-parse", "HEAD")


def update(check_: UpdateCheck, install: bool = True) -> UpdateResult:
    """Moves the clone forward to `check_.target` (a fast-forward), then installs the packages that changed (unless
    not `install`: the caller does it, with install_packages). Raises UpdateError when the code didn't move; once it
    moved, an install that fails is a returncode."""
    if not check_.available:
        raise UpdateError(check_.off or check_.error or "MiningCat is up to date.")
    if check_.release:
        return update_release(check_, install)
    off = why_off()
    if off:
        raise UpdateError(off)
    current = head()
    if current != check_.current:
        raise UpdateError("The code changed since the check: check again.")
    # No timeout: a merge killed halfway would leave the code half updated.
    try:
        _git_out("merge", "--ff-only", "--quiet", check_.target, timeout=None)
    except UpdateError:
        if head() == current:
            raise
    return UpdateResult(check_.commits, install_packages(current) if install else 0)


# This section handles the portable release.


def is_release() -> bool:
    """The portable release: a VERSION file, no git clone."""
    return (PROJECT_ROOT / VERSION_FILE).exists() and not (PROJECT_ROOT / ".git").exists()


def current_version() -> str:
    return (PROJECT_ROOT / VERSION_FILE).read_text(encoding="utf-8").strip()


def parse_version(version: str) -> tuple[int, int, int]:
    """ "v1.2.3" or "1.2.3" -> (1, 2, 3). Raises ValueError for anything else."""
    parts = version.strip().removeprefix("v").split(".")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise ValueError(f"Not a MAJOR.MINOR.PATCH version: {version!r}")
    major, minor, patch = map(int, parts)
    return major, minor, patch


def newer(target: str, current: str) -> bool:
    try:
        return parse_version(target) > parse_version(current)
    except ValueError:
        return False


def release_changes(notes: str) -> list[str]:
    """The entries of a release's notes (its CHANGELOG section): each bullet's bold title, else its text. The download
    help after the "---" isn't one."""
    changes = []
    for line in notes.split("\n---")[0].splitlines():
        bullet = re.match(r"\s*[-*]\s+(.+)", line)
        if bullet:
            title = re.match(r"\*\*(.+?)\*\*", bullet.group(1).strip())
            changes.append((title.group(1) if title else bullet.group(1)).strip().rstrip(".")[:120])
    return changes[:MAX_CHANGES]


def latest_release() -> dict:
    """GitHub's latest release of MiningCat (drafts and pre-releases aren't)."""
    try:
        release = json.loads(http.get(RELEASES_URL, timeout=API_TIMEOUT_S))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:  # GitHub answers 404 to releases/latest for a repository without releases.
            raise UpdateError("GitHub knows no release of MiningCat.")
        raise UpdateError(f"GitHub can't be reached: {exc}")
    except (OSError, ValueError) as exc:
        raise UpdateError(f"GitHub can't be reached: {exc}")
    if not isinstance(release, dict) or not release.get("tag_name"):
        raise UpdateError("GitHub knows no release of MiningCat.")
    return release


def check_release() -> UpdateCheck:
    """Whether GitHub's latest release is newer than this one. Never raises: errors go to UpdateCheck.error."""
    try:
        off = why_off()
        if off:
            return UpdateCheck(off=off, release=True)
        current = current_version()
        release = latest_release()
        target = str(release["tag_name"]).removeprefix("v")
        if not newer(target, current):
            return UpdateCheck(current, current, release=True)
        assets = {asset.get("name"): asset.get("browser_download_url") for asset in release.get("assets") or []}
        archive, checksums = assets.get(UPDATE_ASSET.format(version=target)), assets.get(CHECKSUMS_ASSET)
        if not archive or not checksums:
            raise UpdateError(f"MiningCat {target} has no update archive: download it from {GITHUB_URL}/releases.")
        return UpdateCheck(
            current,
            target,
            release_changes(release.get("body") or ""),
            release=True,
            asset_url=archive,
            checksums_url=checksums,
        )
    except (UpdateError, OSError) as exc:
        return UpdateCheck(error=str(exc), release=True)


def _expected_sha256(checksums: str, name: str) -> str:
    """The SHA-256 of `name` in a sha256sum listing ("<hash>  <name>")."""
    for line in checksums.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == name:
            return parts[0].lower()
    raise UpdateError(f"The release's checksums don't list {name}.")


def _download_update(check_: UpdateCheck) -> bytes:
    """The update archive, once its SHA-256 matches the release's."""
    name = UPDATE_ASSET.format(version=check_.target)
    try:
        expected = _expected_sha256(http.get(check_.checksums_url, timeout=API_TIMEOUT_S).decode("utf-8"), name)
        data = http.download(check_.asset_url, timeout=DOWNLOAD_TIMEOUT_S)
    except (OSError, ValueError) as exc:
        raise UpdateError(f"The update couldn't be downloaded: {exc}")
    if hashlib.sha256(data).hexdigest() != expected:
        raise UpdateError("The update archive is damaged (its checksum doesn't match): try again.")
    return data


def _unpack(data: bytes, into: Path) -> Path:
    """Unpacks the update archive (its MiningCat/ folder) into `into`. The "data" filter refuses links and paths out
    of it."""
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            archive.extractall(into, filter="data")
    except (tarfile.TarError, OSError) as exc:
        raise UpdateError(f"The update archive can't be unpacked: {exc}")
    root = into / "MiningCat"
    if not (root / MANIFEST_FILE).is_file() or not (root / VERSION_FILE).is_file():
        raise UpdateError("The update archive has no manifest or no version.")
    return root


def read_manifest(path: Path) -> set[str]:
    """The files a release owns (relative POSIX paths), from its MANIFEST.txt. None in KEPT, none out of the folder."""
    if not path.is_file():
        return set()
    files = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split("/")
        if line.startswith("/") or ":" in parts[0] or ".." in parts or "" in parts or parts[0] in KEPT:
            raise UpdateError(f"The manifest names a file the update can't write: {line}")
        files.add(line)
    return files


def _launchers_dir() -> str:
    import platform

    return f"{LAUNCHERS}/" + {"Windows": "windows", "Darwin": "macos"}.get(platform.system(), "linux") + "/"


def _same(first: Path, second: Path) -> bool:
    return (
        first.is_file() and first.stat().st_size == second.stat().st_size and first.read_bytes() == second.read_bytes()
    )


def _install_lines_changed(old: Path, new: Path) -> bool:
    """Whether the lines telling what a file installs changed (see _INSTALL_LINE)."""
    before = old.read_text(encoding="utf-8").splitlines() if old.is_file() else []
    diff = "\n".join(difflib.unified_diff(before, new.read_text(encoding="utf-8").splitlines(), lineterm="", n=0))
    return _INSTALL_LINE.search(diff) is not None


def apply_release(new_root: Path, before_writing=lambda changed: None) -> set[str]:
    """Writes the files of the release unpacked in `new_root` that differ from this folder's (this system's launchers
    at the root as well), and removes those the release no longer has. The files replaced are kept in
    .update/backup until it's done: if anything fails, they're put back. VERSION is written last. Returns the files
    changed (INSTALL_FILES only when what they install changed), also given to `before_writing` first."""
    new_files = read_manifest(new_root / MANIFEST_FILE)
    try:
        old_files = read_manifest(PROJECT_ROOT / MANIFEST_FILE)
    except UpdateError:
        old_files = set()
    launchers = _launchers_dir()
    sources = {name: name for name in new_files}
    sources.update(
        {
            name.removeprefix(launchers): name
            for name in new_files
            if name.startswith(launchers) and "/" not in name.removeprefix(launchers)
        }
    )
    changed = {dest for dest, source in sources.items() if not _same(PROJECT_ROOT / dest, new_root / source)}
    removed = {name for name in old_files - new_files - set(sources) if (PROJECT_ROOT / name).is_file()}
    install_relevant = (changed - INSTALL_FILES) | {
        name for name in changed & INSTALL_FILES if _install_lines_changed(PROJECT_ROOT / name, new_root / name)
    }

    before_writing(install_relevant)
    backup = PROJECT_ROOT / UPDATE_DIR / "backup"
    shutil.rmtree(backup, ignore_errors=True)
    existed = {name for name in changed | removed if (PROJECT_ROOT / name).is_file()}
    done: list[str] = []
    try:
        for name in existed:
            (backup / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(PROJECT_ROOT / name, backup / name)
        for name in sorted(
            changed, key=lambda changed_name: changed_name == VERSION_FILE
        ):  # The VERSION file is written last.
            path = PROJECT_ROOT / name
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(path.name + ".mcnew")
            shutil.copy2(new_root / sources[name], temporary)
            os.replace(temporary, path)
            done.append(name)
        for name in sorted(removed):
            (PROJECT_ROOT / name).unlink()
            done.append(name)
        shutil.copy2(new_root / MANIFEST_FILE, PROJECT_ROOT / MANIFEST_FILE)
        _remove_empty_folders(removed)
    except OSError as exc:
        for name in reversed(done):
            try:
                if name in existed:
                    shutil.copy2(backup / name, PROJECT_ROOT / name)
                else:
                    (PROJECT_ROOT / name).unlink(missing_ok=True)
            except OSError:
                pass
        raise UpdateError(f"The update couldn't write its files ({exc}): the previous version was put back.")
    shutil.rmtree(backup, ignore_errors=True)
    return install_relevant


def _remove_empty_folders(removed: set[str]) -> None:
    """The folders the removed files leave empty (a package the release no longer has), up to the root."""
    for name in sorted(removed, key=lambda removed_name: -removed_name.count("/")):
        folder = (PROJECT_ROOT / name).parent
        while folder != PROJECT_ROOT and folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
            folder = folder.parent


def _database() -> Path:
    """The library's database in this folder (config/paths.py's, PROJECT_ROOT being the release's root)."""
    return ProjectPaths(PROJECT_ROOT / DATA_FOLDER, legacy_root=PROJECT_ROOT).database


def backup_database(version: str) -> Path | None:
    """Copies the library's database to my-data/library/backups/miningcat-<version>.db with SQLite's backup (consistent even while MiningCat writes it), and keeps the last DATABASE_BACKUPS.
    None without a database.
    Raises UpdateError when it can't: nothing is updated then."""
    source = _database()
    if not source.is_file():
        return None
    folder = source.parent / "backups"
    target = folder / f"miningcat-{version}.db"
    try:
        folder.mkdir(exist_ok=True)
        target.unlink(missing_ok=True)
        with closing(sqlite3.connect(source)) as connection, closing(sqlite3.connect(target)) as copy:
            connection.backup(copy)
    except (OSError, sqlite3.Error) as exc:
        target.unlink(missing_ok=True)
        raise UpdateError(f"The library's database couldn't be backed up ({exc}): nothing was updated.")
    backups = [path for path in folder.glob("miningcat-*.db") if _backup_version(path)]
    for old in sorted(backups, key=_backup_version)[:-DATABASE_BACKUPS]:
        old.unlink(missing_ok=True)
    return target


def _backup_version(path: Path) -> tuple[int, int, int] | None:
    """The version of a backup of backup_database, None for another file (the user's: never removed)."""
    try:
        return parse_version(path.stem.removeprefix("miningcat-"))
    except ValueError:
        return None


def _pending_path() -> Path:
    return PROJECT_ROOT / UPDATE_DIR / PENDING_FILE


def read_pending() -> dict | None:
    """The last update of the release whose packages aren't installed yet: {"from", "to", "changed"}."""
    try:
        pending = json.loads(_pending_path().read_text(encoding="utf-8"))
    except OSError, ValueError:
        return None
    return pending if isinstance(pending, dict) and pending.get("from") else None


def pending_install() -> str:
    """The version an update of the release came from when its packages still have to be installed (it failed, or
    MiningCat stopped meanwhile), else "". The launcher installs them before the server starts."""
    pending = read_pending() if is_release() else None
    return pending["from"] if pending else ""


def update_release(check_: UpdateCheck, install: bool = True) -> UpdateResult:
    """Updates the release in place to `check_.target`: downloads its update archive (the code alone, checked against
    the release's SHA-256), writes the files that changed, then installs the packages whose requirements changed
    (unless not `install`: the caller does it, with install_packages)."""
    off = why_off()
    if off:
        raise UpdateError(off)
    if current_version() != check_.current:
        raise UpdateError("MiningCat changed since the check: check again.")
    data = _download_update(check_)
    backup_database(check_.current)
    work = PROJECT_ROOT / UPDATE_DIR
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as unpacked:
        new_root = _unpack(data, Path(unpacked))
        if (new_root / VERSION_FILE).read_text(encoding="utf-8").strip() != check_.target:
            raise UpdateError(f"The update archive isn't MiningCat {check_.target}'s.")

        def write_pending(changed: set[str]) -> None:
            """Before the first file is written: if MiningCat stops halfway, the next launch installs the packages."""
            _pending_path().write_text(
                json.dumps({"from": check_.current, "to": check_.target, "changed": sorted(changed)}), encoding="utf-8"
            )

        try:
            apply_release(new_root, write_pending)
        except UpdateError:
            _pending_path().unlink(missing_ok=True)  # The old files are back, so there is nothing to install.
            raise
    return UpdateResult(1, install_packages(check_.current) if install else 0)


if __name__ == "__main__":
    sys.exit(install_since(sys.argv[1]))
