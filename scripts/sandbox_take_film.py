#!/usr/bin/env python3
"""Check and index the original Sandbox take without changing its timebase."""

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from fractions import Fraction

import numpy as np
from PIL import Image, ImageDraw, ImageFont


GAP_BINS_MS = (20, 40, 75, 125, 250, 500, 1000)
MAX_GAP_MS = 250  # The gate: a film with one longer gap between presentations fails.
FRAME_HASH = "murmur3"
NEAR_SIZE = (64, 36)
NEAR_MEAN = 0.35
NEAR_CHANGED = 0.005
NEAR_DELTA = 4
DECISION_S = 10
CLOCK_SLOP_S = 0.35
CAPTURE_EPOCH_SLOP_S = 0.005


def load(path):
    return json.loads(path.read_text()) if path.is_file() else {}


def dump(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def csv_write(path, columns, rows):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: compact(row[key]) if isinstance(row.get(key), (dict, list))
                             else row.get(key) for key in columns})


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def seconds(value):
    return float(value) if value not in (None, "N/A") else None


def epoch(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() if value else None


def rate(value):
    return float(Fraction(value)) if value and value != "0/0" else None


def inspect_stream(film):
    result = subprocess.run([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames", "-show_streams",
        "-show_format", "-show_entries",
        "stream=width,height,avg_frame_rate,r_frame_rate,duration,nb_frames,time_base:"
        "format=duration:frame=pts_time,best_effort_timestamp_time,duration_time,pkt_duration_time",
        "-of", "json", str(film),
    ], capture_output=True, text=True)
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        data = {}
    stream = next(iter(data.get("streams", [])), {})
    frames = data.get("frames", [])
    pts = [seconds(frame.get("pts_time", frame.get("best_effort_timestamp_time"))) for frame in frames]
    first = next((v for v in pts if v is not None), 0)
    last = seconds(frames[-1].get("duration_time", frames[-1].get("pkt_duration_time"))) if frames else None
    duration = seconds(stream.get("duration", data.get("format", {}).get("duration")))
    if pts and pts[-1] is not None and last is not None:
        duration = (pts[-1] - first) + last
    error = result.stderr.strip() or (f"ffprobe exit {result.returncode}" if result.returncode else "")
    return stream, frames, pts, first, duration, error


def decode_changes(film):
    """Hash every decoded full raster and compare successive area-downsampled rasters."""
    read_fd, write_fd = os.pipe()
    try:
        with tempfile.TemporaryFile() as errors, subprocess.Popen([
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "2", "-i", str(film),
            "-filter_complex_threads", "1", "-filter_complex",
            f"[0:v:0]split[full][small];[small]scale={NEAR_SIZE[0]}:{NEAR_SIZE[1]}:flags=area,"
            "format=rgb24[thumb]",
            "-map", "[full]", "-c:v", "rawvideo", "-threads", "1", "-fps_mode", "passthrough",
            "-enc_time_base", "demux",
            "-f", "framehash", "-hash", FRAME_HASH, f"pipe:{write_fd}",
            "-map", "[thumb]", "-threads", "1", "-fps_mode", "passthrough", "-enc_time_base", "demux",
            "-f", "rawvideo", "pipe:1",
        ], stdout=subprocess.PIPE, stderr=errors, pass_fds=(write_fd,)) as proc:
            os.close(write_fd)
            write_fd = None
            with os.fdopen(read_fd, "rb") as hashed, ThreadPoolExecutor(max_workers=1) as worker:
                read_fd = None
                hashes = worker.submit(hashed.read)
                thumbnail_bytes = math.prod(NEAR_SIZE) * 3
                previous = None
                near = []
                for pixels in iter(lambda: proc.stdout.read(thumbnail_bytes), b""):
                    if len(pixels) != thumbnail_bytes:
                        raise ValueError("ffmpeg emitted a truncated thumbnail")
                    current = np.frombuffer(pixels, dtype=np.uint8).astype(np.int16).reshape(-1, 3)
                    delta = None if previous is None else np.abs(current - previous)
                    near.append(delta is not None and delta.mean() <= NEAR_MEAN
                                and (delta.max(axis=1) > NEAR_DELTA).mean() <= NEAR_CHANGED)
                    previous = current
                code = proc.wait()
                digests = [line.rsplit(b",", 1)[-1].strip() for line in hashes.result().splitlines()
                           if line and not line.startswith(b"#")]
            errors.seek(0)
            error = errors.read().decode(errors="replace").strip()
            if code or len(digests) != len(near):
                error = error or f"ffmpeg exit {code}, {len(digests)} hashes for {len(near)} decoded thumbnails"
            return [
                "first" if index == 0 else "exact" if digest == digests[index - 1]
                else "near" if similar else "changed"
                for index, (digest, similar) in enumerate(zip(digests, near))
            ], error
    finally:
        for fd in (read_fd, write_fd):
            if fd is not None:
                os.close(fd)


def trace_rows(path, value):
    if isinstance(value, list):
        yield from value
    elif isinstance(value, dict) and "tracePages" in value:
        start, end = value["tracePages"]
        prefix = "trace-" if value.get("series") is None else f"trace-{value['series']}-"
        count = 0
        for page in range(start, end):
            rows = json.loads(path.with_name(f"{prefix}{page}.json").read_text())
            count += len(rows)
            yield from rows
        if count != value["count"]:
            raise ValueError(f"Incomplete trace series {prefix} in {path}")


class TakeClock:
    """Renderer time translates to epoch via timeOrigin. The app clock is sampled by poses."""

    def __init__(self, film, live_path=None, anchors_path=None):
        if live_path and not live_path.is_file():
            raise ValueError(f"Missing live receipt {live_path}")
        if anchors_path and not anchors_path.is_file():
            raise ValueError(f"Missing clock anchors {anchors_path}")
        self.live_path = live_path or film.with_name("live.json")
        self.live = load(self.live_path)
        self.session = self.live.get("sandboxSession", {})
        self.recording = self.session.get("recording", {})
        self.capture = self.session.get("captureTimes", {})
        self.requests = [ms / 1000 for ms in self.capture.get("requests", [])]
        self.capture_epochs = [ms / 1000 for ms in self.capture.get("epochMs", [])]
        self.trace_path = self.live_path.with_name("session-trace.json")
        self.trace = load(self.trace_path)
        self.renderer_origin = self.capture.get("rendererOrigin") or self.live.get("clock", {}).get("offset")
        if not self.renderer_origin:
            align = self.trace.get("latency", {}).get("clock") or {}
            if align.get("valid"):
                self.renderer_origin = align.get("offset")
        self.poses = []
        self.revisions = {}
        for row in self.rows(self.trace.get("poses")):
            if isinstance(row, dict):
                at, episode, revision, app = row["at"], row.get("episode"), row.get("quantum"), row["simulatedS"]
            else:
                at, episode, revision, app = row[:4]
            self.poses.append((at, episode, app))
            self.revisions.setdefault((episode, revision), (at, app))
        self.poses.sort(key=lambda row: row[0])
        self.pose_times = [row[0] for row in self.poses]
        anchor_data = load(anchors_path) if anchors_path else {}
        self.anchors = []
        self.notes = []
        for row in anchor_data.get("anchors", []):
            if "epochS" in row:
                source_epoch = row["epochS"]
            else:
                # HUD clock is printed to 0.1s. Reject ambiguous readings after a reset.
                matches = [at for at, episode, app in self.poses
                           if abs(app - row["appS"]) <= 0.05001
                           and ("episode" not in row or row["episode"] == episode)]
                if not matches or matches[-1] - matches[0] > 750 or not self.renderer_origin:
                    self.notes.append(f"Unresolved or ambiguous HUD anchor at film {row['filmS']} s")
                    continue
                source_epoch = self.renderer_epoch((matches[0] + matches[-1]) / 2)
            self.anchors.append((float(row["filmS"]), float(source_epoch), row.get("source", "supplied anchor")))
        self.anchors.sort()
        if self.capture_epochs or self.requests:
            self.origin = (self.capture_epochs or self.requests)[0]
            self.origin_source = "capture epoch" if self.capture_epochs else "first capture request proxy"
        elif self.anchors:
            offsets = [wall - film_s for film_s, wall, _ in self.anchors]
            self.origin = float(np.median(offsets))
            self.origin_source = f"estimated from {len(offsets)} film / app clock anchor(s), assuming 1x mapping"
        else:
            self.origin = None
            self.origin_source = "UNKNOWN (no per-frame capture epochs or film anchor)"

    def rows(self, value):
        return trace_rows(self.trace_path, value)

    def renderer_epoch(self, renderer_ms):
        return (self.renderer_origin + renderer_ms) / 1000 if self.renderer_origin and renderer_ms is not None else None

    def app_at(self, wall):
        if wall is None or not self.renderer_origin or not self.pose_times:
            return None
        renderer_ms = wall * 1000 - self.renderer_origin
        if not self.pose_times[0] <= renderer_ms <= self.pose_times[-1]:
            return None
        at, _, app = self.poses[bisect_right(self.pose_times, renderer_ms) - 1]
        return app if renderer_ms - at <= 1000 else None

    def frame_app(self, film_s, index):
        captures = self.capture_epochs or self.requests
        if index < len(captures):
            return self.app_at(captures[index])
        return self.app_at(self.origin + film_s) if self.origin is not None else None

    def film_time(self, wall):
        return round(wall - self.origin, 6) if wall is not None and self.origin is not None else None

    def check(self, pts, duration, failures):
        prior_failures = len(failures)
        sync = {"originEpochS": self.origin, "originSource": self.origin_source, "notes": self.notes,
                "appPoseSamples": len(self.poses), "toleranceS": CLOCK_SLOP_S, "checks": []}
        span = pts[-1] - pts[0] if pts else None
        capture = self.capture_epochs or self.requests
        logged_span = self.recording.get("seconds")
        if logged_span is not None and span is not None:
            error = span - logged_span
            sync["checks"].append({"source": "live recording wall span", "referenceS": logged_span,
                                   "filmPresentationS": span, "errorS": error})
            if abs(error) > CLOCK_SLOP_S:
                failures.append("film presentation span differs from recorded wall span")
        if self.recording.get("frames") is not None and self.recording["frames"] != len(pts):
            failures.append("decoded presentation count differs from live capture count")
        if self.recording.get("failures"):
            failures.append("live receipt reports capture failures")
        if capture and pts:
            if len(pts) != len(capture):
                failures.append("per-frame wall times cannot be paired with decoded presentations")
            else:
                offsets = [(at - pts[0]) - (wall - capture[0]) for at, wall in zip(pts, capture)]
                center = float(np.median(offsets))
                deviations = [abs(offset - center) for offset in offsets]
                worst = max(range(len(pts)), key=deviations.__getitem__)
                spread = max(offsets) - min(offsets)
                threshold = CAPTURE_EPOCH_SLOP_S if self.capture_epochs else CLOCK_SLOP_S
                sync["checks"].append({"source": self.origin_source, "pairs": len(pts),
                                       "medianOffsetS": center, "worstDriftS": deviations[worst],
                                       "worstAtS": pts[worst] - pts[0], "offsetSpreadS": spread,
                                       "minOffsetFilmS": pts[offsets.index(min(offsets))] - pts[0],
                                       "maxOffsetFilmS": pts[offsets.index(max(offsets))] - pts[0],
                                       "toleranceS": threshold})
                if spread > threshold:
                    failures.append("local film PTS drift from recorded capture clock exceeds tolerance")
        if self.anchors:
            offsets = [wall - film_s for film_s, wall, _ in self.anchors]
            spread = max(offsets) - min(offsets)
            sync["checks"].append({"source": "independent film anchors", "offsetSpreadS": spread,
                                   "anchors": [dict(filmS=f, epochS=w, source=s) for f, w, s in self.anchors]})
            if spread > CLOCK_SLOP_S:
                failures.append("film elapsed time disagrees with independent clock anchors")
        session_end = self.session.get("end", {})
        session_span = session_end.get("wallS")
        if session_span is not None and duration is not None:
            session_start_wall = self.renderer_epoch(self.session.get("startedAt"))
            session_end_wall = self.renderer_epoch(session_end.get("at"))
            sim_start = self.app_at(session_start_wall)
            sim_end = self.app_at(session_end_wall)
            sync["session"] = {
                "wallS": session_span, "appSimulatedAdvanceS": self.session.get("total", {}).get("simulatedS"),
                "startAppS": sim_start, "endAppS": sim_end,
                "startFilmS": self.film_time(session_start_wall), "endFilmS": self.film_time(session_end_wall),
                "filmMinusSessionWallS": duration - session_span,
            }
            if session_span - duration > CLOCK_SLOP_S:
                failures.append("film is shorter than the app session wall interval")
            if self.capture_epochs and session_start_wall is not None and session_end_wall is not None:
                if (self.capture_epochs[0] - session_start_wall > CLOCK_SLOP_S
                        or session_end_wall - self.capture_epochs[-1] > CLOCK_SLOP_S):
                    failures.append("capture epochs do not cover the app session boundaries")
        if (capture and len(pts) == len(capture)) or len(self.anchors) >= 2:
            sync["status"] = "checked at recorded samples"
        elif logged_span is not None or session_span is not None:
            sync["status"] = "duration comparison only. Local retiming NOT MEASURED"
        else:
            sync["status"] = "NOT MEASURED (no independent clock span)"
        if len(failures) > prior_failures:
            sync["status"] = "FAIL. " + sync["status"]
        return sync


def session_gaps(clock, pts, first, gaps):
    """Gaps split at the app session's bounds, or None when per-frame capture times do not place them.

    For the reader only: the verdict is on the worst gap of the whole film. A gap that touches
    the session at all counts as inside it.
    """
    session = clock.get("session") or {}
    start, end = session.get("startFilmS"), session.get("endFilmS")
    if (clock["originSource"] != "capture epoch" or clock["status"] != "checked at recorded samples"
            or start is None or end is None or not start < end):
        return None
    split = {"startFilmS": start, "endFilmS": end, "worstGap": None,
             "over250Ms": [], "beforeOver250Ms": [], "afterOver250Ms": []}
    for i, ms in enumerate(gaps):
        row = {"fromS": round(pts[i] - first, 6), "toS": round(pts[i + 1] - first, 6), "ms": ms}
        where = "beforeOver250Ms" if row["toS"] <= start else "afterOver250Ms" if row["fromS"] >= end else "over250Ms"
        if ms > 250:
            split[where].append(row)
        if where == "over250Ms" and (split["worstGap"] is None or ms > split["worstGap"]["ms"]):
            split["worstGap"] = {"fromS": row["fromS"], "ms": ms}
    return split


def verify(args):
    stream, frames, pts, first, duration, probe_error = inspect_stream(args.film)
    changes, decode_error = decode_changes(args.film) if stream else ([], "no video stream")
    failures = []
    errors = [err for err in (probe_error, decode_error) if err]
    if errors:
        failures.append("video decode/probe error")
    if not changes or len(changes) != len(frames):
        failures.append("decoded frame count differs from timestamp count or is zero")
    if stream.get("nb_frames") not in (None, "N/A") and int(stream["nb_frames"]) != len(changes):
        failures.append("container frame count differs from decoded frame count")
    explicit_pts = sum(seconds(frame.get("pts_time")) is not None for frame in frames)
    if explicit_pts != len(frames):
        failures.append("one or more decoded presentations have no explicit PTS")
    usable_pts = all(value is not None for value in pts)
    gaps = [round((b - a) * 1000, 4) for a, b in zip(pts, pts[1:])] if usable_pts else []
    if any(gap <= 0 for gap in gaps):
        failures.append("presentation timestamps do not increase strictly")
    bins = Counter(bisect_left(GAP_BINS_MS, gap) for gap in gaps)
    long = [{"fromS": round(pts[i] - first, 6), "toS": round(pts[i + 1] - first, 6), "ms": gap}
            for i, gap in enumerate(gaps) if gap > MAX_GAP_MS]
    worst_index = max(range(len(gaps)), key=gaps.__getitem__) if gaps else None
    worst = None if worst_index is None else {"fromS": round(pts[worst_index] - first, 6),
                                               "ms": gaps[worst_index]}
    if long:
        failures.append(f"decoded presentation gap exceeds {MAX_GAP_MS} ms ({len(long)} of {len(gaps)}, worst {worst['ms']:.1f} ms)")

    counts = Counter(changes)
    unique = len(changes) - counts["exact"]
    clearly_different = unique - counts["near"]
    output = {
        "film": str(args.film.resolve()), "resolution": [stream.get("width"), stream.get("height")],
        "timeBase": stream.get("time_base"), "containerDurationS": seconds(stream.get("duration")),
        "decodedDurationS": duration, "containerNominalFps": rate(stream.get("r_frame_rate")),
        "containerAverageFps": rate(stream.get("avg_frame_rate")), "decodedFrames": len(changes),
        "explicitPtsFrames": explicit_pts,
        "decodedFps": len(changes) / duration if duration else None,
        "uniqueConsecutiveFrames": unique, "uniqueFps": unique / duration if duration else None,
        "exactDuplicates": counts["exact"], "exactDuplicateRule": f"matching {FRAME_HASH} full decoded raster hashes",
        "nearDuplicatesExcludingExact": counts["near"],
        "fpsExcludingExactAndNear": clearly_different / duration if duration else None,
        "nearRule": f"{NEAR_SIZE[0]}x{NEAR_SIZE[1]} area RGB, mean absolute channel difference <= {NEAR_MEAN}/255 "
                    f"and <= {NEAR_CHANGED:.1%} of pixels with any channel difference > {NEAR_DELTA}/255",
        "gapHistogramMs": {**{f"<= {edge}" if i == 0 else f"({GAP_BINS_MS[i-1]}, {edge}]": bins[i]
                             for i, edge in enumerate(GAP_BINS_MS)}, "> 1000": bins[len(GAP_BINS_MS)]},
        "worstGap": worst, "gapsOver250Ms": long, "decodeErrors": errors,
        "presentations": [{"ptsS": v, "filmS": round(v - first, 6) if v is not None else None,
                           "change": changes[i] if i < len(changes) else None} for i, v in enumerate(pts)],
    }
    with args.film.open("rb") as stream_in:
        output["sha256"] = hashlib.file_digest(stream_in, "sha256").hexdigest()
    clock = TakeClock(args.film, args.live, args.anchors)
    output["clock"] = clock.check(pts if usable_pts else [], duration, failures)
    # A film made again at a steady rate shows a gap of its source as repeated pictures, and a field at rest looks the same.
    # Only the recorder's own time of each frame tells them apart.
    if not clock.capture_epochs and not args.file_only:
        failures.append("no capture time of each frame from the recorder (live.json, captureTimes.epochMs): "
                        "a film made again at a steady rate would hide its gaps")
    output["sessionGaps"] = session_gaps(output["clock"], pts, first, gaps)
    output["failures"] = failures
    output["status"] = "FAIL" if failures else "FILE ONLY, no acceptance check" if args.file_only else "PASS"
    receipt = json.dumps(output, indent=2, allow_nan=False) + "\n"
    if args.json_out:
        args.json_out.write_text(receipt)
    else:
        sys.stdout.write(receipt)
    table = verification_table(output)
    if args.table:
        args.table.write_text(table + "\n")
    print(table, file=sys.stderr)
    return int(bool(failures))


def verification_table(output):
    def fmt(value):
        return "UNKNOWN" if value is None else f"{value:.3f}"

    def gap(value):
        return f'{value["ms"]:.1f} ms at {value["fromS"]:.3f} s' if value else "UNKNOWN"

    worst, held = output["worstGap"], output["sessionGaps"]
    rows = [
        ("Result", output["status"]),
        ("Resolution", " × ".join(map(str, output["resolution"]))),
        ("Decoded duration (s)", fmt(output["decodedDurationS"])),
        ("Frames / exact repeats / near repeats", f'{output["decodedFrames"]} / {output["exactDuplicates"]} / '
                                                   f'{output["nearDuplicatesExcludingExact"]}'),
        ("Nominal / average container fps", f'{fmt(output["containerNominalFps"])} / '
                                            f'{fmt(output["containerAverageFps"])}'),
        ("Decoded / exact-unique / excluding near fps", " / ".join(
            fmt(output[key]) for key in ("decodedFps", "uniqueFps", "fpsExcludingExactAndNear"))),
        ("Worst gap, whole film (judged)", gap(worst)),
        ("App session in the film", f'{held["startFilmS"]:.3f} to {held["endFilmS"]:.3f} s' if held else "UNKNOWN"),
        ("Worst gap in the app session (not judged apart)", gap(held["worstGap"]) if held else "UNKNOWN"),
        ("Gaps >250 ms, whole film / decode errors",
         f'{len(output["gapsOver250Ms"])} / {len(output["decodeErrors"])}'),
        ("Gaps >250 ms before / in / after session", " / ".join(
            str(len(held[key])) for key in ("beforeOver250Ms", "over250Ms", "afterOver250Ms")) if held else "UNKNOWN"),
        ("1× clock", output["clock"]["status"]),
        ("SHA-256", output["sha256"]),
    ]
    source_clock = output["clock"]
    if "session" in source_clock:
        session = source_clock["session"]
        rows.append(("App session wall / simulated advance (s)",
                     f'{fmt(session["wallS"])} / {fmt(session["appSimulatedAdvanceS"])}'))
    for check in source_clock["checks"]:
        if "errorS" in check:
            rows.append(("Presentation span minus capture wall span (s)", fmt(check["errorS"])))
        if "offsetSpreadS" in check:
            rows.append((f'{check["source"]} offset spread (s)', fmt(check["offsetSpreadS"])))
    rows.append(("Consecutive near-duplicate rule", output["nearRule"]))
    rows.extend(("Failure", reason) for reason in output["failures"])
    return "\n".join(["| Measurement | Result |", "| --- | --- |", *(f"| {k} | {v} |" for k, v in rows)])


SIGNALS = {
    "Simulation behind": re.compile(r"Simulation behind", re.I),
    "contact stop": re.compile(r"stopped at (?:first )?contact|contact limit reached|held at the contact limit|stopped on", re.I),
    "Bring status": re.compile(r"Bringing it to the working point|arriving…|Last Bring:", re.I),
    "refusal": re.compile(r"\brefused\b|no clear way to the working point", re.I),
}


def operator_log(room):
    if not room:
        return None, []
    path = room / "spool" / "operator-log.jsonl"
    if not path.is_file():
        raise ValueError(f"Missing operator log {path}")
    with path.open() as stream:
        return path, [(line, json.loads(text)) for line, text in enumerate(stream, 1) if text.strip()]


def events(args):
    take = args.take
    film = args.film or next((p for p in (take / "session.mp4", take / "movie/session.mp4") if p.is_file()),
                            take / "session.mp4")
    output = args.out or take
    output.mkdir(parents=True, exist_ok=True)
    clock = TakeClock(film, args.live, args.anchors)
    log_path, operator = operator_log(args.room)
    source_events = []
    timeline = []
    commands = []
    panes = Counter()

    def add(kind, wall, source, record, app=None, end=None, dense=True):
        row = {"event": kind, "filmS": clock.film_time(wall), "appS": app if app is not None else clock.app_at(wall),
               "epochS": wall, "endFilmS": clock.film_time(end), "endAppS": clock.app_at(end),
               "endEpochS": end, "source": source, "record": record, "dense": dense}
        source_events.append(row)
        return row

    def timeline_row(row, operator_row=None, app_record=None, outcome=None, join=None):
        operator_row = operator_row or {}
        timeline.append({**row, "operatorSeq": operator_row.get("seq"), "operatorCommand": operator_row.get("cmd"),
                         "operatorArgs": operator_row.get("command"), "why": operator_row.get("why"),
                         "appCommand": app_record, "outcome": outcome, "join": join})

    def renderer_event(kind, row, source, key="at", end_key=None):
        return add(kind, clock.renderer_epoch(row.get(key)), source, row, row.get("simulatedS"),
                   clock.renderer_epoch(row.get(end_key)) if end_key else None)

    held_power = None
    last_screen_signals = set()
    last_tools = {}
    for line, row in operator:
        source = f"{log_path}:{line}"
        if "cmd" in row:
            received, started, finished = (epoch(row.get(key)) for key in ("received", "started", "finished"))
            result = row.get("result") or {}
            obs = row.get("observationText") or {}
            screen = obs.get("screen") or {}
            observed = epoch((obs.get("t") or {}).get("wall"))
            if screen.get("pane"):
                panes[tuple(screen["pane"])] += 1
            # Preserve the operator's arguments, why, times and exact dispatched inputs.
            record = {key: row.get(key) for key in (
                "seq", "cmd", "on", "why", "command", "events", "received", "started", "finished",
                "appReceived", "appStarted", "appFinished", "decisionS", "result", "observation")}
            event = add("operator command", received, source, record, row.get("appReceived"), finished, dense=False)
            start_app = row.get("appStarted")
            end_app = row.get("appFinished")
            event.update(startFilmS=clock.film_time(started),
                         startAppS=start_app if start_app is not None else clock.app_at(started),
                         endAppS=end_app if end_app is not None else event["endAppS"])
            timeline_row(event, row, outcome=result)
            if started is not None and finished is not None and row.get("events"):
                commands.append((started, finished, row))
            if (row.get("decisionS") or 0) >= DECISION_S and received is not None:
                add("decision delay", received - row["decisionS"], source, {"seq": row["seq"], "decisionS": row["decisionS"]},
                    end=received)
            if result.get("status") not in (None, "done"):
                add("operator " + result["status"], received, source, result, row.get("appReceived"))
            if row["cmd"].casefold() in {"bring", "exchange", "grasp", "release"}:
                add(row["cmd"], started or received, source, record, row.get("appStarted"), finished)
            requested_actions = (row.get("command") or {}).get("events") or []
            for index, action in enumerate(requested_actions):
                label = action.get("click") if isinstance(action, dict) else None
                if isinstance(label, str) and label.startswith(("Bring ", "Let go ")):
                    kind = "Bring button requested" if label.startswith("Bring ") else "release button requested"
                    add(kind, started or received, f"{source} command.events[{index}]", action,
                        row.get("appStarted"), finished)
            words = [screen.get("status"), screen.get("tag"), result.get("ended"), *(screen.get("notices") or [])]
            for slot, card in (screen.get("hands") or {}).items():
                words.extend(entry.get("text") for entry in card.get("lines", []))
                tool = card.get("tool")
                if tool and slot in last_tools and tool != last_tools[slot]:
                    add("tool exchange observed", observed or finished, source,
                        {"slot": slot, "previous": last_tools[slot], "tool": tool}, row.get("appFinished"))
                if tool:
                    last_tools[slot] = tool
            signals = {(kind, word) for word in words if isinstance(word, str)
                       for kind, pattern in SIGNALS.items() if pattern.search(word)}
            for kind, word in sorted(signals - last_screen_signals):
                add(kind, observed or finished, source, {"seq": row["seq"], "text": word}, row.get("appFinished"))
            last_screen_signals = signals
        else:
            received = epoch(row.get("at"))
            add(row.get("auto") or "operator ended", received, source, row, row.get("app"))

        for index, dispatch in enumerate(row.get("events") or []):
            key = dispatch.get("down") or dispatch.get("up")
            at = received
            if at is not None and "cmd" in row:
                at += dispatch["ms"] / 1000
            dispatch_source = f"{source} events[{index}]"
            if key == "space" and "down" in dispatch and held_power is None:
                held_power = (at, dispatch_source, dispatch)
            elif key == "space" and "up" in dispatch and held_power is not None:
                began, start_source, down = held_power
                add("Space interval (dispatched)", began, start_source,
                    {"down": down, "up": dispatch, "upSource": dispatch_source}, end=at)
                held_power = None
            elif key in ("f", "g", "l") and "down" in dispatch:
                add({"f": "Bring key", "g": "grasp key", "l": "let go key"}[key], at, dispatch_source, dispatch)
    if held_power:
        at, source, dispatch = held_power
        add("Space down (no matching up in log)", at, source, dispatch)

    commands.sort(key=lambda row: row[0])
    starts = [row[0] for row in commands]

    def add_command(kind, row, source, command, key, end_key=None):
        event = renderer_event(kind, row, source, key, end_key)
        wall = event["epochS"]
        i = bisect_right(starts, wall) - 1 if wall is not None else -1
        operator_row = commands[i][2] if i >= 0 and wall <= commands[i][1] else None
        timeline_row(event, operator_row, command,
                     command.get("outcome") or command.get("classificationEvidence") or command.get("classification"),
                     "wall-time overlap with operator dispatch window" if operator_row else None)
        return event

    trace_path = clock.trace_path
    native_commands = 0
    loops = {episode_id: index for index, episode_id in enumerate(clock.rows(clock.trace.get("loops")))}
    for episode_index, episode in enumerate(clock.rows(clock.trace.get("latency", {}).get("episodes"))):
        loop = loops.get(episode.get("episodeId"), episode_index)
        prefix = f"{trace_path} latency.episodes[{episode_index}]"
        for index, row in enumerate(clock.rows(episode.get("commands"))):
            native_commands += 1
            source = f"{prefix}.commands[{index}]"
            outcome = row.get("outcome") or {}
            first, last = row.get("first") or {}, row.get("last") or {}
            kind = row.get("kind", "command")
            data = dict(row, commandEndAt=outcome.get("at"))
            applied = any(effect.get("operation") == "apply" for effect in (first, last))
            label = "apply goal interval" if kind == "apply" else kind
            event = add_command(label, data, source, row, "sentAt", "commandEndAt")
            event["dense"] = applied or kind in {"apply", "exchange", "grasp", "release", "place", "withdraw"}
            for effect, side in ((first, "first"), (last, "last")):
                if side == "last" and effect == first:
                    continue
                revision = effect.get("revision")
                at, app = clock.revisions.get((loop, revision), (None, None))
                effect_time = clock.renderer_epoch(at)
                if effect.get("removedCells", 0) or effect.get("removedSubSamples", 0):
                    add("removal (command evidence)", effect_time, source + "." + side,
                        {"effect": effect, "timeBasis": "matching pose receipt where present"}, app)
                if effect.get("contactStop") or effect.get("outcomeClass") in {"contact-stop", "contact-limit"}:
                    add("contact stop", effect_time, source + "." + side,
                        {"effect": effect, "timeBasis": "matching pose receipt where present"}, app)
                if effect.get("status") in {"refused", "rejected"}:
                    add("app refusal (command evidence)", effect_time, source + "." + side, effect, app)
            if outcome.get("status") in {"refused", "rejected", "blocked"}:
                renderer_event("app " + outcome["status"], outcome, source + ".outcome")
            if kind in {"grasp", "release", "exchange", "place"} and outcome.get("at") is not None:
                renderer_event(kind + " outcome", outcome, source + ".outcome")
        for index, row in enumerate(clock.rows(episode.get("cutDisplay"))):
            renderer_event("removal drawn (GPU fence)", row, f"{prefix}.cutDisplay[{index}]", "fenceAt")

    if not native_commands:
        for index, row in enumerate(clock.rows(clock.trace.get("inputs"))):
            event = add_command(row.get("kind", "app input"), row, f"{trace_path} inputs[{index}]", row, "inputAt")
            event["dense"] = row.get("kind") in {"apply", "exchange", "grasp", "release", "place", "withdraw"}

    live_prefix = f"{clock.live_path} sandboxSession"
    for index, row in enumerate(clock.session.get("brings", [])):
        plans = row.get("plan") or []
        timed = [plan["at"] for plan in plans if plan.get("at") is not None]
        source = f"{live_prefix}.brings[{index}]"
        if timed:
            add("Bring", clock.renderer_epoch(timed[0]), source, row, end=clock.renderer_epoch(timed[-1]))
        else:
            renderer_event("Bring", row, source)
    for index, row in enumerate(clock.session.get("exchanges", [])):
        renderer_event("tool exchange", row, f"{live_prefix}.exchanges[{index}]")
    extraction = clock.session.get("extraction") or {}
    for index, row in enumerate(extraction.get("behind", [])):
        renderer_event("Simulation behind", row, f"{live_prefix}.extraction.behind[{index}]", end_key="clearedAt")
    for index, row in enumerate(extraction.get("marks", [])):
        renderer_event("take marker", row, f"{live_prefix}.extraction.marks[{index}]")
    for index, row in enumerate(clock.rows(clock.trace.get("removed"))):
        add("removal", clock.renderer_epoch(row[0]), f"{trace_path} removed[{index}]", row)
    for index, row in enumerate(clock.live.get("stages", [])):
        if isinstance(row, dict) and row.get("event") in {"surgical-bring-plan", "surgical-bring-result",
                                                        "surgical-episode-working-site"}:
            renderer_event("Bring", row, f"{clock.live_path} stages[{index}]")

    def chronological(row):
        return row["epochS"] is None, row["epochS"] or 0

    source_events.sort(key=chronological)
    timeline.sort(key=chronological)
    notes = clock.notes.copy()
    if not operator:
        notes.append("No operator log supplied. Operator decisions and why are UNKNOWN.")
    if not clock.trace or not native_commands:
        notes.append("Detailed app command evidence unavailable. The timeline uses timestamped inputs where present.")
    if log_path and not log_path.with_name("ended.json").is_file():
        notes.append("Operator spool has no ended.json. These records may be incomplete.")
    if clock.origin is None:
        notes.append("Film alignment UNKNOWN. Source clocks are retained and no event times are guessed.")
    notes.append("Space intervals describe dispatched key state. Apply goals and removal rows preserve app evidence. "
                 "Operator observations sample notices intermittently.")
    if len(panes) > 1:
        notes.append("Multiple operative crop rectangles were recorded. Automatic crop uses the most frequent rectangle.")
    dump(output / "EVENTS.json", {
        "film": str(film.resolve()), "filmOrigin": clock.origin_source, "decisionThresholdS": DECISION_S,
        "operatorPaneCssPx": list(panes.most_common(1)[0][0]) if panes else None,
        "viewportCssPx": clock.live.get("viewport"), "notes": notes, "events": source_events,
    })
    csv_write(output / "timeline.csv",
              ["filmS", "appS", "epochS", "startFilmS", "startAppS", "endFilmS", "endAppS", "endEpochS",
               "event", "operatorSeq", "operatorCommand", "operatorArgs", "why", "appCommand", "outcome",
               "join", "source", "record"], timeline)
    print(f"{len(source_events)} events, {len(timeline)} timeline rows. Film clock: {clock.origin_source}.")
    return 0


def sample_targets(pts, start, end, step):
    """Only show a frame within half a sample period of each target."""
    shown = {}
    missed = []
    for offset in range(math.floor((end - start) / step + 1e-8) + 1):
        target = start + offset * step
        insertion = bisect_left(pts, target)
        frame = min((i for i in (insertion - 1, insertion) if 0 <= i < len(pts)),
                    key=lambda i: (abs(pts[i] - target), i))
        if abs(pts[frame] - target) <= step / 2 + 1e-6:
            shown.setdefault(frame, []).append(round(target, 6))
        else:
            missed.append(round(target, 6))
    return shown, missed


def selection_expression(indices):
    """Use a balanced expression so selects cost logarithmic work per source frame."""
    if not indices:
        return "0"
    bounds = []
    for index in indices:
        if bounds and index == bounds[-1][1] + 1:
            bounds[-1][1] = index
        else:
            bounds.append([index, index])

    def branch(left, right):
        if right - left == 1:
            first, last = bounds[left]
            return f"between(n,{first},{last})" if first != last else f"eq(n,{first})"
        middle = (left + right) // 2
        return f"if(lt(n,{bounds[middle][0]}),{branch(left, middle)},{branch(middle, right)})"

    return branch(0, len(bounds))


def read_tiles(film, indices, size, output):
    if not indices:
        return
    width, height = size
    with tempfile.TemporaryDirectory(prefix=".sheets-", dir=output) as tmp:
        script = Path(tmp) / "select.txt"
        script.write_text(f"select='{selection_expression(indices)}',scale={width}:{height}:flags=area,format=rgb24")
        with tempfile.TemporaryFile() as errors, subprocess.Popen([
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "2", "-i", str(film),
            "-map", "0:v:0", "-filter_threads", "1", "-filter_script:v", str(script),
            "-fps_mode", "passthrough", "-enc_time_base", "demux", "-threads", "1", "-f", "rawvideo", "pipe:1",
        ], stdout=subprocess.PIPE, stderr=errors) as proc:
            try:
                frame_bytes = width * height * 3
                for idx in indices:
                    pixels = proc.stdout.read(frame_bytes)
                    if len(pixels) != frame_bytes:
                        errors.seek(0)
                        raise ValueError(f"Could not decode selected frame {idx}: {errors.read().decode(errors='replace')}")
                    yield idx, Image.frombytes("RGB", size, pixels)
                if proc.stdout.read(1) or proc.wait():
                    errors.seek(0)
                    raise ValueError("Unexpected frame selection or decode error: "
                                     + errors.read().decode(errors="replace"))
            finally:
                if proc.poll() is None:
                    proc.kill()


def event_windows(data, end, step):
    windows = []
    for row in data.get("events", []):
        event_time = row.get("filmS")
        if event_time is None or not row.get("dense", True):
            continue
        times = [event_time]
        if row.get("endFilmS") is not None:
            times.append(row["endFilmS"])
        for at in times:
            start = max(0, math.floor((at - 0.75) / step) * step)
            stop = min(end, at + 0.75)
            if start <= stop:
                windows.append((start, stop, step))
    merged = []
    for start, stop, step in sorted(windows):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(stop, merged[-1][1]), step)
        else:
            merged.append((start, stop, step))
    return merged


def crop_box(args, data, width, height):
    if args.crop:
        x, y, w, h = args.crop
        if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > width or y + h > height:
            raise ValueError(f"crop {args.crop} outside decoded size {width}x{height}")
        return (x, y, x + w, y + h), "explicit decoded-pixel rectangle"
    pane, viewport = data.get("operatorPaneCssPx"), data.get("viewportCssPx")
    if pane and viewport:
        left, top, right, bottom = pane
        sx, sy = width / viewport[0], height / viewport[1]
        return (max(0, round(left * sx)), max(0, round(top * sy)), min(width, round(right * sx)),
                min(height, round(bottom * sy))), "most frequently recorded operator pane, clipped to window"
    if viewport == [1050, 720]:
        return (round(width * 323 / 1050), round(height * 91 / 720), round(width * 803 / 1050),
                round(height * 690 / 720)), "1050 × 720 Sandbox split-pane estimate"
    return (round(width * .30), round(height * .12), width, height), "approximate right-hand viewer crop"


def write_sheets(args, pts, clock, decoded_size, window_size, selections, crop):
    memberships = defaultdict(list)
    for label, selection in selections.items():
        for index in selection:
            memberships[index].append(label)
    tile_size, columns, n_tiles = (420, 312), 3, 12
    font = ImageFont.load_default(size=17)
    tw, th = tile_size
    scale_x, scale_y = [window / decoded for window, decoded in zip(window_size, decoded_size)]
    crop_scaled = tuple(round(pos * scale) for pos, scale in zip(crop, (scale_x, scale_y) * 2))
    pending = defaultdict(list)
    sheet_number = Counter()
    index_rows = []

    def finish(label):
        block = pending.pop(label)
        sheet_number[label] += 1
        names = []
        for kind, variant in enumerate(("window", "field")):
            name = f"{label}-{sheet_number[label]:03d}-{variant}.jpg"
            canvas = Image.new("RGB", (columns * tw, math.ceil(len(block) / columns) * th), "#191c22")
            draw = ImageDraw.Draw(canvas)
            for tile, (_, label_text, pictures, _) in enumerate(block):
                x, y = tile % columns * tw, tile // columns * th
                picture = pictures[kind]
                canvas.paste(picture, (x + (tw - picture.width) // 2, y + 25))
                draw.text((x + 7, y + 3), label_text, fill="white", font=font)
            canvas.save(args.out / name, quality=93, subsampling=0)
            names.append(name)
        for tile, (frame, _, _, app_s) in enumerate(block, 1):
            index_rows.append(dict(series=label, filmS=round(pts[frame], 6), appS=app_s, frame=frame,
                                   tile=tile, window=names[0], field=names[1],
                                   targetsS=selections[label][frame]))

    for frame, whole in read_tiles(args.film, sorted(memberships), window_size, args.out):
        crop_frame = whole.crop(crop_scaled)
        whole.thumbnail((tw - 6, th - 28), Image.Resampling.LANCZOS)
        crop_frame.thumbnail((tw - 6, th - 28), Image.Resampling.LANCZOS)
        app_s = clock.frame_app(pts[frame], frame)
        app = f"{app_s:.2f} s" if app_s is not None else "UNKNOWN"
        label_text = f"Film {pts[frame]:08.3f} s  App trace {app}"
        for label in memberships[frame]:
            pending[label].append((frame, label_text, (whole, crop_frame), app_s))
            if len(pending[label]) == n_tiles:
                finish(label)
    for label in list(pending):
        finish(label)
    index_rows.sort(key=lambda row: (row["series"], row["frame"]))
    csv_write(args.out / "samples.csv", ["series", "filmS", "appS", "frame", "tile", "window", "field", "targetsS"],
              index_rows)
    return tile_size, n_tiles, sheet_number, index_rows


def second_ranges(pts, frames, duration):
    counts = Counter(math.floor(pts[index] + 1e-8) for index in frames)
    ranges = []
    for sec in range(max(1, math.ceil(duration))):
        count = counts[sec]
        if ranges and ranges[-1][2] == count:
            ranges[-1][1] = sec
        else:
            ranges.append([sec, sec, count])
    return ranges


def sheets(args):
    stream, _, raw_pts, first, duration, error = inspect_stream(args.film)
    if error or not raw_pts or any(v is None for v in raw_pts):
        raise ValueError(error or "missing decoded presentation timestamps")
    pts = [round(v - first, 6) for v in raw_pts]
    if any(a >= b for a, b in zip(pts, pts[1:])):
        raise ValueError("presentation timestamps must increase strictly")
    duration = duration or pts[-1]
    args.out.mkdir(parents=True, exist_ok=True)
    if any(args.out.glob("*-window.jpg")):
        raise ValueError(f"Sheet output already exists in {args.out}; use a fresh directory")

    event_data = load(args.events) if args.events else {}
    if args.events and not event_data:
        raise ValueError(f"No event list at {args.events}")
    if isinstance(event_data, list):
        event_data = {"events": event_data}
    clock = TakeClock(args.film, args.live, args.anchors)
    windows = event_windows(event_data, pts[-1], args.event_step)
    windows.extend((start, min(end, pts[-1]), step) for start, end, step in args.dense if start <= pts[-1])
    windows.sort()
    base, missed_base = sample_targets(pts, 0, pts[-1], args.every)
    base.setdefault(len(pts) - 1, [pts[-1]])
    dense = defaultdict(list)
    missed_dense = set()
    for start, end, step in windows:
        shown, missed = sample_targets(pts, start, end, step)
        for index, times in shown.items():
            dense[index].extend(times)
        missed_dense.update(missed)
    for index in dense:
        dense[index] = sorted(set(dense[index]))

    width, height = int(stream["width"]), int(stream["height"])
    if not event_data.get("viewportCssPx"):
        event_data["viewportCssPx"] = clock.live.get("viewport")
    crop, crop_source = crop_box(args, event_data, width, height)
    # Keep enough source detail for an explicitly zoomed field crop.
    field_width = crop[2] - crop[0]
    field_height = crop[3] - crop[1]
    crop_scale = min(414 / max(1, field_width), 284 / max(1, field_height))
    display_width = min(width, max(1050, math.ceil(width * crop_scale)))
    display_size = display_width, max(1, round(height * display_width / width))
    selections = {"overview": base, "dense": dense}
    tile, limit, counts, rows = write_sheets(args, pts, clock, (width, height), display_size, selections, crop)
    ranges = second_ranges(pts, base.keys() | dense.keys(), duration)
    range_rows = [
        {"series": label, "firstSecond": a, "lastSecond": b, "shownPerSecond": n}
        for label, frames in (*selections.items(), ("combined", base.keys() | dense.keys()))
        for a, b, n in second_ranges(pts, frames, duration)
    ]
    csv_write(args.out / "coverage.csv", ["series", "firstSecond", "lastSecond", "shownPerSecond"], range_rows)
    dump(args.out / "coverage.json", {"overviewStepS": args.every, "requestedDenseIntervals": windows,
                                     "missedOverviewTargetsS": missed_base,
                                     "missedDenseTargetsS": sorted(missed_dense),
                                     "coverageByIntegerSecond": range_rows})
    omitted = sum(b - a + 1 for a, b, count in ranges if not count)
    crop_text = ", ".join(map(str, crop))
    index = [
        "# Sandbox take contact sheets", "", f"Film {args.film.resolve()}", "",
        f"Decoded film covers 0–{duration:.3f} s. The last presentation starts at {pts[-1]:.3f} s.",
        f"Overview requested every {args.every:g} s plus the last presentation. It shows {len(base)} source frames. "
        f"Dense selections show {len(dense)} source frames. Across both series {len(base.keys() | dense.keys())} "
        f"of {len(pts)} decoded presentations are shown.",
        f"{omitted} integer-second bins have no tile at all. A tile covers one instant. "
        "Every interval between tile timestamps is unsampled.",
        f"{len(missed_base)} overview and {len(missed_dense)} distinct dense targets had no decoded frame "
        "within half the requested step. One source frame can satisfy more than one target. "
        "Each source index appears at most once per series.", "",
        "App labels use the most recent recorded pose at each frame's capture time where known. "
        "The trace clock and the on-screen HUD can differ while the image is stalled. "
        "Outside the pose record the app clock is UNKNOWN.",
        f"Clock basis · {clock.origin_source}. {sum(row['appS'] is None for row in rows)} tiles have UNKNOWN app time.",
        f"Each tile is {tile[0]} × {tile[1]} px, up to {limit} tiles per sheet. "
        f"Field crop corners in decoded pixels are ({crop_text}), from the {crop_source}.", "",
        "[Every frame, timestamp and tile](samples.csv) · [Actual frames per second by series](coverage.csv) · "
        "[Requested intervals and missed targets](coverage.json)", "",
        "## Sheet pairs", "", "| Series and page | Actual film time (s) | Tiles | Window | Field |",
        "| --- | --- | ---: | --- | --- |",
    ]
    by_page = defaultdict(list)
    for row in rows:
        by_page[row["window"]].append(row)
    for label in selections:
        for page in range(1, counts[label] + 1):
            batch = by_page[f"{label}-{page:03d}-window.jpg"]
            index.append(f"| {label} {page} | {batch[0]['filmS']:.3f}–{batch[-1]['filmS']:.3f} | {len(batch)} | "
                         f"[window]({batch[0]['window']}) | [field]({batch[0]['field']}) |")
    index.extend(["", "## Actual coverage by film second", "",
                  "Each row gives the count of distinct tiles in each one-second bin in the inclusive range. "
                  "Zero marks seconds with no frame in either series. The final bin can be shorter than a second.", "",
                  "| First second | Last second | Distinct frames shown per second |", "| ---: | ---: | ---: |"])
    index.extend(f"| {a} | {b} | {n} |" for a, b, n in ranges)
    (args.out / "INDEX.md").write_text("\n".join(index) + "\n")
    print(f"{len(base)} overview and {len(dense)} dense frames. Index {args.out / 'INDEX.md'}")
    return 0


def positive(arg):
    value = float(arg)
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("expected a finite positive number")
    return value


def interval(arg):
    try:
        start, end, step = map(float, arg.split(":"))
        if all(map(math.isfinite, (start, end, step))) and 0 <= start < end and step > 0:
            return start, end, step
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("expected T0:T1:STEP with 0 <= T0 < T1 and STEP > 0")


def rectangle(arg):
    try:
        x, y, w, h = map(int, arg.split(":"))
        return x, y, w, h
    except ValueError as error:
        raise argparse.ArgumentTypeError("expected X:Y:WIDTH:HEIGHT in decoded pixels") from error


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("verify", help="decode and verify the film")
    check.add_argument("film", type=Path)
    check.add_argument("--json", dest="json_out", type=Path, help="write JSON here instead of stdout")
    check.add_argument("--table", type=Path, help="also write the stderr summary as Markdown")
    check.add_argument("--file-only", action="store_true",
                       help="check an excerpt or a film without the recorder's receipt; the result is never PASS")
    check.set_defaults(run=verify)
    sheet = sub.add_parser("sheets", help="make full-window and operative-field contact sheets")
    sheet.add_argument("film", type=Path)
    sheet.add_argument("out", type=Path)
    sheet.add_argument("--every", type=positive, default=2)
    sheet.add_argument("--dense", action="append", nargs="+", type=interval, default=[], metavar="T0:T1:STEP")
    sheet.add_argument("--events", type=Path)
    sheet.add_argument("--event-step", type=positive, default=.125)
    sheet.add_argument("--crop", type=rectangle)
    sheet.set_defaults(run=sheets)
    derive = sub.add_parser("events", help="derive the film event list and merged timeline")
    derive.add_argument("take", type=Path, metavar="TAKE_DIR")
    derive.add_argument("--room", type=Path)
    derive.add_argument("--film", type=Path, help="override TAKE_DIR/session.mp4 or TAKE_DIR/movie/session.mp4")
    derive.add_argument("--out", type=Path, help="write EVENTS.json and timeline.csv here (default TAKE_DIR)")
    derive.set_defaults(run=events)
    for command in (check, sheet, derive):
        command.add_argument("--live", type=Path, help="override the film's sibling live.json")
        command.add_argument("--anchors", type=Path, help="JSON with filmS and epochS or appS per clock anchor")
    args = parser.parse_args(argv)
    if args.command == "sheets":
        args.dense = [window for group in args.dense for window in group]
    try:
        return args.run(args)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(2, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    sys.exit(main())
