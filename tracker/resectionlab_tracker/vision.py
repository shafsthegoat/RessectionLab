"""External tracker facade. No video devices are opened by this module."""

from concurrent.futures import ThreadPoolExecutor

import cv2 as cv

from .calibrate import Calibration
from .hands import Hands, PenTie, held_pens
from .pens import PEN_IDS, Pens
from .stereo import PairedFrames, StereoFrames, alignment, fuse_hands, fuse_pens, interpolate
from .stereo_calibrate import StereoCalibration


class Vision:
    journal = None      # a recording of this session, or the one being decided again

    def __init__(self, directory, camera, model, backend="mediapipe", hands=None):
        self.setup = Calibration(directory, camera.serial, camera.size)
        self.pens = Pens()
        self.hands = hands or Hands(model, backend)
        self.tie = PenTie()
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vision")

    @property
    def calibration(self):
        return self.setup.status

    def calibrate(self, step):
        self.setup.start(step)
        self.pens = Pens()

    def process_live(self, epoch_ms, bgr, offer):
        """Send a continuing pen from the socket thread as soon as markers resolve.

        Acquisition, bare-hand gestures, competing wrists and arbitration use
        the complete observation. At most one wrist solve can be outstanding.
        """
        setup = self.setup
        if not setup.passed:
            self.tie.clear()
            return self.process(epoch_ms, bgr)
        if bgr.shape[:2] != setup.size[::-1]:
            raise ValueError("Frame dimensions changed. Reselect the camera and calibrate.")
        pending = self.worker.submit(self.hands.process, epoch_ms, bgr, setup)
        try:
            gray = cv.cvtColor(bgr, cv.COLOR_BGR2GRAY)
            poses = self.pens.detect(epoch_ms, gray, setup.k, setup.distortion, setup.to_desk)
            tips = self.pens.tips(epoch_ms, poses, setup.offsets)
            raw = {p: (poses[p].apply(setup.offsets[p]), poses[p].rotation) for p in tips}
            center = setup.status.get("center")
            early = self.tie.continuation(epoch_ms, tips, raw, center, self.pens.ambiguous)
            waiting = not pending.done()
            if self.journal:
                waiting = self.journal.early(waiting)
            if waiting:
                offer(early, tips)
        finally:
            hands = pending.result()
        pens = self.tie.resolve(epoch_ms, hands, tips, raw, center, self.pens.ambiguous,
                                getattr(self.hands, "uncertain", False))
        return {"hands": hands, "pens": pens, "retainedPen": bool(pens and not hands),
                "calibration": setup.status, "handInferenceMs": {"primary": getattr(self.hands, "inference_ms", None)}}

    def process(self, epoch_ms, bgr):
        setup = self.setup
        if bgr.shape[:2] != setup.size[::-1]:
            raise ValueError("Frame dimensions changed. Reselect the camera and calibrate.")
        hands, pens, costs = [], {}, {}
        if setup.state == "busy" or setup.passed:
            gray = cv.cvtColor(bgr, cv.COLOR_BGR2GRAY)
            if setup.passed:
                # Keep the video model on the calling thread. Join this
                # frame's independent marker solve before associating wrists.
                detection = self.worker.submit(self.pens.detect, epoch_ms, gray,
                                                      setup.k, setup.distortion, setup.to_desk)
                hands = self.hands.process(epoch_ms, bgr, setup)
                poses = detection.result()
                costs["primary"] = getattr(self.hands, "inference_ms", None)
                pens = held_pens(hands, self.pens.tips(epoch_ms, poses, setup.offsets), setup.status.get("center"))
            else:
                try:
                    if setup.step in ("intrinsics", "desk"):
                        setup.observe_board(epoch_ms, gray)
                    else:
                        poses = self.pens.detect(epoch_ms, gray, setup.k, setup.distortion, setup.to_desk)
                        pen = setup.touch.pen
                        base = PEN_IDS[pen]
                        count = sum(base <= i < base+5 for i in self.pens.detections)
                        setup.observe_pens(epoch_ms, poses, pen in self.pens.ambiguous, count)
                except (ValueError, cv.error) as exc:
                    setup.finish("Geometry solve failed. Check target visibility and retry."
                                 if isinstance(exc, cv.error) else str(exc), failed=True)
        return {"hands": hands, "pens": pens, "calibration": setup.status, "handInferenceMs": costs}

    def close(self):
        self.worker.shutdown()
        self.hands.close()


class StereoVision(Vision):
    """Fuse measurements before filtering, always at the primary capture time."""

    def __init__(self, directory, primary, secondary, model, backend="mediapipe"):
        self.setup = StereoCalibration(directory, primary, secondary)
        self.frames = StereoFrames(primary, secondary)
        self.pens = Pens()
        self.cache = {}
        self.hands = Hands(model, backend)
        try:
            # Each video model maintains its own track history and timestamps.
            self.other_hands = Hands(model, backend)
        except BaseException:
            self.hands.close()
            raise

    def latest(self):
        return self.frames.latest()

    def calibrate(self, step):
        super().calibrate(step)
        self.cache.clear()

    def observations(self, epoch_ms, bgr, backend):
        markers = self.pens.markers(cv.cvtColor(bgr, cv.COLOR_BGR2GRAY))
        hands = backend.image_points(epoch_ms, bgr) if self.setup.passed else {}
        return markers, hands

    def process(self, epoch_ms, pair: PairedFrames):
        setup = self.setup
        first, (t0, before), (t1, after) = pair
        if any(image.shape[:2] != setup.size[::-1] for image in (first, before, after)):
            raise ValueError("Frame dimensions changed. Reselect both cameras and calibrate.")
        alpha, skew = alignment(epoch_ms, t0, t1)
        info = dict(skewMs=skew, triangulated=[], pairedHands=[])
        hands, tips, costs = [], {}, {}
        if setup.state == "busy" or setup.passed:
            try:
                if setup.step in ("intrinsics", "desk"):
                    a = cv.cvtColor(before, cv.COLOR_BGR2GRAY)
                    b = a if t0 == t1 else cv.cvtColor(after, cv.COLOR_BGR2GRAY)
                    setup.observe_pair(epoch_ms, cv.cvtColor(first, cv.COLOR_BGR2GRAY), a, b, alpha)
                else:
                    markers, left = self.observations(epoch_ms, first, self.hands)
                    if setup.passed:
                        costs["primary"] = getattr(self.hands, "inference_ms", None)
                    # Most frames reuse the preceding secondary endpoint. Never
                    # feed that image to a video landmarker a second time.
                    self.cache = {ts: item for ts, item in self.cache.items() if ts in (t0, t1)}
                    for ts, bgr in (pair.before, pair.after):
                        if ts not in self.cache:
                            self.cache[ts] = self.observations(ts, bgr, self.other_hands)
                            if setup.passed:
                                # A dropped bracket may require two new detections in this turn.
                                ms = getattr(self.other_hands, "inference_ms", None)
                                if ms is not None:
                                    costs["secondary"] = max(ms, costs.get("secondary", 0))
                    (a, right0), (b, right1) = self.cache[t0], self.cache[t1]
                    poses, info["triangulated"] = fuse_pens(
                        self.pens, epoch_ms, setup, markers, interpolate(a, b, alpha))
                    if setup.passed:
                        fused = fuse_hands(setup, left, right0, right1, alpha)
                        hands = self.hands.filtered(epoch_ms, fused)
                        info["pairedHands"] = list(fused)
                        tips = self.pens.tips(epoch_ms, poses, setup.offsets)
                    else:
                        self.pens.detections = markers
                        setup.observe_pens(epoch_ms, poses)
                        if setup.passed:
                            self.cache.clear()
            except (ValueError, cv.error) as exc:
                if setup.passed:
                    raise
                setup.finish("Stereo solve failed. Check both cameras and retry."
                             if isinstance(exc, cv.error) else str(exc), failed=True)
        return {"hands": hands, "pens": held_pens(hands, tips, setup.status.get("center")), "calibration": setup.status,
                "stereo": info, "tips": tips, "handInferenceMs": costs}

    def close(self):
        try:
            self.other_hands.close()
        finally:
            self.hands.close()
