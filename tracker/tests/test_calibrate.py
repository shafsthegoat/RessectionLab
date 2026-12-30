import json

import cv2 as cv
import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from resectionlab_tracker import targets
from resectionlab_tracker.calibrate import Calibration, desk_pose, pivot
from resectionlab_tracker.pens import Pose

SIZE = (1280, 720)
K = np.array([[1100., 0, 640], [0, 1100., 360], [0, 0, 1]])


def pivot_poses(offset, n=200, noise=0.):
    rng = np.random.default_rng(123)
    for r in Rotation.from_rotvec(rng.uniform(-.5, .5, (n, 3))).as_matrix():
        # Pen +Z points down towards desk.
        r = r @ np.diag([1, -1, -1])
        yield Pose(r, np.array([122., 84., 0.]) - r @ offset + rng.normal(0, noise, 3))


def test_pivot_known_noisy_tip_and_degenerate_sweep():
    offset = [1., 2., 120.]
    tip, center, rms = pivot(list(pivot_poses(offset, noise=.1)))
    np.testing.assert_allclose(tip, offset, atol=.06)
    np.testing.assert_allclose(center, [122, 84, 0], atol=.06)
    assert .10 < rms < .25
    with pytest.raises(ValueError, match="pivot motion"):
        pivot([next(pivot_poses(offset))] * 200)


def test_desk_axes_and_nonzero_distortion():
    obj = targets.BOARD.getChessboardCorners()
    distortion = np.array([.12, -.005, .004, -.001, .001])
    rvec = np.array([-.13, .16, -.06])
    tvec = np.array([-100., -75., 480.])
    image = cv.projectPoints(obj, rvec, tvec, K, distortion)[0]
    pose, rms = desk_pose(obj, image, K, distortion)
    assert rms < .001
    r = cv.Rodrigues(rvec)[0]
    np.testing.assert_allclose(pose.apply(tvec), [0, 175, 0], atol=.001)
    np.testing.assert_allclose(pose.apply(tvec + r @ [20, 30, -40]), [20, 145, 40], atol=.001)


def test_detect_rendered_board_and_reject_duplicated_views(tmp_path):
    setup = Calibration(tmp_path, "abc", SIZE)
    setup.start("intrinsics")
    gray = np.full(SIZE[::-1], 255, np.uint8)
    gray[110:610, 290:990] = targets.BOARD.generateImage((700, 500))
    setup.observe_board(0, gray)
    setup.observe_board(500, gray)
    assert setup.status["views"] == 1
    setup.observe_board(1000, np.roll(gray, 45, axis=1))
    assert setup.status["views"] == 2


class ProjectedBoard:
    def __init__(self):
        self.rng = np.random.default_rng(555)

    def detectBoard(self, gray):
        obj = targets.BOARD.getChessboardCorners()
        rvec = self.rng.uniform(-.5, .5, 3)
        tvec = self.rng.uniform([-170., -115., 450.], [-65., -35., 700.])
        return cv.projectPoints(obj, rvec, tvec, K, None)[0], np.arange(len(obj), dtype=np.int32), [], []


def calibrated_desk(tmp_path):
    c = Calibration(tmp_path, "abc", SIZE)
    c.detector = ProjectedBoard()
    c.start("intrinsics")
    for i in range(100):
        c.observe_board(i * 400, None)
        if c.state == "passed":
            break
    assert c.state == "passed" and c.status["views"] == 30
    np.testing.assert_allclose(c.k, K, atol=.1)
    c.start("desk")
    c.observe_board(41000, None)
    assert c.state == "passed"
    return c


def touch(c, point):
    rotation = np.diag([1, -1, -1])
    pose = Pose(rotation, point - rotation @ c.offsets[c.pen])
    for i in range(10):
        c.observe_pens(i * 50, {c.pen: pose})


def test_calibration_walkthrough_saves_evidence_and_rechecks_on_reopen(tmp_path):
    c = calibrated_desk(tmp_path)
    with pytest.raises(ValueError):
        c.start("check")
    c.start("tips")
    for pen, tip in (("A", [0., 1., 110.]), ("B", [0., -1., 120.])):
        for i, pose in enumerate(pivot_poses(tip)):
            c.observe_pens(i * 30, {pen: pose})
        np.testing.assert_allclose(c.offsets[pen], tip, atol=1e-6)
        for target in targets.CORNERS[:3]:
            touch(c, target)
    assert c.status["tipMm"]["A"] < .001
    c.start("volume")
    for target in targets.VOLUME:
        touch(c, target)
    np.testing.assert_allclose(c.status["center"], [122.5, 87.5, 0])
    assert c.load("volume")["tray"] == dict(xMinMm=22.5, xMaxMm=222.5, yBeyondMm=162.5, zMaxMm=12)
    c.start("check")
    touch(c, targets.CORNERS[3])
    assert not c.passed
    touch(c, targets.CORNERS[3] + [0, 0, 2.1])
    assert c.status["state"] == "failed"
    c.start("check")
    for _ in "AB":
        touch(c, targets.CORNERS[3])
    assert c.passed
    for step in ("camera", "intrinsics", "desk", "tips", "volume", "check"):
        data = json.loads((c.directory / f"{step}.json").read_text())
        assert data["cameraSerial"] == "abc" and data["resolution"] == list(SIZE)
        assert data["date"] and data["state"] == "passed"
    reopened = Calibration(tmp_path, "abc", SIZE)
    assert reopened.step == "intrinsics" and not reopened.passed
    assert Calibration(tmp_path, "other", SIZE).k is None
    assert Calibration(tmp_path, "abc", (640, 480)).k is None


def test_incomplete_cached_calibration_never_skips_intrinsics(tmp_path):
    c = Calibration(tmp_path, "abc", SIZE)
    saved = c.identity | dict(state="passed", matrix=K.tolist(), distortion=[0]*5, rmsPx=.05, views=40)
    (c.directory / "intrinsics.json").write_text(json.dumps(saved))
    loaded = Calibration(tmp_path, "abc", SIZE)
    assert loaded.step == "camera" and loaded.k is None
    with pytest.raises(ValueError):
        loaded.start("desk")


def test_pivot_with_initial_frames_before_the_pen_reaches_the_dimple(tmp_path):
    c = calibrated_desk(tmp_path)
    c.start("tips")
    for i in range(75):
        c.observe_pens(i * 30, {"A": Pose(np.eye(3), np.zeros(3))})
    for i, pose in enumerate(pivot_poses([1., -1., 120.]), start=75):
        c.observe_pens(i * 30, {"A": pose})
    np.testing.assert_allclose(c.offsets["A"], [1., -1., 120.], atol=1e-6)
