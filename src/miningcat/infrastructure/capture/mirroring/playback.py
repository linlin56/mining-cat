"""Plays the mirrored sound on the computer: while it mirrors, an iPhone sends its sound to the receiver instead of
playing it (an Android device too, when asked to). With sounddevice (PortAudio, in the AirPlay and Android components),
else with ffplay (when FFmpeg comes with it: not in MiningCat's download), fed raw samples."""

import shutil
import subprocess
import threading
from collections import deque

import numpy as np

# These bound the sound waiting to be played, in seconds, because sound played at the speed it comes keeps any delay once taken.
# Such delays come from the output opening or a burst after a Wi-Fi hiccup.
# Beyond MAX, the oldest sound is dropped, down to CUSHION.
MAX_WAITING_S = 0.15
# Kept ahead when the sound starts, or runs out: the packets don't come at a regular pace.
CUSHION_S = 0.05
_FRAME_BYTES = 8  # It is a float32 for each of the two channels.


class _SoundDevice:
    def __init__(self, rate: int):
        import sounddevice

        self._stream = sounddevice.RawOutputStream(samplerate=rate, channels=2, dtype="float32", latency="low")
        self._stream.start()

    def write(self, data: bytes) -> bool:
        """Whether the sound had run out before it."""
        return bool(self._stream.write(data))

    def close(self) -> None:
        self._stream.stop()
        self._stream.close()


class _Ffplay:
    def __init__(self, rate: int):
        self._process = subprocess.Popen(
            [
                "ffplay",
                "-nodisp",
                "-loglevel",
                "error",
                "-fflags",
                "nobuffer",
                "-f",
                "f32le",
                "-ar",
                str(rate),
                "-ch_layout",
                "stereo",
                "-i",
                "pipe:0",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def write(self, data: bytes) -> bool:
        if self._process.poll() is not None:
            raise OSError("ffplay stopped")
        self._process.stdin.write(data)
        self._process.stdin.flush()
        return False

    def close(self) -> None:
        self._process.kill()


def _output_class():
    """sounddevice when PortAudio loads (bundled on Windows and macOS, libportaudio2 on Linux), else ffplay, else None."""
    try:
        import sounddevice  # noqa: F401  (raises OSError without PortAudio)

        return _SoundDevice
    except ImportError, OSError:
        return _Ffplay if shutil.which("ffplay") else None


class Player:
    def __init__(self, rate: int, log=print):
        self._rate = rate
        self._log = log
        self._chunks: deque[bytes] = deque()
        self._waiting = 0  # This counts the samples in them.
        self._changed = threading.Condition()
        self._closing = False
        self._output = None
        self._thread: threading.Thread | None = None
        self._output_class = _output_class()
        self._failed = False  # This makes a failing output show in the log only once.
        self.gain = 1.0
        if self._output_class is None:
            log(
                "Neither sounddevice (the AirPlay and Android components) nor ffplay can play sound here: the device's "
                "sound won't be played on this computer (it's still recorded for the cards)"
            )

    def play(self, samples: np.ndarray) -> None:
        """float32 samples of shape (2, n)."""
        if self._output_class is None:
            return
        if self._thread is None:
            self._thread = threading.Thread(target=self._feed, name="mirroring-playback", daemon=True)
            self._thread.start()
        with self._changed:
            self._chunks.append((samples.T * self.gain).astype("<f4").tobytes())
            self._waiting += samples.shape[1]
            if self._waiting > MAX_WAITING_S * self._rate:
                while len(self._chunks) > 1 and self._waiting > CUSHION_S * self._rate:
                    self._waiting -= len(self._chunks.popleft()) // _FRAME_BYTES
            self._changed.notify()

    @property
    def waiting_s(self) -> float:
        return self._waiting / self._rate

    def _next(self) -> bytes | None:
        with self._changed:
            self._changed.wait_for(lambda: self._chunks or self._closing)
            if self._closing:
                return None
            chunk = self._chunks.popleft()
            self._waiting -= len(chunk) // _FRAME_BYTES
            return chunk

    def _feed(self) -> None:
        silence = bytes(int(CUSHION_S * self._rate) * _FRAME_BYTES)
        while (chunk := self._next()) is not None:
            try:
                if self._output is None:
                    self._output = self._output_class(self._rate)
                if self._output.write(chunk):
                    self._output.write(silence)  # The next sound gathers meanwhile.
            except (
                Exception
            ) as exc:  # The output is opened again with the next sound, after a missing device or a missing ffplay.
                if not self._failed:
                    self._failed = True
                    self._log(f"The device's sound can't be played on this computer ({exc})")
                self._close_output()
        self._close_output()

    def _close_output(self) -> None:
        output, self._output = self._output, None
        if output is not None:
            try:
                output.close()
            except Exception:
                pass

    def close(self) -> None:
        if self._thread is None:
            return
        with self._changed:
            self._closing = True
            self._changed.notify()
        self._thread.join(timeout=2)
