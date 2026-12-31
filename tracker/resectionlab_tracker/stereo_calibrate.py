"""Paired ChArUco calibration in the same desk frame as the single-camera tracker."""

from datetime import datetime

import cv2 as cv
import numpy as np

from . import targets
from .calibrate import Calibration, desk_pose
from .pens import Pose
from .stereo import Lens, Rig, interpolate


def board_points(detector, gray):
    corners, ids, _, _ = detector.detectBoard(gray)
    if ids is None:
        return {}
    return {int(i): xy for i, xy in zip(ids.ravel(), corners.reshape(-1, 2))}


def matched_board(first, second, minimum=12):
    ids = sorted(first.keys() & second.keys())
    if len(ids) < minimum:
        return None
    obj = targets.BOARD.getChessboardCorners()[ids]
    if np.linalg.matrix_rank(obj[:, :2] - obj[0, :2]) < 2:
        return None
    return obj, np.float32([first[i] for i in ids]), np.float32([second[i] for i in ids])


def calibrate_pair(matches, size, first, second):
    """Solve the secondary from the primary, using calibrated intrinsics unchanged."""
    if not 20 <= len(matches) <= 30:
        raise ValueError("Stereo calibration requires 20–30 matched board views.")
    obj, left, right = zip(*matches)
    rms, _, _, _, _, rotation, translation, _, _ = cv.stereoCalibrate(
        obj, left, right, first.matrix.copy(), first.distortion.copy(),
        second.matrix.copy(), second.distortion.copy(), size, flags=cv.CALIB_FIX_INTRINSIC)
    pose = Pose(rotation, translation.reshape(3))
    if not valid_pose(pose) or not np.isfinite(rms):
        raise ValueError("Invalid stereo fit. Check camera separation and target visibility.")
    return Rig(first, second, pose), float(rms)


def valid_pose(pose):
    r, t = pose.rotation, pose.position
    return (r.shape == (3, 3) and t.shape == (3,) and np.isfinite(r).all() and np.isfinite(t).all()
            and np.allclose(r.T @ r, np.eye(3), atol=1e-6) and np.linalg.det(r) > 0
            and np.linalg.norm(t) > 1.)


def load_lens(data):
    lens = Lens(np.asarray(data["matrix"], float), np.asarray(data["distortion"], float).reshape(5, 1))
    k = lens.matrix
    if (k.shape != (3, 3) or not np.isfinite(k).all() or not np.isfinite(lens.distortion).all()
            or min(k[0, 0], k[1, 1]) <= 0 or not np.allclose(k[2], [0, 0, 1])
            or not 0 <= data["rmsPx"] < .5):
        raise ValueError("Invalid saved lens.")
    return lens


class StereoCalibration(Calibration):
    single_first = False

    def __init__(self, directory, primary, secondary):
        if primary.serial == secondary.serial:
            raise ValueError("Stereo requires two different cameras.")
        if primary.size != secondary.size or primary.fps != secondary.fps:
            raise ValueError("Use the same frame rate and resolution on both cameras.")
        self.rig = None
        identity = dict(version=2, cameraSerial=primary.serial, secondarySerial=secondary.serial,
                        resolution=list(primary.size), fps=primary.fps)
        super().__init__(directory, primary.serial, primary.size, identity=identity)

    def restore_intrinsics(self):
        data = self.load("intrinsics")
        if not data:
            return
        try:
            datetime.fromisoformat(data["date"])
            pose = Pose(np.asarray(data["rotation"], float), np.asarray(data["translationMm"], float))
            if not (30 <= data["views"] <= 50 and data["pairs"] == 30 and 0 <= data["rmsPx"] < 1
                    and valid_pose(pose)):
                return
            self.rig = Rig(load_lens(data["primary"]), load_lens(data["secondary"]), pose)
        except (KeyError, ValueError, TypeError, OverflowError):
            return
        self.step, self.completed = "intrinsics", 1
        self.summary.update({key: data[key] for key in ("date", "rmsPx", "views")})
        self.message = "Loaded the camera pair. Lay the board flat and register the desk."

    def start(self, step):
        super().start(step)
        if step == "intrinsics":
            self.rig = None
            self.message = "Hold the board still in both cameras. Vary tilt and position between views."
        if step == "desk":
            self.message = "Show the whole flat board to both cameras, NEAR edge toward you."

    def observe_pair(self, epoch_ms, primary, before, after, alpha):
        if epoch_ms - self.last_view < 350:
            return
        self.last_view = epoch_ms
        first = board_points(self.detector, primary)
        self.board_pixels = list(first.values())
        a = board_points(self.detector, before)
        b = a if before is after else board_points(self.detector, after)
        if any(np.linalg.norm(a[key] - b[key]) > 4 for key in a.keys() & b.keys()):
            self.message = "Hold the board still between changes of view."
            return
        pair = matched_board(first, interpolate(a, b, alpha), 20 if self.step == "desk" else 12)
        if pair is None:
            self.message = "Show more of the board to both cameras."
            return
        if self.step == "desk":
            self.register_desk(*pair)
            return
        obj, left, right = pair
        outlines = []
        for image in (left, right):
            h = cv.findHomography(obj[:, :2], image)[0]
            if h is None:
                return
            outlines.append(cv.perspectiveTransform(targets.CORNERS[None, :, :2].copy(), h)[0])
        outline = np.vstack(outlines)
        if any(np.mean(np.linalg.norm(old - outline, axis=1)) < min(self.size) * .04 for _, old in self.samples):
            self.message = "Move or tilt the board to show a different view."
            return
        self.samples.append((pair, outline))
        count = self.summary["views"] = len(self.samples)
        self.message = f"{count} paired views. Vary tilt, distance and position."
        if count in (30, 40, 50):
            self.solve()

    def solve(self):
        pairs = [pair for pair, _ in self.samples]
        objects, left, right = zip(*pairs)
        lenses, reports = [], []
        for images in (left, right):
            rms, k, d, _, _ = cv.calibrateCamera(objects, images, self.size, None, None)
            if not np.isfinite(rms) or not np.isfinite(k).all() or not np.isfinite(d).all():
                raise ValueError("Invalid camera fit. Retry with clear tilted views.")
            reports.append(dict(matrix=k.tolist(), distortion=d.tolist(), rmsPx=float(rms)))
            lenses.append(Lens(k, d))
        worst = max(report["rmsPx"] for report in reports)
        if worst < .5:
            rig, rms = calibrate_pair(pairs[-30:], self.size, *lenses)
            self.summary["rmsPx"] = rms
            if rms < 1:
                self.rig = rig
                self.finish(f"Stereo RMS {rms:.2f} px. Lay the board flat before registering the desk.",
                            primary=reports[0], secondary=reports[1], pairs=30,
                            rotation=rig.first_to_second.rotation.tolist(),
                            translationMm=rig.first_to_second.position.tolist())
                return
            message = f"Stereo RMS {rms:.2f} px."
        else:
            self.summary["rmsPx"] = worst
            message = f"Camera RMS {worst:.2f} px."
        if len(pairs) == 50:
            self.finish(message + " Check focus and camera stability. Retry.", failed=True)
        else:
            self.message = message + " Add 10 sharper paired views."

    def register_desk(self, obj, left, right):
        rig = self.rig
        pose, rms = desk_pose(obj, left, rig.first.matrix, rig.first.distortion)
        other_to_desk = pose.compose(rig.first_to_second.inverse())
        desk = obj * [1, -1, -1] + [0, targets.HEIGHT, 0]
        points = other_to_desk.inverse().apply(desk)
        errors = rig.second.project(points) - right
        other_rms = float(np.sqrt(np.mean(np.sum(errors**2, axis=1))))
        if not (other_to_desk.position[2] > 0 and np.all(points[:, 2] > 0) and other_rms <= 1):
            raise ValueError("Stereo desk check failed. Recalibrate if either camera moved.")
        self.to_desk = pose
        self.finish(f"Desk registered in both cameras. RMS {max(rms, other_rms):.2f} px. Prepare pen A.",
                    deskRmsPx=[rms, other_rms], cameraToDeskRotation=pose.rotation.tolist(),
                    cameraToDeskMm=pose.position.tolist())
