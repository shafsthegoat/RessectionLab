"""An observed, deliberately sustained pinch is the only source of a jaw target."""
from dataclasses import dataclass
from math import dist, isfinite


@dataclass
class Pinch:
    engaged: bool = False
    since: float | None = None
    last: float | None = None
    opening: float | None = None

    def reset(self):
        self.engaged = False
        self.since = self.last = self.opening = None

    def observe(self, at, landmarks, scale, maximum):
        """Return a changed target. Retain it only while this gesture is observed."""
        if landmarks is None or len(landmarks) != 21:
            self.reset()
            return None
        palm = dist(landmarks[0], landmarks[9])
        gap = dist(landmarks[4], landmarks[8])
        if not isfinite(gap) or not isfinite(palm) or palm <= 0:
            self.reset()
            return None
        if self.last is not None and not 0 < at - self.last <= 100:
            self.reset()
        self.last = at
        ratio = gap / palm
        opening = min(maximum, gap / scale)
        if not self.engaged and ratio <= .40:
            self.opening = None
        if self.engaged and ratio < .25:
            self.since = None
            # Brief widening must not let go of a piece held between the jaws.
            if opening < self.opening:
                self.opening = opening
                return opening
            return None
        crossing = ratio > .40 if self.engaged else ratio < .25
        if not crossing:
            self.since = None
            return None
        if self.since is None:
            self.since = at
        if at - self.since < (150 if self.engaged else 80):
            return None
        self.engaged = not self.engaged
        self.since = None
        self.opening = opening
        return opening
