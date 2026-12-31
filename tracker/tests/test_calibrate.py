import json

import cv2 as cv
import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from resectionlab_tracker import targets
from resectionlab_tracker.calibrate import Calibration, desk_pose
from resectionlab_tracker.pen_calibration import CHECK, POINTS, PenTouches
from resectionlab_tracker.pens import Pose

SIZE = (1280, 720)
K = np.array([[1100., 0, 640], [0, 1100., 360], [0, 0, 1]])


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


TIPS = {"A": np.array([2., 1., 110.]), "B": np.array([0., -1., 120.])}


def pose_at(pen, point, tilt=0):
    rotation = Rotation.from_rotvec([.1, tilt, -.05]).as_matrix() @ np.diag([1, -1, -1])
    return Pose(rotation, point - rotation @ TIPS[pen])


def pivot(c, point):
    pen = c.touch.pen
    for i in range(13):
        c.observe_pens(i * 50, {pen: pose_at(pen, point, tilt=.025*i)})


def touch(c, point, tilt=0):
    pen = c.touch.pen
    pose = pose_at(pen, point, tilt)
    for i in range(13):
        c.observe_pens(i * 50, {pen: pose})


def test_calibration_walkthrough_saves_evidence_and_rechecks_on_reopen(tmp_path):
    c = calibrated_desk(tmp_path)
    with pytest.raises(ValueError):
        c.start("check")
    c.start("tips")
    for pen, tip in TIPS.items():
        if pen == "B":
            c.add_pen()
        assert c.status["touch"]["index"] == 0
        pivot(c, POINTS[0])
        assert not c.passed and c.touch.index == 1
        original = c.touch.observations.copy()
        touch(c, CHECK + [0, 0, 2.1])
        assert c.touch.check_misses == 1 and c.touch.status["phase"] == "retry"
        c.observe_pens(1000, {})
        touch(c, CHECK)
        assert c.touch.check_misses == 1 and c.touch.progress == 0
        for at in (1050, 1100):
            c.observe_pens(at, {pen: pose_at(pen, CHECK + [0, 0, 12])})
        touch(c, CHECK + [0, 0, 2.1], tilt=.27)
        assert c.touch.check_misses == 2
        np.testing.assert_array_equal(c.touch.observations, original)
        assert not c.passed and pen not in c.offsets
        for at in (1150, 1200):
            c.observe_pens(at, {pen: pose_at(pen, CHECK + [0, 0, 25], .27)})
        touch(c, CHECK + [0, 0, 1], tilt=.27)
        np.testing.assert_allclose(c.offsets[pen], tip, atol=1e-6)
    assert c.passed and "touch" not in c.status
    assert c.status["tipMm"]["A"] < .001 and c.status["checkMm"] == pytest.approx(1)
    np.testing.assert_allclose(c.status["center"], [122.5, 87.5, 0])
    assert c.load("volume")["tray"] == dict(xMinMm=22.5, xMaxMm=222.5, yBeyondMm=162.5, zMaxMm=12)
    for step in ("camera", "intrinsics", "desk", "tips", "volume", "check"):
        data = json.loads((c.directory / f"{step}.json").read_text())
        assert data["cameraSerial"] == "abc" and data["resolution"] == list(SIZE)
        assert data["date"] and data["state"] == "passed"
    reopened = Calibration(tmp_path, "abc", SIZE)
    assert reopened.step == "intrinsics" and not reopened.passed
    assert Calibration(tmp_path, "other", SIZE).k is None
    assert Calibration(tmp_path, "abc", (640, 480)).k is None
    reopened.detector = ProjectedBoard()
    reopened.start("desk")
    reopened.observe_board(0, None)
    reopened.start("tips")
    for pen in "AB":
        if pen == "B":
            reopened.add_pen()
        assert reopened.touch.cached and reopened.touch.pen == pen and not reopened.passed
        touch(reopened, CHECK)
    assert reopened.passed
    reopened.start("check")
    touch(reopened, CHECK)
    reopened.add_pen()
    reopened.start("tips")
    assert reopened.touch.pen == "B" and reopened.touch.index == 0
    assert set(reopened.offsets) == {"A"} and not reopened.passed
    assert reopened.load("pen-B") is None and reopened.load("pen-A")


def test_single_pen_requires_current_check_and_preserves_unused_fit(tmp_path):
    c = calibrated_desk(tmp_path)
    c.start("tips")
    for pen in "AB":
        if pen == "B":
            c.add_pen()
        pivot(c, POINTS[0])
        touch(c, CHECK)
    saved_b = c.load("pen-B")
    c.start("check")
    with pytest.raises(ValueError, match="Verify Pen A"):
        c.single_pen()
    touch(c, CHECK + [0, 0, 1.6])
    assert c.passed and set(c.offsets) == {"A"}
    c.add_pen()
    assert c.touch.pen == "B" and c.touch.cached
    c.single_pen()
    assert c.passed and c.status["checkMm"] == pytest.approx(1.6)
    assert set(c.status["tipMm"]) == set(c.offsets) == {"A"}
    assert "touch" not in c.status and c.status["center"] == [122.5, 87.5, 0.]
    assert set(c.load("check")["errorsMm"]) == set(c.load("tips")["offsetsMm"]) == {"A"}
    assert c.load("pen-B") == saved_b
    with pytest.raises(ValueError):
        c.single_pen()
    c.start("check")
    for pen in "AB":
        if pen == "B":
            c.add_pen()
        assert c.touch.pen == pen and c.touch.cached
        touch(c, CHECK)
    assert c.passed and set(c.offsets) == {"A", "B"}


def test_incomplete_cached_calibration_never_skips_intrinsics(tmp_path):
    c = Calibration(tmp_path, "abc", SIZE)
    saved = c.identity | dict(state="passed", matrix=K.tolist(), distortion=[0]*5, rmsPx=.05, views=40)
    (c.directory / "intrinsics.json").write_text(json.dumps(saved))
    loaded = Calibration(tmp_path, "abc", SIZE)
    assert loaded.step == "camera" and loaded.k is None
    with pytest.raises(ValueError):
        loaded.start("desk")


def test_wrong_mark_and_invalid_cache(tmp_path):
    c = calibrated_desk(tmp_path)
    c.start("tips")
    pivot(c, CHECK)
    assert c.touch.index == 0 and not c.touch.progress
    pivot(c, POINTS[0])
    touch(c, POINTS[0])
    assert c.touch.index == 1 and c.touch.phase == "place"
    touch(c, CHECK)
    c.add_pen()
    assert c.touch.pen == "B" and not c.passed
    c.start("tips")
    assert c.touch.pen == "B" and c.touch.index == 0
    # Stop before B. The next session can still reuse A after checking it.
    d = calibrated_desk(tmp_path)
    d.start("tips")
    assert d.touch.cached
    touch(d, CHECK)
    d.add_pen()
    assert d.touch.pen == "B" and not d.touch.cached
    data = d.load("pen-A")
    data["localMm"][0][0] += 20
    d.save("pen-A", data)
    e = calibrated_desk(tmp_path)
    e.start("tips")
    assert not e.touch.cached


def test_desk_target_geometry():
    np.testing.assert_equal(POINTS, [[105,70,0],[140,70,0]])
    np.testing.assert_equal(CHECK, POINTS[1])


def test_marker_loss_and_motion_recover_without_a_click():
    t = PenTouches("A")
    pose = pose_at("A", POINTS[0])
    for at in range(0, 450, 50):
        t.observe(at, pose)
    t.observe(450, None)
    assert t.progress > 0 and t.index == 0
    t.observe(610, None, faces=3)
    assert not t.progress and t.phase == "angle" and "Roll" in t.message
    t.observe(650, None, ambiguous=True)
    assert t.phase == "faces"
    for at in range(700, 1400, 50):
        t.observe(at, pose_at("A", POINTS[0] + [(at-700)/50, 0, 0]))
    assert t.index == 0
    for at in range(1400, 2200, 50):
        t.observe(at, pose_at("A", POINTS[0], tilt=(at-1400)/1800))
    assert t.index == 1
    for at in range(2200, 3400, 50):
        assert t.observe(at, pose) is None
    assert t.index == 1 and not t.progress


@pytest.mark.parametrize("rate", [30,60])
def test_noisy_contact_occasional_bad_pose_and_dropouts(rate):
    t = PenTouches("A")
    rng = np.random.default_rng(4)
    for i, target in enumerate(POINTS):
        result = None
        for j in range(rate):
            p = target + rng.normal(0, .3, 3)
            if j == 9:
                p[0] += 6
            pose = None if j % 8 == 5 else pose_at("A", p, .12 if i else .5*j/rate)
            result = t.observe((2*i+j/rate)*1000, pose)
            if result is not None or i != t.index:
                break
        assert t.index == 1
    assert result is not None and result < 1


def test_unreliable_views_and_sparse_frames_never_pass():
    t = PenTouches("B")
    for j in range(60):
        t.observe(j*33, pose_at("B", POINTS[0]), ambiguous=True)
    assert t.index == 0 and not t.progress and t.phase == "faces"
    for j in range(100):
        t.observe(2100+j*160, pose_at("B", POINTS[0]))
    assert t.index == 0
    for j in range(30):
        t.observe(20000+j*33, pose_at("B", POINTS[0], tilt=1.55))
    assert t.index == 0 and t.phase == "angle"

@pytest.mark.parametrize("offset", [[32.,-21.,111.], [-27.,2.,160.], [2., 0., -105.]])
def test_known_corner_handles_off_axis_and_reversed_cube_mounts(offset):
    t = PenTouches("B")
    # The barrel need not follow the face normal. A valid pivot should
    # recover the whole translation even for a backwards paper mount.
    def pose(point, angle):
        r = Rotation.from_rotvec([0., angle, .2]).as_matrix()
        if offset[2] > 0:
            r = r @ np.diag([1.,-1.,-1.])
        return Pose(r, point - r @ offset)

    for i in range(40):
        t.observe(20*i, pose(POINTS[0], .32))
    assert t.index == 0 and t.phase == "pivot"
    for i in range(40, 90):
        t.observe(20*i, pose(POINTS[0], .32 - .006*(i-40)))
        if t.index:
            break
    assert t.index == 1
    np.testing.assert_allclose(t.offset, offset, atol=1e-6)
    for i in range(31):
        error = t.observe(2000+20*i, pose(CHECK, -.2))
    assert error == pytest.approx(0, abs=1e-6)


def test_large_check_error_has_feedback_and_never_alters_the_first_touch():
    t = PenTouches("A", saved=np.tile(TIPS["A"], (12, 1)))
    for i in range(13):
        assert t.observe(i*50, pose_at("A", CHECK + [1, -15, 3])) is None
    assert t.phase == "retry"
    np.testing.assert_allclose(t.difference, [1,-15,3], atol=1e-6)
    np.testing.assert_array_equal(t.offset, TIPS["A"])
    t.observe(625, pose_at("A", CHECK))
    t.observe(650, pose_at("A", CHECK))
    assert t.difference is None
    for i in range(1,13):
        error = t.observe(650+i*50, pose_at("A", CHECK))
    assert error == pytest.approx(0, abs=1e-6)


def test_stationary_far_pen_cannot_consume_checks_or_rearm_a_miss():
    t = PenTouches("B", saved=np.tile(TIPS["B"], (12, 1)))
    far = pose_at("B", CHECK + [180, -45, 10])
    for i in range(35):
        t.observe(i*33, far)
    assert t.phase == "place" and not t.progress and not t.check_misses
    for i in range(13):
        t.observe(1200+i*50, pose_at("B", CHECK + [0, 0, 3]))
    assert t.check_misses == 1
    for i in range(20):
        t.observe(1900+i*50, far)
    for i in range(20):
        assert t.observe(2900+i*50, pose_at("B", CHECK)) is None
    assert t.phase == "retry" and t.check_misses == 1


def test_one_bad_rotation_cannot_supply_a_pivot():
    t = PenTouches("A")
    for i in range(100):
        t.observe(i*20, pose_at("A", POINTS[0], tilt=.55 if i == 43 else .25))
    assert t.phase == "pivot" and t.index == 0


def test_square_overshoot_recovers_without_replacing_the_pivot(tmp_path):
    c = calibrated_desk(tmp_path)
    c.start("tips")
    pivot(c, POINTS[0])
    original = c.touch.observations.copy()
    touch(c, CHECK + [35, 0, 0])
    assert "One square past" in c.touch.message and c.touch.overshot
    assert c.touch.check_misses == 0
    for i in range(14):
        c.observe_pens(700+50*i, {"A": pose_at("A", CHECK)})
    assert c.passed and c.touch is None
    np.testing.assert_array_equal(c.load("pen-A")["localMm"], original)


def test_near_miss_requires_real_reposition_and_cues_changed_tilt():
    t = PenTouches("A")
    for i in range(13):
        t.observe(i*50, pose_at("A", POINTS[0], .025*i))
    for i in range(13):
        t.observe(700+i*50, pose_at("A", CHECK + [0, 0, 2.5], .6))
    assert "Match the first tilt" in t.message and "1 cm" in t.message
    for i in range(45):
        # A single pose spike, even after losing sight of the cube, is no lift.
        pose = pose_at("A", CHECK + [0, 0, 10] if i in (3, 18) else CHECK, .6)
        assert t.observe(1400+i*50, None if i == 17 else pose) is None
    assert t.phase == "retry" and t.check_misses == 1
    for i in range(16):
        result = t.observe(3700+i*50, pose_at("A", CHECK + [0, 0, 10] if i < 3 else CHECK))
    assert result == pytest.approx(0, abs=1e-6)


@pytest.mark.parametrize("cached", [True, False])
def test_repeated_independent_misses_only_refit_the_affected_pen(tmp_path, cached):
    c = calibrated_desk(tmp_path)
    c.start("tips")
    pivot(c, POINTS[0])
    touch(c, CHECK)
    c.add_pen()
    pivot(c, POINTS[0])
    if cached:
        touch(c, CHECK)
        c.start("check")
        touch(c, CHECK)
        c.add_pen()
    assert c.touch.pen == "B" and c.touch.cached == cached
    saved_a = c.load("pen-A")
    for n in range(3):
        at = 1000 + n*1000
        for i in range(17):
            p = CHECK + [0, 0, 12 if i < 3 else 2.5]
            c.observe_pens(at+50*i, {"B": pose_at("B", p)})
        assert not c.passed
    assert "Return to the left ring" in c.status["message"]
    assert c.touch.index == 0 and c.touch.offset is None and c.load("pen-B") is None
    assert c.load("pen-A") == saved_a and set(c.offsets) == {"A"}
    # Staying on the right during the transition cannot become a left fit.
    pivot(c, CHECK)
    assert not c.touch.samples and c.touch.index == 0
    pivot(c, POINTS[0])
    touch(c, CHECK)
    assert c.passed and c.load("pen-A") == saved_a


@pytest.mark.parametrize("pen,other", [("A", "B"), ("B", "A")])
def test_wrong_pen_moving_does_not_report_a_distance_or_consume_a_check(tmp_path, pen, other):
    c = calibrated_desk(tmp_path)
    with pytest.raises(ValueError, match="Verify Pen A"):
        c.add_pen()
    c.start("tips")
    if pen == "B":
        pivot(c, POINTS[0])
        touch(c, CHECK)
        assert c.passed and c.touch is None
        c.add_pen()
    pivot(c, POINTS[0])
    for i in range(20):
        # The requested pen alone would miss its check by 12 mm.
        c.observe_pens(700+i*40, {pen: pose_at(pen, CHECK + [12, 0, 0]),
                                  other: pose_at(other, CHECK + [2*i, 0, 0])})
    message = c.status['message']
    assert f"Pen {other} is moving while Pen {pen} is still" in message
    assert "mm" not in message and not c.touch.check_misses and not c.touch.progress
    for i in range(15):
        c.observe_pens(1600+50*i, {pen: pose_at(pen, CHECK)})
    assert c.passed


def test_a_saved_fit_gets_one_check_and_failure_returns_to_the_pivot(tmp_path):
    c = calibrated_desk(tmp_path)
    c.start("tips")
    pivot(c, POINTS[0])
    touch(c, CHECK)
    assert c.passed and set(c.offsets) == {"A"}
    c.start("check")
    assert c.touch.cached and c.touch.index == 1
    touch(c, CHECK + [0, 0, 4])
    assert not c.passed and not c.touch.cached and not c.touch.index
    assert "Saved fit missed by 4.0 mm" in c.status["message"]
    assert c.load("pen-A") is None and not c.offsets
    pivot(c, POINTS[0])
    touch(c, CHECK)
    assert c.passed
