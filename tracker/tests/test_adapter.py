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
