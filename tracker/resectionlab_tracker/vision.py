"""External tracker facade. No video devices are opened by this module."""

import cv2 as cv

from .calibrate import Calibration
from .hands import Hands, held_pens
from .pens import Pens


class Vision:
    def __init__(self, directory, camera, model, backend="mediapipe"):
        self.setup = Calibration(directory, camera.serial, camera.size)
        self.pens = Pens()
        self.hands = Hands(model, backend)

    @property
    def calibration(self):
        return self.setup.status

    def calibrate(self, step):
        self.setup.start(step)
        self.pens = Pens()

    def process(self, epoch_ms, bgr):
        setup = self.setup
        if bgr.shape[:2] != setup.size[::-1]:
            raise ValueError("Frame dimensions changed. Reselect the camera and calibrate.")
        hands, pens = [], {}
        if setup.state == "busy" or setup.passed:
            gray = cv.cvtColor(bgr, cv.COLOR_BGR2GRAY)
            if setup.passed:
                poses = self.pens.detect(epoch_ms, gray, setup.k, setup.distortion, setup.to_desk)
                hands = self.hands.process(epoch_ms, bgr, setup)
                pens = held_pens(hands, self.pens.tips(epoch_ms, poses, setup.offsets))
            else:
                try:
                    if setup.step in ("intrinsics", "desk"):
                        setup.observe_board(epoch_ms, gray)
                    else:
                        poses = self.pens.detect(epoch_ms, gray, setup.k, setup.distortion, setup.to_desk)
                        setup.observe_pens(epoch_ms, poses)
                except (ValueError, cv.error) as exc:
                    setup.finish("Geometry solve failed. Check target visibility and retry."
                                 if isinstance(exc, cv.error) else str(exc), failed=True)
        return {"hands": hands, "pens": pens, "calibration": setup.status}

    def close(self):
        self.hands.close()
