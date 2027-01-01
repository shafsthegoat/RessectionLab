"""A recorded session, decided again from its own frames. Markers are rendered and really detected."""
import json
import shutil
import subprocess
import time
from types import SimpleNamespace

import cv2 as cv
import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from resectionlab_tracker import frames, service
from resectionlab_tracker.hands import Hands
from resectionlab_tracker.pens import CORNERS, Pose
from resectionlab_tracker.vision import Vision
from test_pens import folded_net, render_faces
from test_tracker_service import options

SIZE = (1920, 1080)
K = np.array([[1500., 0, 960], [0, 1500., 540], [0, 0, 1]])
pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")


def test_grey_survives_the_round_trip_through_colour():
    grey = np.arange(256, dtype=np.uint8).reshape(16, 16)
    np.testing.assert_array_equal(cv.cvtColor(cv.cvtColor(grey, cv.COLOR_GRAY2BGR), cv.COLOR_BGR2GRAY), grey)


def picture(i, noise):
    turn = Rotation.from_rotvec(np.array([.5, .62, -.12]) + [0, 0, .1*np.sin(i/9)]).as_rotvec()
    grey = render_faces(folded_net({}), [0, 1, 4], 0, turn, np.array([40*np.sin(i/12), 25*np.sin(i/7), 450.]), K, .8)
    bgr = cv.cvtColor(grey, cv.COLOR_GRAY2BGR).astype(np.int16)
    bgr[..., 2] += noise[i % len(noise)]                 # the colour channels differ, as a camera's do
    return np.clip(bgr, 0, 255).astype(np.uint8)


def session(folder, monkeypatch, *, count=70, record=True, at_start=False):
    """Press, lift, lose the wrist, lose the marker and stop, at the speed of the machine."""
    noise = np.random.default_rng(3).integers(-6, 7, (5, *SIZE[::-1]), np.int16)
    images = [picture(i, noise) for i in range(count)]
    to_desk = Pose(np.diag([1., -1., -1.]), np.array([100., 75., 500.]))
    sent = []

    def detect(at, bgr):
        i = detect.count = detect.count + 1
        time.sleep(.001 + .03*(i % 3 == 0))               # the wrist sometimes arrives after the marker
        if 30 <= i < 36:
            return []
        wrist = [.5 + .00001*i, .52, 0.]
        return [dict(slot="right", confidence=.93, landmarks=[wrist]*21)]
    detect.count = -1
    hands = Hands.__new__(Hands)
    hands.backend = SimpleNamespace(detect=detect, close=lambda: None)
    hands.restart()
    settings = options(folder)
    settings.record_frames, settings.steering_revision = record, 2
    settings.record_at_start = at_start
    s = service.Service(settings, lambda: [], None, None)
    pending = []
    s.camera = SimpleNamespace(name="Mock", serial="Mock", size=SIZE, latest=lambda: pending.pop() if pending else None)
    v = s.vision = Vision(folder, s.camera, None, hands=hands)
    s.resources.callback(v.close)
    v.setup.k, v.setup.distortion, v.setup.to_desk = K, np.zeros((5, 1)), to_desk
    v.setup.offsets, v.setup.step = {"A": np.array([0., 0., 130.])}, "check"
    v.setup.finish("Checked", center=None)
    s.calibration = v.setup.status

    def send(slot, row):
        sent.append((slot, row))
        return "anchored" if row["kind"] == "take" else "steered"
    monkeypatch.setattr(s.writers, "send", send)
    try:
        s.control(dict(kind="clutch", enabled=False), service.epoch_ms())
        if not at_start:
            s.control(dict(kind="record", enabled=True), service.epoch_ms())
        for i, image in enumerate(images):
            if i in (12, 20):
                s.control(dict(kind="apply", slot="right", enabled=i == 12), service.epoch_ms())
            if 45 <= i < 53:
                image = np.full_like(image, 215)
            pending.append((service.epoch_ms() - 8, image))
            s.tick(lambda _: None)
            for _ in range(3):
                s.tick(lambda _: None)
                time.sleep(.002)
            assert s.error is None
        assert s.writers.recording
        s.control(dict(kind="record", enabled=False), service.epoch_ms())
    finally:
        s.close()
    return sent


@pytest.fixture
def recorded(tmp_path, monkeypatch):
    sent = session(tmp_path, monkeypatch)
    folder, = (p.parent for p in (tmp_path / "out" / "recordings").glob("*/events.jsonl"))
    return folder, sent


def test_recorded_frames_reproduce_every_sent_row(recorded):
    folder, sent = recorded
    kinds = [row["kind"] for _, row in sent]
    assert kinds.count("take") >= 2 and "end" in kinds and any(row.get("active") for _, row in sent)
    rows = [json.loads(line) for line in (folder / "events.jsonl").open()]
    assert {row[1] for row in rows if row[0] == "e"} == {True, False}     # both orders of wrist and marker
    report = frames.again(folder)
    assert report == dict(identical=True, frames=70, recordedFrames=70, sentRows=len(sent), recordedSentRows=len(sent),
                          lostFrames=0, complete=True, difference=None)
    colour = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-show_entries", "stream=nb_read_packets",
                             "-of", "csv=p=0", str(folder / "colour.mkv")], capture_output=True, text=True)
    assert int(colour.stdout.strip().strip(",")) == 35


def test_a_recording_that_starts_itself_can_be_decided_again_in_its_own_folder(tmp_path, monkeypatch):
    sent = session(tmp_path, monkeypatch, count=25, record=tmp_path / "drive", at_start=True)
    folder, = (p.parent for p in (tmp_path / "drive").glob("*/events.jsonl"))
    # The tool had answered a take. The recording ends that stream and holds the pen's next take whole.
    assert [row["kind"] for _, row in sent][:3] == ["take", "end", "take"]
    report = frames.again(folder)
    assert report["identical"] and report["sentRows"] == len(sent) - 2


@pytest.mark.parametrize("change", ["hand", "clock", "order", "lost", "unfinished"])
def test_a_changed_or_partial_recording_is_reported(recorded, change):
    folder, _ = recorded
    path = folder / "events.jsonl"
    rows = [json.loads(line) for line in path.open()]
    if change == "hand":
        next(r for r in rows if r[0] == "h" and r[2])[2][0]["slot"] = "left"
    elif change == "clock":
        for r in rows[200:]:
            if r[0] == "t":
                r[1] += 500
    elif change == "order":
        next(r for r in rows if r[0] == "k")[1]["enabled"] = False
    elif change == "lost":
        next(r for r in rows[200:] if r[0] == "f")[0] = "d"
    else:
        rows = rows[:-1]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    report = frames.again(folder)
    assert not report["identical"] and (report["difference"] or not report["complete"])


def test_a_stalled_disk_loses_frames_openly_and_never_delays_the_tracker(tmp_path, monkeypatch):
    monkeypatch.setattr(frames, "WAITING", 2)
    write = frames.FrameLog._write

    def stalled(self):
        time.sleep(.6)
        write(self)
    monkeypatch.setattr(frames.FrameLog, "_write", stalled)
    plain = session(tmp_path / "plain", monkeypatch, count=12, record=False)
    started = time.perf_counter()
    assert session(tmp_path / "full", monkeypatch, count=12)
    folder, = (p.parent for p in (tmp_path / "full" / "out" / "recordings").glob("*/events.jsonl"))
    report = frames.again(folder)
    assert report["lostFrames"] and "lost" in report["difference"] and plain
    assert time.perf_counter() - started < 30


def test_recording_frames_needs_ffmpeg_before_it_starts(tmp_path, monkeypatch):
    monkeypatch.setattr(frames.shutil, "which", lambda _: None)
    with pytest.raises(ValueError, match="ffmpeg"):
        session(tmp_path, monkeypatch, count=1)
    assert not list(tmp_path.rglob("*.partial"))
