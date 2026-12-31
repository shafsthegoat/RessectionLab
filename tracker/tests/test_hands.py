import json
from threading import Event, get_ident
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab_tracker import vision
from resectionlab_tracker.hands import desk_landmarks, held_pens, MediaPipeHands
from resectionlab_tracker.pens import Pose


def test_normalized_unmirrored_wrist_and_relative_depth_in_mm():
    points = np.tile([.5, .5, 0.], (21, 1))
    points[1] = [.6, .4, 0.]
    points[2, 2] = -.025
    k = np.array([[1000., 0, 640], [0, 1000., 360], [0, 0, 1.]])
    to_desk = Pose(np.diag([1., -1., -1.]), np.array([122.5, 87.5, 500.]))
    desk = desk_landmarks(points, (1280, 720), k, None, to_desk)
    np.testing.assert_allclose(desk[0], [122.5, 87.5, 0])
    np.testing.assert_allclose(desk[1] - desk[0], [64, 36, 0])
    np.testing.assert_allclose(desk[2] - desk[0], [0, 0, 16])
    assert desk_landmarks(points[:20], (1280, 720), k, None, to_desk) is None


def test_mediapipe_preserves_subject_handedness_and_raw_image_direction():
    backend = MediaPipeHands.__new__(MediaPipeHands)
    backend.mp = SimpleNamespace(ImageFormat=SimpleNamespace(SRGB=0), Image=lambda **kw: kw["data"])
    backend.last_ms = -1
    seen = []

    def infer(rgb, at):
        seen.append(at)
        np.testing.assert_array_equal(rgb[0, 0], [100, 0, 0])
        return SimpleNamespace(handedness=[[SimpleNamespace(category_name="Right", score=.93)]],
                               hand_landmarks=[[SimpleNamespace(x=.2, y=.3, z=.4)]*21])

    backend.detector = SimpleNamespace(detect_for_video=infer)
    bgr = np.zeros((3, 4, 3), np.uint8)
    bgr[0, 0, 2] = 100
    result = backend.detect(20., bgr)
    backend.detect(20.75, bgr)
    assert seen == [20, 21]
    assert result[0]["slot"] == "right" and result[0]["landmarks"][0] == [.2, .3, .4]


def test_nearest_wrist_independent_of_pen_id_and_ambiguous_or_missing_tracking():
    hands = [dict(slot="left", landmarks=[[0., 0., 0.]]*21, confidence=.9),
             dict(slot="right", landmarks=[[150., 0., 0.]]*21, confidence=.9)]
    pens = {"A": dict(pen="A", position=[15., 10., 40.]), "B": dict(pen="B", position=[120., 3., 0.])}
    assert held_pens(hands, pens) == {"left": pens["A"], "right": pens["B"]}
    assert not held_pens([], pens)
    pens["A"]["position"] = [75., 0., 0.]
    assert held_pens(hands, pens) == {"right": pens["B"]}
    hands[0]["confidence"] = .1
    hands[1]["confidence"] = .1
    assert not held_pens(hands, pens)


def test_facade_blocks_steering_until_check_and_after_reset(tmp_path, monkeypatch):
    hand = dict(slot="left", landmarks=[[50., 0., 0.]]*21, confidence=.95)
    model = SimpleNamespace(process=lambda *args: [hand], close=lambda: None)
    monkeypatch.setattr(vision, "Hands", lambda *args: model)
    camera = SimpleNamespace(serial="sample", size=(640, 480))
    v = vision.Vision(tmp_path, camera, None)
    image = np.full((480, 640, 3), 255, np.uint8)
    assert v.calibration["step"] == "camera"
    assert v.process(0, image)["pens"] == {}
    v.calibrate("intrinsics")
    assert v.process(20, image)["calibration"]["state"] == "busy"
    with pytest.raises(ValueError, match="dimensions changed"):
        v.process(30, image[:320])
    v.setup.step = "check"
    v.setup.finish("Checked")
    v.setup.offsets = {"A": [0., 0., 100.]}
    # Only A passed. A visible but unverified B must neither steer nor
    # compete for the same wrist.
    v.pens.detect = lambda *args: {"A": Pose(np.eye(3), np.array([45., 0., -100.])),
                                   "B": Pose(np.eye(3), np.array([50., 0., -100.]))}
    frame = v.process(40, image)
    assert frame["hands"] == [hand]
    assert frame["pens"]["left"]["position"] == [45., 0., 0.]
    json.dumps(frame, allow_nan=False)
    v.calibrate("intrinsics")
    assert not v.process(60, image)["pens"]
    v.close()


def test_a_resting_pen_by_the_wrist_does_not_mask_the_pen_in_use():
    hands = [{"slot": "right", "confidence": .95, "landmarks": [[0, 0, 0]]}]
    flat = dict(pen="A", position=[5, 0, 4], quaternion=[.70710678, 0, 0, .70710678])
    lifted = dict(pen="B", position=[36, 22, 58], quaternion=[1, 0, 0, 0])
    center = [0, 0, 0]
    for rest in [flat, dict(flat, position=[0, 80, 8], quaternion=[1, 0, 0, 0])]:
        assert held_pens(hands, {"A": rest}, center) == {"right": rest}
        assert held_pens(hands, {"A": rest, "B": lifted}, center) == {"right": lifted}


def test_marker_detection_overlaps_hand_model_and_joins_on_same_capture(tmp_path, monkeypatch):
    caller = get_ident()
    markers_started, hand_started = Event(), Event()

    def hands(at, bgr, calibration):
        assert get_ident() == caller
        hand_started.set()
        assert markers_started.wait(2)
        return [dict(slot="right", landmarks=[[at, 0, 0]]*21, confidence=.95)]

    def markers(at, gray, *args):
        markers_started.set()
        assert hand_started.wait(2)
        return {"A": Pose(np.eye(3), np.array([at, 0., 0.]))}

    monkeypatch.setattr(vision, "Hands", lambda *args: SimpleNamespace(process=hands, close=lambda: None))
    camera = SimpleNamespace(serial="sample", size=(640, 480))
    v = vision.Vision(tmp_path, camera, None)
    try:
        v.setup.step = "check"
        v.setup.finish("Checked")
        v.setup.offsets = {"A": [0., 0., 0.]}
        v.pens.detect = markers
        for at in (10, 310):
            markers_started.clear()
            hand_started.clear()
            result = v.process(at, np.zeros((480, 640, 3), np.uint8))
            assert result["pens"]["right"]["position"] == [at, 0, 0]
    finally:
        v.close()
