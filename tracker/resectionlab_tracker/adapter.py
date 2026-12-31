"""Two independent, acquisition-clocked streams of desk poses."""
from dataclasses import dataclass, field
from math import radians
import os
from typing import Callable

import numpy as np
from scipy.spatial.transform import Rotation

from .hands import resting_pen
from .pinch import Pinch

SLOTS = ("left", "right")
PERIOD_MS = 20
LOSS_MS = 100
MAX_MM = 3
MAX_RAD = radians(15)


def step_fraction(interval_ms):
    # At 30 Hz a 3 mm per-frame clamp would throttle the pen to 90 mm/s.
    # Accumulate at most two periods even after a long camera interval.
    return min(2., interval_ms / PERIOD_MS)


def steering_revision_for_take(requested, speed=None):
    if requested not in (1, 2):
        raise ValueError("Steering revision must be 1 or 2")
    paths = os.environ.get("RESECTIONLAB_REFERENCE_PATHS", "").split(",")
    if requested == 2 and not any(name.strip() == "native-steering-1" for name in paths):
        return dict(steeringRevision=2, speedMmPerSecond=60 if speed is None else speed)
    return dict(speedMmPerSecond=speed if speed in (5, 15) else 15)


@dataclass(frozen=True)
class Pose:
    position: np.ndarray
    rotation: Rotation

    @classmethod
    def measured(cls, pen):
        p = np.asarray(pen["position"], dtype=float)
        q = np.asarray(pen["quaternion"], dtype=float)
        if (p.shape != (3,) or q.shape != (4,) or not np.isfinite(p).all()
                or not abs(np.linalg.norm(q) - 1) < .001):
            raise ValueError("Invalid tracked pose")
        return cls(p, Rotation.from_quat(q))

    def interpolate(self, other, fraction):
        turn = (other.rotation * self.rotation.inv()).as_rotvec()
        return Pose(self.position + fraction * (other.position - self.position),
                    Rotation.from_rotvec(fraction * turn) * self.rotation)

    def limited(self, other, fraction=1.):
        # Jump limits are checked in desk coordinates before the page divides by scale.
        move = other.position - self.position
        turn = (other.rotation * self.rotation.inv()).as_rotvec()
        distance, angle = fraction * MAX_MM, fraction * MAX_RAD
        move *= distance / max(distance, np.linalg.norm(move))
        turn *= angle / max(angle, np.linalg.norm(turn))
        return Pose(self.position + move, Rotation.from_rotvec(turn) * self.rotation)

    def fields(self):
        return {"position": self.position.tolist(), "quaternion": self.rotation.as_quat().tolist()}


@dataclass
class Hand:
    seq: int = 0
    pen: str | None = None
    measured: Pose | None = None
    acquired: float = 0
    processed: float = 0
    sent: Pose | None = None
    sent_at: float = 0
    next_at: float = 0
    press_at: float | None = None
    powered: bool = False
    action: tuple[float, str] | None = None
    missing: bool = False
    pinch: Pinch = field(default_factory=Pinch)
    jaw: list[tuple[float, float]] = field(default_factory=list)


class Adapter:
    """Only an accepted neutral take enables samples on that hand."""
    def __init__(self, send: Callable[[str, dict], str], scale=3, steering_revision=1):
        self.send = send
        self.scale = scale
        self.steering = steering_revision_for_take(steering_revision)
        self.clutched = True
        self.hands = {slot: Hand() for slot in SLOTS}
        self.jaws = dict.fromkeys(SLOTS)

    def _emit(self, slot, kind, epoch_ms, **extra):
        h = self.hands[slot]
        h.seq += 1
        row = dict(v=2, kind=kind, seq=h.seq, epochMs=epoch_ms, **extra)
        return self.send(slot, row)

    def _end(self, slot, now):
        h = self.hands[slot]
        if h.sent is not None:
            h.sent_at = max(now, h.sent_at)
            self._emit(slot, "end", h.sent_at)
        self.hands[slot] = Hand(seq=h.seq, sent_at=max(now, h.sent_at))

    def stop(self, now):
        for slot in SLOTS:
            self._end(slot, now)

    def clutch(self, enabled, now):
        if enabled:
            self.stop(now)
        self.clutched = enabled

    def set_scale(self, scale, now):
        if not 1 <= scale <= 5:
            raise ValueError("Scale must be between 1 and 5")
        if self.scale != scale:
            self.stop(now)
            self.scale = scale

    def set_jaw(self, slot, maximum, now):
        if self.jaws[slot] == maximum:
            return
        self.jaws[slot] = maximum
        h = self.hands[slot]
        h.pinch.reset()
        h.jaw.clear()
        if h.pen == "pinch" and maximum is None:
            self._end(slot, now)

    def apply(self, slot, enabled, now):
        h = self.hands[slot]
        if h.sent is None or h.missing or h.pen == "pinch":
            return
        if enabled:
            if h.press_at is None and h.action is None:
                h.press_at = now
                h.pinch.reset()
                h.jaw.clear()
        else:
            h.press_at = None
            if h.powered:
                # A key release must not wait for another camera frame.
                self._sample(slot, max(now, h.sent_at), h.sent)

    def action(self, slot, action, now):
        h = self.hands[slot]
        if action == "release" and h.sent is not None:
            # A release is a control at the last transmitted pose. It never
            # requires another inference or an additional motion sample.
            h.press_at = None
            h.action = (now, action)
            h.pinch.reset()
            h.jaw.clear()
            self._sample(slot, max(now, h.sent_at), h.sent)
            return
        if h.sent is not None and not h.missing and h.press_at is None and h.action is None:
            h.action = (now, action)
            h.pinch.reset()
            h.jaw.clear()

    def expire(self, now):
        for slot, h in self.hands.items():
            if h.sent is not None and now - h.acquired > LOSS_MS:
                self._end(slot, now)

    def can_continue(self, at, pens, now):
        """A cached wrist may move only a live, neutral, single pen stream."""
        if self.clutched or len(pens) != 1 or not 0 <= now-at <= LOSS_MS:
            return False
        slot, tip = next(iter(pens.items()))
        h = self.hands[slot]
        return (h.sent is not None and h.pen == tip["pen"] and not h.missing and
                0 < at-h.acquired <= LOSS_MS and 0 <= now-h.processed <= LOSS_MS and
                h.press_at is None and not h.powered and h.action is None and
                all(v is None for v in self.jaws.values()) and
                all(side == slot or other.sent is None for side, other in self.hands.items()))

    def _take(self, slot, pen, pose, at):
        h = self.hands[slot]
        marker = {"pen": pen} if pen in ("A", "B") else {}
        status = self._emit(slot, "take", at, **pose.fields(), frame="desk",
                            scale=self.scale, **marker, **self.steering, active=False, jawOpeningMm=None)
        if status == "anchored":
            h.pen = pen
            h.measured = h.sent = pose
            h.acquired = h.sent_at = at
            h.next_at = at + PERIOD_MS

    def _sample(self, slot, at, pose):
        h = self.hands[slot]
        active = h.press_at is not None and at >= h.press_at
        extra = {}
        if h.action and at >= h.action[0]:
            extra["action"] = h.action[1]
            h.action = None
        jaw = None
        # Each direct sample grants at most one native aperture increment.
        # Retain the newest target already observed at this grid time.
        while len(h.jaw) > 1 and at >= h.jaw[1][0]:
            h.jaw.pop(0)
        if h.jaw and at >= h.jaw[0][0] and not active and not extra:
            jaw = h.jaw[0][1]
        status = self._emit(slot, "sample", at, **pose.fields(), active=active,
                            jawOpeningMm=jaw, **extra)
        if status in ("steered", "unchanged", "stroke-pending", "control", "ineligible"):
            h.sent, h.sent_at, h.powered = pose, at, active
        else:
            self._end(slot, at)

    def _missing(self, slot, at, now):
        h = self.hands[slot]
        if h.sent is None:
            return
        if now - h.acquired > LOSS_MS:
            self._end(slot, max(at, now))
        elif not h.missing:
            # One inactive sample at the last sent pose cancels both
            # movement and power, including before hand inference returns.
            h.missing = True
            h.action = h.press_at = None
            h.pinch.reset()
            h.jaw.clear()
            self._sample(slot, max(at, h.sent_at), h.sent)

    def markers_resolved(self, at, tips, now, center):
        if self.clutched:
            return
        for slot, h in self.hands.items():
            if h.sent is None or h.pen not in ("A", "B"):
                continue
            if h.pen not in tips:
                self._missing(slot, at, now)
            elif resting_pen(tips[h.pen], center):
                self._end(slot, at)

    def frame(self, epoch_ms, pens, now, *, hands=(), center=None):
        """Use only bracketed poses or the fresh measured endpoint, never extrapolation."""
        if self.clutched or not 0 <= now - epoch_ms <= LOSS_MS:
            self.expire(now)
            return
        left = next((hand["landmarks"] for hand in hands
                     if hand["slot"] == "left" and hand["confidence"] >= .5), None)
        jaw_slot = None
        if left is not None and "left" not in pens:
            jaw_slot = "left" if self.jaws["left"] is not None else "right"
        pending = []
        for slot, h in self.hands.items():
            pen = pens.get(slot)
            if pen and resting_pen(pen, center):
                self._end(slot, epoch_ms)
                continue
            if slot == "left" and jaw_slot == "left":
                # A bare hand supplies no tool orientation or translation. The
                # wrist locates the neutral origin once, then the pose is fixed.
                pen = dict(pen="pinch", position=left[0], quaternion=[0, 0, 0, 1])
            if slot != jaw_slot or self.jaws[slot] is None:
                h.pinch.reset()
                h.jaw.clear()
            if not pen:
                self._missing(slot, epoch_ms, now)
                continue
            if epoch_ms < h.sent_at:
                continue
            pose = Pose.measured(pen)
            # Compare captures to captures and completions to completions.
            # At 85 ms latency even a continuous 30 Hz stream would expire
            # on every frame if we compared now to the previous capture.
            if h.sent is not None and (h.missing or h.pen != pen["pen"] or
                                       epoch_ms - h.acquired > LOSS_MS or now - h.processed > LOSS_MS):
                self._end(slot, epoch_ms)
                h = self.hands[slot]
            if h.sent is None:
                self._take(slot, pen["pen"], pose, epoch_ms)
            if h.sent is None:
                continue
            h.processed = now
            if h.pen == "pinch":
                pose = h.sent
            if slot == jaw_slot and self.jaws[slot] is not None and h.press_at is None and h.action is None:
                opening = h.pinch.observe(epoch_ms, left, self.scale, self.jaws[slot])
                if h.pinch.opening is None:
                    h.jaw.clear()
                if opening is not None:
                    h.jaw.append((epoch_ms, opening))
            if epoch_ms <= h.acquired:
                continue
            if self.steering.get("steeringRevision") == 2 and h.pen in ("A", "B"):
                # A synchronous receipt for each older grid point can use up
                # the lifetime of the endpoint. Send the actual acquisition
                # once. A short interval earns only its share of the step.
                if epoch_ms > h.sent_at:
                    fraction = step_fraction(epoch_ms - h.sent_at)
                    pending.append((epoch_ms, slot, pose, fraction))
                h.acquired, h.measured = epoch_ms, pose
                continue
            # Leave at least one grid period for delivery when possible.
            # If interpolation would spend that time on older points, use
            # this capture directly and resume the grid from there.
            if epoch_ms - h.sent_at >= PERIOD_MS and now - h.next_at > LOSS_MS - PERIOD_MS:
                pending.append((epoch_ms, slot, pose, 1.))
                h.next_at = epoch_ms + PERIOD_MS
            while h.next_at <= epoch_ms:
                if h.next_at > h.sent_at:
                    fraction = (h.next_at - h.acquired) / (epoch_ms - h.acquired)
                    pending.append((h.next_at, slot, h.measured.interpolate(pose, fraction), 1.))
                h.next_at += PERIOD_MS
            h.acquired, h.measured = epoch_ms, pose
        for at, slot, pose, allowance in sorted(pending):
            h = self.hands[slot]
            if h.sent is not None:
                self._sample(slot, at, h.sent.limited(pose, allowance))
