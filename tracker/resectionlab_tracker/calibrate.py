"""Guided camera, desk and checkerboard tip calibration. Geometry is in physical mm."""

from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

import cv2 as cv
import numpy as np

from . import targets
from .pens import CUBE_MM, PEN_IDS, Pose
from .pen_calibration import METHOD, POINTS, REFIT_AFTER, PenTouches, fit, saved_fit

STEPS = ("camera", "intrinsics", "desk", "tips", "volume", "check")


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
    single_first = True

    def __init__(self, directory, serial, size, *, identity=None):
        self.size = tuple(size)
        self.identity = identity or {"version": 1, "cameraSerial": serial, "resolution": list(self.size)}
        key = sha256(json.dumps(self.identity).encode()).hexdigest()[:16]
        self.directory = Path(directory) / "calibration" / key
        self.directory.mkdir(parents=True, exist_ok=True)
        self.detector = cv.aruco.CharucoDetector(targets.BOARD)
        self.k = self.distortion = self.to_desk = None
        self.offsets = {}
        self.touch = None
        self.samples = []
        self.summary = {}
        self.step = "camera"
        self.finish("Camera selected. Start intrinsics with the board in view.")
        # Intrinsics belong to a camera and capture mode. A new session always
        # re-registers the board and verifies each enabled tip before use.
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
        status = dict(step=self.step, state=self.state, message=self.message, **self.summary)
        if self.state == "busy" and self.touch is not None:
            status.update(touch=self.touch.status, message=self.touch.message)
        return status

    @property
    def passed(self):
        return self.step == "check" and self.state == "passed"

    def finish(self, message, *, failed=False, **values):
        self.state = "failed" if failed else "passed"
        self.message = message
        self.completed = STEPS.index(self.step) - int(failed)
        self.summary["date"] = datetime.now(timezone.utc).isoformat()
        self.save(self.step, self.status | values)

    def save(self, name, values):
        payload = self.identity | values
        path = self.directory / f"{name}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, allow_nan=False, indent=2) + "\n")
        tmp.replace(path)

    def start(self, step):
        if step not in ("intrinsics", "desk", "tips", "check") or STEPS.index(step) > self.completed + 1:
            raise ValueError("Complete the preceding calibration step first.")
        if step == "tips" and self.touch is not None and self.state == "busy":
            self.restart_pen()
            return
        self.completed = STEPS.index(step) - 1
        self.step, self.state = step, "busy"
        self.samples = []
        self.last_view = -np.inf
        self.touch = None
        self.summary.pop("checkMm", None)
        self.board_pixels = []
        self.summary.pop("center", None)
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
        else:
            self.checks, self.residuals = {}, {}
            self.begin_pen("A")

    def begin_pen(self, pen):
        saved = saved_fit(self.load(f"pen-{pen}"), pen)
        self.touch = PenTouches(pen, saved)

    def restart_pen(self, *, returning_from=None, failed_check=None):
        # Keep the registered desk and any already verified pen.
        if self.touch.cached:
            self.save(f"pen-{self.touch.pen}", dict(state="superseded", method=METHOD))
        self.touch = PenTouches(self.touch.pen, returning_from=returning_from, failed_check=failed_check)

    def observe_board(self, epoch_ms, gray):
        if epoch_ms - self.last_view < 350:
            return
        corners, ids, _, _ = self.detector.detectBoard(gray)
        self.board_pixels = corners.reshape(-1, 2) if corners is not None else []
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

    def observe_pens(self, epoch_ms, poses, ambiguous=False, faces=0):
        if self.state != "busy" or self.touch is None:
            return
        pen = self.touch.pen
        if self.single_first and self.touch.other_moving(epoch_ms, poses):
            return
        error = self.touch.observe(epoch_ms, poses.get(pen), ambiguous, faces)
        if self.single_first and self.touch.cached and self.touch.check_misses:
            self.restart_pen(returning_from=self.touch.offset, failed_check=self.touch.error_mm)
            return
        if self.touch.check_misses >= REFIT_AFTER:
            self.restart_pen(returning_from=self.touch.offset)
            return
        if error is None:
            return
        observations = self.touch.observations
        offset, residuals = fit(observations)
        self.offsets[pen] = offset
        self.residuals[pen] = residuals.tolist()
        self.checks[pen] = error
        self.summary.setdefault("tipMm", {})[pen] = float(np.sqrt(np.mean(residuals**2)))
        self.save(f"pen-{pen}", dict(state="passed", method=METHOD, baseId=PEN_IDS[pen], cubeMm=CUBE_MM,
                                    targetsMm=POINTS.tolist(), localMm=observations.tolist(),
                                    date=datetime.now(timezone.utc).isoformat(), checkMm=error))
        if pen == "A" and not self.single_first:
            self.begin_pen("B")
            return
        self._finish_pens()

    def add_pen(self):
        """Verify B on this desk without discarding the current verified A."""
        if not self.passed or set(self.offsets) != {"A"} or set(self.checks) != {"A"}:
            raise ValueError("Verify Pen A before adding Pen B.")
        self.step, self.state = "tips", "busy"
        self.completed = STEPS.index("desk")
        self.summary.pop("checkMm", None)
        self.summary.pop("center", None)
        self.begin_pen("B")

    def single_pen(self):
        """Use only the fit verified on this desk. Leave the other pen's saved fit untouched."""
        if (self.state != "busy" or self.touch is None or self.touch.pen != "B"
                or set(self.offsets) != {"A"} or set(self.checks) != {"A"}):
            raise ValueError("Verify Pen A before continuing with one pen.")
        self._finish_pens()

    def _finish_pens(self):
        # Desk registration already locates all four printed work-area corners.
        self.touch = None
        self.step = "tips"
        single = "B" not in self.offsets
        self.finish("Pen A fit saved." if single else "Both pen fits saved.",
                    method=METHOD, holdResidualsMm=self.residuals,
                    offsetsMm={p: v.tolist() for p, v in self.offsets.items()})
        self.step = "volume"
        self.summary["center"] = np.mean(targets.VOLUME, axis=0).tolist()
        self.finish("Work area registered from the board geometry.", method=METHOD,
                    cornersMm=targets.VOLUME.tolist(), tray=tray_bounds(self.summary["center"]))
        self.step = "check"
        self.summary["checkMm"] = max(self.checks.values())
        verified = "Only Pen A" if single else "Both tips"
        self.finish(f"{verified} verified within 2 mm. Check motion in free space.",
                    method=METHOD, targetMm=POINTS[1].tolist(), errorsMm=self.checks)
