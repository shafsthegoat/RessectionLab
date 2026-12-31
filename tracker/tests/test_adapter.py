import math

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from resectionlab_tracker.adapter import Adapter


def pen(x=0, angle=0, name="A", sign=1):
    q = Rotation.from_euler("z", angle, degrees=True).as_quat()
    return dict(position=[x, 0, 0], quaternion=(sign * q).tolist(), pen=name)


@pytest.fixture
def stream():
    rows = []

    def send(slot, row):
        rows.append(dict(row, slot=slot))
        return {"take": "anchored", "sample": "steered", "end": "ended"}[row["kind"]]

    adapter = Adapter(send)
    adapter.clutch(False, 0)
    return adapter, rows


def test_fifty_hz_uses_bracketed_interpolation_without_extrapolation(stream):
    adapter, rows = stream
    for at in [0, 33, 67, 99, 100]:
        adapter.frame(at, {"right": pen(at / 10, at / 2, sign=-1 if at == 33 else 1)}, at)
        assert rows[-1]["epochMs"] <= at
    assert [row["epochMs"] for row in rows] == [0, 20, 40, 60, 80, 100]
    assert [row["position"][0] for row in rows] == pytest.approx([0, 2, 4, 6, 8, 10])
    turns = Rotation.from_quat([row["quaternion"] for row in rows]).as_rotvec()
    assert np.rad2deg(turns[:, 2]) == pytest.approx([0, 10, 20, 30, 40, 50])
    assert rows[0]["scale"] == 3 and rows[0]["speedMmPerSecond"] == 15
    assert rows[0]["frame"] == "desk" and rows[0]["active"] is False
    assert all("scale" not in row for row in rows[1:])


@pytest.mark.parametrize("paths,requested,expected", [
    ("", 1, {"speedMmPerSecond": 15}),
    ("native-steering-10", 2, {"steeringRevision": 2, "speedMmPerSecond": 60}),
    ("other, native-steering-1 ", 2, {"speedMmPerSecond": 15}),
])
def test_steering_revision_applies_only_to_neutral_takes(monkeypatch, paths, requested, expected):
    monkeypatch.setenv("RESECTIONLAB_REFERENCE_PATHS", paths)
    rows = []
    adapter = Adapter(lambda slot, row: rows.append(row) or "anchored", steering_revision=requested)
    adapter.clutch(False, 0)
    adapter.frame(0, {"right": pen()}, 0)
    adapter.frame(20, {"right": pen()}, 20)
    adapter.stop(40)
    fields = {"steeringRevision", "speedMmPerSecond"}
    assert {k: v for k, v in rows[0].items() if k in fields} == expected
    assert all(not fields.intersection(row) for row in rows[1:])


def test_clamp_each_step_of_large_translation_and_rotation(stream):
    adapter, rows = stream
    adapter.frame(0, {"right": pen()}, 0)
    adapter.frame(80, {"right": pen(100, 100)}, 80)
    assert [row["position"][0] for row in rows] == pytest.approx([0, 3, 6, 9, 12])
    rotations = Rotation.from_quat([row["quaternion"] for row in rows])
    assert (rotations[1:] * rotations[:-1].inv()).magnitude() == pytest.approx([math.radians(15)] * 4)


def test_clutch_loss_and_pen_change_permit_only_a_fresh_press(stream):
    adapter, rows = stream
    both = {"left": pen(name="B"), "right": pen()}
    adapter.frame(0, both, 0)
    adapter.apply("right", True, 1)
    adapter.frame(20, both, 20)
    assert rows[-1]["active"]
    adapter.frame(40, {"left": pen(name="B")}, 40)
    assert [row["slot"] for row in rows[-2:]] == ["right", "left"]
    assert not rows[-2]["active"]
    adapter.frame(60, both, 60)
    assert [row["kind"] for row in rows if row["slot"] == "right"][-2:] == ["end", "take"]
    adapter.frame(80, both, 80)
    assert not rows[-1]["active"]
    adapter.clutch(True, 90)
    assert [row["kind"] for row in rows[-2:]] == ["end", "end"]
    adapter.apply("left", True, 95)
    adapter.frame(100, both, 100)
    assert rows[-1]["kind"] == "end"
    adapter.clutch(False, 110)
    adapter.frame(120, both, 120)
    assert all(row["kind"] == "take" and not row["active"] for row in rows[-2:])
    adapter.frame(140, {"right": pen(name="B")}, 140)
    assert [row["kind"] for row in rows[-2:]] == ["end", "take"]
    assert not rows[-1]["active"]


def test_missing_frames_expire_after_100_ms_and_old_frames_cannot_restart(stream):
    adapter, rows = stream
    adapter.frame(1, {"right": pen()}, 1)
    adapter.expire(101)
    assert len(rows) == 1
    adapter.expire(102)
    assert rows[-1] == dict(v=2, slot="right", seq=2, epochMs=102, kind="end")
    adapter.frame(101, {"right": pen()}, 103)
    adapter.frame(102, {"right": pen()}, 203)
    assert len(rows) == 2
    adapter.frame(200, {"right": pen()}, 210)
    assert rows[-1]["kind"] == "take"


def test_delayed_fresh_captures_keep_one_take_and_space_follows_motion(stream):
    adapter, rows = stream
    # At 30 Hz with 85 ms latency the previous capture is already over
    # 100 ms old, even though both the camera and inference are continuous.
    adapter.frame(0, {"right": pen()}, 85)
    adapter.apply("right", True, 90)
    for at, lag in [(33, 87), (67, 86), (117, 94), (150, 83), (183, 92)]:
        adapter.frame(at, {"right": pen(at / 20)}, at + lag)
    assert [r["kind"] for r in rows] == ["take"] + ["sample"] * 5
    assert [r["epochMs"] for r in rows] == [0, 33, 67, 117, 150, 183]
    assert [r["position"][0] for r in rows] == pytest.approx([0, 1.65, 3.35, 5.85, 7.5, 9.15])
    assert [r["active"] for r in rows] == [False, False, False, True, True, True]
    adapter.apply("right", False, 276)
    assert not rows[-1]["active"] and rows[-1]["position"] == rows[-2]["position"]


def test_delayed_steering_respects_caps_and_reanchors_after_stale_frame(stream):
    adapter, rows = stream
    adapter.frame(0, {"right": pen()}, 87)
    adapter.apply("right", True, 88)
    for at in [33, 67, 117]:
        adapter.frame(at, {"right": pen(99, 90)}, at + 90)
    assert [r["position"][0] for r in rows] == pytest.approx([0, 3, 6, 9])
    turns = Rotation.from_quat([r["quaternion"] for r in rows]).magnitude()
    assert np.rad2deg(turns) == pytest.approx([0, 15, 30, 45])
    assert rows[-1]["active"]
    adapter.frame(150, {"right": pen(110)}, 251)
    assert rows[-1]["kind"] == "end"
    adapter.frame(183, {"right": pen(120)}, 270)
    assert rows[-1]["kind"] == "end"
    adapter.frame(267, {"right": pen(150)}, 350)
    assert rows[-1]["kind"] == "take" and not rows[-1]["active"]


@pytest.mark.parametrize("at,now", [(101, 160), (80, 175)])
def test_gap_in_capture_or_processing_requires_neutral_take(stream, at, now):
    adapter, rows = stream
    adapter.frame(0, {"right": pen()}, 70)
    adapter.apply("right", True, 71)
    adapter.frame(at, {"right": pen(20)}, now)
    assert [r["kind"] for r in rows] == ["take", "end", "take"]
    assert not rows[-1]["active"]


def test_missing_marker_cancels_an_unpowered_move_without_drift(stream):
    adapter, rows = stream
    adapter.frame(0, {"right": pen()}, 0)
    adapter.frame(20, {"right": pen(18)}, 20)
    adapter.frame(40, {}, 40)
    adapter.frame(60, {}, 60)
    assert [r["position"][0] for r in rows] == [0, 3, 3]
    assert not rows[-1]["active"]
    adapter.frame(80, {"right": pen(60)}, 80)
    assert [r["kind"] for r in rows[-2:]] == ["end", "take"]


def test_controls_apply_once_never_power_a_prepress_sample_and_release_immediately(stream):
    adapter, rows = stream
    right = {"right": pen()}
    adapter.frame(0, right, 0)
    adapter.action("right", "take", 5)
    adapter.frame(40, right, 40)
    assert rows[1]["action"] == "take" and not rows[1]["active"]
    assert "action" not in rows[2]
    adapter.apply("right", True, 65)
    adapter.action("right", "extract", 66)
    adapter.frame(80, right, 80)
    assert not rows[-2]["active"] and rows[-1]["active"]
    assert "action" not in rows[-1]
    adapter.apply("right", False, 81)
    assert rows[-1]["epochMs"] == 81 and not rows[-1]["active"]
    adapter.set_scale(1.5, 85)
    adapter.frame(100, right, 100)
    assert rows[-1]["kind"] == "take" and rows[-1]["scale"] == 1.5


def test_refused_sample_stops_and_requires_a_fresh_neutral_take(stream):
    adapter, rows = stream
    right = {"right": pen()}
    adapter.frame(0, right, 0)
    adapter.apply("right", True, 1)
    send = adapter.send
    adapter.send = lambda slot, row: "gap" if row["kind"] == "sample" else send(slot, row)
    adapter.frame(60, right, 60)
    assert rows[-1]["kind"] == "end"
    adapter.send = send
    adapter.frame(80, right, 80)
    adapter.frame(100, right, 100)
    assert rows[-2]["kind"] == "take" and not rows[-1]["active"]


def bare(gap, wrist=0, confidence=.9):
    points = [[wrist, 0, 0] for _ in range(21)]
    points[9] = [wrist, 100, 0]
    points[4] = [wrist, 0, gap]
    return [dict(slot="left", confidence=confidence, landmarks=points)]


def test_bare_left_hand_moves_only_jaw_with_no_automatic_actions(stream):
    adapter, rows = stream
    adapter.set_jaw("left", 10, 0)
    for at in range(0, 101, 20):
        adapter.frame(at, {}, at, hands=bare(9, wrist=at))
    assert rows[0]["kind"] == "take" and rows[0]["jawOpeningMm"] is None
    assert all(r["position"] == [0, 0, 0] and not r["active"] and "action" not in r for r in rows)
    assert [r["jawOpeningMm"] for r in rows if r["jawOpeningMm"] is not None] == [3, 3]
    adapter.frame(120, {}, 120, hands=bare(60))
    adapter.frame(140, {}, 140, hands=bare(60, confidence=.3))
    adapter.frame(160, {}, 160, hands=bare(60))
    for at in [220, 300, 380]:
        adapter.frame(at, {}, at, hands=bare(60))
    assert all(r.get("jawOpeningMm") is None for r in rows if r["epochMs"] >= 140)
    adapter.set_jaw("left", None, 400)
    assert rows[-1]["kind"] == "end"
    adapter.frame(420, {}, 420, hands=bare(6))
    assert rows[-1]["kind"] == "end"


def test_bare_hand_can_control_jawed_right_pen_but_not_while_holding_a_pen(stream):
    adapter, rows = stream
    adapter.set_jaw("right", 5, 0)
    for at in (0, 33, 66, 99, 132, 165):
        adapter.frame(at, {"right": pen(at / 10)}, at, hands=bare(24 if at < 132 else 3))
    assert [(r["epochMs"], r["jawOpeningMm"]) for r in rows if r["jawOpeningMm"] is not None] == [
        (100, 5), (120, 5), (140, 1), (160, 1)]
    assert all(r["slot"] == "right" for r in rows)
    for at in (200, 240, 280, 320):
        adapter.frame(at, {"right": pen(), "left": pen(name="B")}, at, hands=bare(0))
    assert all(r.get("jawOpeningMm") is None for r in rows if r["epochMs"] >= 200)


def test_pinch_keeps_sending_targets_for_single_tick_jaw_increments(stream):
    adapter, rows = stream
    adapter.set_jaw("left", 6, 0)
    for at in range(0, 401, 20):
        adapter.frame(at, {}, at, hands=bare(0 if at < 100 else 60))
    samples = [r for r in rows if r["kind"] == "sample"]
    assert all(r["jawOpeningMm"] == 0 for r in samples if 80 <= r["epochMs"] < 260)
    assert all(r["jawOpeningMm"] == 6 for r in samples if r["epochMs"] >= 260)
    adapter.frame(420, {}, 420, hands=bare(60, confidence=.2))
    adapter.frame(440, {}, 440, hands=bare(60))
    adapter.frame(460, {}, 460, hands=bare(60))
    assert rows[-1]["jawOpeningMm"] is None


def test_five_minute_hold_with_jitter_and_dropouts_has_no_false_release(stream):
    adapter, rows = stream
    adapter.set_jaw("left", 6, 0)
    rng = np.random.default_rng(13)
    for at in range(0, 300_000, 20):
        # Short spikes and gaps should never commit an opening.
        phase = at % 6000
        gap = 50 if 3000 <= phase < 3100 else max(0, rng.normal(.6, .25))
        fingers = [] if 4400 <= phase < 4540 else bare(gap)
        adapter.frame(at, {}, at, hands=fingers)
    targets = [r["jawOpeningMm"] for r in rows if r.get("jawOpeningMm") is not None]
    assert len(targets) > 12_000
    assert max(targets) < .5
    assert not any(r.get("active") or r.get("action") for r in rows)


def test_visible_tray_pen_ends_immediately_without_reanchoring_on_the_tray(stream):
    adapter, rows = stream
    adapter.set_jaw("left", 6, 0)
    center = [120, 80, 0]
    active_pen = {"left": pen(name="B")}
    adapter.frame(0, active_pen, 0, center=center)
    parked = {"left": dict(pen(name="B"), position=[220, 155.01, 12])}
    for at in (20, 40, 60):
        adapter.frame(at, parked, at, center=center, hands=bare(5))
    assert [r["kind"] for r in rows] == ["take", "end"]
    assert rows[-1]["epochMs"] == 20
    adapter.frame(80, active_pen, 80, center=center)
    assert rows[-1]["kind"] == "take" and not rows[-1]["active"]
    for position in ([220, 155, 12], [220.1, 156, 12], [20, 156, 12.1]):
        adapter.frame(100, {"left": dict(pen(name="B"), position=position)}, 100, center=center)
        assert rows[-1]["kind"] != "end"


def test_desk_rest_ends_power_even_if_the_marker_is_still_by_a_wrist(stream):
    adapter, rows = stream
    center = [0, 0, 0]
    lifted = dict(pen(), position=[0, 0, 22])
    flat = dict(pen(), position=[0, 0, 6],
                quaternion=Rotation.from_euler("x", 90, degrees=True).as_quat().tolist())
    adapter.frame(0, {"right": lifted}, 0, center=center)
    assert rows[0]["pen"] == "A"
    adapter.apply("right", True, 1)
    adapter.frame(20, {"right": lifted}, 20, center=center)
    assert rows[-1]["active"]
    adapter.frame(40, {"right": flat}, 40, center=center)
    adapter.frame(60, {"right": flat}, 60, center=center)
    assert rows[-1]["kind"] == "end" and rows[-1]["epochMs"] == 40
    assert all("pen" not in row for row in rows[1:])
    adapter.frame(80, {"right": lifted}, 80, center=center)
    assert rows[-1]["pen"] == "A" and not rows[-1]["active"]
    adapter.frame(100, {"right": pen(name="B")}, 100, center=center)
    assert rows[-1]["pen"] == "B" and not rows[-1]["active"]


def test_fast_pen_sends_only_current_capture_and_replays_with_the_same_spacing(tmp_path, monkeypatch):
    from resectionlab_tracker.record import Recording
    from resectionlab_tracker.replay import read_rows

    monkeypatch.delenv("RESECTIONLAB_REFERENCE_PATHS", raising=False)
    recording = Recording(tmp_path)

    def send(slot, row):
        recording.append(slot, row)
        return {"take": "anchored", "sample": "steered", "end": "ended"}[row["kind"]]

    adapter = Adapter(send, steering_revision=2)
    adapter.clutch(False, 0)
    # Continuous 120 mm/s, then two jumps. A short exposure interval
    # cannot spend a full 20 ms step. A stall cannot accumulate >2 steps.
    times = [1000, 1033, 1066, 1082, 1150]
    for at, x in zip(times, (0, 3.96, 7.92, 50, 100)):
        adapter.frame(at, {"right": pen(x, x)}, at + 65)
    adapter.stop(1220)
    recording.close()
    rows = read_rows(recording.path)
    assert [r["epochMs"] for r in rows[:-1]] == times
    assert [r["position"][0] for r in rows[:-1]] == pytest.approx([0, 3.96, 7.92, 10.32, 16.32])
    turns = Rotation.from_quat([r["quaternion"] for r in rows[:-1]])
    assert np.rad2deg(turns.magnitude()) == pytest.approx([0, 3.96, 7.92, 19.92, 49.92])


def test_fast_pen_loss_cancels_immediately_and_reacquisition_is_neutral(stream, monkeypatch):
    monkeypatch.delenv("RESECTIONLAB_REFERENCE_PATHS", raising=False)
    original, rows = stream
    adapter = Adapter(original.send, steering_revision=2)
    adapter.clutch(False, 0)
    adapter.frame(1000, {"right": pen()}, 1060)
    adapter.apply("right", True, 1061)
    adapter.frame(1065, {"right": pen(3)}, 1125)
    adapter.frame(1080, {}, 1140)
    adapter.frame(1097, {"right": pen(4)}, 1157)
    assert [r["kind"] for r in rows] == ["take", "sample", "sample", "end", "take"]
    assert rows[1]["active"] and not rows[2]["active"] and not rows[-1]["active"]
    assert rows[1]["position"] == rows[2]["position"]
