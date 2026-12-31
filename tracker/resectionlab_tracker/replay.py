"""Check a complete tracker recording before starting a new timed playback."""
import json
from math import dist, isfinite
from pathlib import Path

from .adapter import MAX_MM, MAX_RAD, Pose, SLOTS, steering_revision_for_take, step_fraction


def read_rows(path: Path):
    with path.open(encoding="utf8") as file:
        rows = [json.loads(line) for line in file]
    if not rows:
        raise ValueError("Empty hand recording")
    seq = {}
    active = {}
    previous = 0
    for index, row in enumerate(rows, 1):
        def invalid():
            raise ValueError(f"Invalid hand recording at row {index}")

        if not isinstance(row, dict):
            invalid()
        slot, kind = row.get("slot"), row.get("kind")
        at, number = row.get("epochMs"), row.get("seq")
        if (row.get("v") != 2 or slot not in SLOTS or row.get("source") != f"tracker-{slot}"
                or type(number) is not int or not seq.get(slot, 0) < number < 2**53 - 1
                or type(at) not in (int, float) or not isfinite(at) or at < previous):
            invalid()
        previous, seq[slot] = at, number
        fields = {"v", "kind", "slot", "source", "epochMs", "seq"}
        if kind == "end":
            active.pop(slot, None)
        elif kind in ("take", "sample"):
            fields.update(("position", "quaternion", "active", "jawOpeningMm"))
            jaw = row.get("jawOpeningMm")
            if type(row.get("active")) is not bool or (jaw is not None and (
                    kind != "sample" or row["active"] or "action" in row
                    or type(jaw) not in (int, float) or not isfinite(jaw) or not 0 <= jaw <= 12)):
                invalid()
            for key in ("position", "quaternion"):
                if not isinstance(row.get(key), list) or not all(type(value) in (int, float) for value in row[key]):
                    invalid()
            pose = Pose.measured(row)
            if kind == "take":
                fast = row.get("steeringRevision") == 2
                fields.update(("frame", "scale"))
                speed = row.get("speedMmPerSecond")
                if "steeringRevision" in row:
                    fields.add("steeringRevision")
                    if row["steeringRevision"] != 2:
                        invalid()
                if "speedMmPerSecond" in row:
                    fields.add("speedMmPerSecond")
                    if speed not in (5, 15) and not (row.get("steeringRevision") == 2 and speed == 60):
                        invalid()
                if (row["active"] or row.get("frame") != "desk" or (speed is None and "steeringRevision" not in row)
                        or type(row.get("scale")) not in (int, float) or not 1 <= row["scale"] <= 5):
                    invalid()
            else:
                if "action" in row:
                    fields.add("action")
                    if row["active"] or row["action"] not in ("take", "release", "extract"):
                        invalid()
                if slot not in active:
                    invalid()
                prior, time, fast = active[slot]
                # Older grid recordings have a fixed per-row allowance.
                fraction = max(1., step_fraction(at - time)) if fast else 1.
                if (at - time > 120 or dist(pose.position, prior.position) > fraction * MAX_MM + 1e-6
                        or (pose.rotation * prior.rotation.inv()).magnitude() > fraction * MAX_RAD + 1e-6):
                    invalid()
            active[slot] = (pose, at, fast)
        else:
            invalid()
        if row.keys() != fields:
            invalid()
    if active:
        raise ValueError("Unfinished hand recording")
    return rows


class Replay:
    def __init__(self, directory: Path):
        latest = max((p for p in directory.glob("*.jsonl") if not p.name.startswith(".")), default=None)
        if latest is None:
            raise ValueError("No recording yet")
        self.rows = read_rows(latest)
        self.shift = None
        self.cursor = 0

    def advance(self, now, send, jaw_limits=None):
        if self.shift is None:
            self.shift = now - self.rows[0]["epochMs"]
        while self.cursor < len(self.rows):
            row = self.rows[self.cursor]
            at = row["epochMs"] + self.shift
            if at > now:
                return False
            if now - at > 100:
                raise ValueError("Replay fell behind the recording")
            jaw = row.get("jawOpeningMm")
            if jaw is not None and jaw_limits is not None:
                maximum = jaw_limits.get(row["slot"])
                if maximum is None or jaw > maximum:
                    raise ValueError(f"Replay needs a matching jawed tool in the {row['slot']} hand")
            payload = {key: value for key, value in row.items() if key not in ("slot", "source")}
            if "steeringRevision" in payload:
                payload.update(steering_revision_for_take(payload.pop("steeringRevision"), row.get("speedMmPerSecond")))
            payload["epochMs"] = at
            status = send(row["slot"], payload)
            if status not in {"take": {"anchored"}, "sample": {"steered", "unchanged", "control",
                                                               "stroke-pending"},
                              "end": {"ended"}}[row["kind"]]:
                raise ValueError(f"Replay stopped at row {self.cursor + 1} ({status})")
            self.cursor += 1
        return True
