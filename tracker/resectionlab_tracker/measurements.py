"""Private camera measurements. No pixels, hand identities or engine state."""
import argparse
import json
from math import dist, isfinite
from pathlib import Path
import sys
import time

import numpy as np

from .adapter import LOSS_MS
from .targets import HEIGHT, WIDTH


class Measurements:
    def __init__(self, path):
        self.file = None
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.file = path.open("a", encoding="utf8")

    def close(self):
        if self.file:
            self.file.close()

    def observe(self, at, inference_ms, result):
        if self.file is None:
            return
        import resource  # Live capture runs on macOS.
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        stereo = result.get("stereo") or {}
        hands = result.get("hands", [])
        tips = result.get("tips", result.get("pens", {}))
        row = dict(epochMs=at, processedMs=time.time_ns()/1e6, inferenceMs=inference_ms,
                   cpuS=time.process_time(), peakMiB=peak/(1024**2 if sys.platform == "darwin" else 1024),
                   hands=len(hands), calibration=result["calibration"]["step"],
                   recording=result.get("recording", False),
                   handInferenceMs=result.get("handInferenceMs", {}),
                   socketRoundTripMs=result.get("socketRoundTripMs", []),
                   positions={p["pen"]: p["position"] for p in tips.values()},
                   skewMs=stereo.get("skewMs"), triangulated=stereo.get("triangulated", []),
                   pinchMm={h["slot"]: dist(h["landmarks"][4], h["landmarks"][8]) for h in hands
                            if h["slot"] in stereo.get("pairedHands", [])})
        if "retainedPen" in result:
            row.update(retainedPen=bool(result["retainedPen"] and tips), earlyPen=bool(result.get("earlyPen")))
        if "penAgeAtAdapterMs" in result:
            row["penAgeAtAdapterMs"] = result["penAgeAtAdapterMs"]
        self.file.write(json.dumps(row, allow_nan=False, separators=(",", ":")) + "\n")


def summary(rows):
    """Observed process costs and detection rates, independent of the desktop."""
    if not rows:
        return dict(frames=0)
    elapsed = (rows[-1]["epochMs"] - rows[0]["epochMs"])/1000
    if any(a["epochMs"] >= b["epochMs"] for a, b in zip(rows, rows[1:])):
        raise ValueError("Expected increasing camera acquisition times")
    skew = [abs(r["skewMs"]) for r in rows if r.get("skewMs") is not None]
    ages = [r["penAgeAtAdapterMs"] for r in rows if "penAgeAtAdapterMs" in r]
    return dict(frames=len(rows), elapsedS=elapsed, fps=(len(rows)-1)/elapsed if elapsed else None,
                penAgeAtAdapterMs=dict(frames=len(ages), p50=float(np.median(ages)),
                                       p95=float(np.percentile(ages, 95)),
                                       overLimit=sum(age > LOSS_MS for age in ages)) if ages else None,
                bothHandsFrames=sum(r["hands"] == 2 for r in rows),
                meanCpuCores=(rows[-1]["cpuS"]-rows[0]["cpuS"])/elapsed if elapsed else None,
                peakMiB=max(r["peakMiB"] for r in rows),
                inferenceP95Ms=float(np.percentile([r["inferenceMs"] for r in rows], 95)),
                alignedFrames=len(skew), maxResidualSkewMs=max(skew, default=None))


def targets(height_mm):
    if not isfinite(height_mm) or height_mm <= 0:
        raise ValueError("Measure a positive second height in mm")
    return [[WIDTH/2 + x, HEIGHT/2 + y, z] for z in (0., height_mm)
            for y in (-75, 0, 75) for x in (-100, 0, 100)]


def guide(height_mm, path):
    """Label stationary windows with the same Unix clock as the recorder."""
    with path.open("x", encoding="utf8") as out:
        for i, point in enumerate(targets(height_mm), 1):
            input(f"{i}/18. Seat pen A at {point} mm from the NEAR left corner. Press Return and hold still.")
            start = time.time_ns()/1e6
            time.sleep(1)
            out.write(json.dumps(dict(expectedMm=point, startMs=start, endMs=time.time_ns()/1e6)) + "\n")
            out.flush()


def survey(rows, windows):
    """Score only triangulated observations, never the one-view fallback."""
    if len(windows) != 18 or [w["expectedMm"] for w in windows] != targets(windows[-1]["expectedMm"][2]):
        raise ValueError("Expected all nine positions at two heights in survey order")
    result = []
    for i, w in enumerate(windows):
        start, end = w["startMs"], w["endMs"]
        if not start < end or (i and start < windows[i-1]["endMs"]):
            raise ValueError("Survey windows must be ordered and disjoint")
        points = np.asarray([r["positions"]["A"] for r in rows if start <= r["epochMs"] < end
                             and "A" in r["triangulated"] and "A" in r["positions"]], dtype=float)
        row = dict(expectedMm=w["expectedMm"], samples=len(points), meanMm=None, errorMm=None, rmsMm=None)
        if len(points) >= 2:
            mean = points.mean(axis=0)
            row.update(meanMm=mean.tolist(), errorMm=dist(mean, w["expectedMm"]),
                       rmsMm=float(np.sqrt(np.mean(np.sum((points-mean)**2, axis=1)))))
        result.append(row)
    report = dict(points=result, maxDistanceErrorMm=None, maxRmsMm=None, withinOneMm=None)
    if all(r["meanMm"] is not None for r in result):
        error = max(abs(dist(a["meanMm"], b["meanMm"])-dist(a["expectedMm"], b["expectedMm"]))
                    for i, a in enumerate(result) for b in result[:i])
        rms = max(r["rmsMm"] for r in result)
        report.update(maxDistanceErrorMm=error, maxRmsMm=rms, withinOneMm=error <= 1 and rms <= 1)
    return report


def drift(rows, start_ms=None):
    """The fixed second pen must be present for the full observation."""
    start = last = base = None
    peak = 0.
    for r in rows:
        if "B" not in r["triangulated"] or "B" not in r["positions"]:
            continue
        t = r["epochMs"]
        if start_ms is not None and t < start_ms:
            continue
        if last is None and start_ms is not None and t - start_ms > 100:
            break
        if last is not None and t-last > 100:
            break
        if start is None:
            start, base = t, r["positions"]["B"]
        last = t
        peak = max(peak, dist(base, r["positions"]["B"]))
        if last - start >= 1800000:
            return dict(elapsedS=(last-start)/1000, maxDriftMm=peak, belowOneMm=peak < 1)
    return dict(elapsedS=(last-start)/1000 if start is not None else 0, maxDriftMm=None, belowOneMm=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--guide", type=float, metavar="SECOND_HEIGHT_MM")
    parser.add_argument("--survey", type=Path, help="Read windows created with --guide")
    args = parser.parse_args()
    if args.guide is not None:
        guide(args.guide, args.file)
        return
    rows = [json.loads(line) for line in args.file.read_text().splitlines()]
    report = dict(capture=summary(rows))
    start_ms = None
    if args.survey:
        windows = [json.loads(line) for line in args.survey.read_text().splitlines()]
        report["survey"] = survey(rows, windows)
        # Exclude the owner's initial placement of B. Never search for a quieter interval.
        start_ms = windows[0]["startMs"]
    report["fixedPen"] = drift(rows, start_ms)
    print(json.dumps(report, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
