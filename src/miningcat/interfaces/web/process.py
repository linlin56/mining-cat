"""What the web GUI's two processes share (see __main__.py and serve.py), light: __main__.py loads no package that
an update may install again."""

import os
import threading
from enum import Enum

LAUNCHER_MODULE = "miningcat.interfaces.web"
SERVER_MODULE = "miningcat.interfaces.web.serve"
STDIN = 0
# The flag of a process started by another with stdin=PIPE: it stops with it (see watch_parent).
WATCH_PARENT = "--watch-parent"
# Set when MiningCat was found up to date at launch: the home page doesn't look again.
UP_TO_DATE_ENV = "MININGCAT_UP_TO_DATE"


class ServerEnd(Enum):
    """Why the server stopped: the exit code of its process."""

    STOPPED = 0  # The user pressed Ctrl+C.
    PORT_TAKEN = 1  # The server never started.
    RESTART = 3  # An update from the home page restarts to install the packages that changed.


def port_taken(port: int) -> str:
    return f"Port {port} can't be opened: is MiningCat running already? Choose another port with make gui PORT=8080."


def watch_parent(stop) -> int:
    """Calls `stop()` once the process that started this one (with stdin=PIPE) is gone, however it went (killed,
    terminated on Windows): its end of the pipe closes.
    The pipe is read from a copy of its descriptor, and stdin becomes the null device: the processes this one starts
    (jobs, pip, git, ffmpeg) inherit stdin, and on Windows a process starting on a pipe that another reads waits for
    that read to end, forever. Returns that copy: a launcher replaced by exec (__main__.relaunch) hands it on."""
    pipe = os.dup(STDIN)
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, STDIN)
    os.close(null)

    def watch() -> None:
        # The file descriptor, not sys.stdin: its lock, held by this thread, would crash the interpreter's end.
        while os.read(pipe, 4096):
            pass
        stop()

    threading.Thread(target=watch, daemon=True, name="miningcat-parent").start()
    return pipe
