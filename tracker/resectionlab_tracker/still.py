"""Measure filtered static-hold jitter in a declared stationary recording window."""
import argparse
import json
from pathlib import Path

import numpy as np

from .replay import read_rows


def static_hold(rows, slot="right", seconds=5):
    """The owner holds still from the first take. Never search for a quieter interval."""
    if not np.isfinite(seconds) or seconds <= 0:
        raise ValueError("Choose a positive hold duration")
    out = dict(slot=slot, seconds=seconds, rmsMm=None, withinOneMm=None)
    origin = None
    positions = []
    for row in rows:
        if row["slot"] != slot:
            continue
        if origin is None:
            if row["kind"] != "take":
                break
            origin = row["epochMs"]
            scale = row["scale"]
            out.update(scale=scale, startEpochMs=origin)
        elif (row["kind"] != "sample" or row["epochMs"] - last > 40.001 or
              row["active"] or row["jawOpeningMm"] is not None or "action" in row):
            break
        last = row["epochMs"]
        positions.append(row["position"])
        if last - origin >= seconds * 1000:
            points = np.asarray(positions, dtype=float) / scale
            rms = float(np.sqrt(np.mean(np.sum((points - points.mean(axis=0)) ** 2, axis=1))))
            return dict(out, samples=len(points), rmsMm=rms, withinOneMm=rms <= 1)
    return dict(out, samples=len(positions), reason="No uninterrupted inactive hold at the first take")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--slot", choices=("left", "right"), default="right")
    parser.add_argument("--seconds", type=float, default=5)
    args = parser.parse_args()
    print(json.dumps(static_hold(read_rows(args.file), args.slot, args.seconds), allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
