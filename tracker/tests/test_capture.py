import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from resectionlab_tracker import capture


@pytest.fixture
def camera_device(monkeypatch):
    """Test through Camera's configuration path without discovery or a real input."""
    for name in ("av", "cm", "cv", "dispatch", "RLFrameSink"):
        monkeypatch.setattr(capture, name, Mock(), raising=False)
    session = capture.av.AVCaptureSession.alloc().init()
    session.startRunning.side_effect = lambda: capture.RLFrameSink.alloc().init().started.set()
    capture.cm.CMVideoFormatDescriptionGetDimensions.side_effect = lambda desc: desc
    capture.cm.CMFormatDescriptionGetMediaSubType.side_effect = lambda desc: int.from_bytes(desc.codec, "big")
    capture.cm.CMTimeMake.side_effect = lambda n, d: (n, d)
    capture.av.AVCaptureDeviceInput.deviceInputWithDevice_error_.return_value = (object(), None)
    device = Mock()
    device.lockForConfiguration_.return_value = (True, None)
    monkeypatch.setattr(capture, "_devices", lambda: {"Phone": device})
    return device


def video_format(*ranges, size=(1920, 1080), codec=b"420v"):
    fmt = Mock()
    fmt.formatDescription.return_value = SimpleNamespace(width=size[0], height=size[1], codec=codec)
    fmt.videoSupportedFrameRateRanges.return_value = [
        Mock(minFrameRate=Mock(return_value=low), maxFrameRate=Mock(return_value=high))
        for low, high in ranges
    ]
    return fmt


@pytest.mark.parametrize("maximum,expected", [(120, 60), (60, 60), (59.94, 30), (30, 30)])
def test_auto_rate_configures_both_frame_durations_at_1080p(camera_device, capsys, maximum, expected):
    hd = video_format((24, maximum))
    camera_device.formats.return_value = [video_format((30, 60), size=(1280, 720)), hd]
    with capture.Camera("Phone") as camera:
        assert (camera.size, camera.fps) == ((1920, 1080), expected)
        camera_device.setActiveFormat_.assert_called_once_with(hd)
        camera_device.setActiveVideoMinFrameDuration_.assert_called_once_with((1, expected))
        camera_device.setActiveVideoMaxFrameDuration_.assert_called_once_with((1, expected))
    message = capsys.readouterr().err
    assert f"1920 × 1080, {expected} fps" in message
    assert ("60 fps unavailable" in message) == (expected == 30)


def test_rate_outranks_codec_and_explicit_rates_remain_exact(camera_device):
    slow = video_format((30, 30), codec=b"MJPG")
    fast = video_format((24, 30), (60, 60), (120, 120))
    camera_device.formats.return_value = [slow, fast]

    def choose(fps):
        return capture._choose_format(camera_device, (1920, 1080), fps)

    assert choose(None) == (fast, 60)
    assert choose(30) == (slow, 30)
    assert choose(120) == (fast, 120)
    camera_device.formats.return_value = [slow]
    with pytest.raises(ValueError, match="at 60 Hz"):
        choose(60)


def test_unsupported_resolution_or_rates_fail_before_camera_input(camera_device):
    camera_device.formats.return_value = [video_format((24, 25)), video_format((30, 60), size=(1280, 720))]
    with pytest.raises(ValueError, match="1920 × 1080 at 60 or 30 Hz"):
        capture.Camera("Phone")
    capture.av.AVCaptureDeviceInput.deviceInputWithDevice_error_.assert_not_called()


def test_camera_access_failure_is_not_a_rate_fallback(camera_device):
    camera_device.formats.return_value = [video_format((30, 60))]
    open_input = capture.av.AVCaptureDeviceInput.deviceInputWithDevice_error_
    open_input.return_value = (None, "access denied")
    with pytest.raises(RuntimeError, match="access denied"):
        capture.Camera("Phone")
    open_input.assert_called_once()


def test_one_pending_frame_only(monkeypatch):
    monkeypatch.setattr(time, 'time_ns', lambda: 1000_000_000)
    q = capture.LatestFrame()
    for t in (1, 200, 879):
        q.put(t, t)
    assert q.latest() is None
    for t in (880, 990, 960):
        q.put(t, t)
    assert q.latest() == (990, 990)
    assert q.latest() is None
    q.put(1002, 'future')
    assert q.latest() is None


@pytest.mark.skipif(sys.platform != 'darwin', reason='Core Media is macOS only')
def test_capture_clock_and_padded_buffer():
    cm, cv = capture.cm, capture.cv
    host = cm.CMClockGetHostTimeClock()
    then = cm.CMTimeSubtract(cm.CMClockGetTime(host), cm.CMTimeMake(60, 1000))
    assert time.time_ns()/1e6 - capture._epoch_ms(then, host) == pytest.approx(60, abs=3)
    status, b = cv.CVPixelBufferCreate(None, 9, 3, cv.kCVPixelFormatType_32BGRA, None, None)
    assert status == 0
    cv.CVPixelBufferLockBaseAddress(b, 0)
    stride = cv.CVPixelBufferGetBytesPerRow(b)
    buf = cv.CVPixelBufferGetBaseAddress(b).as_buffer(stride * 3)
    buf[stride:stride+4] = bytes([1, 2, 3, 255])
    cv.CVPixelBufferUnlockBaseAddress(b, 0)
    frame = capture._bgr(b)
    assert frame.shape == (3, 9, 3)
    assert list(frame[1, 0]) == [1, 2, 3]


@pytest.mark.skipif(sys.platform != 'darwin', reason='Core Video is macOS only')
def test_padded_monochrome_pixels_convert_to_owned_bgr():
    cv = capture.cv
    status, buffer = cv.CVPixelBufferCreate(None, 9, 3, cv.kCVPixelFormatType_OneComponent8, None, None)
    assert status == 0
    cv.CVPixelBufferLockBaseAddress(buffer, 0)
    stride = cv.CVPixelBufferGetBytesPerRow(buffer)
    raw = cv.CVPixelBufferGetBaseAddress(buffer).as_buffer(stride * 3)
    raw[stride:stride+2] = bytes([32, 201])
    cv.CVPixelBufferUnlockBaseAddress(buffer, 0)
    frame = capture._bgr(buffer)
    assert frame.shape == (3, 9, 3)
    assert frame[1, :2].tolist() == [[32] * 3, [201] * 3]
    assert frame.flags.owndata
