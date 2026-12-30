"""Two independent, acquisition-clocked streams of desk poses."""
from dataclasses import dataclass
from math import radians
from typing import Callable

import numpy as np
from scipy.spatial.transform import Rotation

SLOTS = ("left", "right")
PERIOD_MS = 20
LOSS_MS = 100
MAX_MM = 3
MAX_RAD = radians(15)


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

    def limited(self, other):
        # Jump limits are checked in desk coordinates before the page divides by scale.
        move = other.position - self.position
        turn = (other.rotation * self.rotation.inv()).as_rotvec()
        move *= MAX_MM / max(MAX_MM, np.linalg.norm(move))
        turn *= MAX_RAD / max(MAX_RAD, np.linalg.norm(turn))
        return Pose(self.position + move, Rotation.from_rotvec(turn) * self.rotation)

    def fields(self):
        return {"position": self.position.tolist(), "quaternion": self.rotation.as_quat().tolist()}


@dataclass
class Hand:
    seq: int = 0
    pen: str | None = None
    measured: Pose | None = None
    acquired: float = 0
    sent: Pose | None = None
    sent_at: float = 0
    next_at: float = 0
    press_at: float | None = None
    powered: bool = False
    action: tuple[float, str] | None = None
    missing: bool = False


class Adapter:
    """Only an accepted neutral take enables samples on that hand."""
    def __init__(self, send: Callable[[str, dict], str], scale=3):
        self.send = send
        self.scale = scale
        self.clutched = True
        self.hands = {slot: Hand() for slot in SLOTS}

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

    def apply(self, slot, enabled, now):
        h = self.hands[slot]
        if h.sent is None or h.missing:
            return
        if enabled:
            if h.press_at is None and h.action is None:
                h.press_at = now
        else:
            h.press_at = None
            if h.powered:
                # A key release must not wait for another camera frame.
                self._sample(slot, max(now, h.sent_at), h.sent)

    def action(self, slot, action, now):
        h = self.hands[slot]
        if h.sent is not None and not h.missing and h.press_at is None and h.action is None:
            h.action = (now, action)

    def expire(self, now):
        for slot, h in self.hands.items():
            if h.sent is not None and now - h.acquired > LOSS_MS:
                self._end(slot, now)

    def _take(self, slot, pen, pose, at):
        h = self.hands[slot]
        status = self._emit(slot, "take", at, **pose.fields(), frame="desk",
                            scale=self.scale, speedMmPerSecond=15, active=False, jawOpeningMm=None)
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
        status = self._emit(slot, "sample", at, **pose.fields(), active=active,
                            jawOpeningMm=None, **extra)
        if status in ("steered", "unchanged", "stroke-pending", "control", "ineligible"):
            h.sent, h.sent_at, h.powered = pose, at, active
        else:
            self._end(slot, at)

    def frame(self, epoch_ms, pens, now):
        """Emit only grid times bracketed by measured poses, with a fresh take after loss."""
        self.expire(now)
        if self.clutched or not 0 <= now - epoch_ms <= LOSS_MS:
            return
        pending = []
        for slot, h in self.hands.items():
            pen = pens.get(slot)
            if not pen:
                if h.sent is not None:
                    h.missing = True
                    h.action = h.press_at = None
                    if h.powered:
                        self._sample(slot, max(now, h.sent_at), h.sent)
                continue
            if epoch_ms < h.sent_at:
                continue
            pose = Pose.measured(pen)
            if h.sent is not None and (h.missing or h.pen != pen["pen"] or epoch_ms - h.acquired > LOSS_MS):
                self._end(slot, epoch_ms)
                h = self.hands[slot]
            if h.sent is None:
                self._take(slot, pen["pen"], pose, epoch_ms)
                continue
            if epoch_ms <= h.acquired:
                continue
            while h.next_at <= epoch_ms:
                if h.next_at > h.sent_at:
                    fraction = (h.next_at - h.acquired) / (epoch_ms - h.acquired)
                    pending.append((h.next_at, slot, h.measured.interpolate(pose, fraction)))
                h.next_at += PERIOD_MS
            h.acquired, h.measured = epoch_ms, pose
        for at, slot, pose in sorted(pending):
            h = self.hands[slot]
            if h.sent is not None:
                self._sample(slot, at, h.sent.limited(pose))
