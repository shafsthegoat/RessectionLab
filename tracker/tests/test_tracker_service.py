from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace

import pytest

from resectionlab_tracker import service
from resectionlab_tracker.__main__ import main
from resectionlab_tracker.service import Service, Writers, encode


def options(path):
    return SimpleNamespace(sockets=path, output=path / "out", camera=None, width=1280,
                           height=720, fps=30, model=None, backend="vision", record_frames=False,
                           steering_revision=1)


def listener(path):
    sock = socket.socket(socket.AF_UNIX)
    sock.bind(str(path))
    sock.settimeout(1)
    sock.listen()
    return sock


@pytest.mark.parametrize("args,revision", [([], 1), (["--steering-revision", "2"], 2)])
def test_cli_forwards_steering_opt_in_without_opening_a_camera(monkeypatch, args, revision):
    received = []
    monkeypatch.setattr(service, "run", lambda options, *unused: received.append(options))
    monkeypatch.setattr(sys, "argv", ["rl-tracker", "--backend", "vision", "--sockets", "sockets",
                                      "--output", "out", *args])
    main()
    assert received[0].steering_revision == revision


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
