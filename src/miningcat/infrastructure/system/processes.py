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


def _command_lines() -> list[tuple[int, str]]:
    """(pid, command line) of every process. Raises OSError or subprocess.SubprocessError when the system doesn't tell."""
    if os.name == "nt":
        script = 'Get-CimInstance Win32_Process | ForEach-Object { "$($_.ProcessId) $($_.CommandLine)" }'
        args = ["powershell", "-NoProfile", "-NonInteractive", "-Command", script]
    else:
        args = ["ps", "-A", "-o", "pid=,command="]
    out = subprocess.run(args, capture_output=True, text=True, check=True, timeout=30).stdout
    lines = []
    for line in out.splitlines():
        pid, _, command = line.strip().partition(" ")
        if pid.isdigit():
            lines.append((int(pid), command))
    return lines


def others_running() -> bool:
    """Whether another process of MiningCat runs (this one and its parent aside: the launcher that started it again after an update).
    True when the system doesn't tell: the caller then does nothing it couldn't do with MiningCat running."""
    try:
        lines = _command_lines()
    except OSError, subprocess.SubprocessError:
        return True
    mine = {os.getpid(), os.getppid()}
    return any(pid not in mine and _MININGCAT_COMMAND.search(command) for pid, command in lines)
