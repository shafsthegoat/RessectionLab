"""Produce synthetic single-pen status frames for the hidden desktop verifier."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from test_calibrate import (CHECK, POINTS, SIZE, Calibration, ProjectedBoard,
                            calibrated_desk, pivot, pose_at, touch)


def saved_pen_frames(directory):
    """A projected camera and a known tip, then reopen and touch one ring."""
    first = calibrated_desk(directory)
    first.start("tips")
    pivot(first, POINTS[0])
    touch(first, CHECK)
    assert first.passed and set(first.offsets) == {"A"}
    c = Calibration(directory, "abc", SIZE)
    assert c.step == "intrinsics"
    frames = [c.status]
    c.detector = ProjectedBoard()
    c.start("desk")
    c.observe_board(0, None)
    frames.append(c.status)
    c.start("tips")
    assert c.touch.cached and c.touch.pen == "A"
    frames.append(c.status)
    for i in range(1, 15):
        c.observe_pens(i * 50, {"A": pose_at("A", CHECK)})
        frames.append(c.status)
        if c.passed:
            break
    assert c.passed and set(c.offsets) == {"A"}
    return frames


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(saved_pen_frames(Path(tmp)), allow_nan=False, indent=2))
