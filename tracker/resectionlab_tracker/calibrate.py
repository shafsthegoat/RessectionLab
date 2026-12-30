"""Guided camera, desk and pivot calibration. Geometry is in physical mm."""

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

import cv2 as cv
import numpy as np

from . import targets
from .pens import Pose

STEPS = ("camera", "intrinsics", "desk", "tips", "volume", "check")
PIVOT_SAMPLES = 200


def pivot(poses):
    """Least squares R_i * local_tip + t_i = fixed_dimple for every sample."""
    rotations = np.vstack([p.rotation for p in poses])
    translations = np.concatenate([p.position for p in poses])
    matrix = np.column_stack((rotations, -np.tile(np.eye(3), (len(poses), 1))))
    fit, _, rank, singular = np.linalg.lstsq(matrix, -translations, rcond=None)
    if rank != 6 or singular[-1] < 0.04 * singular[0]:
        raise ValueError("Too little pivot motion. Tilt in multiple directions and retry.")
    residual = (matrix @ fit + translations).reshape(-1, 3)
    return fit[:3], fit[3:], float(np.sqrt(np.mean(np.sum(residual**2, axis=1))))


def desk_pose(obj, image, k, distortion):
    # ChArUco measures from the far left with y down. Reverse Y and Z
    # once to obtain a right-handed desk with +Z pointing above the board.
    desk = obj.reshape(-1, 3) * [1, -1, -1] + [0, targets.HEIGHT, 0]
    ok, rvec, tvec = cv.solvePnP(desk, image, k, distortion)
    if not ok:
        raise ValueError("Could not solve the desk pose. Retry with the full board flat.")
    to_desk = Pose(cv.Rodrigues(rvec)[0], tvec.ravel()).inverse()
    error = cv.projectPoints(desk, rvec, tvec, k, distortion)[0].reshape(-1, 2) - image.reshape(-1, 2)
    rms = float(np.sqrt(np.mean(np.sum(error**2, axis=1))))
    if not np.isfinite(rms) or rms > 1 or to_desk.position[2] <= 0:
        raise ValueError("Desk fit failed. Check print scale, camera focus and board orientation.")
    return to_desk, rms


def tray_bounds(center):
    """The surface outside the FAR edge, aligned with the 200 mm work width."""
    return dict(xMinMm=center[0] - 100, xMaxMm=center[0] + 100,
                yBeyondMm=center[1] + 75, zMaxMm=12)


def on_tray(position, center):
    if center is None:
        return False
    x, y, z = position
    bounds = tray_bounds(center)
    return (bounds["xMinMm"] <= x <= bounds["xMaxMm"]
            and y > bounds["yBeyondMm"] and z <= bounds["zMaxMm"])


class Calibration:
    def __init__(self, directory, serial, size, *, identity=None):
        self.size = tuple(size)
        self.identity = identity or {"version": 1, "cameraSerial": serial, "resolution": list(self.size)}
        key = sha256(json.dumps(self.identity).encode()).hexdigest()[:16]
        self.directory = Path(directory) / "calibration" / key
        self.directory.mkdir(parents=True, exist_ok=True)
        self.detector = cv.aruco.CharucoDetector(targets.BOARD)
        self.k = self.distortion = self.to_desk = None
        self.offsets = {}
        self.samples = []
        self.summary = {}
        self.step = "camera"
        self.finish("Camera selected. Start intrinsics with the board in view.")
        # Intrinsics belong to a camera and capture mode. A new session always
        # re-registers the board and verifies both physical tips before use.
        self.restore_intrinsics()

    def restore_intrinsics(self):
        saved = self.load("intrinsics")
        if saved:
            try:
                k, distortion = np.asarray(saved["matrix"], float), np.asarray(saved["distortion"], float)
                rms, views, date = float(saved["rmsPx"]), int(saved["views"]), saved["date"]
                datetime.fromisoformat(date)
                if (30 <= views <= 50 and k.shape == (3, 3) and distortion.size == 5 and 0 <= rms < .5 and
                        np.isfinite(k).all() and np.isfinite(distortion).all() and min(k[0, 0], k[1, 1]) > 0):
                    self.k, self.distortion = k, distortion.reshape(-1, 1)
                    self.step, self.completed = "intrinsics", 1
                    self.summary.update(rmsPx=rms, views=views, date=date)
                    self.message = "Loaded camera intrinsics. Place the board flat and register the desk."
            except (KeyError, TypeError, ValueError, OverflowError):
                pass

    def load(self, step):
        try:
            data = json.loads((self.directory / f"{step}.json").read_text())
        except (OSError, ValueError):
            return None
        if (isinstance(data, dict) and data.get("state") == "passed" and
                all(data.get(k) == v for k, v in self.identity.items())):
            return data
        return None

    @property
    def status(self):
        return dict(step=self.step, state=self.state, message=self.message, **self.summary)

    @property
    def passed(self):
        return self.step == "check" and self.state == "passed"

    def finish(self, message, *, failed=False, **values):
        self.state = "failed" if failed else "passed"
        self.message = message
        self.completed = STEPS.index(self.step) - int(failed)
        self.summary["date"] = datetime.now(timezone.utc).isoformat()
        payload = self.identity | self.status | values
        path = self.directory / f"{self.step}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, allow_nan=False, indent=2) + "\n")
        tmp.replace(path)

    def start(self, step):
        if step not in STEPS[1:] or STEPS.index(step) > self.completed + 1:
            raise ValueError("Complete the preceding calibration step first.")
        self.completed = STEPS.index(step) - 1
        self.step, self.state = step, "busy"
        self.samples = []
        self.last_view = -np.inf
        self.touches = []
        self.touch_at = None
        self.summary.pop("checkMm", None)
        if self.completed < 4:
            self.summary.pop("center", None)
        if self.completed < 3:
            self.offsets = {}
            self.summary.pop("tipMm", None)
        if self.completed < 2:
            self.to_desk = None
        if step == "intrinsics":
            self.k = self.distortion = None
            self.summary.pop("rmsPx", None)
            self.summary["views"] = 0
            self.message = "Show the board at different tilts and distances across the image."
        elif step == "desk":
            self.message = "Lay the whole board flat, NEAR edge toward you. Keep the camera fixed."
        elif step == "tips":
            self.pen = "A"
            self.pivot_start = None
            self.pivot_errors, self.corner_errors = {}, {}
            self.message = self.pivot_prompt()
        else:
            self.pen = "A"
            self.message = self.touch_prompt()

    def observe_board(self, epoch_ms, gray):
        if epoch_ms - self.last_view < 350:
            return
        corners, ids, _, _ = self.detector.detectBoard(gray)
        if ids is None or len(ids) < (20 if self.step == "desk" else 12):
            self.message = "Show more of the printed board. Keep the squares sharp."
            return
        obj, image = targets.BOARD.matchImagePoints(corners, ids)
        if self.step == "desk":
            self.to_desk, rms = desk_pose(obj, image, self.k, self.distortion)
            self.finish(f"Desk registered. Reprojection RMS {rms:.2f} px. Prepare pen A.",
                        deskRmsPx=rms, cameraToDeskRotation=self.to_desk.rotation.tolist(),
                        cameraToDeskMm=self.to_desk.position.tolist())
            return
        self.last_view = epoch_ms
        # Reject duplicates even if a different subset of the board is visible.
        homography = cv.findHomography(obj.reshape(-1, 3)[:, :2], image)[0]
        if homography is None:
            return
        outline = cv.perspectiveTransform(targets.CORNERS[None, :, :2].copy(), homography)[0]
        if any(np.mean(np.linalg.norm(old - outline, axis=1)) < min(self.size)*.04
               for _, _, old in self.samples):
            self.message = "Move or tilt the board to show a different view."
            return
        self.samples.append((obj, image, outline))
        count = self.summary["views"] = len(self.samples)
        self.message = f"{count} views. Vary the tilt, distance and position."
        if count not in (30, 40, 50):
            return
        objects, images, _ = zip(*self.samples)
        rms, k, distortion, _, _ = cv.calibrateCamera(objects, images, self.size, None, None)
        if not np.isfinite(rms) or not np.isfinite(k).all() or not np.isfinite(distortion).all():
            raise ValueError("Camera fit failed. Retry with clear tilted views.")
        self.summary["rmsPx"] = float(rms)
        if rms < .5:
            self.k, self.distortion = k, distortion
            self.finish(f"Camera RMS {rms:.2f} px. Lay the board flat for desk registration.",
                        matrix=k.tolist(), distortion=distortion.tolist())
        elif count == 50:
            self.finish(f"RMS {rms:.2f} px exceeds the limit. Refocus and retry.", failed=True)
        else:
            self.message = f"RMS {rms:.2f} px. Add 10 sharper views from different angles."

    def pivot_prompt(self):
        return (f"Seat pen {self.pen} in a dimple. Tilt 30–45° in all directions without lifting. "
                f"{len(self.samples)}/{PIVOT_SAMPLES} poses.")

    def touch_prompt(self):
        if self.step == "check":
            return f"Hold pen {self.pen} on the far left outer corner for the 2 mm check."
        what = "white cross" if self.step == "volume" else "outer corner"
        return f"Hold pen {self.pen} on the {targets.LABELS[len(self.touches)]} {what}."

    def observe_pens(self, epoch_ms, poses):
        pose = poses.get(self.pen)
        if pose is None:
            self.touch_at = None
            self.message = f"Show a complete marker on pen {self.pen}."
            return
        if self.step == "tips" and self.pen not in self.offsets:
            if self.pivot_start is None:
                self.pivot_start = epoch_ms
            self.samples.append(pose)
            self.message = self.pivot_prompt()
            if len(self.samples) == PIVOT_SAMPLES:
                # The second pen may already be in view while its user is
                # positioning it. Allow those poses to roll out of the fit.
                try:
                    offset, _, error = pivot(self.samples)
                    if error > 2 or offset[2] <= 15:
                        raise ValueError(f"Pen {self.pen} pivot RMS {error:.2f} mm. Reseat the tip and retry.")
                except ValueError:
                    if epoch_ms - self.pivot_start >= 30_000:
                        raise
                    del self.samples[:25]
                    return
                self.offsets[self.pen] = offset
                self.pivot_errors[self.pen] = error
                self.summary["tipMm"] = dict(self.pivot_errors)
                self.samples.clear()
                self.message = self.touch_prompt()
            return
        target = (targets.VOLUME[len(self.touches)] if self.step == "volume" else
                  targets.CORNERS[3 if self.step == "check" else len(self.touches)])
        tip = pose.apply(self.offsets[self.pen])
        distance = np.linalg.norm(tip - target)
        self.message = f"{self.touch_prompt()} {distance:.1f} mm away."
        if distance > 12:
            self.touch_at = None
            return
        if self.touch_at is None or not 0 < epoch_ms - self.last_touch <= 100:
            self.touch_at = epoch_ms
            self.samples.clear()
        self.last_touch = epoch_ms
        self.samples.append(tip)
        if epoch_ms - self.touch_at < 450 or len(self.samples) < 6:
            return
        measured = np.median(self.samples, axis=0)
        self.touch_at = None
        if np.max(np.linalg.norm(self.samples - measured, axis=1)) > 3:
            self.message = f"{self.touch_prompt()} Keep the tip still."
            return
        self.touches.append(measured)
        self.samples.clear()
        if self.step == "check":
            error = float(np.linalg.norm(measured - target))
            self.summary["checkMm"] = max(error, self.summary.get("checkMm", 0))
            if error > 2:
                self.finish(f"Pen {self.pen} missed by {error:.2f} mm. Check the desk and tips.", failed=True)
            elif self.pen == "A":
                self.pen = "B"
                self.message = self.touch_prompt()
            else:
                self.finish("Both desk tips verified within 2 mm. Check the drawn tools in free space.",
                            measuredMm=np.asarray(self.touches).tolist())
        elif self.step == "tips" and len(self.touches) == 3:
            residual = np.linalg.norm(self.touches - targets.CORNERS[:3], axis=1)
            self.corner_errors[self.pen] = residual.tolist()
            self.summary["tipMm"][self.pen] = float(np.sqrt(np.mean(residual**2)))
            if max(residual) > 2:
                self.finish(f"Pen {self.pen} missed a corner by {max(residual):.2f} mm. Retry tips.",
                            failed=True, cornerResidualsMm=self.corner_errors)
            elif self.pen == "A":
                self.pen = "B"
                self.pivot_start = None
                self.touches.clear()
                self.message = self.pivot_prompt()
            else:
                self.finish("Both tips verified at three corners. Use pen A for the work area.",
                            offsetsMm={p: v.tolist() for p, v in self.offsets.items()},
                            pivotRmsMm=self.pivot_errors, cornerResidualsMm=self.corner_errors)
        elif self.step == "volume" and len(self.touches) == 4:
            if np.max(np.linalg.norm(self.touches - targets.VOLUME, axis=1)) > 2:
                raise ValueError("Work area does not match the 200 × 150 mm marks. Retry.")
            self.summary["center"] = np.mean(self.touches, axis=0).tolist()
            self.finish("Tray beyond FAR edge, within the work width, at desk height. Check both tips.",
                        cornersMm=np.asarray(self.touches).tolist(), tray=tray_bounds(self.summary["center"]))
        else:
            self.message = self.touch_prompt()
