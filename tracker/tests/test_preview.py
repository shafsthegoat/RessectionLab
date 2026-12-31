import json
import socket
from base64 import b64decode
from types import SimpleNamespace

import cv2 as cv
import numpy as np
import pytest

from resectionlab_tracker.pen_calibration import PenTouches
from resectionlab_tracker.pens import Pose
from resectionlab_tracker.preview import draw_preview, draw_target, Preview


def desk():
    return SimpleNamespace(to_desk=Pose(np.diag([1.,-1.,-1.]), np.array([120.,90.,450.])),
                           k=np.array([[1500.,0,960],[0,1500.,540],[0,0,1]]), distortion=None,
                           touch=PenTouches("A"), step="tips", passed=False)


def test_preview_has_open_targets_and_only_reports_a_completed_miss():
    frame = np.zeros((1080,1920,3), np.uint8)
    setup = desk()
    for index in (0, 1):
        setup.touch.index = index
        view, data = draw_preview(frame, setup, {}, False)
        assert view.shape[0] <= 432 and view.shape[1] <= 768 and view.any() and not frame.any()
        assert "delta" not in data
        # The projected corner and surrounding pixels are unobstructed.
        # Compute the actual crop from the same known synthetic camera.
        # Rounding takes place in the full preview before the crop.
        x = round(384+(105+35*index-120)*1500/450*.4) - round(387.5-view.shape[1]/2)
        y = round(216+(90-70)*1500/450*.4) - round(219.5-view.shape[0]/2)
        assert not view[y-6:y+7,x-6:x+7].any()
        assert view[y-16:y+17,x-16:x+17].any()
        setup.touch.offset = np.array([18,0,123])
        fitted, data = draw_preview(frame, setup, {}, False)
        np.testing.assert_equal(fitted, view)
        assert "delta" not in data
    setup.touch.difference = np.array([3.,-4.,7.])
    setup.touch.phase = "retry"
    _, data = draw_preview(frame, setup, {}, False)
    assert data["delta"] == [3,-4,7]
    setup.touch.phase = "faces"
    _, data = draw_preview(frame, setup, {}, True)
    assert "delta" not in data and data["ambiguous"]


@pytest.mark.parametrize("direction", [1, -1])
def test_second_touch_points_from_first_crossing_to_adjacent_corner(direction):
    marks = np.array([[60 - 50 * direction, 30], [60, 30]])
    view = np.zeros((60, 120, 3), np.uint8)
    draw_target(view, marks[0])
    assert not view[30, 35:85].any()

    view.fill(0)
    draw_target(view, marks[1], marks[0])
    assert view[30, 60 - 25 * direction].any()
    assert view[26, 60 - 22 * direction].any()  # Arrowhead
    assert view[30, 60 - 9 * direction].any()   # Centring tick
    for x, y in marks:
        assert not view[y-6:y+7, x-6:x+7].any()

    view.fill(0)
    draw_target(view, marks[1])
    assert not view[30, 60 - 25 * direction].any()


def test_arrow_tracks_the_requested_move_and_reverses_for_an_overshoot():
    frame = np.zeros((1080,1920,3), np.uint8)
    setup = desk()
    t = setup.touch
    t.index = 1
    view, _ = draw_preview(frame, setup, {}, False)
    x = round(384+20*1500/450*.4) - round(387.5-view.shape[1]/2)
    y = round(216+20*1500/450*.4) - round(219.5-view.shape[0]/2)

    def direction():
        view, _ = draw_preview(frame, setup, {}, False)
        return view[y,x-24].any(), view[y,x+24].any()

    assert direction() == (True, False)
    t.cached = True
    assert direction() == (False, False)
    t.phase = "retry"
    t.difference = np.array([35., -.4, .2])
    assert direction() == (False, True)
    t.difference = np.array([0, 0, 2.5])
    assert direction() == (False, False)


def test_local_preview_rate_expiry_and_no_publish_after_check(tmp_path):
    # Short path for macOS domain sockets.
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory(dir='/tmp') as d, socket.socket(socket.AF_UNIX) as server:
        server.bind(d+'/view.sock')
        server.listen()
        server.settimeout(.5)
        v = SimpleNamespace(setup=desk(), pens=SimpleNamespace(detections={},ambiguous=set()))
        image = np.zeros((720,1280,3), np.uint8)
        preview = Preview(Path(d))
        preview.update(1000, image, v)
        with server.accept()[0] as peer:
            peer.settimeout(.1)
            raw = b''
            while not raw.endswith(b'\n'):
                raw += peer.recv(65536)
                preview.flush()
            data = json.loads(raw)
            assert data["pen"] == "A" and data["epochMs"] == 1000
            assert cv.imdecode(np.frombuffer(b64decode(data["jpeg"]), np.uint8),1).shape[1] <= 768
            preview.update(1000+1000/60, image, v)
            assert peer.recv(65536)
            preview.update(1019, image, v)
            with pytest.raises(socket.timeout):
                peer.recv(1)
            v.setup.passed = True
            preview.update(1200, image, v)
            assert peer.recv(1) == b''
