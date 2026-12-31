"""Single-camera ownership. All generated poses are in desk millimetres."""
from threading import Event, get_ident
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab_tracker import service, vision
from resectionlab_tracker.hands import PenTie
from resectionlab_tracker.pens import Pose
from test_tracker_service import options


def wrist(slot="right", confidence=.95):
    return dict(slot=slot, landmarks=[[50., 25., 0.]]*21, confidence=confidence)


def observation(tie, at, hands, x=52., ambiguous=False, uncertain=False, turn=None):
    tip = dict(pen="A", position=[x, 25., 35.], quaternion=[0., 0., 0., 1.])
    raw = {"A": (np.array(tip["position"]), np.eye(3) if turn is None else turn)}
    return tie.resolve(at, hands, {"A": tip}, raw, None, {"A"} if ambiguous else set(), uncertain)


def test_only_positive_wrist_evidence_renews_the_tie():
    tie = PenTie()
    assert not observation(tie, 0, [])
    assert observation(tie, 10, [wrist()])
    for at in [60, 110, 160, 210, 260]:
        assert observation(tie, at, [])["right"]["pen"] == "A"
    assert not observation(tie, 261, [])
    assert not observation(tie, 262, [])
    assert observation(tie, 263, [wrist()])
    assert not observation(tie, 364, [])


@pytest.mark.parametrize("conflict", [
    dict(hands=[wrist("left")]), dict(hands=[wrist(), wrist("left")]),
    dict(hands=[], ambiguous=True), dict(hands=[], uncertain=True),
    dict(hands=[wrist(confidence=.2)]), dict(hands=[wrist(confidence=.65)]), dict(hands=[], x=70.),
    dict(hands=[], turn=np.diag([-1., -1., 1.])),
])
def test_no_retention_through_jump_transfer_or_doubt(conflict):
    tie = PenTie()
    assert observation(tie, 0, [wrist()])
    assert not observation(tie, 20, **conflict)
    assert not observation(tie, 40, [])
    assert set(observation(tie, 60, [wrist('left')])) == {'left'}


@pytest.fixture
def live(tmp_path, monkeypatch):
    clock = [1000]
    monkeypatch.setattr(service, 'epoch_ms', lambda: clock[0])
    settings = options(tmp_path)
    settings.steering_revision = 2
    settings.measurements = tmp_path / "camera.jsonl"
    s = service.Service(settings, lambda: [], None, None)
    m = SimpleNamespace(close=lambda: None, inference_ms=1., process=lambda *a: [wrist()])
    monkeypatch.setattr(vision, "Hands", lambda *args: m)
    s.camera = SimpleNamespace(name="Mock", serial="Mock", size=(64, 48))
    v = s.vision = vision.Vision(tmp_path, s.camera, None)
    s.resources.callback(v.close)
    v.setup.step = "check"
    v.setup.finish("Checked", center=[50., 25., 0.])
    v.setup.offsets = {"A": [0., 0., 0.]}
    v.pens.detect = lambda t, *args: {"A": Pose(np.eye(3), np.array([50.+(t-1000)/50, 25., 32.]))}
    s.calibration = v.setup.status
    s.control(dict(kind="clutch", enabled=False), 990)
    records = []
    thread = get_ident()
    def send(slot, row):
        assert get_ident() == thread
        records.append((slot, row))
        return "anchored" if row["kind"] == "take" else "steered"
    s.adapter.send = send

    def frame(i):
        clock[0] = 1000 + 20*i
        return s._process(clock[0], np.zeros((48, 64, 3), np.uint8))
    try:
        yield s, m, records, frame
    finally:
        s.close()


def test_every_other_detection_absent_keeps_one_stream_without_inventing_landmarks(live):
    s, model, records, frame = live
    for i in range(50):
        model.process = lambda *a: [] if i % 2 else [wrist()]
        result = frame(i)
        assert len(result["hands"]) == 1-i%2
        assert result["pens"]["right"]["pen"] == "A"
    assert [side for side, _ in records] == ["right"]*50
    assert [r["kind"] for _, r in records] == ["take"]+["sample"]*49
    assert records[-1][1]["position"][0] > records[0][1]["position"][0]+15
    assert not any(r["active"] for _, r in records)


def test_solved_marker_reaches_socket_before_slow_wrist_and_late_conflict_ends_take(live):
    s, model, records, frame = live
    frame(0)
    sent = Event()
    original = s.adapter.send
    def send(*args):
        reply = original(*args)
        sent.set()
        return reply
    def hands(*args):
        assert sent.wait(1), "marker blocked on hand inference"
        return [wrist('left')]
    s.adapter.send, model.process = send, hands
    assert not frame(1)["pens"]
    assert [(slot, r["kind"]) for slot, r in records] == [
        ("right", "take"), ("right", "sample"), ("right", "end")]
    model.process = lambda *args: []
    assert not frame(2)["pens"]


@pytest.mark.parametrize("reason", ["marker", "rest", "clutch", "release", "apply"])
def test_missing_or_released_pen_cannot_resume_on_cached_ownership(live, reason):
    s, model, records, frame = live
    frame(0)
    frame(1)
    original = s.vision.pens.detect
    if reason == 'marker':
        s.vision.pens.detect = lambda *args: {}
    elif reason == 'rest':
        s.vision.pens.detect = lambda *args: {"A": Pose(np.eye(3), np.array([50., 106., 3.]))}
    elif reason == 'clutch':
        s.control(dict(kind='clutch', enabled=True), 1021)
        assert records[-1][1]['kind'] == 'end'
        s.control(dict(kind='clutch', enabled=False), 1022)
    elif reason == 'release':
        s.control(dict(kind='action', action='release', slot='right'), 1021)
        assert records[-1][1]['action'] == 'release' and not records[-1][1]['active']
    else:
        s.control(dict(kind='apply', enabled=True, slot='right'), 1021)
        frame(2)
        assert records[-1][1]['active']
        s.control(dict(kind='apply', enabled=False, slot='right'), 1041)
        assert not records[-1][1]['active']
    model.process = lambda *args: []
    held = s.adapter.hands['right'].sent
    assert not frame(3)['pens']
    s.vision.pens.detect = original
    assert not frame(4)['pens']
    if held:
        assert records[-1][1]['position'] == held.position.tolist()
        assert not records[-1][1]['active'] and s.adapter.hands['right'].missing
    assert all(r['kind']!='take' for _, r in records[1:])


def test_missing_marker_stops_power_before_slow_hand_inference(live):
    s, model, records, frame = live
    frame(0)
    s.control(dict(kind="apply", enabled=True, slot="right"), 1001)
    frame(1)
    assert records[-1][1]["active"]
    cancelled = Event()
    original = s.adapter.send
    def send(slot, row):
        result = original(slot, row)
        if not row.get('active', True):
            cancelled.set()
        return result
    def hands(*args):
        assert cancelled.wait(1), "waiting on hand inference while power remains active"
        return [wrist()]
    s.vision.pens.detect = lambda *args: {}
    s.adapter.send, model.process = send, hands
    assert not frame(2)["pens"]
    assert len(records) == 3 and not records[-1][1]['active']


def test_delivery_time_counts_towards_the_wrist_lease(live, monkeypatch):
    s, model, records, frame = live
    frame(0)
    model.process = lambda *args: []
    for i in range(1, 12):
        assert frame(i)["pens"]
    # 240 ms since confirmation at capture. Still a fresh marker but the
    # wrist tie has expired at actual delivery. Only cancellation may pass.
    prior = records[-1][1]['position']
    monkeypatch.setattr(service, 'epoch_ms', lambda: 1251)
    assert not frame(12)["pens"]
    assert records[-1][1]['position'] == prior and s.adapter.hands['right'].missing
