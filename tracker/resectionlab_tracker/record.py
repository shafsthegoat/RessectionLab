"""Record the writer's exact rows, with the file-only source and slot envelope."""
from datetime import datetime, timezone
from heapq import heappop, heappush
import json
from pathlib import Path

import numpy as np


class Recording:
    def __init__(self, directory: Path, frames=False):
        directory.mkdir(parents=True, exist_ok=True)
        name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        self.path = directory / f"{name}.jsonl"
        self.pending = self.path.with_suffix(".partial")
        self.file = self.pending.open("x", encoding="utf8")
        self.wire = None
        self.queue = []
        self.count = 0
        self.frames = directory / name if frames else None
        self.last_second_at = None
        if self.frames:
            self.frames.mkdir()

    def emitted(self, slot, row):
        # Keep even refused take attempts and unacknowledged packets for diagnosis.
        # They must not become fresh takes when replayed with another tool inserted.
        if self.wire is None:
            self.wire = self.path.with_suffix(".wire").open("x", encoding="utf8")
        self.wire.write(json.dumps(dict(row, slot=slot, source=f"tracker-{slot}"), allow_nan=False) + "\n")

    def append(self, slot, row):
        # A key-up on one hand can precede arrival of an older camera sample
        # for the other. Keep one acquisition window in order before flushing.
        # Physical identity arbitrates live ownership only. The wire log keeps
        # it, while replay uses the accepted slot without requiring that pen.
        accepted = dict(row, slot=slot, source=f"tracker-{slot}")
        accepted.pop("pen", None)
        line = json.dumps(accepted, allow_nan=False)
        at = row["epochMs"]
        heappush(self.queue, (at, self.count, line))
        self.count += 1
        self._flush(at - 120)

    def _flush(self, before):
        while self.queue and self.queue[0][0] < before:
            self.file.write(heappop(self.queue)[2] + "\n")

    def frame(self, epoch_ms, bgr, *, second=False):
        if not self.frames:
            return
        # Consecutive stereo pairs can reuse one secondary bracket.
        if second:
            if self.last_second_at is not None and epoch_ms <= self.last_second_at:
                return
            self.last_second_at = epoch_ms
        prefix = "second-" if second else ""
        np.save(self.frames / f"{prefix}{epoch_ms:.3f}.npy", bgr, allow_pickle=False)

    def close(self):
        self._flush(float("inf"))
        self.file.close()
        if self.wire:
            self.wire.close()
        if self.count:
            self.pending.replace(self.path)
        else:
            self.pending.unlink()
