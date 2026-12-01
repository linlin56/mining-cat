"""Plays the mirrored sound on the computer: while it mirrors, the phone sends its sound to the receiver instead of
playing it. With ffplay (installed with ffmpeg), fed raw samples through a pipe."""
import queue
import shutil
import subprocess
import threading

import numpy as np

# About 1.5 s of sound waiting for ffplay: beyond it (ffplay stuck), the newest sound is dropped rather than delayed.
_MAX_CHUNKS = 150


class Player:
    def __init__(self, rate: int, log=print):
        self._rate = rate
        self._log = log
        self._chunks: queue.Queue[bytes] = queue.Queue(maxsize=_MAX_CHUNKS)
        self._process: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._missing = shutil.which("ffplay") is None
        self.gain = 1.0
        if self._missing:
            log("ffplay isn't installed (it comes with ffmpeg): the phone's sound won't be played on this computer")

    def play(self, samples: np.ndarray) -> None:
        """float32 samples of shape (2, n)."""
        if self._missing:
            return
        if self._thread is None:
            self._thread = threading.Thread(target=self._feed, name="airplay-playback", daemon=True)
            self._thread.start()
        try:
            self._chunks.put_nowait((samples.T * self.gain).astype("<f4").tobytes())
        except queue.Full:
            pass

    def _start(self) -> subprocess.Popen:
        return subprocess.Popen(
            ["ffplay", "-nodisp", "-loglevel", "error", "-fflags", "nobuffer", "-f", "f32le", "-ar", str(self._rate),
             "-ch_layout", "stereo", "-i", "pipe:0"],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _feed(self) -> None:
        while True:
            chunk = self._chunks.get()
            if chunk is None:
                return
            try:
                if self._process is None or self._process.poll() is not None:
                    self._process = self._start()
                self._process.stdin.write(chunk)
                self._process.stdin.flush()
            except (OSError, ValueError):
                self._process = None

    def close(self) -> None:
        if self._thread is not None:
            try:
                self._chunks.put_nowait(None)
            except queue.Full:
                pass
        if self._process is not None:
            self._process.kill()
            self._process = None
