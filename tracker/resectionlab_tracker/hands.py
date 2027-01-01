"""Estimated hand landmarks and wrist association for measured pen poses."""

import json
from pathlib import Path
import select
import subprocess
import tempfile
import time

import cv2 as cv
import numpy as np

from .calibrate import on_tray
from .filters import OneEuro


class MediaPipeHands:
    def __init__(self, model):
        if model is None or not Path(model).is_file():
            raise ValueError("Supply a local Hand Landmarker .task file with --model.")
        import mediapipe as mp
        self.mp = mp
        self.last_ms = -1
        options = mp.tasks.vision.HandLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(model),
                                              delegate=mp.tasks.BaseOptions.Delegate.CPU),
            running_mode=mp.tasks.vision.RunningMode.VIDEO, num_hands=2)
        self.detector = mp.tasks.vision.HandLandmarker.create_from_options(options)

    def detect(self, epoch_ms, bgr):
        image = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=cv.cvtColor(bgr, cv.COLOR_BGR2RGB))
        self.last_ms = max(int(epoch_ms), self.last_ms + 1)
        result = self.detector.detect_for_video(image, self.last_ms)
        # Tasks 1.5.0 labels the subject's hands for an unmirrored image.
        # AVFoundation mirroring is disabled on the capture connection.
        return [dict(slot=cats[0].category_name.lower(), confidence=float(cats[0].score),
                     landmarks=[[p.x, p.y, p.z] for p in points])
                for cats, points in zip(result.handedness, result.hand_landmarks) if cats]

    def close(self):
        self.detector.close()


class VisionHands:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="rl-vision-")
        binary = Path(self.tmp.name) / "HandsVision"
        try:
            subprocess.run(["swiftc", str(Path(__file__).with_name("HandsVision.swift")), "-o", str(binary)],
                           check=True, timeout=60)
            self.worker = subprocess.Popen([str(binary)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            # Apple Vision can spend several seconds preparing its model on first use.
            self.timeout = 20
        except Exception:
            self.tmp.cleanup()
            raise

    def detect(self, epoch_ms, bgr):
        ok, jpeg = cv.imencode(".jpg", bgr)
        if not ok:
            raise ValueError("Could not encode frame for Apple Vision")
        self.worker.stdin.write(jpeg.size.to_bytes(4, "big"))
        self.worker.stdin.write(jpeg.tobytes())
        self.worker.stdin.flush()
        if not select.select([self.worker.stdout], [], [], self.timeout)[0]:
            raise TimeoutError("Apple Vision did not return a result")
        self.timeout = 5
        line = self.worker.stdout.readline()
        if not line:
            raise RuntimeError("Apple Vision worker stopped")
        return json.loads(line)

    def close(self):
        self.worker.terminate()
        try:
            self.worker.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.worker.kill()
            self.worker.wait()
        finally:
            self.worker.stdin.close()
            self.worker.stdout.close()
            self.tmp.cleanup()


def desk_landmarks(normalized, size, k, distortion, to_desk):
    """Intersect image rays with the desk, using wrist-relative model depth only for display."""
    points = np.asarray(normalized, float)
    if points.shape != (21, 3) or not np.isfinite(points).all():
        return None
    pixels = points[:, :2] * size
    rays = cv.undistortPoints(pixels.reshape(-1, 1, 2), k, distortion).reshape(-1, 2)
    rays = np.column_stack((rays, np.ones(21))) @ to_desk.rotation.T
    if np.any(rays[:, 2] >= -1e-5):
        return None
    # The hand model reports z in image-width units, negative toward the lens.
    wrist_distance = -to_desk.position[2] / rays[0, 2]
    depth = (points[:, 2] - points[0, 2]) * size[0] * wrist_distance / k[0, 0]
    result = to_desk.position + rays * (-to_desk.position[2] / rays[:, 2] + depth)[:, None]
    return result if np.isfinite(result).all() else None


class Hands:
    def __init__(self, model, backend):
        if backend == "mediapipe":
            self.backend = MediaPipeHands(model)
        elif backend == "vision":
            self.backend = VisionHands()
        else:
            raise ValueError("Choose mediapipe or vision")
        self.restart()

    def restart(self):
        self.filters = {side: OneEuro() for side in ("left", "right")}

    def _detect(self, epoch_ms, bgr):
        start = time.perf_counter()
        results = self.backend.detect(epoch_ms, bgr)
        self.inference_ms = (time.perf_counter() - start) * 1000
        return results

    def image_points(self, epoch_ms, bgr):
        """Unfiltered pixels for stereo. Do not match ambiguous handedness."""
        found, seen = {}, set()
        for hand in self._detect(epoch_ms, bgr):
            slot, confidence = hand["slot"], float(hand["confidence"])
            points = np.asarray(hand["landmarks"], float)
            if (slot not in self.filters or not 0 < confidence <= 1 or points.shape != (21, 3)
                    or not np.isfinite(points).all()):
                continue
            if slot in seen:
                found.pop(slot, None)
                continue
            seen.add(slot)
            found[slot] = confidence, points[:, :2] * bgr.shape[1::-1]
        return found

    def filtered(self, epoch_ms, found):
        return [dict(slot=slot, confidence=confidence, landmarks=self.filters[slot](epoch_ms, points).tolist())
                for slot, (confidence, points) in found.items()]

    def process(self, epoch_ms, bgr, calibration):
        found = {}
        observed = self._detect(epoch_ms, bgr)
        for hand in observed:
            slot, confidence = hand["slot"], hand["confidence"]
            if slot not in self.filters or not 0 < confidence <= 1:
                continue
            points = desk_landmarks(hand["landmarks"], calibration.size, calibration.k,
                                    calibration.distortion, calibration.to_desk)
            if points is not None and (slot not in found or confidence > found[slot][0]):
                found[slot] = confidence, points
        # A rejected observation or duplicate side is evidence of doubt.
        # It must never be interpreted as an empty detection.
        self.uncertain = len(observed) != len(found) or any(c < .5 for c, _ in found.values())
        return self.filtered(epoch_ms, found)

    def close(self):
        self.backend.close()


def resting_pen(pen, center):
    if center is None:
        return False
    if on_tray(pen["position"], center):
        return True
    # A flat pen can still be the closest marker to a wrist. Its local
    # tip axis is +Z. Use the same vertical component as hands-position.ts.
    x, y = pen["quaternion"][:2]
    return pen["position"][2] <= 10 and abs(1 - 2 * (x*x + y*y)) < .35


def held_pens(hands, pens, center=None):
    """Assign a visible pen only to its nearest observed wrist in the desk plane.

    Distorted relative depth from one camera is unsuitable for comparing
    distances to a physical pen. Suppress conflicts instead of swapping tools.
    """
    wrists = {h["slot"]: np.asarray(h["landmarks"][0][:2]) for h in hands if h["confidence"] >= .5}
    if not wrists:
        return {}
    by_hand, parked = {}, {}
    for pen in pens.values():
        tip = np.asarray(pen["position"][:2])
        distances = sorted((np.linalg.norm(wrist - tip), slot) for slot, wrist in wrists.items())
        distance, slot = distances[0]
        if distance > 200 or (len(distances) > 1 and distances[1][0] - distance < 10):
            continue
        group = parked if resting_pen(pen, center) else by_hand
        group.setdefault(slot, []).append(pen)
    # Report an otherwise idle wrist's resting pen so the adapter sends
    # END immediately. Never let a parked marker mask a lifted one.
    for slot, resting in parked.items():
        by_hand.setdefault(slot, resting)
    return {slot: candidates[0] for slot, candidates in by_hand.items() if len(candidates) == 1}


class PenTie:
    """A short lease on one wrist, never on the measured marker or hand landmarks."""
    slot = None

    def current(self, at):
        return self.slot is not None and 0 <= at - self.confirmed <= 250

    def clear(self):
        self.slot = None

    def _stable(self, at, position, rotation):
        dt = at - self.at
        # Check the raw marker solve. Smoothing and the output step clamp
        # must not hide a transfer. Bound both translation and rotation.
        return (0 < dt <= 100 and np.linalg.norm(position-self.position) <= min(10., 2.+.18*dt)
                and np.trace(rotation.T @ self.rotation) >= 1 + 2*np.cos(np.deg2rad(30.)))

    def continuation(self, at, tips, raw, center, ambiguous):
        if (not self.current(at) or len(tips) != 1 or self.pen not in tips
                or self.pen in ambiguous or resting_pen(tips[self.pen], center)):
            return {}
        if not self._stable(at, *raw[self.pen]):
            return {}
        return {self.slot: tips[self.pen]}

    def resolve(self, at, hands, tips, raw, center, ambiguous, uncertain=False):
        # Only a fresh, confident wrist resets the 250 ms clock. A marker
        # alone may advance the pose but can never acquire a different hand.
        if not hands and not uncertain:
            retained = self.continuation(at, tips, raw, center, ambiguous)
            if retained:
                self.at = at
                self.position, self.rotation = raw[self.pen]
                return retained
        matched = held_pens(hands, tips, center)
        old = self.slot
        self.clear()
        if uncertain:
            return {}
        if old and self.pen in tips:
            if (matched.get(old, {}).get('pen') != self.pen or
                    any(h["slot"] == old and h["confidence"] < .8 for h in hands) or
                    (at-self.at <= 100 and not self._stable(at, *raw[self.pen]))):
                return {}  # Break contact before a new wrist can acquire the marker.
        if len(hands) == len(tips) == len(matched) == 1 and hands[0]["confidence"] >= .8:
            slot, tip = next(iter(matched.items()))
            if tip["pen"] not in ambiguous and not resting_pen(tip, center):
                self.slot, self.pen = slot, tip["pen"]
                self.at = self.confirmed = at
                self.position, self.rotation = raw[self.pen]
        return matched
