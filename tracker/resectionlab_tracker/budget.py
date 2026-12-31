"""Compare an offline Hands session with its baseline and the published budgets."""
import argparse
import json
from math import isfinite
from operator import ge, le, lt
from pathlib import Path

import numpy as np

from .measurements import summary


def number(value, name):
    if value is not None and (type(value) not in (int, float) or not isfinite(value) or value < 0):
        raise ValueError(f"{name} must be a finite nonnegative number or null")
    return value


def session_fields(data):
    if not isinstance(data, dict):
        raise ValueError("Expected a session JSON object")
    fields = ("durationS", "tickP95Ms", "overlayHz", "peakMiB", "inputToDrawP95Ms",
              "physicsHz", "completedFps", "drawnPoseHz", "trackerHz")
    result = {key: number(data.get(key), key) for key in fields}
    case = data.get("caseId")
    revision = data.get("steeringRevision")
    if case is not None and (not isinstance(case, str) or not case.strip()):
        raise ValueError("caseId must identify the start or be null")
    if revision is not None and (type(revision) is not int or revision not in (1, 2)):
        raise ValueError("steeringRevision must be 1, 2 or null")
    return dict(result, caseId=case, steeringRevision=revision)


def check(value, op, limit):
    status = "unknown"
    if value is not None and limit is not None:
        status = "pass" if {"<=": le, "<": lt, ">=": ge}[op](value, limit) else "fail"
    return dict(value=value, op=op, limit=limit, status=status)


def timings(rows):
    inference = {"primary": [], "secondary": []}
    round_trips = []
    for row in rows:
        for camera, samples in inference.items():
            value = number((row.get("handInferenceMs") or {}).get(camera), "handInferenceMs")
            if value is not None:
                samples.append(value)
        for value in row.get("socketRoundTripMs") or []:
            value = number(value, "socketRoundTripMs")
            if value is not None:
                round_trips.append(value)
    per_camera = {camera: float(np.percentile(samples, 95)) if samples else None
                  for camera, samples in inference.items()}
    worst = max((p95 for p95 in per_camera.values() if p95 is not None), default=None)
    socket = float(np.percentile(round_trips, 95)) if round_trips else None
    return per_camera, worst, socket


def recording_window(rows):
    """Longest uninterrupted recorded interval. Acquisition gaps above 120 ms interrupt tracking."""
    start = last = None
    longest = 0.
    seen = False
    for row in rows:
        seen = seen or "recording" in row
        if not row.get("recording"):
            start = last = None
            continue
        t = row["epochMs"]
        if last is None or t - last > 120:
            start = t
        last = t
        longest = max(longest, (t - start)/1000)
    return longest if seen else None


def report(camera_rows, session, baseline=None, optical_ms=None, median_ms=None):
    for row in camera_rows:
        for key in ("epochMs", "cpuS", "peakMiB", "inferenceMs"):
            if number(row.get(key), key) is None:
                raise ValueError(f"Missing {key} in camera measurement")
    run = session_fields(session)
    first, last = (number(session.get(key), key) for key in ("firstFenceMs", "lastFenceMs"))
    if first is not None and last is not None:
        camera_rows = [r for r in camera_rows if first <= r["epochMs"] <= last]
    capture = summary(camera_rows)
    capture["continuousRecordingS"] = recording_window(camera_rows)
    if any(a["cpuS"] > b["cpuS"] for a, b in zip(camera_rows, camera_rows[1:])):
        # A restart breaks the cumulative CPU counter across this interval.
        capture["meanCpuCores"] = None
    capture["handInferenceP95Ms"], worst_inference, round_trip = timings(camera_rows)
    base = session_fields(baseline) if baseline is not None else None
    optical = number(optical_ms, "optical p95")
    median = number(median_ms, "optical median")
    if median is not None and optical is not None and median > optical:
        raise ValueError("Optical median exceeds p95")
    rise = None
    if base and all(run[key] is not None and run[key] == base[key] for key in ("caseId", "steeringRevision")):
        if run["tickP95Ms"] is not None and base["tickP95Ms"] is not None:
            rise = run["tickP95Ms"] - base["tickP95Ms"]

    # Separate peaks bound the combined footprint conservatively. The
    # desktop sample excludes the tracker and need not peak at the same time.
    tracker_peak = capture.get("peakMiB")
    peak_sum = None if tracker_peak is None or run["peakMiB"] is None else tracker_peak + run["peakMiB"]
    optical_limit = {1: 200, 2: 150}.get(run["steeringRevision"])
    budgets = dict(
        durationS=check(run["durationS"], ">=", 1800),
        recordingS=check(capture["continuousRecordingS"], ">=", 1800),
        opticalMedianMs=check(median, "<=", 150),
        trackerCpuCores=check(capture.get("meanCpuCores"), "<=", 1.5),
        trackerPeakMiB=check(tracker_peak, "<=", 600),
        peakSumMiB=check(peak_sum, "<", 12 * 1024),
        tickP95RiseMs=check(rise, "<=", 3),
        overlayHz=check(run["overlayHz"], ">=", 25),
        physicsHz=check(run["physicsHz"], ">=", 39.6),
        physicsHzUpper=check(run["physicsHz"], "<=", 40.4),
        completedFps=check(run["completedFps"], ">=", 30),
        tickP95Ms=check(run["tickP95Ms"], "<=", 25),
        inputToDrawP95Ms=check(run["inputToDrawP95Ms"], "<", 100),
        opticalP95Ms=check(optical, "<=", optical_limit),
        perCameraInferenceP95Ms=check(worst_inference, "<=", 12),
        socketRoundTripP95Ms=check(round_trip, "<=", 2),
    )
    budgets["socketRoundTripP95Ms"]["note"] = "Conservative estimate including the page receipt."
    return dict(capture=capture, session=run, baseline=base, budgets=budgets)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", type=Path, required=True, help="Tracker measurements JSON Lines")
    parser.add_argument("--session", type=Path, required=True, help="Session summary JSON")
    parser.add_argument("--baseline", type=Path, help="Same-start summary without the tracker")
    parser.add_argument("--optical-ms", type=float, help="Motion-to-photon p95 from the owner's film")
    parser.add_argument("--optical-median-ms", type=float, help="Motion-to-photon median from the same film")
    args = parser.parse_args()
    try:
        with args.camera.open(encoding="utf8") as stream:
            rows = [json.loads(line) for line in stream if line.strip()]
        session = json.loads(args.session.read_text(encoding="utf8"))
        baseline = json.loads(args.baseline.read_text(encoding="utf8")) if args.baseline else None
        result = report(rows, session, baseline, args.optical_ms, args.optical_median_ms)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
