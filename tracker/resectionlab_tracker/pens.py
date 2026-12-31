"""Fiducial pen cubes. Poses transform local millimetres into camera or desk mm."""

from dataclasses import dataclass

import cv2 as cv
import numpy as np
from scipy.spatial.transform import Rotation

from .filters import OneEuro, PEN_ORIENTATION, PEN_POSITION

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
NORMALS = np.array([axes[:, 2] for axes in AXES], float)
MAX_FOLD = np.deg2rad(12)
FOLD_RMS_RATIO = .75
BOARDS = {pen: cv.aruco.Board(CORNERS, DICTIONARY, np.arange(base, base + 5, dtype=np.int32))
          for pen, base in PEN_IDS.items()}


def edge_corners(gray, quad):
    """Intersect four fitted ink boundaries, away from blurred corner pixels."""
    start = quad.reshape(4, 2).astype(float)
    edge = np.roll(start, -1, axis=0) - start
    length = np.linalg.norm(edge, axis=1)
    if min(length) < 15 or max(length) < 20:
        return quad
    # Clockwise image corners. Sample from the white margin toward black.
    normal = np.column_stack((-edge[:, 1], edge[:, 0])) / length[:, None]
    fraction = np.linspace(.16, .84, 16)
    base = start[:, None] + fraction[None, :, None]*edge[:, None]
    scan = np.arange(-5., 6.)
    xy = base[:, :, None] + normal[:, None, None]*scan[None, :, None]
    pixels = cv.remap(gray, np.float32(xy.reshape(-1, len(scan), 2)), None,
                      cv.INTER_LINEAR, borderMode=cv.BORDER_REPLICATE)
    slope = -np.diff(pixels.reshape(4, -1, len(scan)).astype(float), axis=2)
    weight = np.maximum(slope - 2., 0.)
    strength = weight.sum(axis=2)
    offset = weight @ (scan[:-1]+.5) / np.maximum(strength, 1.)
    # Ignore glare, tape and corners of a neighbouring marker. Keep the
    # original quadrilateral if any of the four sides is poorly observed.
    valid = (strength > 35) & (np.abs(offset - np.median(offset, axis=1)[:, None]) < 1.25)
    if min(valid.sum(axis=1)) < 10:
        return quad
    centre = (valid @ fraction)/valid.sum(axis=1)
    t = (fraction-centre[:, None])*valid
    tilt = (t*offset).sum(axis=1)/(t*t).sum(axis=1)
    shift = (valid*offset).sum(axis=1)/valid.sum(axis=1) - centre*tilt
    point = start + shift[:, None]*normal
    direction = edge + tilt[:, None]*normal
    previous = np.roll(direction, 1, axis=0)
    def cross(a, b):
        return a[:, 0]*b[:, 1] - a[:, 1]*b[:, 0]
    det = cross(direction, previous)
    if min(abs(det)) < 1:
        return quad
    position = cross(np.roll(point, 1, axis=0)-point, previous)/det
    corners = point + position[:, None]*direction
    if max(np.linalg.norm(corners-start, axis=1)) > 3:
        return quad
    return np.float32(corners.reshape(quad.shape))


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


def tool_axes(offset):
    """Local tool +Z follows the calibrated center-to-tip line in the cube frame."""
    length = np.linalg.norm(offset)
    if not length:
        return np.eye(3)  # Center-only test fixture.
    # Rotate the printed frame through the shortest arc, retaining its roll.
    # For a reversed mount there are infinitely many half turns. Keep X.
    x, y, z = np.asarray(offset) / length
    if z < -1 + 1e-12:
        return np.diag([1., -1., -1.])
    return Rotation.from_quat([-y, x, 0., 1 + z]).as_matrix()


def _fit_creases(faces, obj, image, seed, k, distortion, previous):
    """Jointly refine one camera pose and each visible side's fold angle.

    A small fold can bias the rigid solve by several degrees while keeping
    pixel RMS low. The cap fixes the local frame, even when only two sides
    are visible. All constraints here come from the printed net and image.
    """
    sides = np.flatnonzero(faces)
    normals = NORMALS[faces]
    # Each side extends along +Z from the edge of the cap. A positive
    # angle swings it outward. Cap corners have zero arm, hence no motion.
    arm = obj[:, 2].reshape(-1, 4, 1) + CUBE_MM / 2
    angles = np.zeros((len(faces), 1))
    rvec = cv.Rodrigues(seed.rotation)[0].ravel()
    origin = seed.position.copy()
    points = obj.copy().reshape(-1, 4, 3)
    change = np.inf
    for iteration in range(6):
        sine, cosine = np.sin(angles), np.cos(angles)
        swing = sine * normals
        swing[:, 2] += cosine[:, 0] - 1
        points[:] = obj.reshape(-1, 4, 3) + arm * swing[:, None]
        facing = cosine * normals
        facing[:, 2] -= sine[:, 0]
        rotation = cv.Rodrigues(rvec)[0]
        projected, jac = cv.projectPoints(points.reshape(-1, 3), rvec, origin, k, distortion)
        residual = image - projected.reshape(-1, 2)
        if iteration == 5 or change < 1e-5:
            break
        # OpenCV's translation columns differentiate the projection w.r.t.
        # a corner's camera XYZ. Its fold derivative is arm * face normal.
        design = np.zeros((len(jac), 6 + len(sides)))
        design[:, :6] = jac[:, :6]
        velocity = arm * (facing @ rotation.T)[:, None]
        derivative = np.einsum("ijk,ik->ij", jac[:, 3:6].reshape(-1, 2, 3), velocity.reshape(-1, 3))
        for column, side in enumerate(sides):
            design[8*side:8*side+8, 6+column] = derivative.reshape(-1, 8)[side]
        # Normalize pixels/rad and pixels/mm before testing conditioning.
        scale = np.linalg.norm(design, axis=0)
        if not np.all(scale > 1e-6):
            return None
        step, _, rank, _ = np.linalg.lstsq(design / scale, residual.ravel(), rcond=.02)
        if rank < len(scale):
            return None
        step /= scale
        change = np.max(np.abs(step))
        rvec += step[:3]
        origin += step[3:6]
        angles[sides, 0] += step[6:]
        if origin[2] < CUBE_MM or np.max(np.abs(angles)) > 1.5 * MAX_FOLD:
            return None
    if (np.max(np.abs(angles)) > MAX_FOLD or change > .01
            or np.any(np.sum((points[:, 0] + origin @ rotation) * facing, axis=1) >= 0)
            or (previous is not None and np.trace(previous.rotation.T @ rotation) < 2)):
        return None
    return Pose(rotation, origin), np.sqrt(np.mean(np.sum(residual**2, axis=1)))


def _fold_error(face, pose, quad, k, distortion):
    """Check a paper side against a small rotation about its printed crease.

    Use two other faces for the pose. Neither the desk target nor the
    displaced face is allowed to steer that pose.
    """
    normal = AXES[face][:, 2]
    axis = np.cross(normal, AXES[0][:, 2])
    hinge = CENTERS[0] + CENTERS[face]
    flat = CORNERS[face] - hinge
    rvec = cv.Rodrigues(pose.rotation)[0]

    def residual(angle):
        folded = flat @ cv.Rodrigues(axis*angle)[0].T + hinge
        points = cv.projectPoints(folded, rvec, pose.position, k, distortion)[0]
        return (points.reshape(4, 2) - quad).ravel()

    angle = 0.
    for _ in range(2):
        error = residual(angle)
        derivative = (residual(angle+.001) - error)*1000
        angle -= (derivative @ error) / max(derivative @ derivative, 1e-6)
        if abs(angle) > MAX_FOLD:
            return None
    distances = np.linalg.norm(residual(angle).reshape(4, 2), axis=1)
    if max(distances) <= 3 and np.mean(distances**2) <= 4:
        return distances
    return None


def cube_pose(pen, detections, k, distortion, previous=None, *, quality=None):
    """Fit all visible corners, using each square's two planar branches as seeds."""
    base = PEN_IDS[pen]
    faces = [i for i in detections if base <= i < base + 5]
    if not faces:
        return None
    obj, image = BOARDS[pen].matchImagePoints(
        [np.float32(detections[i]).reshape(1, 4, 2) for i in faces], np.int32(faces))
    obj, image = obj.reshape(-1, 3).astype(float), image.reshape(-1, 2).astype(float)
    candidates = []
    seed = None
    seed_rms = np.inf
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
            # IPPE is only the seed. Refine both planar branches even with
            # one face. A small orientation error is amplified at the far tip.
            rvec, origin = cv.solvePnPRefineLM(obj, image, k, distortion, rvec, origin.reshape(3, 1))
            cube = cv.Rodrigues(rvec)[0]
            origin = origin.reshape(3)
            error = cv.projectPoints(obj, rvec, origin, k, distortion)[0].reshape(-1, 2) - image
            rms = np.sqrt(np.mean(np.sum(error**2, axis=1)))
            if 2 <= len(faces) <= 3 and origin[2] >= CUBE_MM and rms < seed_rms:
                seed, seed_rms = Pose(cube, origin), rms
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
            if rms <= 2 and np.isfinite(turn):
                candidates.append((rms + (1.5 if len(faces) == 1 else .5) * turn, Pose(cube, origin), rms))
    # The rigid branches generally converge to the same pose. Refine only
    # the best one. Require a substantial improvement over corner noise.
    if seed is not None and seed_rms > .12:
        refined = _fit_creases(np.asarray(faces) - base, obj, image, seed, k, distortion, previous)
        if refined is None:
            # A grossly bent side can still fit the rigid model to 2 px
            # at a distance. Do not revive that biased pose on rejection.
            candidates.clear()
        elif refined[1] <= 2 and refined[1] < FOLD_RMS_RATIO * seed_rms:
            # Keep the original pixel budget for both physical models.
            # Above 1 px a third face can still reveal a displaced seam.
            pose, rms = refined
            candidates = [(rms / FOLD_RMS_RATIO, pose, rms)]
    if len(faces) == 3 and min((rms for _, _, rms in candidates), default=np.inf) > 1:
        # A folded seam can displace one printed face. Require a normal
        # two-face solve and independently check the omitted marker. Never
        # fall back to a single square or fit to the requested desk point.
        for index, dropped in enumerate(faces):
            pair = {i: detections[i] for i in faces if i != dropped}
            pose = cube_pose(pen, pair, k, distortion, previous)
            if pose is None or pose.position @ pose.rotation @ AXES[dropped-base][:, 2] >= -CUBE_MM / 2:
                continue
            projected = cv.projectPoints(obj, cv.Rodrigues(pose.rotation)[0], pose.position,
                                         k, distortion)[0].reshape(-1, 2)
            errors = np.linalg.norm(projected - image, axis=1)
            # Bound disagreement to a small fraction of a printed edge,
            # including at lower resolutions and larger working distances.
            quad = np.asarray(detections[dropped]).reshape(4, 2)
            edge = np.max(np.linalg.norm(quad - np.roll(quad, 1, axis=0), axis=1))
            # The folded side can be a few degrees out even when its
            # printed pattern is perfectly legible. Check the actual hinge
            # rather than discarding every face whenever this happens.
            if max(errors) > min(7., .08 * edge) and dropped != base:
                folded = _fold_error(dropped-base, pose, quad, k, distortion)
                if folded is None:
                    continue
                errors.reshape(3, 4)[index] = folded
            if max(errors) <= min(7., .08 * edge):
                rms = float(np.sqrt(np.mean(errors**2)))
                pair_errors = np.delete(errors.reshape(3, 4), index, axis=0)
                pair_rms = float(np.sqrt(np.mean(pair_errors**2)))
                # Prefer all three unless the pair is substantially cleaner.
                candidates.append((pair_rms + .5 * rms, pose, rms))
    if not candidates:
        return None
    _, best, rms = min(candidates, key=lambda c: c[0])
    if quality is not None and len(faces) == 1:
        # A nearly front-on plane may give two similarly accurate image
        # fits but very different pen angles. Never use the requested target
        # to choose a branch. A second visible face resolves the ambiguity.
        normal = best.rotation @ AXES[faces[0] - base][:, 2]
        facing = -normal @ best.position / np.linalg.norm(best.position)
        quality["ambiguous"] = bool(facing > .985 or any(
            other_rms <= rms + .35 and np.linalg.norm(other.rotation[:, 2] - best.rotation[:, 2]) > .05
            for _, other, other_rms in candidates))
    return best


class Pens:
    def __init__(self):
        params = cv.aruco.DetectorParameters()
        params.cornerRefinementMethod = cv.aruco.CORNER_REFINE_SUBPIX
        self.detector = cv.aruco.ArucoDetector(DICTIONARY, params)
        # Near the phone a single black cell can be as wide as the default
        # 23 px threshold window. Look for large faces at half resolution too.
        wide = cv.aruco.DetectorParameters()
        wide.adaptiveThreshWinSizeMin = 23
        wide.adaptiveThreshWinSizeMax = 55
        wide.adaptiveThreshWinSizeStep = 32
        self.wide = cv.aruco.ArucoDetector(DICTIONARY, wide)
        # On 1080p inputs, search at half size, then use the original pixels
        # for every corner and edge measurement. Avoid two full image scans.
        fast = cv.aruco.DetectorParameters()
        fast.adaptiveThreshWinSizeMin = 3
        fast.adaptiveThreshWinSizeMax = 55
        fast.adaptiveThreshWinSizeStep = 13
        self.fast = cv.aruco.ArucoDetector(DICTIONARY, fast)
        # A foreshortened marker can be only three pixels per cell. Decode
        # the local crop without subpixel snapping onto a neighbouring cell.
        narrow = cv.aruco.DetectorParameters()
        narrow.adaptiveThreshWinSizeMin = 7
        narrow.adaptiveThreshWinSizeMax = 17
        narrow.polygonalApproxAccuracyRate = .024
        narrow.errorCorrectionRate = 0.
        self.narrow = cv.aruco.ArucoDetector(DICTIONARY, narrow)
        self.previous = {}
        self.last_regions = {}
        self.detections = {}
        self.ambiguous = set()
        # Keep the low cutoff at rest but follow a moving tip promptly.
        # Quaternion speed is about half the angular speed in rad/s, much
        # smaller numerically than tip speed in mm/s.
        self.filters = {pen: (OneEuro(*PEN_POSITION), OneEuro(*PEN_ORIENTATION, quaternion=True))
                        for pen in PEN_IDS}

    def markers(self, gray, epoch_ms=None):
        h, w = gray.shape
        large = min(h,w) >= 1080
        ids, found = [], {}
        if not large:
            corners, ids, _ = self.detector.detectMarkers(gray)
            ids = [] if ids is None else ids.ravel().tolist()
            found = {i: pts for i, pts in zip(ids, corners) if ids.count(i) == 1}
            if min(h, w) < 480:
                return found
        half = cv.resize(gray, (w//2, h//2), interpolation=cv.INTER_AREA)
        coarse, keys, _ = (self.fast if large else self.wide).detectMarkers(half)
        keys = [] if keys is None else keys.ravel().tolist()
        for i, quad in zip(keys, coarse):
            if not any(base <= i < base+5 for base in PEN_IDS.values()):
                continue
            # Map pixel centres, then measure corners on the original image.
            pts = (quad+.5)*np.float32([w/(w//2), h/(h//2)])-.5
            if keys.count(i) != 1 or (i in found and np.max(np.abs(found[i]-pts)) > 8):
                found.pop(i, None)
                continue
            if i in ids or np.min(np.linalg.norm(pts - np.roll(pts, 1, axis=1), axis=2)) < 20:
                continue
            cv.cornerSubPix(gray, pts, (5,5), (-1,-1),
                            (cv.TERM_CRITERIA_EPS | cv.TERM_CRITERIA_COUNT, 30, .01))
            found[i] = pts
        if large:
            for pen, base in PEN_IDS.items():
                last_at, last_region = self.last_regions.get(pen, (-np.inf, None))
                recent = epoch_ms is not None and 0 < epoch_ms - last_at <= 100
                self._nearby_faces(gray, base, keys, found, last_region if recent else None)
        return {i: edge_corners(gray, pts) if any(b <= i < b+5 for b in PEN_IDS.values()) else pts
                for i, pts in found.items()}

    def _nearby_faces(self, gray, base, keys, found, last_region):
        """Resolve a missing or foreshortened side without a full-frame scan."""
        seen = [i for i in found if base <= i < base+5]
        if seen:
            edges = {i: np.linalg.norm(found[i] - np.roll(found[i], 1, axis=1), axis=2).ravel()
                     for i in seen}
            thin = {i for i, e in edges.items() if min(e) < .4 * max(e)}
            if len(seen) > 1 and not thin:
                return
            pts = found[max(seen, key=lambda i: min(edges[i]))].reshape(4,2)
        else:
            # Half-size decoding can lose both faces in one blurred frame.
            # Reuse only the search area. Never restore a duplicate identity.
            if last_region is None or any(base <= i < base+5 for i in keys):
                return
            pts = last_region
            thin = set()
        # Only decoding uses contrast enhancement. Measure edges on the raw image.
        radius = int(2.4 * np.ptp(pts, axis=0).max())
        x,y = np.rint(pts.mean(axis=0)).astype(int)
        x0,y0 = max(0,x-radius), max(0,y-radius)
        crop = gray[y0:y+radius,x0:x+radius]
        sharp = cv.addWeighted(crop, 5, cv.blur(crop, (13,13)), -4, 0)
        extra, keys_near, _ = self.narrow.detectMarkers(sharp)
        near = [] if keys_near is None else keys_near.ravel().tolist()
        recovered = {}
        for i, q in zip(near, extra):
            if not base <= i < base+5 or near.count(i) != 1 or (i in keys and i not in thin):
                continue
            quad = q + np.float32([x0,y0])
            if i in found and np.max(np.abs(found[i] - quad)) > 8:
                continue
            refined = edge_corners(gray, quad)
            if refined is not quad:
                recovered[i] = refined
        if seen or len(recovered) >= 2:
            found.update(recovered)
        if len(seen) == 1 and not any(base <= i < base+5 and i not in seen for i in found):
            # Preserve the normal subpixel search for a low-contrast face.
            extra, keys_near, _ = self.detector.detectMarkers(crop)
            near = [] if keys_near is None else keys_near.ravel().tolist()
            for i, q in zip(near, extra):
                if base <= i < base+5 and i not in keys and near.count(i) == 1:
                    found[i] = q + np.float32([x0,y0])

    def detect(self, epoch_ms, gray, k, distortion, camera_to_desk):
        detections = self.markers(gray, epoch_ms)
        self.detections = detections
        self.ambiguous.clear()
        poses = {}
        for pen in PEN_IDS:
            at, last = self.previous.get(pen, (-np.inf, None))
            quality = {}
            pose = cube_pose(pen, detections, k, distortion, last if 0 < epoch_ms - at <= 100 else None,
                             quality=quality)
            # A single plane can look accurate to a fraction of a pixel and
            # still swing the remote tip by centimetres. During a desk hold,
            # require two faces. Stereo observations use their own depth fit.
            if quality.get("ambiguous") or sum(PEN_IDS[pen] <= i < PEN_IDS[pen]+5 for i in detections) == 1:
                self.ambiguous.add(pen)
            if pose is not None:
                self.previous[pen] = epoch_ms, pose
                base = PEN_IDS[pen]
                faces = [q.reshape(4, 2) for i, q in detections.items() if base <= i < base + 5]
                self.last_regions[pen] = epoch_ms, max(faces, key=lambda q: cv.contourArea(q))
                poses[pen] = camera_to_desk.compose(pose)
        return poses

    def tips(self, epoch_ms, poses, offsets):
        result = {}
        for pen, pose in poses.items():
            if pen not in offsets:
                continue  # No independent check for this pen on the current desk.
            pos, quat = self.filters[pen]
            axes = pose.rotation @ tool_axes(offsets[pen])
            result[pen] = {
                "pen": pen,
                "position": pos(epoch_ms, pose.apply(offsets[pen])).tolist(),
                "quaternion": quat(epoch_ms, Rotation.from_matrix(axes).as_quat()).tolist(),
            }
        return result
