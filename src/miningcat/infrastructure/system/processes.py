import os
import re
import subprocess
from collections.abc import Callable

from miningcat.config.runtime import SRC_DIR


def start(args: list[str]) -> subprocess.Popen:
    """Starts a process of the app (from SRC_DIR), its output (stdout and stderr) read line by line as text."""
    return subprocess.Popen(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        cwd=str(SRC_DIR),
        env={**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONUTF8": "1"},
        encoding="utf-8",
    )


def run(args: list[str], on_line: Callable[[str], None]) -> int:
    """Runs a process of the app until it ends, passing each line of its output on. Returns its exit code."""
    proc = start(args)
    for line in proc.stdout:
        on_line(line)
    proc.wait()
    return proc.returncode


def stop(proc: subprocess.Popen, timeout: float = 5) -> None:
    """SIGTERM lets the process shut down cleanly; it's killed if it doesn't in time."""
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()


# A process of MiningCat: always started as a module of the package (python -m miningcat...).
_MININGCAT_COMMAND = re.compile(r"-m\s+miningcat\b")


def _processes() -> list[tuple[int, int, str]]:
    """(pid, parent pid, command line) of every process.
    Raises OSError or subprocess.SubprocessError when the system doesn't tell."""
    if os.name == "nt":
        script = (
            "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
            'Get-CimInstance Win32_Process | ForEach-Object { "$($_.ProcessId) $($_.ParentProcessId) $($_.CommandLine)" }'
        )
        args = ["powershell", "-NoProfile", "-NonInteractive", "-Command", script]
    else:
        args = ["ps", "-A", "-o", "pid=,ppid=,command="]
    # Bytes decoded here: a command line in another encoding (Windows' OEM code page) must not stop the launcher.
    out = subprocess.run(args, capture_output=True, check=True, timeout=30).stdout.decode("utf-8", errors="replace")
    processes = []
    for line in out.splitlines():
        parts = line.split(maxsplit=2)
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            processes.append((int(parts[0]), int(parts[1]), parts[2] if len(parts) == 3 else ""))
    return processes


def others_running() -> bool | None:
    """Whether another process of MiningCat runs, this one and its ancestors aside (on Windows, the launchers that started it again after updates wait for it).
    None when the system doesn't tell."""
    try:
        processes = _processes()
    except OSError, subprocess.SubprocessError:
        return None
    parents = {pid: ppid for pid, ppid, _ in processes}
    mine, pid = set(), os.getpid()
    while pid not in mine:  # This goes up the chain of parents until one the listing doesn't have, or a loop.
        mine.add(pid)
        pid = parents.get(pid, pid)
    mine.add(os.getppid())
    return any(pid not in mine and _MININGCAT_COMMAND.search(command) for pid, _, command in processes)
