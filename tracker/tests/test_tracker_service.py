from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import signal
import socket
import sys
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab_tracker import service
from resectionlab_tracker.__main__ import main
from resectionlab_tracker.service import Service, Writers, encode


def options(path):
    return SimpleNamespace(sockets=path, output=path / "out", camera=None, width=1280,
                           height=720, fps=30, model=None, backend="vision", record_frames=False,
                           steering_revision=1, second_camera=None)


def listener(path):
    sock = socket.socket(socket.AF_UNIX)
    sock.bind(str(path))
    sock.settimeout(1)
    sock.listen()
    return sock


@pytest.mark.parametrize("args,revision", [([], 2), (["--steering-revision", "1"], 1), (["--steering-revision", "2"], 2)])
def test_cli_forwards_steering_revision_without_opening_a_camera(monkeypatch, args, revision):
    received = []
    monkeypatch.setattr(service, "run", lambda options, *unused: received.append(options))
    monkeypatch.setattr(sys, "argv", ["rl-tracker", "--backend", "vision", "--sockets", "sockets",
                                      "--output", "out", *args])
    main()
    assert received[0].steering_revision == revision


@pytest.mark.parametrize("args,expected", [
    ([], (1920, 1080, None)),
    (["--width", "1920", "--height", "1080"], (1920, 1080, None)),
    (["--width", "1280", "--height", "720"], (1280, 720, None)),
    (["--fps", "60"], (1920, 1080, 60)),
    (["--fps", "30"], (1920, 1080, 30)),
])
def test_cli_single_camera_capture_options(monkeypatch, args, expected):
    received = []
    monkeypatch.setattr(service, "run", lambda options, *unused: received.append(options))
    monkeypatch.setattr(sys, "argv", ["rl-tracker", "--backend", "vision", "--sockets", "sockets",
                                      "--output", "out", *args])
    main()
    settings = received[0]
    assert (settings.width, settings.height, settings.fps) == expected


@pytest.mark.parametrize("fps", ["0", "-1"])
def test_cli_rejects_nonpositive_frame_rates(monkeypatch, fps):
    monkeypatch.setattr(service, "run", lambda *args: pytest.fail("Unexpected service launch"))
    monkeypatch.setattr(sys, "argv", ["rl-tracker", "--backend", "vision", "--sockets", "sockets",
                                      "--output", "out", "--fps", fps])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2


def test_cli_stereo_and_measurements_are_opt_in(monkeypatch):
    from resectionlab_tracker import vision
    received = []
    monkeypatch.setattr(vision, "StereoVision", object, raising=False)
    monkeypatch.setattr(service, "run", lambda *args: received.append(args))
    argv = ["rl-tracker", "--backend", "vision", "--sockets", "sockets", "--output", "out",
            "--second-camera", "Desk B", "--measurements", "capture.jsonl"]
    monkeypatch.setattr(sys, "argv", argv)
    main()
    assert received[0][0].camera is None
    assert received[0][0].second_camera == "Desk B"
    assert (received[0][0].width, received[0][0].height, received[0][0].fps) == (1280, 720, 30)
    assert received[0][0].measurements == Path("capture.jsonl")
    assert received[0][-1] is object
    argv.extend(["--camera", "Desk B"])
    with pytest.raises(SystemExit):
        main()
    assert len(received) == 1


def test_termination_unwinds_service_and_restores_previous_handler(monkeypatch):
    previous = signal.getsignal(signal.SIGTERM)
    closed = []

    def run(*args):
        try:
            signal.getsignal(signal.SIGTERM)(signal.SIGTERM, None)
        finally:
            closed.append(True)

    monkeypatch.setattr(service, "run", run)
    monkeypatch.setattr(sys, "argv", ["rl-tracker", "--backend", "vision", "--sockets", "sockets",
                                      "--output", "out"])
    main()
    assert closed == [True]
    assert signal.getsignal(signal.SIGTERM) == previous


def test_stereo_consumes_only_the_pair_and_records_secondary_brackets_once(tmp_path, monkeypatch):
    from resectionlab_tracker.stereo import StereoFrames

    settings = options(tmp_path)
    settings.second_camera = "Desk B"
    settings.record_frames = True
    settings.measurements = tmp_path / "trace.jsonl"
    clock = [2000]
    monkeypatch.setattr(service, "epoch_ms", lambda: clock[0])
    closed = []
    opened = []

    class Camera:
        def __init__(self, name, size, fps):
            self.name, self.serial, self.size, self.fps = name, name, size, fps
            opened.append(name)
            self.times = iter([1970, None, 2000, None, 2020, 2040] if name == "Desk A"
                              else [1960, 1980, 1990, 2010, 2030, 2050])

        def latest(self):
            at = next(self.times)
            if at is None:
                return None
            return at, np.full((2, 3, 3), 10 if self.name == "Desk A" else 20, dtype=np.uint8)

        def close(self):
            closed.append(self.name)

    class Stereo:
        def __init__(self, directory, first, second, model, backend):
            assert first.name == "Desk A" and second.name == "Desk B"
            self.calibration = dict(step="check", state="passed", message="Ready")
            self.frames = StereoFrames(first, second)

        def latest(self):
            return self.frames.latest()

        def process(self, at, pair):
            pen = dict(pen="A", position=[1, 2, 3], quaternion=[0, 0, 0, 1])
            return dict(hands=[], pens={"right": pen}, calibration=self.calibration,
                        stereo=dict(skewMs=1, triangulated=["A"], pairedHands=[]))

        def close(self):
            closed.append("vision")

    tracker = Service(settings, lambda: ["Desk A", "Desk B"], Camera, None, Stereo)
    assert tracker.tick()["cameras"] == ["Desk A"]
    assert not opened
    tracker.control(dict(kind="camera", name="Desk A"), 1900)
    assert opened == ["Desk A", "Desk B"]
    tracker.control(dict(kind="clutch", enabled=False), 1900)
    tracker.control(dict(kind="record", enabled=True), 1900)
    directory = tracker.writers.recording.frames
    sent = []
    tracker.adapter.send = lambda slot, row: sent.append(row) or "anchored"
    for at in (1970, 2000, 2020):
        if at < 2020:
            clock[0] = at
            assert tracker.tick() is None
        clock[0] = at + 10
        status = tracker.tick()
        assert status["epochMs"] == at
        assert status["camera"] == "Desk A"
        assert "stereo" not in status
    assert sent[0]["epochMs"] == 1970 and sent[0]["kind"] == "take"
    clock[0] = 2200
    stopped = tracker.tick()
    assert stopped["epochMs"] == 2200 and not stopped["pens"]
    assert sent[-1]["kind"] == "end"
    tracker.close()
    assert closed == ["vision", "Desk B", "Desk A"]
    assert sorted(p.name for p in directory.glob("*.npy")) == [
        "1970.000.npy", "2000.000.npy", "2020.000.npy", "second-1960.000.npy",
        "second-1980.000.npy", "second-1990.000.npy", "second-2010.000.npy", "second-2030.000.npy"]
    assert np.load(directory / "second-2010.000.npy")[0, 0, 0] == 20
    trace = [json.loads(line) for line in settings.measurements.read_text().splitlines()]
    assert [row["epochMs"] for row in trace] == [1970, 2000, 2020]
    assert all(row["skewMs"] == 1 for row in trace)


@pytest.mark.parametrize("failure", ["duplicate", "serial", "size", "rate", "open", "vision", "process"])
def test_stereo_setup_and_processing_errors_close_all_open_cameras(tmp_path, failure):
    settings = options(tmp_path)
    settings.second_camera = "Desk B"
    opened, closed = [], []

    class Camera:
        def __init__(self, name, size, fps):
            if name == "Desk B" and failure == "open":
                raise ValueError("Device unavailable")
            self.name = name
            self.serial = "same" if failure == "serial" else name
            self.size = (640, 480) if name == "Desk B" and failure == "size" else size
            self.fps = 60 if name == "Desk B" and failure == "rate" else fps
            opened.append(name)

        def close(self):
            closed.append(self.name)

    class Stereo:
        def __init__(self, *args):
            if failure == "vision":
                raise ValueError("Bad calibration")
            self.calibration = dict(step="camera", state="passed", message="Ready")

        def latest(self):
            raise RuntimeError("Second camera lost")

        def close(self):
            closed.append("vision")

    tracker = Service(settings, lambda: ["Desk A", "Desk B"], Camera, None, Stereo)
    command = dict(kind="camera", name="Desk B" if failure == "duplicate" else "Desk A")
    if failure == "process":
        tracker.control(command, 1000)
        assert tracker.tick()["error"] == "Second camera lost"
        assert closed.pop(0) == "vision"
    else:
        with pytest.raises(ValueError):
            tracker.control(command, 1000)
    assert tracker.camera is None and tracker.secondary is None and tracker.vision is None
    assert closed == opened[::-1]
    assert tracker.calibration["state"] == "failed"
    tracker.close()


@pytest.fixture
def sockets():
    with TemporaryDirectory(dir="/tmp") as directory:
        yield Path(directory)


def test_service_connects_to_existing_socket_and_reclutches_after_disconnect(sockets, monkeypatch):
    states = []
    original = Service.serve

    def inspect(self, peer):
        states.append(self.adapter.clutched)
        original(self, peer)
        states.append(self.adapter.clutched)

    monkeypatch.setattr(Service, "serve", inspect)
    path = sockets / "hands.sock"
    server = None
    ready = Event()

    def retry(delay):
        nonlocal server
        if not server:
            server = listener(path)
            ready.set()
        elif len(states) == 4:
            raise KeyboardInterrupt()

    monkeypatch.setattr(service.time, "sleep", retry)
    with ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(service.run, options(sockets), lambda: ["Desk"], None, None)
        assert ready.wait(1)
        for _ in range(2):
            with server.accept()[0] as peer:
                peer.settimeout(1)
                frame = json.loads(peer.recv(4096))
                assert frame["camera"] is None and frame["cameras"] == ["Desk"]
                assert frame["calibration"]["step"] == "camera"
                peer.sendall(encode(dict(kind="clutch", enabled=False)))
                assert json.loads(peer.recv(4096))["v"] == 1
        with pytest.raises(KeyboardInterrupt):
            task.result(timeout=1)
    assert states == [True, False, True, False]
    assert path.exists()
    server.close()


def test_writer_drops_stale_data_and_rejects_mismatched_receipts(sockets, monkeypatch):
    monkeypatch.setattr(service, "epoch_ms", lambda: 1000)
    writer = Writers(sockets)
    with listener(sockets / "left.sock") as server, ThreadPoolExecutor(max_workers=1) as pool:
        row = dict(v=2, seq=1, kind="end", epochMs=879)
        assert writer.send("left", row) == "unavailable"
        assert not writer.sockets
        row["epochMs"] = 880
        result = pool.submit(writer.send, "left", row)
        with server.accept()[0] as peer:
            assert json.loads(peer.recv(1024)) == row
            peer.sendall(encode(dict(seq=2, status="ended")))
            assert result.result(timeout=1) == "unavailable"
        assert not writer.sockets


def test_camera_gates_steering_and_discovery_is_cached(tmp_path, monkeypatch):
    names = []
    clock = [2000]
    monkeypatch.setattr(service, "epoch_ms", lambda: clock[0])

    class Camera:
        def __init__(self, name, size, fps):
            self.name = name
            self.closed = False

        def latest(self):
            return clock[0], None

        def close(self):
            self.closed = True

    class Vision:
        def __init__(self, *args):
            self.calibration = dict(step="camera", state="passed", message="Camera ready")

        def calibrate(self, step):
            self.calibration = dict(step=step, state="passed", message="Done")

        def process(self, at, image):
            pen = dict(pen="A", position=[1, 2, 3], quaternion=[0, 0, 0, 1])
            return dict(hands=[], pens={"right": pen}, calibration=self.calibration)

        def close(self):
            pass

    def cameras():
        names.append("Desk")
        return ["Desk"]

    tracker = Service(options(tmp_path), cameras, Camera, Vision)
    sent = []
    tracker.adapter.send = lambda slot, row: sent.append(row) or "anchored"
    tracker.control(dict(kind="clutch", enabled=False), 2000)
    assert tracker.tick()["camera"] is None
    tracker.control(dict(kind="camera", name="Desk"), 2000)
    assert not tracker.tick()["pens"]
    assert not sent
    tracker.control(dict(kind="calibrate", step="check"), 2000)
    tracker.control(dict(kind="jaw", slot="left", maxMm=6), 2000)
    assert tracker.adapter.jaws["left"] == 6
    tracker.control(dict(kind="jaw", slot="left", maxMm=None), 2000)
    assert tracker.adapter.jaws["left"] is None
    clock[0] += 20
    assert tracker.tick()["pens"]["right"]["pen"] == "A"
    assert sent[0]["kind"] == "take"
    assert len(names) == 1
    tracker.control(dict(kind="clutch", enabled=True), 2020)
    assert sent[-1]["kind"] == "end"
    camera = tracker.camera
    tracker.close()
    assert camera.closed


def test_single_pen_command_updates_the_ready_status(tmp_path):
    tracker = Service(options(tmp_path), lambda: [], None, None)
    command = dict(kind="singlePen")
    with pytest.raises(ValueError, match="camera"):
        tracker.control(command, 1000)
    with pytest.raises(ValueError, match="Unexpected"):
        tracker.control(dict(command, pen="B"), 1000)
    setup = SimpleNamespace(calibration=dict(step="tips", state="busy"))
    setup.single_pen = lambda: setup.calibration.update(step="check", state="passed", tipMm={"A": .8})
    tracker.vision = SimpleNamespace(setup=setup, calibration=setup.calibration)
    tracker.control(command, 1001)
    assert tracker.ready() and tracker.status(1001)["calibration"]["tipMm"] == {"A": .8}
    tracker.close()


def test_cursor_delivery_precedes_socket_waits_but_not_loss_cancellation(tmp_path, monkeypatch):
    clock = [1080]
    monkeypatch.setattr(service, "epoch_ms", lambda: clock[0])
    settings = options(tmp_path)
    settings.measurements = tmp_path / "camera.jsonl"
    tracker = Service(settings, lambda: [], None, None)
    ready = dict(step="check", state="passed", message="Ready")
    pen = dict(pen="A", position=[0, 0, 20], quaternion=[0, 0, 0, 1])
    pens = {"right": pen}
    tracker.camera = SimpleNamespace(name="Desk", latest=lambda: (clock[0] - 80, None))
    tracker.vision = SimpleNamespace(process=lambda *args: dict(hands=[], pens=pens, calibration=ready))
    tracker.control(dict(kind="clutch", enabled=False), 990)
    seen = []

    def send(slot, row):
        clock[0] += 20
        seen.append(row["kind"])
        return "anchored" if row["kind"] == "take" else "unchanged"

    tracker.adapter.send = send
    assert tracker.tick(lambda frame: seen.append(frame["epochMs"])) is None
    assert seen == [1000, "take"]
    pens = {}
    stopped = tracker.tick(lambda frame: pytest.fail("Await cancellation first"))
    assert seen[-1] == "sample" and stopped["pens"] == {}
    # Slow delivery must not cause stale motion on a new observation.
    pens = {"right": pen}
    clock[0] += 40
    tracker.tick(lambda frame: clock.__setitem__(0, clock[0] + 30))
    assert seen == [1000, "take", "sample", "end"]
    tracker.close()
    from resectionlab_tracker.measurements import summary
    rows = [json.loads(line) for line in settings.measurements.read_text().splitlines()]
    assert [r.get("penAgeAtAdapterMs") for r in rows] == [80, None, 110]
    assert summary(rows)["penAgeAtAdapterMs"] == dict(frames=2, p50=95, p95=108.5, overLimit=1)


def test_waiting_frame_gets_freshness_check_before_expiring_camera(tmp_path, monkeypatch):
    clock = [1055]
    monkeypatch.setattr(service, "epoch_ms", lambda: clock[0])
    frames = iter([(1000, None), (1050, None), (1100, None), None])
    ready = dict(step="check", state="passed", message="Ready")

    def process(at, image):
        clock[0] = at + 85
        pen = dict(pen="A", position=[(at - 1000) / 20, 0, 0], quaternion=[0, 0, 0, 1])
        return dict(hands=[], pens={"right": pen}, calibration=ready)

    tracker = Service(options(tmp_path), lambda: [], None, None)
    tracker.camera = SimpleNamespace(name="Desk", latest=lambda: next(frames))
    tracker.vision = SimpleNamespace(process=process)
    sent = []
    tracker.adapter.send = lambda slot, row: sent.append(row) or {
        "take": "anchored", "sample": "steered", "end": "ended"}[row["kind"]]
    tracker.control(dict(kind="clutch", enabled=False), 950)
    tracker.tick()
    tracker.control(dict(kind="apply", slot="right", enabled=True), 1090)
    for received in (1105, 1155):
        clock[0] = received
        tracker.tick()
    assert [r["kind"] for r in sent] == ["take", "sample", "sample"]
    assert sent[-1]["active"] and sent[-1]["position"] == [5, 0, 0]
    clock[0] = 1201
    assert tracker.tick()["pens"] == {}
    assert sent[-1]["kind"] == "end"
    tracker.close()


def test_recording_and_replay_run_without_camera_and_restart_neutral(sockets, monkeypatch):
    clock = [1000]
    monkeypatch.setattr(service, "epoch_ms", lambda: clock[0])
    tracker = Service(options(sockets), lambda: [], None, None)
    tracker.calibration = dict(step="check", state="passed", message="Done")
    pen = {"left": dict(pen="B", position=[0, 0, 0], quaternion=[0, 0, 0, 1])}
    sent = []

    def receive():
        for _ in range(2):
            with server.accept()[0] as client:
                client.settimeout(1)
                with client.makefile("rb") as stream:
                    for line in stream:
                        row = json.loads(line)
                        sent.append(row)
                        status = {"take": "anchored", "sample": "steered", "end": "ended"}[row["kind"]]
                        client.sendall(encode(dict(seq=row["seq"], status=status)))

    with listener(sockets / "left.sock") as server, ThreadPoolExecutor(max_workers=1) as pool:
        task = pool.submit(receive)
        tracker.control(dict(kind="clutch", enabled=False), 1000)
        tracker.control(dict(kind="record", enabled=True), 1000)
        tracker.adapter.frame(1000, pen, 1000)
        tracker.control(dict(kind="apply", enabled=True, slot="left"), 1001)
        clock[0] = 1020
        tracker.adapter.frame(1020, pen, 1020)
        clock[0] = 1040
        tracker.control(dict(kind="record", enabled=False), 1040)
        tracker.control(dict(kind="replay", enabled=True), 1040)
        assert tracker.tick()["replaying"]
        clock[0] = 1060
        tracker.tick()
        clock[0] = 1080
        assert not tracker.tick()["replaying"]
        task.result(timeout=1)
    assert [row["kind"] for row in sent] == ["take", "sample", "end"] * 2
    assert not sent[0]["active"] and sent[1]["active"] and not sent[3]["active"]
    assert sent[4]["active"]
    assert [row["epochMs"] for row in sent] == [1000, 1020, 1040, 1040, 1060, 1080]
    tracker.close()


@pytest.mark.parametrize("command", [
    dict(kind="apply", slot="right", enabled=1),
    dict(kind="action", slot="other", action="extract"),
    dict(kind="scale", scale=0),
    dict(kind="record", enabled=True, path="/tmp/file"),
    dict(kind="camera", name=""),
    dict(kind="jaw", slot="left", maxMm=-1),
    dict(kind="jaw", slot="left", maxMm=13),
    dict(kind="jaw", slot="left", maxMm=True),
    dict(kind="jaw", slot="left", maxMm=float("inf")),
])
def test_invalid_control_rejected_before_side_effects(command):
    with pytest.raises(ValueError):
        service.validate(command)


def test_withdrawn_second_hand_does_not_poison_recording(sockets, monkeypatch):
    from resectionlab_tracker.replay import read_rows
    monkeypatch.setattr(service, "epoch_ms", lambda: 1050)
    writer = Writers(sockets)
    writer.round_trips = []
    writer.recording = recording = service.Recording(sockets)
    pose = dict(position=[0, 0, 0], quaternion=[0, 0, 0, 1], active=False,
                jawOpeningMm=None, frame="desk", scale=3, speedMmPerSecond=15)
    for slot, status in [("left", "not-visible"), ("right", "anchored")]:
        sock, peer = socket.socketpair()
        writer.sockets[slot] = sock
        with peer:
            peer.sendall(encode(dict(seq=1, status=status)))
            writer.send(slot, dict(v=2, kind="take", seq=1, epochMs=1000, **pose))
            if slot == "right":
                peer.sendall(encode(dict(seq=2, status="ended")))
                writer.send(slot, dict(v=2, kind="end", seq=2, epochMs=1050))
    writer.close()
    recording.close()
    assert [r["slot"] for r in read_rows(recording.path)] == ["right", "right"]
    assert len(recording.path.with_suffix(".wire").read_text().splitlines()) == 3
    assert len(writer.round_trips) == 3 and all(ms >= 0 for ms in writer.round_trips)


def test_add_pen_halts_live_input_and_never_interrupts_record_or_replay(tmp_path):
    tracker = Service(options(tmp_path), lambda: [], None, None)
    command = dict(kind="addPen")
    with pytest.raises(ValueError, match="camera"):
        tracker.control(command, 1000)
    with pytest.raises(ValueError, match="Unexpected"):
        tracker.control(dict(command, pen="B"), 1000)
    setup = SimpleNamespace(calibration=dict(step="check", state="passed", tipMm={"A": .8}))
    setup.add_pen = lambda: setup.calibration.update(step="tips", state="busy", touch={"pen": "B"})
    tracker.vision = SimpleNamespace(setup=setup, calibration=setup.calibration)
    tracker.calibration = setup.calibration
    tracker.pens = {"right": {"pen": "A"}}
    for owner, key in [(tracker, "replay"), (tracker.writers, "recording")]:
        token = object()
        setattr(owner, key, token)
        with pytest.raises(ValueError, match="recording or replay"):
            tracker.control(command, 1001)
        assert getattr(owner, key) is token and tracker.ready()
        setattr(owner, key, None)
    tracker.control(command, 1002)
    assert not tracker.ready() and not tracker.pens
    assert tracker.status(1002)["calibration"]["touch"] == {"pen": "B"}
    tracker.close()
