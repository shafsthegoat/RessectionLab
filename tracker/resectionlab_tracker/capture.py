"""AVFoundation capture. Each camera has its own serial queue and one frame slot.

The output timestamp belongs to the capture session clock, not the Python
callback. Convert it through the host clock before comparing with Unix time.
"""
from __future__ import annotations

from contextlib import AbstractContextManager
import math
import sys
import threading
import time

import cv2
import numpy as np

DEFAULT_SIZE = (1920, 1080)
AUTO_RATES = (60, 30)

if sys.platform == "darwin":
    import AVFoundation as av
    import CoreMedia as cm
    import dispatch
    from Foundation import NSObject
    import objc
    import Quartz as cv


def _devices():
    if sys.platform != "darwin":
        raise RuntimeError("Live capture requires AVFoundation on macOS")
    types = [av.AVCaptureDeviceTypeBuiltInWideAngleCamera, av.AVCaptureDeviceTypeExternal,
             av.AVCaptureDeviceTypeContinuityCamera]
    discovery = av.AVCaptureDeviceDiscoverySession.discoverySessionWithDeviceTypes_mediaType_position_(
        types, av.AVMediaTypeVideo, av.AVCaptureDevicePositionUnspecified)
    found = list(discovery.devices())
    names = [str(d.localizedName()) for d in found]
    # Two identical UVC cameras can have the same localised name.
    return {name if names.count(name) == 1 else f"{name} ({d.uniqueID()})": d
            for name, d in zip(names, found)}


def devices() -> list[str]:
    return list(_devices())


class LatestFrame:
    def __init__(self):
        self.lock = threading.Lock()
        self.pending = None
        self.last_ms = -math.inf

    def put(self, epoch_ms, frame):
        with self.lock:
            if math.isfinite(epoch_ms) and epoch_ms > self.last_ms:
                self.last_ms = epoch_ms
                self.pending = (epoch_ms, frame)

    def latest(self):
        with self.lock:
            item, self.pending = self.pending, None
        if item and -1 <= time.time_ns() / 1e6 - item[0] <= 120:
            return item
        return None


def _bgr(buffer):
    if cv.CVPixelBufferLockBaseAddress(buffer, cv.kCVPixelBufferLock_ReadOnly):
        raise RuntimeError("Could not read the capture buffer")
    try:
        pixel_format = cv.CVPixelBufferGetPixelFormatType(buffer)
        if pixel_format not in (cv.kCVPixelFormatType_32BGRA, cv.kCVPixelFormatType_OneComponent8):
            raise RuntimeError("Unexpected camera pixel format")
        width, height = cv.CVPixelBufferGetWidth(buffer), cv.CVPixelBufferGetHeight(buffer)
        stride = cv.CVPixelBufferGetBytesPerRow(buffer)
        raw = cv.CVPixelBufferGetBaseAddress(buffer).as_buffer(height * stride)
        if pixel_format == cv.kCVPixelFormatType_OneComponent8:
            gray = np.ndarray((height, width), np.uint8, raw, strides=(stride, 1))
            return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        pixels = np.ndarray((height, width, 4), np.uint8, raw, strides=(stride, 4, 1))
        return cv2.cvtColor(pixels, cv2.COLOR_BGRA2BGR)  # own the copy after unlocking
    finally:
        cv.CVPixelBufferUnlockBaseAddress(buffer, cv.kCVPixelBufferLock_ReadOnly)


def _epoch_ms(pts, clock):
    host = cm.CMClockGetHostTimeClock()
    when = cm.CMSyncConvertTime(pts, clock, host)
    now = cm.CMClockGetTime(host)
    wall = time.time_ns() / 1e6
    return wall + 1000 * cm.CMTimeGetSeconds(cm.CMTimeSubtract(when, now))


if sys.platform == "darwin":
    class RLFrameSink(NSObject, protocols=[objc.protocolNamed("AVCaptureVideoDataOutputSampleBufferDelegate")]):
        def captureOutput_didOutputSampleBuffer_fromConnection_(self, output, sample, connection):
            try:
                if not self.started.is_set():
                    self.started.set()
                if not self.configured:
                    return
                clock = self.session.synchronizationClock()
                if clock is None:
                    return
                epoch = _epoch_ms(cm.CMSampleBufferGetPresentationTimeStamp(sample), clock)
                if -1 <= time.time_ns() / 1e6 - epoch <= 120:
                    self.frames.put(epoch, _bgr(cm.CMSampleBufferGetImageBuffer(sample)))
            except Exception as exc:
                # Exceptions must not cross the native delegate boundary.
                self.failure = str(exc)


def _choose_format(device, size, fps):
    """Choose the capture format and its supported rate before opening the input."""
    rates = AUTO_RATES if fps is None else (fps,)
    candidates = []
    for fmt in device.formats():
        desc = fmt.formatDescription()
        dim = cm.CMVideoFormatDescriptionGetDimensions(desc)
        if (dim.width, dim.height) != tuple(size):
            continue
        ranges = fmt.videoSupportedFrameRateRanges()
        for rate in rates:
            if any(r.minFrameRate() <= rate <= r.maxFrameRate() for r in ranges):
                codec = cm.CMFormatDescriptionGetMediaSubType(desc).to_bytes(4, 'big')
                candidates.append((rate, codec in (b'jpeg', b'dmb1', b'MJPG', b'mjpg'), fmt))
                break
    if not candidates:
        requested = " or ".join(map(str, rates))
        raise ValueError(f"No camera format for {size[0]} × {size[1]} at {requested} Hz")
    # Prefer a faster capture over MJPEG. Use codec preference only to break ties.
    rate, _, fmt = max(candidates, key=lambda entry: entry[:2])
    return fmt, rate


class Camera(AbstractContextManager):
    def __init__(self, name: str, size=DEFAULT_SIZE, fps=None):
        device = _devices().get(name)
        if device is None:
            raise ValueError(f"Camera not connected: {name}")
        self.name, self.serial, self.size = name, str(device.uniqueID()), tuple(size)
        fmt, self.fps = _choose_format(device, self.size, fps)
        source, error = av.AVCaptureDeviceInput.deviceInputWithDevice_error_(device, None)
        if source is None:
            raise RuntimeError(f"Cannot open {name}: {error}")
        self.session = av.AVCaptureSession.alloc().init()
        self.output = av.AVCaptureVideoDataOutput.alloc().init()
        self.output.setAlwaysDiscardsLateVideoFrames_(True)
        encoding = cm.CMFormatDescriptionGetMediaSubType(fmt.formatDescription())
        pixel_format = (cv.kCVPixelFormatType_OneComponent8 if encoding == cv.kCVPixelFormatType_OneComponent8
                        else cv.kCVPixelFormatType_32BGRA)
        self.output.setVideoSettings_({cv.kCVPixelBufferPixelFormatTypeKey: pixel_format})
        self.session.beginConfiguration()
        try:
            if not self.session.canAddInput_(source):
                raise RuntimeError("Camera input is unavailable")
            self.session.addInput_(source)
            if not self.session.canAddOutput_(self.output):
                raise RuntimeError("Camera output is unavailable")
            self.session.addOutput_(self.output)
            conn = self.output.connectionWithMediaType_(av.AVMediaTypeVideo)
            if conn and conn.isVideoMirroringSupported():
                conn.setAutomaticallyAdjustsVideoMirroring_(False)
                conn.setVideoMirrored_(False)
        finally:
            self.session.commitConfiguration()
        self.sink = RLFrameSink.alloc().init()
        self.sink.session, self.sink.frames, self.sink.failure = self.session, LatestFrame(), None
        self.queue = dispatch.dispatch_queue_create(b"org.resectionlab.frames", None)
        self.sink.started = threading.Event()
        self.sink.configured = False
        self.output.setSampleBufferDelegate_queue_(self.sink, self.queue)
        try:
            self.session.startRunning()
            if not self.session.isRunning():
                raise RuntimeError(f"Camera failed to start: {name}. Check macOS camera permission.")
            # Starting a macOS High session can silently replace the selected
            # input with its 30 Hz counterpart. Select the exact format on
            # the running session before allowing any samples into the slot.
            self.sink.started.wait(timeout=2)
            ok, error = device.lockForConfiguration_(None)
            if not ok:
                raise RuntimeError(str(error))
            try:
                device.setActiveFormat_(fmt)
                duration = cm.CMTimeMake(1, self.fps)
                device.setActiveVideoMinFrameDuration_(duration)
                device.setActiveVideoMaxFrameDuration_(duration)
            finally:
                device.unlockForConfiguration()
            self.sink.configured = True
            fallback = " (60 fps unavailable)" if fps is None and self.fps == 30 else ""
            print(f"Capture configured at {self.size[0]} × {self.size[1]}, {self.fps} fps{fallback}",
                  file=sys.stderr, flush=True)
        except BaseException:
            self.close()
            raise

    def latest(self):
        if self.sink.failure:
            raise RuntimeError(self.sink.failure)
        frame = self.sink.frames.latest()
        if frame is not None and frame[1].shape[:2] != self.size[::-1]:
            raise RuntimeError("Capture resolution changed. Calibrate the new resolution before use.")
        return frame

    def close(self):
        self.output.setSampleBufferDelegate_queue_(None, None)
        if self.session.isRunning():
            self.session.stopRunning()

    def __exit__(self, *args):
        self.close()
