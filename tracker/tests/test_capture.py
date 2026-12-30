import sys
import time
import pytest
from resectionlab_tracker import capture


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
