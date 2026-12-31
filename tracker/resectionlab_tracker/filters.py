"""One Euro smoothing of desk positions and unit xyzw quaternions."""

import numpy as np


# Position: minimum cutoff (Hz), speed gain, full-gain speed (desk mm/s).
# Orientation: minimum cutoff and gain on unit-quaternion speed.
PEN_POSITION = (.5, .2, 10.)
PEN_ORIENTATION = (2.5, 10.)


class OneEuro:
    def __init__(self, min_cutoff=1.0, beta=0.03, full_gain_speed=0., *, quaternion=False):
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.full_gain_speed = full_gain_speed
        self.quaternion = quaternion
        self.at = None

    def __call__(self, epoch_ms, value):
        raw = np.asarray(value, dtype=float)
        if self.quaternion:
            raw = raw / np.linalg.norm(raw)
        if self.at is None or epoch_ms - self.at > 100 or epoch_ms <= self.at:
            self.filtered = raw.copy()
            self.rate = np.zeros_like(raw)
        else:
            dt = (epoch_ms - self.at) / 1000

            def alpha(hz):
                return 1 / (1 + 1 / (2 * np.pi * dt * hz))

            if self.quaternion and np.dot(raw, self.previous) < 0:
                raw = -raw
            self.rate += alpha(1.0) * ((raw - self.previous) / dt - self.rate)
            # One cutoff per point. A tensor of 21 landmarks filters independently.
            speed = np.linalg.norm(self.rate, axis=-1, keepdims=True)
            if self.full_gain_speed:
                # Attenuate noise in the speed estimate near rest. Keep
                # the positive minimum cutoff even at zero velocity.
                speed *= np.minimum(1., speed/self.full_gain_speed)**2
            self.filtered += alpha(self.min_cutoff + self.beta * speed) * (raw - self.filtered)
            if self.quaternion:
                self.filtered /= np.linalg.norm(self.filtered)
        self.previous = raw.copy()
        self.at = epoch_ms
        return self.filtered.copy()
