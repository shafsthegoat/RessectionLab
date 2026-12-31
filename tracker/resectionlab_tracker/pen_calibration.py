"""Use a known desk pivot to locate the tip in the cube's local frame."""

import numpy as np
from scipy.spatial.distance import pdist

from . import targets
from .pens import CUBE_MM, PEN_IDS

# Desk coordinates (mm). The lower edge of the centre square has two
# unambiguous printed corners, far enough apart to require a real move.
POINTS = np.array([[3., 2., 0.], [4., 2., 0.]]) * targets.SQUARE_MM
CHECK = POINTS[1]
# The crease-aware cube frame can differ from the old rigid fit. Reuse
# camera intrinsics, but never silently mix tip offsets across models.
METHOD = "desk-middle-square-v3"
LIMIT_MM = 2.
HOLD_MS = 600
MIN_FRAMES = 10
GAP_MS = 180
REARM_MM = 4.
REFIT_AFTER = 3
# A sideways rock of about 8 degrees moves the neighbouring grid vertex
# 5 mm in cube coordinates. The planted vertex must stay fixed throughout.
PIVOT_MM = 5.


def plausible(offset):
    # Only reject a point inside the cube or beyond the working reach.
    # A hand-mounted cube need not be centred or square to the barrel.
    return (offset.shape == (3,) and np.isfinite(offset).all()
            and max(abs(offset)) > CUBE_MM / 2 and np.linalg.norm(offset) < 300)


def fit(observations):
    """Only the first contact contributes samples to this estimate."""
    offset = np.median(observations, axis=0)
    return offset, np.linalg.norm(observations - offset, axis=1)


def saved_fit(data, pen):
    if not data or data.get("method") != METHOD or data.get("baseId") != PEN_IDS[pen]:
        return None
    try:
        observations = np.asarray(data["localMm"], float)
        if (observations.ndim != 2 or observations.shape[1] != 3
                or not MIN_FRAMES <= len(observations) <= 128 or not all(map(plausible, observations))
                or data["targetsMm"] != POINTS.tolist() or data["cubeMm"] != CUBE_MM
                or not 0 <= float(data["checkMm"]) <= LIMIT_MM):
            return None
        _, residuals = fit(observations)
        if max(residuals) <= LIMIT_MM:
            return observations
    except (KeyError, TypeError, ValueError, OverflowError):
        pass
    return None


class PenTouches:
    def __init__(self, pen, saved=None, *, returning_from=None, failed_check=None):
        self.pen = pen
        self.cached = saved is not None
        self.observations = None if saved is None else saved.copy()
        self.offset = None if saved is None else fit(saved)[0]
        self.index = int(self.cached)
        self.check_misses = 0
        self.missed_contact = None
        self.moved_at = None
        self.pair = []
        self.wrong_pen_rest = None
        self.failed_check = failed_check
        self.returning_from = returning_from
        self.pivot_rotation = None
        self.difference = None
        self.samples = []
        self.progress = 0.
        self.guide("place", self.instruction)

    @property
    def instruction(self):
        if self.returning_from is not None:
            if self.failed_check is not None:
                return f"Saved fit missed by {self.failed_check:.1f} mm. Return to the left ring to refit this pen."
            return "Checks disagree. Return to the left ring to refit this pen."
        if not self.index:
            return "Plant the tip at the center of the left ring. Rock only the cube."
        if self.cached:
            return "Rest the tip at the center of the right ring."
        return "Slide to the next ring. Keep the same grip and tilt."

    @property
    def overshot(self):
        return (self.difference is not None and
                np.linalg.norm(self.difference - [targets.SQUARE_MM, 0, 0]) < 6)

    def miss(self, estimate, rotation, error):
        self.error_mm = error
        self.missed_contact = estimate
        self.difference = rotation @ (self.offset - estimate)
        # A full cell of lateral displacement is a different problem from
        # two inconsistent touches. Keep the fit and point out the crossing.
        if self.overshot:
            action = "One square past the target. Move back to the mint ring."
        else:
            self.check_misses += 1
            turned = (self.pivot_rotation is not None and
                      np.trace(self.pivot_rotation.T @ rotation) < 1 + 2*np.cos(np.deg2rad(20)))
            if turned:
                action = "Match the first tilt. Lift 1 cm and touch the right ring."
            elif self.difference[2] > 7:
                action = "Check the cube is snug. Lift 1 cm and retouch the ring."
            else:
                action = "Lift the tip 1 cm. Set it back in the center of the right ring."
        self.retry_hint = f"{error:.1f} mm off. {action}"
        self.guide("retry", self.retry_hint)

    def guide(self, phase, hint):
        self.phase, self.hint = phase, hint

    @property
    def message(self):
        return f"Pen {self.pen} · {self.hint}"

    @property
    def status(self):
        return dict(pen=self.pen, index=self.index, progress=self.progress,
                    cached=self.cached, phase=self.phase)

    def reset_hold(self):
        self.samples.clear()
        self.progress = 0.

    def other_moving(self, at, poses):
        """Veto a touch when the wrong cube moves beside a still requested cube.

        Compare observed cube centres and axes. Neither cube needs a tip fit.
        Require motion across several frames, never a single marker flip.
        """
        other = "B" if self.pen == "A" else "A"
        requested, alternate = poses.get(self.pen), poses.get(other)
        if self.pair and not 0 < at-self.pair[-1][0] <= GAP_MS:
            self.pair.clear()
        if requested is None:
            self.pair.clear()
            return False

        def features(pose):
            return np.r_[pose.position, pose.rotation.ravel()*CUBE_MM/2]

        point = features(requested)
        if self.wrong_pen_rest is not None and np.linalg.norm(point-self.wrong_pen_rest) >= REARM_MM:
            self.wrong_pen_rest = None
            self.pair.clear()
        if alternate is not None:
            self.pair.append((at, point, features(alternate)))
            self.pair = [s for s in self.pair[-64:] if at-s[0] <= 500]
            if len(self.pair) >= 6 and at-self.pair[0][0] >= 150:
                def shift(i):
                    start = np.median([s[i] for s in self.pair[:3]], axis=0)
                    end = np.median([s[i] for s in self.pair[-3:]], axis=0)
                    return np.linalg.norm(end-start)
                if shift(1) < 3 and shift(2) >= 10:
                    self.wrong_pen_rest = point
        else:
            self.pair.clear()
        if self.wrong_pen_rest is None:
            return False
        self.reset_hold()
        self.moved_at = None
        self.guide("place", f"Pen {other} is moving while Pen {self.pen} is still. Pick up Pen {self.pen} to continue.")
        return True

    def observe(self, at, pose, ambiguous=False, faces=0):
        """Anchor each contact at its printed vertex. Only the first fits the tip."""
        if self.samples and not 0 < at - self.samples[-1][0] <= GAP_MS:
            self.reset_hold()
        if ambiguous or pose is None:
            self.moved_at = None
            if self.samples:
                return  # Brief gap. Add no evidence and keep the current progress.
            if ambiguous:
                self.guide("faces", "Keep the tip down. Tilt the pen until two blue outlines appear.")
            elif faces >= 2:
                self.guide("angle", "Roll the pen slightly so the camera sees two broad faces.")
            else:
                self.guide("missing", f"Bring the cube into view. {self.instruction}")
            return

        # The physical tip is on the known desk point. Transform that point
        # directly, without intersecting a guessed shaft axis with the desk.
        local = pose.inverse().apply(POINTS[self.index])
        if not plausible(local) or pose.position[2] < CUBE_MM / 2:
            self.reset_hold()
            self.guide("angle", "Keep the tip on the corner and raise the cube above the paper.")
            return
        if self.returning_from is not None:
            # Do not accidentally fit the right-hand contact as a new pivot.
            # The old offset can only gate a return, never supply fit samples.
            if pose.apply(self.returning_from)[0] >= POINTS[:, 0].mean():
                self.guide("place", self.instruction)
                return
            self.returning_from = None
        if self.index:
            # A second cube can sit motionless across the desk while the
            # operator swaps pens. It is not a check, or a lift after a miss.
            # Keep an adjacent crossing in range for the overshoot cue.
            if np.linalg.norm(local - self.offset) > 1.5 * targets.SQUARE_MM:
                self.reset_hold()
                self.moved_at = None
                self.guide("place", "Bring this pen to the right ring. If the cube moved, choose Redo pen.")
                return
            if self.missed_contact is not None:
                # Re-arm on a real lift or repositioning. A lost frame or
                # waiting for a favourable sample cannot clear a miss.
                if np.linalg.norm(local - self.missed_contact) < REARM_MM:
                    self.moved_at = None
                    self.guide("retry", self.retry_hint)
                    return
                if self.moved_at is None or not 0 < at - self.moved_at <= GAP_MS:
                    self.moved_at = at
                    self.guide("retry", self.retry_hint)
                    return
                self.moved_at = None
                self.missed_contact = self.difference = None
            # Do not start checking while the tip is still on the left.
            # A large discrepancy on the right should produce feedback,
            # never a silent rejection based on a guessed pen length.
            left = pose.inverse().apply(POINTS[0])
            if np.linalg.norm(local - self.offset) >= np.linalg.norm(left - self.offset):
                self.reset_hold()
                self.guide("place", self.instruction)
                return

        self.samples.append((at, local, pose.rotation))
        # Allow a slow rock. Trim approach motion as soon as it stops
        # agreeing with the planted point. Gaps never supply evidence.
        window = HOLD_MS if self.index else 2400
        while len(self.samples) > 128 or (len(self.samples) > 1 and at - self.samples[1][0] >= window):
            self.samples.pop(0)
        points = np.array([p for _, p, _ in self.samples])
        _, residuals = fit(points)
        keep = residuals <= LIMIT_MM
        good = points[keep]
        if len(good) < .75*len(points):
            while len(self.samples) > 1 and at - self.samples[1][0] >= HOLD_MS:
                self.samples.pop(0)
            self.progress = 0.
            self.guide("settle", "Keep the tip and cube still on the right ring." if self.index else
                       "Keep the tip planted on the left ring. Move only the cube.")
            return
        rotations = np.array([r for _, _, r in self.samples])[keep]
        recent = sum(ok and at - sample[0] <= HOLD_MS + 1
                     for ok, sample in zip(keep, self.samples))
        # Approach and lift outliers at either end cannot fill in hold time.
        valid = np.flatnonzero(keep)
        elapsed = self.samples[valid[-1]][0] - self.samples[valid[0]][0]
        self.progress = min(1., elapsed/HOLD_MS, recent/MIN_FRAMES)
        if not self.index:
            # R^T times the desk X direction is the first row of R.
            # Look for a change supported by several consistent views,
            # never a lone pose flip. No barrel direction is assumed.
            rock = 0.
            if len(good) >= 6:
                x = rotations[:, 0, :]
                smooth = np.median(np.lib.stride_tricks.sliding_window_view(x, 3, axis=0), axis=-1)
                rock = targets.SQUARE_MM * pdist(smooth).max()
            self.progress = min(self.progress, .35 + .65*rock/PIVOT_MM)
            self.guide("pivot", "Keep the tip planted. Rock the cube 2–3 cm side to side.")
        else:
            self.guide("hold", "Hold still on the right ring for 0.6 seconds.")
        if self.progress < 1 or not keep[-1]:
            return
        estimate, spread = fit(good)
        if max(spread) > LIMIT_MM:
            self.progress = 0.
            self.guide("settle", "Rest the tip on the corner and steady the cube.")
            return

        self.reset_hold()
        if not self.index:
            self.observations = good
            self.offset = estimate
            self.pivot_rotation = rotations[len(rotations)//2]
            self.index = 1
            self.guide("place", self.instruction)
            return
        error = float(np.linalg.norm(estimate - self.offset))
        if error <= LIMIT_MM:
            return error
        self.miss(estimate, rotations[len(rotations)//2], error)
