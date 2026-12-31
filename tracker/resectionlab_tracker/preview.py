"""Ephemeral, annotated primary camera frames for local calibration only."""

from base64 import b64encode
from contextlib import suppress
import json
import socket

import cv2 as cv
import numpy as np

from . import targets
from .pen_calibration import POINTS
from .pens import PEN_IDS

MINT = (194, 230, 81)
CYAN = (251, 201, 72)
SHADOW = (15, 20, 22)


def draw_target(view, center, start_mark=None):
    if start_mark is not None:
        # Follow the projected edge of the middle square even when the board
        # is rotated. Keep both crossings and the progress arc clear.
        edge = center - start_mark
        length = np.linalg.norm(edge)
        if length >= 40:
            direction = edge / length
            start = tuple(np.int32(np.rint(start_mark + 10 * direction)))
            end = tuple(np.int32(np.rint(center - 18 * direction)))
            for color, width in ((SHADOW, 2), (MINT, 1)):
                cv.arrowedLine(view, start, end, color, width, cv.LINE_AA,
                               tipLength=8 / (length - 28))

    cv.circle(view, tuple(center), 13, SHADOW, 1, cv.LINE_AA)
    cv.circle(view, tuple(center), 12, MINT, 1, cv.LINE_AA)
    # Four short ticks point to the crossing without covering the pen tip.
    for axis in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        direction = np.array(axis)
        cv.line(view, tuple(center + 8 * direction), tuple(center + 11 * direction),
                MINT, 1, cv.LINE_AA)


def draw_preview(image, setup, detections, ambiguous):
    """Draw only registered marks and detected faces on a reduced copy."""
    h, w = image.shape[:2]
    scale = min(768 / w, 576 / h, 1.)
    # Integer area downsampling first avoids an expensive fractional area
    # filter across every input pixel at high camera rates.
    reduced = cv.resize(image, (w//2,h//2), interpolation=cv.INTER_AREA) if scale <= .5 else image
    view = cv.resize(reduced, (round(w*scale),round(h*scale)), interpolation=cv.INTER_LINEAR)
    data = {}
    if setup.to_desk is None:
        for pixel in getattr(setup, "board_pixels", ()):
            cv.circle(view, tuple(np.int32(pixel * scale)), 2, MINT, 1, cv.LINE_AA)
        return view, data

    camera = setup.to_desk.inverse()
    if getattr(setup, "rig", None):
        k, distortion = setup.rig.first.matrix, setup.rig.first.distortion
    else:
        k, distortion = setup.k, setup.distortion

    def project(points):
        xyz = camera.apply(np.asarray(points, float).reshape(-1, 3))
        if np.min(xyz[:, 2]) <= 0:
            return None
        px = cv.projectPoints(xyz, np.zeros(3), np.zeros(3), k, distortion)[0].reshape(-1, 2)
        if not np.isfinite(px).all() or np.max(np.abs(px)) > 1e5:
            return None
        return np.int32(np.rint(px * scale))

    outline = project(targets.CORNERS)
    if outline is not None:
        cv.polylines(view, [outline], True, MINT, 1, cv.LINE_AA)
    touch = setup.touch
    if touch is None:
        return view, data
    data.update(pen=touch.pen, index=touch.index, ambiguous=bool(ambiguous), faces=0)
    base = PEN_IDS[touch.pen]
    for key, points in detections.items():
        if base <= key < base + 5:
            data["faces"] += 1
            cv.polylines(view, [np.int32(points.reshape(4, 2) * scale)], True, CYAN, 1, cv.LINE_AA)

    if touch.phase == "retry" and touch.difference is not None and not ambiguous:
        data["delta"] = touch.difference.round(2).tolist()

    marks = project(POINTS)
    if marks is not None:
        start_mark = None
        if touch.index == 1 and touch.phase == "place" and not touch.cached:
            start_mark = marks[0]
        elif touch.phase == "retry" and touch.overshot:
            # Point back from the next printed crossing. Do not project an
            # unverified tip, or keep pointing right after a failed hold.
            beyond = project(2*POINTS[1] - POINTS[0])
            if beyond is not None:
                start_mark = beyond[0]
        draw_target(view, marks[touch.index], start_mark)
        if touch.progress > 0:
            cv.ellipse(view, tuple(marks[touch.index]), (16,16), -90, 0, 360*touch.progress,
                       (255,255,255), 1, cv.LINE_AA)
    # Crop once from the fixed desk geometry. Never follow a moving cube.
    if outline is not None and marks is not None:
        height, width = view.shape[:2]
        span = np.ptp(outline, axis=0)
        # Leave space for the raised cube beyond either edge of the paper.
        ratio = max(.65, 1.65*span[0]/width, 1.45*span[1]/height)
        if ratio < .97:
            extent = np.rint(np.array([width, height])*ratio).astype(int)
            x,y = np.clip(np.rint(outline.mean(axis=0)-extent/2).astype(int), 0,
                          [width,height]-extent)
            view = view[y:y+extent[1], x:x+extent[0]]
    return view, data


class Preview:
    """Latest calibration view at up to 60 Hz. No image data on status or tool sockets."""
    def __init__(self, directory):
        self.path = str(directory / "view.sock")
        self.peer = None
        self.pending = b""
        self.next_at = 0

    def close(self):
        if self.peer:
            self.peer.close()
        self.peer = None
        self.pending = b""
        self.next_at = 0

    def flush(self):
        try:
            self.pending = self.pending[self.peer.send(self.pending):]
        except BlockingIOError:
            pass

    def update(self, at, image, vision):
        setup = getattr(vision, "setup", None)
        if setup is None or setup.passed:
            self.close()
            return
        try:
            if self.pending:
                self.flush()
                if self.pending:
                    return
            if at < self.next_at:
                return
            self.next_at = at + 15
            if self.peer is None:
                self.peer = socket.socket(socket.AF_UNIX)
                # macOS defaults to 8 KiB, which can otherwise spread a
                # single JPEG over many capture ticks. Still allow partial I/O.
                with suppress(OSError):
                    self.peer.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 192 * 1024)
                self.peer.setblocking(False)
                self.peer.connect(self.path)
            view, data = draw_preview(image, setup, vision.pens.detections,
                                      setup.touch and setup.touch.pen in vision.pens.ambiguous)
            ok, jpg = cv.imencode(".jpg", view, [cv.IMWRITE_JPEG_QUALITY, 76])
            if ok and len(jpg) <= 128 * 1024:
                self.pending = (json.dumps(dict(epochMs=at, step=setup.step, **data,
                                                jpeg=b64encode(jpg).decode("ascii")), allow_nan=False)
                                + "\n").encode()
                self.flush()
        except (OSError, cv.error, ValueError):
            # An unavailable or slow display can never disconnect tracking.
            self.close()
            self.next_at = at + 1000
