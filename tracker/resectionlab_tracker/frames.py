"""Record everything a single-camera session was decided from, and decide it again.

The marker solver reads only the grey image, so that is kept exactly. Colour serves
people and later tests of the hand model. It is compressed and holds every other frame.
Two raw 1080p colour minutes exceed 40 GB and the write speed of an external disk.

``events.jsonl`` starts with the calibration and adapter state, then lists in order:
clock reads (t), frames taken (f) or lost by the recorder (d), hand model results (h),
whether a pose left before them (e), desktop commands (k) and sent rows with receipts (s).
"""
import argparse
from collections import deque
import json
from pathlib import Path
from queue import Full, Queue
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace

import cv2 as cv
import numpy as np

from .hands import Hands
from .pens import Pens, Pose

WAITING = 120   # frames held in memory while the disk stalls, about two seconds


def encoder():
    found = shutil.which("ffmpeg")
    if not found:
        raise ValueError("Install ffmpeg to record camera frames.")
    # The engine and the page need the fast cores more than the recorder does.
    policy = ["taskpolicy", "-c", "utility"] if shutil.which("taskpolicy") else []
    return [*policy, found, "-v", "error", "-nostdin"]


class FrameLog:
    def __init__(self, directory, service):
        vision, adapter = service.vision, service.adapter
        setup = vision.setup
        self.directory = directory
        directory.mkdir(parents=True)
        self.size = setup.size
        self.lines, self.queue = deque(), Queue(WAITING)    # only the writer thread touches the disk
        self.lost = self.count = 0
        self.failure = None
        # The detector's memory and the filters start empty here and in a replay.
        vision.pens = Pens()
        vision.hands.restart()
        self.vision, self.backend = vision, vision.hands.backend
        vision.hands.backend = self
        self.file = (directory / "events.jsonl").open("x", encoding="utf8", buffering=1 << 16)
        self.event("start", dict(
            schema="resectionlab.tracker-frames.v1", size=list(self.size), calibration=setup.status,
            matrix=setup.k.tolist(), distortion=setup.distortion.tolist(),
            toDesk=[setup.to_desk.rotation.tolist(), setup.to_desk.position.tolist()],
            offsets={pen: np.asarray(v).tolist() for pen, v in setup.offsets.items()},
            lastFrame=service.last_frame, scale=adapter.scale, steering=adapter.steering, clutched=adapter.clutched,
            jaws=adapter.jaws, hands={s: [h.seq, h.sent_at] for s, h in adapter.hands.items()}))
        size = ["-s", f"{self.size[0]}x{self.size[1]}"]
        self.grey = self._encode(["-pix_fmt", "gray", *size, "-r", "60"], ["-c:v", "ffvhuff", "-threads", "1"], "grey.mkv")
        self.colour = self._encode(["-pix_fmt", "bgr24", *size, "-r", "30"],
                                   ["-c:v", "hevc_videotoolbox", "-b:v", "20M"] if sys.platform == "darwin" else
                                   ["-c:v", "mpeg4", "-q:v", "3"], "colour.mkv")
        self.thread = Thread(target=self._write, name="frames", daemon=True)
        self.thread.start()
        vision.journal = service.journal = self

    def _encode(self, source, codec, name):
        return subprocess.Popen([*encoder(), "-f", "rawvideo", *source, "-i", "-", *codec, str(self.directory / name)],
                                stdin=subprocess.PIPE, start_new_session=True)   # outlives Ctrl-C until closed

    def event(self, kind, *values):
        self.lines.append(json.dumps([kind, *values], allow_nan=False, separators=(",", ":")) + "\n")

    def _flush(self):
        while self.lines:
            self.file.write(self.lines.popleft())

    def clock(self, now):
        self.event("t", now)
        return now

    def early(self, waiting):
        self.event("e", waiting)
        return waiting

    def command(self, command, now):
        self.event("k", command, now)

    def sent(self, slot, row, status):
        self.event("s", slot, row, status)

    def detect(self, at, bgr):
        hands = self.backend.detect(at, bgr)
        self.event("h", at, hands)
        return hands

    def frame(self, at, bgr):
        """Never make the tracker wait for the disk. A lost frame is written down, not hidden."""
        try:
            if self.failure:
                raise Full
            self.queue.put_nowait(bgr)
            self.event("f", at)
        except Full:
            self.lost += 1
            self.event("d", at)

    def _write(self):
        try:
            while (bgr := self.queue.get()) is not None:
                self.grey.stdin.write(cv.cvtColor(bgr, cv.COLOR_BGR2GRAY).data)
                if self.count % 2 == 0:
                    self.colour.stdin.write(bgr.data)
                self.count += 1
                self._flush()
        except (OSError, ValueError) as exc:
            self.failure = str(exc)

    def close(self):
        self.vision.journal, self.vision.hands.backend = None, self.backend
        if self.thread.is_alive():
            self.queue.put(None)
        self.thread.join()
        for process in (self.grey, self.colour):
            try:
                process.stdin.close()
            except OSError:
                pass
            if process.wait():
                self.failure = self.failure or "ffmpeg stopped early"
        self.event("end", dict(frames=self.count, lost=self.lost, failure=self.failure))
        self._flush()
        self.file.close()


class Different(Exception):
    pass


class Recorded:
    """The recorded inputs in order. Asking for anything else means that the run has diverged."""
    def __init__(self, directory):
        self.directory = directory
        rows = [json.loads(line) for line in (directory / "events.jsonl").open(encoding="utf8")]
        if not rows or rows[0][0] != "start" or rows[0][1].get("schema") != "resectionlab.tracker-frames.v1":
            raise ValueError("Not a tracker frame recording")
        self.start = rows[0][1]
        self.end = rows.pop()[1] if rows[-1][0] == "end" else None
        self.observed = {at: hands for kind, at, hands in (r for r in rows if r[0] == "h")}
        self.rows = [r for r in rows[1:] if r[0] != "h"]
        self.cursor = self.rows_sent = self.frames = 0

    def peek(self):
        return self.rows[self.cursor][0] if self.cursor < len(self.rows) else None

    def next(self, kind):
        if self.peek() != kind:
            raise Different(f"row {self.cursor + 2}: recorded {self.peek()}, replay needs {kind}")
        self.cursor += 1
        return self.rows[self.cursor - 1][1:]

    # the tracker's own inputs
    def clock(self, _=None):
        return self.next("t")[0]

    def early(self, _):
        return self.next("e")[0]

    def frame(self, *_):
        pass    # read from grey.mkv already

    command = close = frame

    def latest(self):
        if self.peek() == "d":
            raise Different("the recorder lost this frame, so later poses cannot be decided again")
        if self.peek() != "f":
            return None
        at, = self.next("f")
        width, height = self.start["size"]
        grey = self.pipe.stdout.read(width * height)
        if len(grey) != width * height:
            raise Different(f"frame {self.frames + 1} is missing from grey.mkv")
        self.frames += 1
        return at, cv.cvtColor(np.frombuffer(grey, np.uint8).reshape(height, width), cv.COLOR_GRAY2BGR)

    def send(self, slot, row):
        wanted, recorded, status = self.next("s")
        if (slot, json.loads(json.dumps(row))) != (wanted, recorded):
            raise Different(f"sent row {self.rows_sent + 1}: recorded {wanted} {recorded}, replay {slot} {row}")
        self.rows_sent += 1
        return status

    def hand(self):
        hand = Hands.__new__(Hands)
        hand.backend = SimpleNamespace(detect=lambda at, _: self.observed[at], close=lambda: None)
        hand.restart()
        return hand


def again(directory):
    """Run the recorded grey frames through the tracker. Report the first row that differs, if any."""
    from .service import Service
    from .vision import Vision
    log = Recorded(directory)
    first = log.start
    with TemporaryDirectory() as scratch:
        options = SimpleNamespace(sockets=Path(scratch), output=Path(scratch), steering_revision=1)
        s = Service(options, lambda: [], None, None)
        log.pipe = subprocess.Popen([*encoder(), "-i", str(directory / "grey.mkv"), "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                                    stdout=subprocess.PIPE)
        s.camera = SimpleNamespace(name="Recorded", serial="Recorded", size=tuple(first["size"]), latest=log.latest)
        v = s.vision = Vision(Path(scratch), s.camera, None, hands=log.hand())
        setup = v.setup
        setup.k, setup.distortion = np.array(first["matrix"]), np.array(first["distortion"])
        setup.to_desk = Pose(*map(np.array, first["toDesk"]))
        setup.offsets = {pen: np.array(p) for pen, p in first["offsets"].items()}
        status = dict(first["calibration"])
        setup.step, setup.state, setup.message = (status.pop(key) for key in ("step", "state", "message"))
        setup.summary = status
        s.calibration, s.last_frame = setup.status, first["lastFrame"]
        a = s.adapter
        a.scale, a.steering, a.clutched, a.jaws, a.send = (first["scale"], first["steering"], first["clutched"],
                                                            dict(first["jaws"]), log.send)
        for slot, (seq, sent_at) in first["hands"].items():
            a.hands[slot].seq, a.hands[slot].sent_at = seq, sent_at
        s.writers.recording = SimpleNamespace(frames=None, close=lambda: None)
        s.journal = v.journal = log
        problem = None
        try:
            while (kind := log.peek()) is not None:
                if kind == "k":
                    command, now = log.next("k")
                    s.control(command, now)
                else:
                    s._tick(lambda _: None)
        except Different as exc:
            problem = str(exc)
        finally:
            log.pipe.kill()
            log.pipe.stdout.close()
            log.pipe.wait()
            v.close()
    wanted = sum(r[0] == "s" for r in log.rows)
    return dict(identical=problem is None and log.end is not None, frames=log.frames,
                recordedFrames=sum(r[0] == "f" for r in log.rows), sentRows=log.rows_sent, recordedSentRows=wanted,
                lostFrames=sum(r[0] == "d" for r in log.rows), complete=log.end is not None, difference=problem)


def main():
    parser = argparse.ArgumentParser(description="Feed recorded frames back through the tracker and compare every row it sent.")
    parser.add_argument("recording", type=Path, help="A folder written by --record-frames")
    report = again(parser.parse_args().recording)
    print(json.dumps(report, indent=2))
    return 0 if report["identical"] else 1


if __name__ == "__main__":
    sys.exit(main())
