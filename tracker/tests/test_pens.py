import cv2 as cv
import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from resectionlab_tracker.filters import OneEuro
from resectionlab_tracker.pen_calibration import POINTS, PenTouches
from resectionlab_tracker.pens import AXES, CENTERS, CORNERS, DICTIONARY, Pens, Pose, cube_pose, edge_corners

K = np.array([[1000., 0., 640], [0., 1000., 360], [0., 0., 1.]])
DISTORTION = np.array([.05, -.003, -.001, .002, 0.])


@pytest.mark.parametrize("base,pen", [(0, "A"), (10, "B")])
@pytest.mark.parametrize("faces,sign", [([0], 1), ([1], 1), ([2], -1), ([3], -1), ([4], 1),
                                         ([0, 1, 4], 1), ([0, 2, 3], -1)])
def test_all_visible_cube_faces(base, pen, faces, sign):
    r = sign * np.array([.5, .62, -.12])
    t = np.array([1., 20., 450.])
    rotation = cv.Rodrigues(r)[0]
    detections = {base+i: cv.projectPoints(CORNERS[i], r, t, K, DISTORTION)[0] for i in faces}
    pose = cube_pose(pen, detections, K, DISTORTION)
    np.testing.assert_allclose(pose.position, t, atol=.001)
    np.testing.assert_allclose(pose.rotation, rotation, atol=.0001)
    np.testing.assert_allclose(pose.apply([0, 0, 120]), t + rotation[:, 2] * 120, atol=.005)
    assert cube_pose("A" if pen == "B" else "B", detections, K, DISTORTION) is None
    # A plausible image on its own cannot flip a continuing track.
    flipped = Pose(rotation @ np.diag([-1., -1., 1.]), t)
    assert cube_pose(pen, detections, K, DISTORTION, flipped) is None


def test_one_euro_point_independence_time_reset_and_quaternion_sign():
    f = OneEuro()
    f(0, np.zeros((21, 3)))
    moved = np.zeros((21, 3))
    moved[0, 0] = 2
    moved[1, 0] = 20
    out = f(20, moved)
    assert 0 < out[0, 0] / 2 < out[1, 0] / 20 < 1
    np.testing.assert_array_equal(f(141, moved), moved)
    q = OneEuro(1.5, quaternion=True)
    q(0, [0., 0., 0., 1.])
    np.testing.assert_allclose(q(20, [0., 0., 0., -1.]), [0, 0, 0, 1])
    assert np.linalg.norm(q(40, [.1, .1, 0, -.99])) == pytest.approx(1)


def test_detect_rendered_cap_and_drop_on_blank_image():
    detector = Pens()
    image = np.full((720, 1280), 255, np.uint8)
    image[320:400, 600:680] = cv.aruco.generateImageMarker(DICTIONARY, 10, 80)
    to_desk = Pose(np.diag([1., -1., -1.]), np.array([100., 75., 400.]))
    poses = detector.detect(0, image, K, None, to_desk)
    assert list(poses) == ["B"]
    assert detector.ambiguous == {"B"}
    # 80 px at f=1000 gives 275 mm to the cap, 290 mm to the cube center.
    tip = detector.tips(0, poses, {"B": [0, 0, 110]})["B"]
    np.testing.assert_allclose(tip["position"], [100., 75., 0.], atol=1)
    image.fill(255)
    assert detector.detect(20, image, K, None, to_desk) == {}
    assert not detector.ambiguous


@pytest.mark.parametrize("offset", [[0., 0., 130.], [-18., -6., 142.], [-28., 13., 143.], [0., 0., -120.]])
def test_tool_points_from_cube_to_the_verified_tip_and_keeps_roll(offset):
    base = Rotation.from_rotvec([2.7, .3, -.2])
    unit = np.asarray(offset) / np.linalg.norm(offset)
    pens = Pens()
    for i, angle in enumerate([0., .7]):
        turn = Rotation.from_rotvec(angle * (base.as_matrix() @ unit))
        pose = Pose((turn * base).as_matrix(), np.array([120., 70., 160.]))
        row = pens.tips(i*200, {"A": pose}, {"A": offset})["A"]
        tool = Rotation.from_quat(row["quaternion"])
        np.testing.assert_allclose(row["position"], pose.apply(offset))
        np.testing.assert_allclose(tool.apply([0, 0, 1]), pose.rotation @ unit, atol=1e-10)
        if not i:
            first = tool
            if not any(offset[:2]):
                np.testing.assert_allclose(tool.apply([1, 0, 0]), base.apply([1, 0, 0]))
        else:
            np.testing.assert_allclose(tool.as_matrix(), (turn * first).as_matrix())


def test_large_marker_second_scale_and_duplicates():
    pens = Pens()
    class Missed:
        def detectMarkers(self, gray):
            return [], None, []
    pens.detector = Missed()
    image = np.full((721,1281), 245, np.uint8)
    image[160:280,420:540] = cv.aruco.generateImageMarker(DICTIONARY, 0, 120)
    corners = pens.markers(cv.GaussianBlur(image, (0,0), 1.7))[0]
    np.testing.assert_allclose(corners.reshape(4,2),
                               [[419.5,159.5],[539.5,159.5],[539.5,279.5],[419.5,279.5]], atol=.2)
    image[160:280,740:860] = image[160:280,420:540]
    assert not pens.markers(image)
    assert not Pens().markers(image)
    assert edge_corners(np.full_like(image, 100), corners) is corners


def folded_net(angles):
    net = CORNERS.astype(float)
    for face, angle in angles.items():
        hinge = CENTERS[0] + CENTERS[face]
        axis = np.cross(AXES[face][:, 2], AXES[0][:, 2])
        net[face] = (net[face] - hinge) @ cv.Rodrigues(axis * np.deg2rad(angle))[0].T + hinge
    return net


def render_faces(net, faces, base, r, t, k, blur):
    image = np.full((1080, 1920), 215, np.uint8)
    source = np.float32([[0,0],[240,0],[240,240],[0,240]])-.5
    for i in faces:
        ink = cv.aruco.generateImageMarker(DICTIONARY, base+i, 240)
        ink = np.where(ink, 215, 40).astype(np.uint8)
        points = cv.projectPoints(net[i], r, t, k, None)[0].reshape(4,2)
        transform = cv.getPerspectiveTransform(source, np.float32(points))
        cv.warpPerspective(ink, transform, (1920,1080), image, borderMode=cv.BORDER_TRANSPARENT)
    return cv.GaussianBlur(image, (0,0), blur)


@pytest.mark.parametrize("base,pen", [(0, "A"), (10, "B")])
@pytest.mark.parametrize("narrow", [False, True])
@pytest.mark.parametrize("fold", [0., 5.])
def test_phone_view_blurred_print_recovers_3d_tip(base, pen, narrow, fold):
    # A small inward bias at each blurred corner changes apparent depth by
    # several mm. Render the ink edges at subpixel coordinates and exercise
    # the actual detector, PnP and projection all the way to a distant tip.
    k = np.array([[1500., 0, 960], [0, 1500., 540], [0, 0, 1]])
    if narrow:
        # On the right corner one side can narrow to a few pixels per
        # marker cell. A half-size solve alone can miss it or shift the tip.
        t = np.array([75., -4., 370.])
        r = np.array([.03, .49, -.3])
    else:
        t = np.array([25., -20., 340.])
        r = np.array([.03, .7, -.46])
    image = render_faces(folded_net({1: fold}), (0, 1), base, r, t, k, 1.8 if narrow else 2.)
    pens = Pens()
    pose = pens.detect(0, image, k, None, Pose(np.eye(3), np.zeros(3)))[pen]
    assert not pens.ambiguous
    tip = [25., -8., 128.] if narrow else [1., -1.5, 130.]
    tolerance = 1.5 if narrow else 1.
    assert np.linalg.norm(pose.apply(tip) - (cv.Rodrigues(r)[0] @ tip + t)) < tolerance


def test_brief_coarse_marker_loss_requires_fresh_two_face_measurement():
    k = np.array([[1504., 0, 977.6], [0, 1499., 527.], [0, 0, 1.]])
    r, t = np.array([.05, .83, -.3]), np.array([175., 22., 345.])
    net = folded_net({1: 5.})
    desk = Pose(np.eye(3), np.zeros(3))
    pens = Pens()
    sharp = render_faces(net, [0, 1], 0, r, t, k, 1.6)
    assert "A" in pens.detect(0, sharp, k, None, desk)
    # Emulate the half-resolution detector missing both codes. Both must
    # be decoded again in the current full-resolution image.
    class Missed:
        def detectMarkers(self, gray):
            return [], None, []
    pens.fast = Missed()
    t += [-5, 4, 2]
    tip = [-18., -6., 142.]
    for at, blur in [(16, 2.), (33, 4.5)]:
        moved = render_faces(net, [0, 1], 0, r, t, k, blur)
        pose = pens.detect(at, moved, k, None, desk)["A"]
        # A desk error below 3 mm maps to under 1 mm at the default 3:1.
        assert np.linalg.norm(pose.apply(tip) - (cv.Rodrigues(r)[0] @ tip + t)) < 3.
    assert not pens.detect(50, np.zeros_like(moved), k, None, desk)
    assert not pens.detect(65, render_faces(net, [0], 0, r, t, k, 2.), k, None, desk)
    assert not pens.detect(80, render_faces(net, [0, 1], 10, r, t, k, 2.), k, None, desk)
    assert not pens.detect(140, moved, k, None, desk)


def test_full_phone_frames_with_a_folded_cube_can_complete_both_contacts():
    # At 30 Hz this rendered sequence used to report a 13.9 mm miss even
    # though the same physical tip was exactly on both printed crossings.
    k = np.array([[1500., 0, 960], [0, 1500., 540], [0, 0, 1]])
    desk = Pose(np.diag([1., -1., -1.]), np.array([122.5, 87.5, 450.]))
    tip = np.array([1., 1., 130.])
    net = folded_net({1: 5.})
    pens, touch = Pens(), PenTouches("A")
    for index, faces in enumerate(((0, 1), (0, 1, 4))):
        for i in range(24):
            at = 2000*index + 1000*i/30
            r = np.array([.15, .24 + .32*i/30, 0.]) if not index else np.array([.32, .4, 0.])
            t = desk.inverse().apply(POINTS[index]) - cv.Rodrigues(r)[0] @ tip
            image = render_faces(net, faces, 0, r, t, k, 1.6)
            poses = pens.detect(at, image, k, None, desk)
            error = touch.observe(at, poses.get("A"), "A" in pens.ambiguous, len(pens.detections))
            if error is not None or touch.index != index:
                break
        assert touch.index == 1 and touch.check_misses == 0
    assert error is not None and error < 1.


def test_pen_angle_quality_and_noisy_tilt():
    k = np.array([[1500., 0, 960], [0, 1500., 540], [0, 0, 1]])
    t = np.array([0., 0., 300.])
    rng = np.random.default_rng(12)
    for angle, faces, ambiguous in ((.02, [0], True), (.53, [0,1], False), (.5, [0], False)):
        r = np.array([0., angle, .04])
        detections = {i: cv.projectPoints(CORNERS[i], r, t, k, None)[0]+rng.normal(0,.12,(4,1,2))
                      for i in faces}
        quality = {}
        pose = cube_pose("A", detections, k, None, quality=quality)
        assert quality.get("ambiguous", False) == ambiguous
        if not ambiguous:
            actual = cv.Rodrigues(r)[0] @ [0,0,130.] + t
            assert np.linalg.norm(pose.apply([0,0,130.]) - actual) < 2.


@pytest.mark.parametrize("shifted", [0, 1, 4])
def test_three_faces_with_one_displaced_seam(shifted):
    k = np.array([[1500., 0, 970], [0, 1500., 520], [0, 0, 1]])
    r, t = np.array([.52, .61, .04]), np.array([0., 0., 300.])
    detections = {i: cv.projectPoints(CORNERS[i], r, t, k, None)[0] for i in (0, 1, 4)}
    detections[shifted][:, 0, 0] += 6
    pose = cube_pose("A", detections, k, None)
    np.testing.assert_allclose(pose.apply([0, 0, 125]), cv.Rodrigues(r)[0] @ [0, 0, 125] + t, atol=.01)
    detections[shifted][:, 0, 0] += 19
    assert cube_pose("A", detections, k, None) is None


@pytest.mark.parametrize("bent", [1, 4])
def test_small_fold_angle_does_not_hide_a_good_two_face_pose(bent):
    k = np.array([[1500., 0, 970], [0, 1500., 520], [0, 0, 1]])
    r, t = np.array([.52, .61, .04]), np.array([0., 0., 320.])
    detections = {i: cv.projectPoints(CORNERS[i], r, t, k, None)[0] for i in (0,1,4)}
    for angle in (9., 25.):
        model = folded_net({bent: angle})[bent]
        detections[bent] = cv.projectPoints(model, r, t, k, None)[0]
        pose = cube_pose("A", detections, k, None)
        if angle == 9.:
            np.testing.assert_allclose(pose.apply([0,0,125]), cv.Rodrigues(r)[0] @ [0,0,125]+t, atol=.01)
        else:
            assert pose is None


@pytest.mark.parametrize("pen,base,pair", [("A", 0, (1, 0)), ("B", 10, (4, 1))])
def test_folded_pen_pivot_and_independent_check_across_face_changes(pen, base, pair):
    # With a rigid solve the left pivot can be repeatable yet biased by
    # over 10 mm. Adding the third face on the right then exposes that bias.
    k = np.array([[1500., 0, 960], [0, 1500., 540], [0, 0, 1]])
    desk = Pose(np.diag([1., -1., -1.]), np.array([122.5, 87.5, 450.]))
    tip = np.array([1., 1., 130.])
    net = folded_net({1: 5., 4: -3.})
    rng = np.random.default_rng(733)
    touch = PenTouches(pen)
    previous = None
    for index, faces in enumerate((pair, (4, 0, 1))):
        for i in range(25):
            r = np.array([.45, .24 + .01*i, 0.]) if not index else np.array([.38, .52, .08])
            t = desk.inverse().apply(POINTS[index]) - cv.Rodrigues(r)[0] @ tip
            detections = {base+j: cv.projectPoints(net[j], r, t, k, DISTORTION)[0]
                          + rng.normal(0, .15, (4, 1, 2)) for j in faces}
            previous = cube_pose(pen, detections, k, DISTORTION, previous)
            assert previous is not None
            pose = desk.compose(previous)
            assert np.linalg.norm(pose.apply(tip) - POINTS[index]) < 2.
            error = touch.observe(1000*index + 30*i, pose, faces=len(faces))
            if error is not None or touch.index != index:
                break
        assert touch.index == 1
        assert np.linalg.norm(touch.offset - tip) < .75
    assert error is not None and error < 1.


@pytest.mark.parametrize("faces", [(0, 1), (4, 1), (0, 4, 1)])
def test_excessive_fold_cannot_fall_back_to_biased_rigid_solution(faces):
    # Even a 15 degree fold can produce a rigid RMS below 2 px here.
    k = np.array([[600., 0, 640], [0, 600., 360], [0, 0, 1]])
    r = np.array([.45, .8, 0.])
    t = np.array([-17.5, 17.5, 450.]) - cv.Rodrigues(r)[0] @ [1., 1., 130.]
    net = folded_net({1: 15.})
    detections = {i: cv.projectPoints(net[i], r, t, k, None)[0] for i in faces}
    assert cube_pose("A", detections, k, None) is None


@pytest.mark.parametrize("faces", [(0, 1), (4, 1), (0, 4, 1)])
def test_noisy_and_displaced_prints_retain_the_rigid_pixel_budget(faces):
    # An imperfect print can still give a usable pose. The independent desk
    # check decides whether its tip is accurate enough for calibration.
    k = np.array([[1500., 0, 960], [0, 1500., 540], [0, 0, 1]])
    rng = np.random.default_rng(18)
    for noise, shift in ((.4, -1.), (.4, 1.), (.6, 0.), (1., 0.)):
        net = CORNERS.copy()
        net[1, :, 2] += shift
        errors = []
        for y in np.linspace(.28, .65, 12):
            r, t = np.array([.51, y, .1]), np.array([-30., 40., 350.])
            detections = {i: cv.projectPoints(net[i], r, t, k, None)[0]
                          + rng.normal(0, noise, (4, 1, 2)) for i in faces}
            pose = cube_pose("A", detections, k, None)
            assert pose is not None
            tip = [1., 1., 130.]
            errors.append(np.linalg.norm(pose.apply(tip) - (cv.Rodrigues(r)[0] @ tip + t)))
        if not shift:
            assert np.median(errors) < 2.5


@pytest.mark.parametrize("hz", [30, 60])
def test_moving_tip_tracks_translation_and_roll_while_a_resting_tip_stays_quiet(hz):
    pens = Pens()
    error, angle, jitter = [], [], []
    for i in range(hz + 1):
        t = i / hz
        roll = Rotation.from_euler("z", 90*t, degrees=True)
        poses = {"A": Pose(roll.as_matrix(), np.array([60*t, 0., 0.])),
                 "B": Pose(np.eye(3), np.array([.5*(-1)**i, 0., 0.]))}
        tips = pens.tips(1000*t, poses, {"A": [0, 0, 100], "B": [0, 0, 100]})
        error.append(60*t - tips["A"]["position"][0])
        angle.append(np.rad2deg((roll * Rotation.from_quat(tips["A"]["quaternion"]).inv()).magnitude()))
        jitter.append(tips["B"]["position"][0])
    assert min(error) >= 0 and max(error) < 2 and error[-1] < 1
    assert max(angle) < 3.5 and angle[-1] < 2
    assert np.std(jitter[hz//2:]) < .1
