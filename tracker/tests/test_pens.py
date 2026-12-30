import cv2 as cv
import numpy as np
import pytest

from resectionlab_tracker.filters import OneEuro
from resectionlab_tracker.pens import CORNERS, Pose, cube_pose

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
    from resectionlab_tracker.pens import DICTIONARY, Pens
    detector = Pens()
    image = np.full((720, 1280), 255, np.uint8)
    image[320:400, 600:680] = cv.aruco.generateImageMarker(DICTIONARY, 10, 80)
    to_desk = Pose(np.diag([1., -1., -1.]), np.array([100., 75., 400.]))
    poses = detector.detect(0, image, K, None, to_desk)
    assert list(poses) == ["B"]
    # 80 px at f=1000 gives 275 mm to the cap, 290 mm to the cube center.
    tip = detector.tips(0, poses, {"B": [0, 0, 110]})["B"]
    np.testing.assert_allclose(tip["position"], [100., 75., 0.], atol=1)
    image.fill(255)
    assert detector.detect(20, image, K, None, to_desk) == {}
