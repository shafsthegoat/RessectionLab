"""One Euro pen response on known paths and archived measurements. No camera or images."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from .filters import OneEuro, PEN_ORIENTATION, PEN_POSITION
from .replay import read_rows
from .still import static_hold

# Position is in desk mm, orientation uses xyzw. Keep the two speed gains separate.
TRIALS = {
    "review": (1.5, .03, 1.5, .03),
    "dec31": (1.5, .15, 1.5, 8.),
    "steady": (.9, .16, 2., 9.),
    "medium": (2., .18, 2.5, 10.),
    "fast": (3., .22, 3., 12.),
    "high": (5., .3, 5., 16.),
    "selected": (*PEN_POSITION, *PEN_ORIENTATION),
}
SCALE = 3.


def apply(times, values, settings, rotation=False):
    smooth = OneEuro(*settings, quaternion=rotation)
    return np.array([smooth(t, p) for t, p in zip(times, values, strict=True)])


def stationary(times, points):
    """Apply the existing first-take contract to a declared interval without searching it."""
    rows = [dict(kind="take" if i == 0 else "sample", slot="right", epochMs=float(t),
                 position=p.tolist(), scale=SCALE, active=False, jawOpeningMm=None)
            for i, (t, p) in enumerate(zip(times, points, strict=True))]
    return static_hold(rows)


def capture(file):
    """Keep each actual acquisition and its timestamp. No ground truth between frames."""
    pens = {}
    with file.open() as stream:
        for line in stream:
            row = json.loads(line)
            for key, p in row["positions"].items():
                pens.setdefault(key, []).append([row["epochMs"], *p])
    for key in sorted(pens):
        data = np.asarray(pens[key], dtype=float)
        if data.shape[1] != 4 or not np.isfinite(data).all() or np.any(np.diff(data[:, 0]) <= 0):
            raise ValueError(f"Invalid or unordered tip measurements in {file.name}")
        yield dict(session=file.parent.name, pen=key), data


def first_span(data):
    """The first sequential five seconds with no gap above 40 ms. No selection on jitter."""
    for run in np.split(data, np.where(np.diff(data[:, 0]) > 40.001)[0]+1):
        if run[-1, 0] - run[0, 0] >= 5000:
            return run[:np.searchsorted(run[:, 0], run[0, 0]+5000)+1]


def declared_still(file):
    rows = read_rows(file)
    result = static_hold(rows)
    if result["rmsMm"] is None:
        raise ValueError(result["reason"])
    first = [r for r in rows if r["slot"] == "right"][:result["samples"]]
    data = np.asarray([[r["epochMs"], *r["position"]] for r in first])
    q = Rotation.from_quat([r["quaternion"] for r in first])
    return data, (q.mean().inv()*q).as_rotvec()


def response(settings, data, angles=None, hz=60):
    """Stationary noise is time-interpolated, never scaled to force a particular jitter."""
    pos, rot = settings[:-2], settings[-2:]
    at, measured = data[:, 0]-data[0, 0], data[:, 1:]
    if at[-1] < 5000:
        raise ValueError("Need five seconds")
    hold = stationary(at, apply(at, measured, pos))
    t = np.arange(5*hz+1)/hz
    ms = t*1000
    def noise(v):
        return np.array([np.interp(ms, at, a) for a in (v-v.mean(axis=0)).T]).T
    errors = noise(measured)
    # A stop at 1.5 s, a second stroke at 2 s, reversal at 3.5 s.
    x = np.minimum(t, 1.5)+np.clip(t-2., 0., 1.5)-np.maximum(0., t-3.5)
    steady = (t >= .6) & (t < 1.5)
    after = (t >= 1.5) & (t <= 1.75)
    behind = {}
    for speed in (10, 30, 90):
        desk = errors.copy()
        desk[:, 0] += speed*x
        observed = apply(ms, desk, pos)[:, 0]
        delta = speed*x-observed
        lag = float(delta[steady].mean())
        behind[speed] = dict(patientMm=lag/SCALE, equivalentMs=lag*1000/speed)
        if speed == 30:
            overshoot = max(0., float(-delta[after].min()/SCALE))
            # Time of the smoothed maximum in a fixed interval about reversal.
            region = np.flatnonzero(np.abs(t-3.5) <= .25)
            i = region[np.argmax(observed[region])]
            reversal = float(ms[i]-3500.)
    # Bound peak lag at start separately from average lag at speed.
    x60 = 60*t
    startup = x60-apply(ms, x60[:, None], pos)[:, 0]
    truth = Rotation.from_euler('z', 30*t[:, None], degrees=True)
    samples = truth if angles is None else truth*Rotation.from_rotvec(noise(angles))
    filtered = Rotation.from_quat(apply(ms, samples.as_quat(), rot, True))
    turn = (filtered.inv()*truth).as_rotvec(degrees=True)[:, 2]
    return dict(steady=behind, abrupt60PeakDeskMm=float(startup.max()), hold=hold, stopOvershootMm=overshoot, reversalMs=reversal,
                turnMs=float(turn[steady].mean()*1000/30))


def measured(settings, data):
    """Additional smoothing displacement, never absolute position error or tracking lag."""
    at, p = data[:, 0], data[:, 1:]
    shift = np.linalg.norm(apply(at, p, settings[:-2])-p, axis=1)/SCALE
    return dict(medianMm=float(np.median(shift)), p95Mm=float(np.percentile(shift, 95)))


def bench(files, still=None):
    takes, spans = [], []
    for f in files:
        for info, data in capture(f):
            takes.append((info, data))
            span = first_span(data)
            if span is not None:
                spans.append((info, span))
    if still:
        data, angles = declared_still(still)
        source = dict(file=still.name, type="declared first inactive take, already filtered",
                      role="declared-hold", stationarity="operator-declared")
    elif spans:
        info, data = spans[0]
        source = dict(**info, type="archived camera measurements, already filtered, may include movement",
                      role="five-second jitter proxy", stationarity="UNKNOWN")
        angles = None
    else:
        raise ValueError("No first-take recording or uninterrupted five-second camera interval")
    return dict(scale=SCALE, source=source, angleNoise="measured" if angles is not None else "none",
                original=stationary(data[:, 0], data[:, 1:]),
                trials={k: dict(parameters=v, rates={hz: response(v, data, angles, hz) for hz in (30, 60)})
                        for k, v in TRIALS.items()},
                physical=[dict(**info, samples=len(take),
                               extraDisplacement={k: measured(v, take) for k, v in TRIALS.items()})
                          for info, take in takes],
                firstIntervals=[dict(**info, role="five-second jitter proxy", stationarity="UNKNOWN",
                                     original=stationary(span[:, 0], span[:, 1:]),
                                     jitterMm={k: response(v, span)["hold"]["rmsMm"] for k, v in TRIALS.items()})
                                for info, span in spans])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--measurements", type=Path, help="Directory containing session-*/camera.jsonl")
    p.add_argument("--still", type=Path, help="Tracker recording with a declared right-hand stationary take")
    args = p.parse_args()
    files = sorted(args.measurements.glob("session-*/camera.jsonl")) if args.measurements else []
    if args.measurements and not files:
        p.error("No session measurements")
    print(json.dumps(bench(files, args.still), allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
