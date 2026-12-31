"""Synthetic stereo geometry. No camera, model, or stored calibration required."""

import json
from types import SimpleNamespace

import cv2 as cv
import numpy as np
import pytest

from resectionlab_tracker import targets, vision
from resectionlab_tracker.hands import Hands
from resectionlab_tracker.pens import CORNERS, Pose
from resectionlab_tracker.stereo import (
    Lens, PairedFrames, Rig, StereoFrames, alignment, fused_cube, interpolate, rigid_fit,
)
from resectionlab_tracker.stereo_calibrate import StereoCalibration, calibrate_pair, matched_board

SIZE = (1280, 800)


def rig():
    left = Lens(np.array([[1000., 0, 640], [0, 995, 400], [0, 0, 1]]),
                np.array([.05, -.009, .001, .002, .001]))
    right = Lens(np.array([[951., 0, 638], [0, 948, 404], [0, 0, 1]]),
                 np.array([-.07, .005, .004, -.001, .001]))
    rotation = cv.Rodrigues(np.array([.01, .51, -.04]))[0]
    return Rig(left, right, Pose(rotation, -rotation @ [320., 5, 0]))


def images(pair, points):
    return pair.first.project(points), pair.second.project(pair.first_to_second.apply(points))


def camera(name, frames=(), fps=60):
    stream = iter(frames)
    return SimpleNamespace(serial=name, fps=fps, size=SIZE, latest=lambda: next(stream, None))


def test_frame_alignment_preserves_the_pending_primary_without_extrapolation():
    def frames(*times):
        return [None if t is None else (t, str(t)) for t in times]

    primary = camera("A", frames(5, 25, None, 40, 51, 105, 125))
    secondary = camera("B", frames(0, 20, 40, None, None, 100, 120))
    stream = StereoFrames(primary, secondary)
    assert stream.latest() is None
    assert stream.latest() == (5, PairedFrames("5", (0, "0"), (20, "20")))
    assert stream.latest() == (25, PairedFrames("25", (20, "20"), (40, "40")))
    assert stream.latest() == (40, PairedFrames("40", (40, "40"), (40, "40")))
    assert stream.latest() is None
    assert stream.latest() is None  # drop 51: secondary frames 60 ms apart
    assert stream.latest()[0] == 105
    assert stream.latest() is None
    assert alignment(15, 10, 30) == (.25, 0.)
    assert alignment(100, 100, 100) == (0., 0.)
    for args in [(9, 10, 20), (21, 10, 20), (15, 0, 55), (np.nan, 0, 30)]:
        with pytest.raises(ValueError):
            alignment(*args)
    assert interpolate({2: 10, 5: 3}, {2: 20, 3: 4}, .25) == {2: 12.5}
    with pytest.raises(ValueError):
        interpolate({}, {}, 1.2)


def test_metric_depth_at_nine_positions_and_two_heights_with_distortion():
    pair = rig()
    points = np.array([[x, y, z] for z in (500., 600.) for x in (-150., 0., 150.) for y in (-100., 0., 100.)])
    a, b = images(pair, points)
    np.testing.assert_allclose(pair.triangulate(a, b), points, atol=.001)
    with pytest.raises(ValueError):
        pair.triangulate(a, b + [0., 25.])
    with pytest.raises(ValueError):
        pair.triangulate(*images(pair, [[10., 100., -400.]]))
    pair.first_to_second = Pose(np.eye(3), np.zeros(3))
    with pytest.raises(ValueError, match="parallax"):
        pair.triangulate(*images(pair, points))


def cube_images(pair, pose, base=0):
    a, b = images(pair, pose.apply(CORNERS[0]))
    return {base: a}, {base: b}


@pytest.mark.parametrize("base,pen", [(0, "A"), (10, "B")])
def test_cube_pose_single_shared_face_and_pnp_fallback_from_each_side(base, pen):
    pair = rig()
    pose = Pose(cv.Rodrigues(np.array([.3, .12, -.06]))[0], np.array([30., 20., 450.]))
    a, b = cube_images(pair, pose, base)
    for left, right, expected in [(a, b, True), (a, {}, False), ({}, b, False)]:
        fitted, stereo = fused_cube(pen, left, right, pair)
        assert stereo == expected
        np.testing.assert_allclose(fitted.position, pose.position, atol=.002)
        np.testing.assert_allclose(fitted.rotation, pose.rotation, atol=.0001)
        np.testing.assert_allclose(fitted.apply([0, 0, 120]), pose.apply([0, 0, 120]), atol=.005)
        previous = Pose(pose.rotation @ np.diag([-1., -1., 1.]), pose.position)
        assert fused_cube(pen, left, right, pair, previous)[0] is None
    assert fused_cube(pen, {}, {}, pair) == (None, False)
    b[base][1, 1] += 20
    with pytest.raises(ValueError):
        fused_cube(pen, a, b, pair)


def test_rigid_fit_cannot_reflect_and_rejects_line():
    obj = np.vstack(CORNERS)
    assert np.linalg.det(rigid_fit(obj, -obj).rotation) == pytest.approx(1.)
    with pytest.raises(ValueError):
        rigid_fit(np.ones((5, 3)), np.zeros((5, 3)))


def board_images(pair, pose, partial=False):
    obj = targets.BOARD.getChessboardCorners()
    left, right = images(pair, pose.apply(obj))
    ids = np.arange(len(obj), dtype=np.int32)

    def response(pixels, indices):
        return np.float32(pixels[indices, None]), indices[:, None], [], []
    return (response(left, ids[2:] if partial else ids),
            response(right, ids[-3::-1] if partial else ids[::-1]))


def test_calibration_matches_ids_fixes_each_lens_and_rechecks_the_desk(tmp_path):
    pair = rig()
    a, b = camera("A"), camera("B")
    setup = StereoCalibration(tmp_path, a, b)
    setup.detector = SimpleNamespace(detectBoard=lambda frame: frame)
    setup.start("intrinsics")
    rng = np.random.default_rng(92)
    for i in range(80):
        pose = Pose(cv.Rodrigues(rng.uniform(-.5, .5, 3))[0],
                    rng.uniform([-170., -110., 510.], [-50., -40., 680.]))
        first, second = board_images(pair, pose, partial=True)
        setup.observe_pair(400 * i, first, second, second, 0.)
        if setup.state != "busy":
            break
    assert setup.state == "passed" and setup.summary["views"] == 30
    assert setup.samples[0][0][0].shape == (20, 3)
    assert setup.summary["rmsPx"] < .001
    assert setup.load("intrinsics")["pairs"] == 30
    np.testing.assert_allclose(setup.rig.first.matrix, pair.first.matrix, atol=.03)
    np.testing.assert_allclose(setup.rig.second.matrix, pair.second.matrix, atol=.03)
    np.testing.assert_allclose(setup.rig.first_to_second.position, pair.first_to_second.position, atol=.05)
    matches = [sample[0] for sample in setup.samples]
    rig20, rms = calibrate_pair(matches[:20], SIZE, pair.first, pair.second)
    assert rms < .001
    np.testing.assert_allclose(rig20.first_to_second.rotation, pair.first_to_second.rotation, atol=.0001)
    with pytest.raises(ValueError):
        calibrate_pair(matches[:19], SIZE, pair.first, pair.second)
    assert matched_board({1: [1, 1]}, {2: [3, 4]}) is None
    reopened = StereoCalibration(tmp_path, a, b)
    assert reopened.step == "intrinsics" and not reopened.passed
    assert StereoCalibration(tmp_path, b, a).rig is None
    assert StereoCalibration(tmp_path, camera("A", fps=30), camera("B", fps=30)).rig is None
    reopened.detector = setup.detector
    reopened.start("desk")
    desk = Pose(np.eye(3), np.array([-110., -90., 600.]))
    first, second = board_images(pair, desk)
    reopened.observe_pair(0, first, second, second, 0.)
    assert reopened.state == "passed"
    np.testing.assert_allclose(reopened.to_desk.apply(desk.position), [0., targets.HEIGHT, 0.], atol=.01)
    second[0][:, :, 0] += 10
    reopened.start("desk")
    with pytest.raises(ValueError, match="Stereo desk"):
        reopened.observe_pair(0, first, second, second, 0.)
    with pytest.raises(ValueError):
        StereoCalibration(tmp_path, a, a)
    with pytest.raises(ValueError):
        StereoCalibration(tmp_path, a, camera("B", fps=30))
    saved = setup.load("intrinsics")
    saved["rotation"][0] = [0, 0, 0]
    (setup.directory / "intrinsics.json").write_text(json.dumps(saved))
    assert StereoCalibration(tmp_path, a, b).rig is None


def test_vision_aligns_secondary_observations_before_fusing_and_filtering(tmp_path, monkeypatch):
    from resectionlab_tracker import hands as hand_module

    pair = rig()
    desk = Pose(np.diag([1., -1., -1.]), np.array([100., 85., 600.]))
    points = np.tile([5., 20., 520.], (21, 1))
    points[:, 2] += np.arange(21)
    first, second = images(pair, points)
    pixels = {1: first, 2: second - [3., 1.], 3: second + [3., 1.], 4: second - [3., 1.]}
    calls, closed = [], []

    class Model:
        def __init__(self, model):
            pass

        def detect(self, epoch_ms, bgr):
            key = int(bgr[0, 0, 0])
            calls.append((epoch_ms, key))
            landmarks = np.column_stack((pixels[key] / SIZE, np.full(21, 88.)))
            return [dict(slot="right", confidence=.91, landmarks=landmarks)]

        def close(self):
            closed.append(self)

    monkeypatch.setattr(hand_module, "MediaPipeHands", Model)
    tracker = vision.StereoVision(tmp_path, camera("A"), camera("B"), None)

    def frame(value):
        return np.full((*SIZE[::-1], 3), value, np.uint8)

    bracket = PairedFrames(frame(1), (0, frame(2)), (20, frame(3)))
    assert tracker.process(10, bracket)["pens"] == {}
    assert not calls
    tracker.setup.step, tracker.setup.rig, tracker.setup.to_desk = "check", pair, desk
    tracker.setup.offsets = {pen: [0, 0, 110.] for pen in ("A", "B")}
    tracker.setup.finish("Checked")
    rotation = cv.Rodrigues(np.array([.2, .05, -.1]))[0]
    pose = Pose(rotation, np.array([5., 20., 410.]))
    l, r = cube_images(pair, pose)
    other = Pose(rotation, np.array([280., 20., 410.]))
    b1, b2 = cube_images(pair, other, 10)
    left, right = l | b1, r | b2

    def markers(gray):
        key = int(gray[0, 0])
        if key == 1:
            return left
        return {i: p + ([3., 1.] if key == 3 else [-3., -1.]) for i, p in right.items()}

    tracker.pens.markers = markers
    result = tracker.process(10, bracket)
    assert result["stereo"] == dict(skewMs=0., triangulated=["A", "B"], pairedHands=["right"])
    assert list(result["tips"]) == ["A", "B"] and list(result["pens"]) == ["right"]
    np.testing.assert_allclose(result["hands"][0]["landmarks"], desk.apply(points), atol=.001)
    np.testing.assert_allclose(result["pens"]["right"]["position"], desk.apply(pose.apply([0, 0, 110.])), atol=.001)
    json.dumps(result, allow_nan=False)
    tracker.process(30, PairedFrames(bracket.first_bgr, bracket.after, (40, frame(4))))
    assert calls == [(10, 1), (0, 2), (20, 3), (30, 1), (40, 4)]
    with pytest.raises(ValueError, match="bracket"):
        tracker.process(35, bracket)
    with pytest.raises(ValueError, match="dimensions"):
        tracker.process(10, bracket._replace(first_bgr=frame(1)[:320]))
    tracker.calibrate("intrinsics")
    assert tracker.process(10, bracket)["tips"] == {}
    tracker.close()
    assert len(closed) == 2


def test_same_handedness_twice_is_not_a_correspondence():
    model = Hands.__new__(Hands)
    model.filters = {"left": None, "right": None}
    hand = dict(slot="left", confidence=.8, landmarks=np.zeros((21, 3)))
    model.backend = SimpleNamespace(detect=lambda *args: [hand, hand])
    assert model.image_points(33, np.zeros((4, 8, 3))) == {}


def test_rendered_marker_reaches_metric_cube_fit_without_a_mock_detector():
    from resectionlab_tracker.pens import DICTIONARY, Pens

    pair, pens = rig(), Pens()
    pose = Pose(cv.Rodrigues(np.array([.1, .05, -.1]))[0], np.array([5., 20., 410.]))
    raw = cv.aruco.generateImageMarker(DICTIONARY, 0, 220)
    box = np.float32([[-.5, -.5], [219.5, -.5], [219.5, 219.5], [-.5, 219.5]])

    def render(corners):
        # Supersample a crop around the cap, restoring full-frame coordinates
        # after the real detector and its subpixel corner refinement.
        origin = np.int32(np.min(corners[0], axis=0)) - 20
        h = cv.getPerspectiveTransform(box, np.float32(corners[0] - origin) * 4 + 1.5)
        image = cv.warpPerspective(raw, h, (512, 512), borderValue=255)
        markers = pens.markers(cv.resize(image, (128, 128), interpolation=cv.INTER_AREA))
        markers[0] += origin
        return markers

    first, second = cube_images(pair, pose)
    observed, fused = fused_cube("A", render(first), render(second), pair)
    assert fused and np.linalg.norm(observed.position - pose.position) < .5
    tip = [0., 0., 120.]
    assert np.linalg.norm(observed.apply(tip) - pose.apply(tip)) < 2.
