"""The captured window as a video, with ScreenCaptureKit's stream: about 30 ms behind the window at 30 images/s, when
screenshots one by one (MacOSCapture.grab_frame) give 10 images/s."""

import queue
import threading

import numpy as np

from miningcat.infrastructure.capture.base import CaptureError
from miningcat.infrastructure.capture.video import VideoStream

_BGRA = 0x42475241  # This is kCVPixelFormatType_32BGRA.
_READ_ONLY = 1  # This is kCVPixelBufferLock_ReadOnly.
_TIMEOUT_S = 5
_USER_STOPPED = -3817  # This is SCStreamErrorUserStopped, sent when the user stops it from the menu bar.

_sink_class = None


# Defined once, when the first stream starts: pyobjc classes are registered with the Objective-C runtime by name.
def _video_sink_class():
    global _sink_class
    if _sink_class is None:
        import CoreMedia
        import objc
        import Quartz
        import ScreenCaptureKit
        from Foundation import NSObject

        class MiningCatVideoSink(
            NSObject, protocols=[objc.protocolNamed("SCStreamOutput"), objc.protocolNamed("SCStreamDelegate")]
        ):
            def initWithImage_stopped_(self, on_image, on_stopped):
                self = objc.super(MiningCatVideoSink, self).init()
                if self is not None:
                    self.on_image, self.on_stopped = on_image, on_stopped
                return self

            def stream_didOutputSampleBuffer_ofType_(self, _stream, sample_buffer, output_type):
                if output_type != ScreenCaptureKit.SCStreamOutputTypeScreen:
                    return
                buffer = CoreMedia.CMSampleBufferGetImageBuffer(sample_buffer)
                if buffer is None:  # Nothing changed in the window.
                    return
                Quartz.CVPixelBufferLockBaseAddress(buffer, _READ_ONLY)
                try:
                    height = Quartz.CVPixelBufferGetHeight(buffer)
                    width = Quartz.CVPixelBufferGetWidth(buffer)
                    row = Quartz.CVPixelBufferGetBytesPerRow(buffer)
                    data = Quartz.CVPixelBufferGetBaseAddress(buffer).as_buffer(row * height)
                    # The pixels are copied because the buffer goes back to the stream.
                    pixels = np.frombuffer(data, np.uint8).reshape(height, row // 4, 4)[:, :width].copy()
                finally:
                    Quartz.CVPixelBufferUnlockBaseAddress(buffer, _READ_ONLY)
                self.on_image(pixels)

            def stream_didStopWithError_(self, _stream, error):
                self.on_stopped(
                    str(error.localizedDescription()) if error else "The capture stopped.", error.code() if error else 0
                )

        _sink_class = MiningCatVideoSink
    return _sink_class


class MacOSVideoStream(VideoStream):
    """`bounds`: the window's bounds now, `find`: its SCWindow now (they raise CaptureError when it's gone)."""

    def __init__(self, SCK, sck_window, bounds, fps: int, find):
        super().__init__()
        self._SCK, self._bounds, self._fps, self._find = SCK, bounds, fps, find
        self._lock = threading.Lock()  # Each page watching the capture calls check().
        self._started = self._stopped = False
        self._open(sck_window)

    def _open(self, sck_window) -> None:
        import dispatch

        SCK = self._SCK
        content_filter = SCK.SCContentFilter.alloc().initWithDesktopIndependentWindow_(sck_window)
        self._scale = content_filter.pointPixelScale() or 1.0
        self._size = self._window_size()
        self._sink = _video_sink_class().alloc().initWithImage_stopped_(self._put, self._on_stopped)
        self._stream = SCK.SCStream.alloc().initWithFilter_configuration_delegate_(
            content_filter, self._config(self._size), self._sink
        )
        self._queue = dispatch.dispatch_queue_create(b"miningcat.capture.video", None)
        added, error = self._stream.addStreamOutput_type_sampleHandlerQueue_error_(
            self._sink, SCK.SCStreamOutputTypeScreen, self._queue, None
        )
        if not added:
            raise CaptureError(
                f"Couldn't show the window live: {error.localizedDescription() if error else 'unknown error'}"
            )

    # When macOS stops the stream (the display slept), check() starts it again unless the user stopped it.
    def _on_stopped(self, message: str, code: int) -> None:
        self._fail(message)
        self._stopped = code != _USER_STOPPED

    def start(self) -> None:
        self._call(self._stream.startCaptureWithCompletionHandler_, "show the window live")
        self._started = True

    def close(self) -> None:
        with self._lock:
            if self._started:
                self._started = False
                try:
                    self._call(self._stream.stopCaptureWithCompletionHandler_, "stop the live view")
                except CaptureError:
                    pass  # It was stopped already, with its window closed.

    # A resized window: the stream would keep sending images of its first size. A closed one sends nothing more.
    def check(self) -> None:
        with self._lock:
            if not self._started:
                return
            try:
                if self._stopped:
                    self._open(self._find())
                    self._call(self._stream.startCaptureWithCompletionHandler_, "show the window live")
                    self._stopped = False
                    return
                size = self._window_size()
                if size != self._size:
                    self._call(
                        lambda done: self._stream.updateConfiguration_completionHandler_(self._config(size), done),
                        "follow the window's size",
                    )
                    self._size = size  # The size is kept only once it worked, so that a failure is tried again.
            except CaptureError as exc:
                self._fail(str(exc))

    def _window_size(self) -> tuple[int, int]:
        bounds = self._bounds()
        return round(bounds["Width"] * self._scale), round(bounds["Height"] * self._scale)

    def _config(self, size: tuple[int, int]):
        import CoreMedia

        config = self._SCK.SCStreamConfiguration.alloc().init()
        # Full Retina resolution, for the OCR: the page gets smaller images.
        config.setWidth_(size[0])
        config.setHeight_(size[1])
        config.setShowsCursor_(False)
        config.setIgnoreGlobalClipSingleWindow_(True)
        config.setPixelFormat_(_BGRA)
        config.setQueueDepth_(3)
        config.setMinimumFrameInterval_(CoreMedia.CMTimeMake(1, self._fps))
        return config

    @staticmethod
    def _call(method, action: str) -> None:
        results = queue.Queue()
        method(results.put)
        try:
            error = results.get(timeout=_TIMEOUT_S)
        except queue.Empty:
            raise CaptureError(f"macOS didn't {action} in time (timeout)") from None
        if error is not None:
            raise CaptureError(f"Couldn't {action}: {error.localizedDescription()}")
