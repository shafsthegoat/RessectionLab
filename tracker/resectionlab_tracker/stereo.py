"""Stereo observations. Pixel measurements enter here, physical camera mm leave."""

from dataclasses import dataclass
import math
from typing import NamedTuple

import cv2 as cv
import numpy as np

from .pens import AXES, CORNERS, CUBE_MM, PEN_IDS, Pose, cube_pose

MAX_BRACKET_MS = 50.
MAX_SKEW_MS = 3.


class PairedFrames(NamedTuple):
    first_bgr: np.ndarray
    before: tuple[float, np.ndarray]
    after: tuple[float, np.ndarray]


def alignment(when, before, after):
    """Return interpolation weight and residual on the reported capture clocks."""
    if not (math.isfinite(when) and before <= when <= after and after - before <= MAX_BRACKET_MS):
        raise ValueError("No recent secondary frames bracket the primary timestamp.")
    alpha = (when - before) / (after - before) if after != before else 0.
    skew = abs((1 - alpha) * (before - when) + alpha * (after - when))
    if skew >= MAX_SKEW_MS:
        raise ValueError("Stereo capture times are too far apart.")
    return alpha, float(skew)


class StereoFrames:
    """Keep two monotonic secondary frames and at most one pending primary."""

    def __init__(self, primary, secondary):
        self.primary, self.secondary = primary, secondary
        self.pending = self.before = self.after = None
        self.first_at = -math.inf

    def latest(self):
        second = self.secondary.latest()
        if second and math.isfinite(second[0]) and (self.after is None or second[0] > self.after[0]):
            self.before, self.after = self.after, second
        first = self.primary.latest()
        if first and math.isfinite(first[0]) and first[0] > self.first_at:
            self.first_at = first[0]
        else:
            first = None
        old, self.pending = self.pending, first
        for item in (old, first):
            if item is None:
                continue
            at, bgr = item
            if self.after is None or at > self.after[0]:
                self.pending = first or item
                return None
            if item is first:
                self.pending = None
            if at == self.after[0]:
                return at, PairedFrames(bgr, self.after, self.after)
            if self.before and at == self.before[0]:
                return at, PairedFrames(bgr, self.before, self.before)
            if self.before and self.before[0] < at and self.after[0] - self.before[0] <= MAX_BRACKET_MS:
                return at, PairedFrames(bgr, self.before, self.after)
        return None


def interpolate(a, b, alpha):
    """Only observations of the same identity in both images can be interpolated."""
    if not 0 <= alpha <= 1:
        raise ValueError("Cannot extrapolate observations.")
    if alpha == 0:
        return a
    if alpha == 1:
        return b
    return {key: (1 - alpha) * a[key] + alpha * b[key] for key in a if key in b}


@dataclass
class Lens:
    matrix: np.ndarray
    distortion: np.ndarray

    def rays(self, points):
        return cv.undistortPoints(np.ascontiguousarray(points, dtype=float).reshape(-1, 1, 2),
                                  self.matrix, self.distortion).reshape(-1, 2)

    def project(self, points):
        return cv.projectPoints(np.asarray(points, float), np.zeros(3), np.zeros(3),
                                self.matrix, self.distortion)[0].reshape(-1, 2)


@dataclass
class Rig:
    first: Lens
    second: Lens
    first_to_second: Pose

    def triangulate(self, a, b, *, tolerance_px=2.):
        """Triangulate in the first camera frame, using normalized, undistorted rays."""
        a, b = (np.asarray(points, float).reshape(-1, 2) for points in (a, b))
        if not len(a) or a.shape != b.shape or not np.isfinite([a, b]).all():
            raise ValueError("Missing or invalid stereo observations.")
        pose = self.first_to_second
        x, y = self.first.rays(a), self.second.rays(b)
        first = np.column_stack((x, np.ones(len(x))))
        second = np.column_stack((y, np.ones(len(y)))) @ pose.rotation
        sine = (np.linalg.norm(np.cross(first, second), axis=1)
                / (np.linalg.norm(first, axis=1) * np.linalg.norm(second, axis=1)))
        if not np.all(sine > .05):
            raise ValueError("Insufficient stereo parallax.")
        h = cv.triangulatePoints(np.eye(3, 4), np.column_stack((pose.rotation, pose.position)),
                                 x.T.copy(), y.T.copy())
        if not np.isfinite(h).all() or np.any(abs(h[3]) < 1e-9):
            raise ValueError("Invalid stereo depth.")
        points = (h[:3] / h[3]).T.copy()
        other = pose.apply(points)
        if np.any(points[:, 2] <= 0) or np.any(other[:, 2] <= 0):
            raise ValueError("Point behind a camera.")
        errors = np.vstack((self.first.project(points) - a, self.second.project(other) - b))
        if not np.all(np.linalg.norm(errors, axis=1) <= tolerance_px):
            raise ValueError("The two images disagree.")
        return points


def rigid_fit(local, measured):
    """Kabsch fit. A single square is sufficient, a line or a reflection is not."""
    local, measured = np.asarray(local, float), np.asarray(measured, float)
    if (local.shape != measured.shape or local.ndim != 2 or local.shape[1] != 3 or len(local) < 3
            or not np.isfinite([local, measured]).all()):
        raise ValueError("Invalid rigid correspondences.")
    a, b = local.mean(axis=0), measured.mean(axis=0)
    u, s, vt = np.linalg.svd((local - a).T @ (measured - b))
    if s[1] < 1e-6:
        raise ValueError("Collinear corners.")
    if np.linalg.det(vt.T @ u.T) < 0:
        vt[-1] *= -1
    rotation = vt.T @ u.T
    return Pose(rotation, b - rotation @ a)


def fused_cube(pen, a, b, rig, previous=None):
    """Return a cube-to-primary pose and whether it was measured by both cameras."""
    base = PEN_IDS[pen]
    faces = [i for i in range(base, base + 5) if i in a and i in b]
    second = rig.first_to_second
    if not faces:
        # Without a common visible face, use the view with more complete faces.
        def count(detections):
            return sum(i in detections for i in range(base, base + 5))

        if count(b) > count(a):
            pose = cube_pose(pen, b, rig.second.matrix, rig.second.distortion,
                             second.compose(previous) if previous else None)
            return (second.inverse().compose(pose) if pose else None), False
        return cube_pose(pen, a, rig.first.matrix, rig.first.distortion, previous), False

    def corners(detections):
        return np.vstack([detections[i].reshape(4, 2) for i in faces])

    local = np.vstack([CORNERS[i - base] for i in faces])
    observed = rig.triangulate(corners(a), corners(b))
    pose = rigid_fit(local, observed)
    rms = np.sqrt(np.mean(np.sum((pose.apply(local) - observed) ** 2, axis=1)))
    if rms > 1.5 or (previous and np.trace(previous.rotation.T @ pose.rotation) < 2):
        return None, False  # 60 degree turn within the continuity window
    for camera_pose in (pose, second.compose(pose)):
        if camera_pose.position[2] < CUBE_MM or any(
                camera_pose.position @ camera_pose.rotation @ AXES[i - base][:, 2] >= -CUBE_MM / 2
                for i in faces):
            return None, False
    return pose, True


def fuse_pens(pens, epoch_ms, setup, first, second):
    poses, triangulated = {}, []
    for pen in PEN_IDS:
        at, previous = pens.previous.get(pen, (-np.inf, None))
        try:
            pose, fused = fused_cube(pen, first, second, setup.rig,
                                     previous if 0 < epoch_ms - at <= 100 else None)
        except (ValueError, cv.error, np.linalg.LinAlgError):
            continue  # a contradictory pair is not evidence for a single-view pose
        if pose is not None:
            pens.previous[pen] = epoch_ms, pose
            poses[pen] = setup.to_desk.compose(pose)
            if fused:
                triangulated.append(pen)
    return poses, triangulated


def fuse_hands(setup, first, before, after, alpha):
    found = {}
    aligned = interpolate({slot: hand[1] for slot, hand in before.items()},
                          {slot: hand[1] for slot, hand in after.items()}, alpha)
    for slot, (confidence, pixels) in first.items():
        if slot not in aligned:
            continue
        try:
            # Landmark estimates are coarser than subpixel marker corners.
            points = setup.rig.triangulate(pixels, aligned[slot], tolerance_px=10.)
        except (ValueError, cv.error):
            continue
        scores = [confidence] + [sample[slot][0] for sample in (before, after) if slot in sample]
        found[slot] = float(min(scores)), setup.to_desk.apply(points)
    return found
