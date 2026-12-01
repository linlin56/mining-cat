"""Plays the mirrored sound on the computer: while it mirrors, the phone sends its sound to the receiver instead of
playing it. With sounddevice (PortAudio, in the AirPlay component), else with ffplay (when FFmpeg comes with it: not
in MiningCat's download), fed raw samples."""
import queue
import shutil
import subprocess
import threading

import numpy as np

# About 1.5 s of sound waiting to be played: beyond it (the output stuck), the newest sound is dropped rather than delayed.
_MAX_CHUNKS = 150


class _SoundDevice:
    def __init__(self, rate: int):
        import sounddevice

        self._stream = sounddevice.RawOutputStream(samplerate=rate, channels=2, dtype="float32", latency="low")
        self._stream.start()

    def write(self, data: bytes) -> None:
        self._stream.write(data)

    def close(self) -> None:
        self._stream.stop()
        self._stream.close()


class _Ffplay:
    def __init__(self, rate: int):
        self._process = subprocess.Popen(
            ["ffplay", "-nodisp", "-loglevel", "error", "-fflags", "nobuffer", "-f", "f32le", "-ar", str(rate),
             "-ch_layout", "stereo", "-i", "pipe:0"],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def write(self, data: bytes) -> None:
        if self._process.poll() is not None:
            raise OSError("ffplay stopped")
        self._process.stdin.write(data)
        self._process.stdin.flush()

    def close(self) -> None:
        self._process.kill()


def _output_class():
    """sounddevice when PortAudio loads (bundled on Windows and macOS, libportaudio2 on Linux), else ffplay, else None."""
    try:
        import sounddevice  # noqa: F401  (raises OSError without PortAudio)
        return _SoundDevice
    except (ImportError, OSError):
        return _Ffplay if shutil.which("ffplay") else None


class Player:
    def __init__(self, rate: int, log=print):
        self._rate = rate
        self._log = log
        self._chunks: queue.Queue[bytes | None] = queue.Queue(maxsize=_MAX_CHUNKS)
        self._output = None
        self._thread: threading.Thread | None = None
        self._output_class = _output_class()
        self._failed = False  # the output failed once: said in the log once
        self.gain = 1.0
        if self._output_class is None:
            log("Neither sounddevice (the AirPlay component) nor ffplay can play sound here: the phone's sound won't be "
                "played on this computer (it's still recorded for the cards)")

    def play(self, samples: np.ndarray) -> None:
        """float32 samples of shape (2, n)."""
        if self._output_class is None:
            return
        if self._thread is None:
            self._thread = threading.Thread(target=self._feed, name="airplay-playback", daemon=True)
            self._thread.start()
        try:
            self._chunks.put_nowait((samples.T * self.gain).astype("<f4").tobytes())
        except queue.Full:
            pass

    def _feed(self) -> None:
        while True:
            chunk = self._chunks.get()
            if chunk is None:
                break
            try:
                if self._output is None:
                    self._output = self._output_class(self._rate)
                self._output.write(chunk)
            except Exception as exc:  # no output device, unplugged, ffplay gone...: opened again with the next sound
                if not self._failed:
                    self._failed = True
                    self._log(f"The phone's sound can't be played on this computer ({exc})")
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
        try:
            self._chunks.put_nowait(None)
        except queue.Full:
            pass
        self._thread.join(timeout=2)
