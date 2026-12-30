"""Fiducial pen cubes. Poses transform local millimetres into camera or desk mm."""

from dataclasses import dataclass

import cv2 as cv
import numpy as np
from scipy.spatial.transform import Rotation

from .filters import OneEuro

CUBE_MM = 30
MARKER_MM = 22
PEN_IDS = {"A": 0, "B": 10}
DICTIONARY = cv.aruco.getPredefinedDictionary(cv.aruco.DICT_4X4_50)
# Net coordinates in paper squares, local printed-right and printed-up.
# The marked cap faces -Z. The unmarked face and the tip lie along +Z.
FACES = [
    ((1, 1), (1, 0, 0), (0, -1, 0)),
    ((2, 1), (0, 0, 1), (0, -1, 0)),
    ((1, 2), (1, 0, 0), (0, 0, -1)),
    ((0, 1), (0, 0, -1), (0, -1, 0)),
    ((1, 0), (1, 0, 0), (0, 0, 1)),
]
# IPPE_SQUARE needs these points in top-left, top-right, bottom-right, bottom-left order.
SQUARE = np.array([[-1, 1, 0], [1, 1, 0], [1, -1, 0], [-1, -1, 0]], float) * (MARKER_MM / 2)
AXES = [np.column_stack((x, y, np.cross(x, y))) for _, x, y in FACES]
CENTERS = [axes[:, 2] * (CUBE_MM / 2) for axes in AXES]
CORNERS = np.float32([SQUARE @ axes.T + center for axes, center in zip(AXES, CENTERS)])
BOARDS = {pen: cv.aruco.Board(CORNERS, DICTIONARY, np.arange(base, base + 5, dtype=np.int32))
          for pen, base in PEN_IDS.items()}


@dataclass
class Pose:
    rotation: np.ndarray
    position: np.ndarray

    def apply(self, point):
        return np.asarray(point) @ self.rotation.T + self.position

    def compose(self, inner):
        return Pose(self.rotation @ inner.rotation, self.apply(inner.position))

    def inverse(self):
        return Pose(self.rotation.T, -self.rotation.T @ self.position)


def cube_pose(pen, detections, k, distortion, previous=None):
    """Fit all visible corners, using each square's two planar branches as seeds."""
    base = PEN_IDS[pen]
    faces = [i for i in detections if base <= i < base + 5]
    if not faces:
        return None
    obj, image = BOARDS[pen].matchImagePoints(
        [np.float32(detections[i]).reshape(1, 4, 2) for i in faces], np.int32(faces))
    obj, image = obj.reshape(-1, 3).astype(float), image.reshape(-1, 2).astype(float)
    candidates = []
    for i in faces:
        _, rotations, translations, _ = cv.solvePnPGeneric(
            SQUARE, np.asarray(detections[i], dtype=float).reshape(4, 2),
            k, distortion, flags=cv.SOLVEPNP_IPPE_SQUARE)
        for r, t in zip(rotations, translations):
            cube = cv.Rodrigues(r)[0] @ AXES[i - base].T
            origin = t.reshape(3) - cube @ CENTERS[i - base]
            if not np.isfinite(origin).all() or origin[2] < CUBE_MM:
                continue
            rvec = cv.Rodrigues(cube)[0]
            if len(faces) > 1:
                # OpenCV 5.1's in/out vectors must both be column vectors.
                rvec, origin = cv.solvePnPRefineLM(obj, image, k, distortion, rvec, origin.reshape(3, 1))
                cube = cv.Rodrigues(rvec)[0]
                origin = origin.reshape(3)
            # Every decoded face must face the camera. Never accept a mirror
            # image, a behind-camera solution, or a large one-frame flip.
            if origin[2] < CUBE_MM or any(
                origin @ cube @ AXES[j - base][:, 2] >= -CUBE_MM / 2 for j in faces
            ):
                continue
            turn = 0.
            if previous is not None:
                turn = np.arccos(np.clip((np.trace(previous.rotation.T @ cube) - 1) / 2, -1, 1))
                if turn > np.pi / 3:
                    continue
            error = cv.projectPoints(obj, rvec, origin, k, distortion)[0].reshape(-1, 2) - image
            rms = np.sqrt(np.mean(np.sum(error**2, axis=1)))
            if rms <= 2 and np.isfinite(turn):
                candidates.append((rms + 0.5 * turn, Pose(cube, origin)))
    return min(candidates, key=lambda c: c[0])[1] if candidates else None


class Pens:
    def __init__(self):
        params = cv.aruco.DetectorParameters()
        params.cornerRefinementMethod = cv.aruco.CORNER_REFINE_SUBPIX
        self.detector = cv.aruco.ArucoDetector(DICTIONARY, params)
        self.previous = {}
        self.filters = {pen: (OneEuro(1.5), OneEuro(1.5, quaternion=True)) for pen in PEN_IDS}

    def markers(self, gray):
        corners, ids, _ = self.detector.detectMarkers(gray)
        if ids is None:
            return {}
        ids = ids.ravel().tolist()
        return {i: pts for i, pts in zip(ids, corners) if ids.count(i) == 1}

    def detect(self, epoch_ms, gray, k, distortion, camera_to_desk):
        detections = self.markers(gray)
        poses = {}
        for pen in PEN_IDS:
            at, last = self.previous.get(pen, (-np.inf, None))
            pose = cube_pose(pen, detections, k, distortion, last if epoch_ms - at <= 100 else None)
            if pose is not None:
                self.previous[pen] = epoch_ms, pose
                poses[pen] = camera_to_desk.compose(pose)
        return poses

    def tips(self, epoch_ms, poses, offsets):
        result = {}
        for pen, pose in poses.items():
            pos, quat = self.filters[pen]
            result[pen] = {
                "pen": pen,
                "position": pos(epoch_ms, pose.apply(offsets[pen])).tolist(),
                "quaternion": quat(epoch_ms, Rotation.from_matrix(pose.rotation).as_quat()).tolist(),
            }
        return result
