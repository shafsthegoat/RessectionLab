from pathlib import Path

import numpy as np
import pytest

from resectionlab_tracker.record import Recording
from resectionlab_tracker.replay import Replay, read_rows


def row(seq, at, kind):
    wire = dict(v=2, seq=seq, epochMs=at, kind=kind)
    if kind != "end":
        wire.update(position=[0, 0, 0], quaternion=[0, 0, 0, 1], active=False, jawOpeningMm=None)
    if kind == "take":
        wire.update(frame="desk", scale=3, speedMmPerSecond=15)
    return wire


def test_recording_reorders_late_acquisitions_and_replay_preserves_spacing(tmp_path):
    record = Recording(tmp_path, frames=True)
    image = np.arange(48, dtype=np.uint8).reshape(4, 4, 3)
    record.frame(1000, image)
    assert np.array_equal(np.load(record.frames / "1000.000.npy"), image)
    record.append("right", row(1, 1000, "take"))
    record.append("left", row(1, 1010, "take"))
    record.append("left", row(2, 1070, "end"))
    record.append("right", dict(row(2, 1020, "sample"), jawOpeningMm=2.5))
    record.append("right", row(3, 1040, "sample"))
    record.append("right", row(4, 1060, "end"))
    record.close()
    rows = read_rows(record.path)
    assert [r["epochMs"] for r in rows] == [1000, 1010, 1020, 1040, 1060, 1070]
    sent = []

    def send(slot, wire):
        sent.append((slot, wire))
        return {"take": "anchored", "sample": "unchanged", "end": "ended"}[wire["kind"]]

    replay = Replay(tmp_path)
    assert not replay.advance(4000, send)
    assert not replay.advance(4005, send)
    assert len(sent) == 1
    assert replay.advance(4070, send)
    assert [r["epochMs"] for _, r in sent] == [4000, 4010, 4020, 4040, 4060, 4070]
    assert all("source" not in wire and "slot" not in wire for _, wire in sent)
    assert sent[2][1]["jawOpeningMm"] == 2.5


def test_incomplete_or_invalid_files_never_start_a_replay(tmp_path):
    for invalid in [dict(active=True, action="take"), dict(mapping="absolute"), dict(jawOpeningMm=-1),
                    dict(jawOpeningMm=13), dict(jawOpeningMm=1, active=True), dict(jawOpeningMm=1, action="extract"),
                    dict(position=[0, 4, 0]), dict(seq=1), dict(epochMs=999)]:
        record = Recording(tmp_path)
        record.append("right", row(1, 1000, "take"))
        record.append("right", dict(row(2, 1020, "sample"), **invalid))
        record.append("right", row(3, 1040, "end"))
        record.close()
        with pytest.raises(ValueError):
            Replay(tmp_path)
    record = Recording(tmp_path)
    record.append("right", row(1, 2000, "take"))
    record.close()
    with pytest.raises(ValueError, match="Unfinished"):
        Replay(tmp_path)


@pytest.mark.parametrize("paths,speed,expected", [
    ("", None, {"steeringRevision": 2, "speedMmPerSecond": 60}),
    ("", 60, {"steeringRevision": 2, "speedMmPerSecond": 60}),
    ("", 5, {"steeringRevision": 2, "speedMmPerSecond": 5}),
    ("native-steering-1", 60, {"speedMmPerSecond": 15}),
    ("other, native-steering-1", 5, {"speedMmPerSecond": 5}),
])
def test_replay_uses_recorded_revision_unless_reference_selected(tmp_path, monkeypatch, paths, speed, expected):
    monkeypatch.setenv("RESECTIONLAB_REFERENCE_PATHS", paths)
    record = Recording(tmp_path)
    take = dict(row(1, 1000, "take"), steeringRevision=2)
    if speed is None:
        del take["speedMmPerSecond"]
    else:
        take["speedMmPerSecond"] = speed
    record.append("right", take)
    record.append("right", row(2, 1020, "end"))
    record.close()
    sent = []
    Replay(tmp_path).advance(4000, lambda slot, wire: sent.append(wire) or "anchored")
    assert {k: v for k, v in sent[0].items() if k in ("speedMmPerSecond", "steeringRevision")} == expected


@pytest.mark.parametrize("kind,extra", [
    ("take", {"steeringRevision": 1}),
    ("take", {"speedMmPerSecond": 60}),
    ("take", {"steeringRevision": 2, "speedMmPerSecond": 30}),
    ("sample", {"steeringRevision": 2}),
    ("end", {"steeringRevision": 2}),
])
def test_replay_refuses_invalid_steering_before_motion(tmp_path, kind, extra):
    record = Recording(tmp_path)
    for seq, name in enumerate(("take", "sample", "end"), 1):
        wire = row(seq, 1000 + 20 * seq, name)
        if kind == name:
            wire.update(extra)
        record.append("left", wire)
    record.close()
    with pytest.raises(ValueError, match="Invalid hand recording"):
        Replay(tmp_path)


def test_refused_replay_stops_without_sending_the_next_row(tmp_path):
    record = Recording(tmp_path)
    record.append("left", row(1, 1000, "take"))
    record.append("left", row(2, 1020, "sample"))
    record.append("left", row(3, 1040, "end"))
    record.close()
    replay = Replay(tmp_path)
    with pytest.raises(ValueError, match="not-visible"):
        replay.advance(4000, lambda slot, wire: "not-visible")
    assert replay.cursor == 0


@pytest.mark.parametrize("limit", [None, 1])
def test_replay_refuses_a_jaw_target_without_a_matching_tool(tmp_path, limit):
    record = Recording(tmp_path)
    record.append("left", row(1, 1000, "take"))
    record.append("left", dict(row(2, 1020, "sample"), jawOpeningMm=2))
    record.append("left", row(3, 1040, "end"))
    record.close()
    replay = Replay(tmp_path)
    sent = []
    send = lambda slot, wire: sent.append(wire) or "anchored"
    replay.advance(4000, send, {"left": limit})
    with pytest.raises(ValueError, match="jawed tool"):
        replay.advance(4020, send, {"left": limit})
    assert len(sent) == 1


LIVE = Path("/Volumes/shafrir/old coding projects/RessectionLabData/qc/"
            "hands-in-sandbox-20261230/phase1")
CLIP = max((LIVE / "live/recordings").glob("[0-9]*.jsonl"), default=LIVE / "hand-input.jsonl")


@pytest.mark.skipif(not CLIP.is_file(), reason=f"No recorded Phase 1 clip at {LIVE}/live/recordings/*.jsonl or {CLIP}")
def test_recorded_clip_replays_without_a_camera(tmp_path):
    (tmp_path / "clip.jsonl").write_bytes(CLIP.read_bytes())
    replay = Replay(tmp_path)
    emitted = []

    def send(slot, row):
        emitted.append(dict(row, source=f"tracker-{slot}", slot=slot))
        return {"take": "anchored", "sample": "steered", "end": "ended"}[row["kind"]]

    for row in replay.rows:
        replay.advance(row["epochMs"], send)
    assert emitted == replay.rows and replay.shift == 0


def test_hold_rms_uses_one_fixed_window_and_the_declared_scale():
    from resectionlab_tracker.still import static_hold
    rows = [dict(row(1, 1000, "take"), slot="right", scale=3, position=[0, 0, 0])]
    rows += [dict(row(i + 1, 1000 + i * 20, "sample"), slot="right", position=[i % 2 * 3, 0, 0])
             for i in range(1, 301)]
    report = static_hold(rows)
    assert report["withinOneMm"] and report["rmsMm"] == pytest.approx(.5, abs=.0001)
    assert report["samples"] == 251
    for broken in (rows[:100], rows[:5] + rows[7:], [rows[0], dict(rows[1], active=True), *rows[2:]]):
        assert static_hold(broken)["rmsMm"] is None
    assert static_hold(rows, "left")["withinOneMm"] is None


def test_physical_pen_is_only_needed_for_the_live_take(tmp_path):
    import json
    record = Recording(tmp_path)
    take = dict(row(1, 1000, "take"), pen="B")
    record.emitted("left", take)
    record.append("left", take)
    record.append("left", row(2, 1020, "end"))
    record.close()
    assert json.loads(record.path.with_suffix(".wire").read_text())["pen"] == "B"
    assert "pen" not in read_rows(record.path)[0]


@pytest.mark.parametrize("interval", [20, 33, 90])
def test_fast_pen_recording_rejects_excess_travel_even_after_a_stall(tmp_path, interval):
    record = Recording(tmp_path)
    record.append("right", dict(row(1, 1000, "take"), steeringRevision=2, speedMmPerSecond=60))
    excess = min(6., interval * .15) + .1
    record.append("right", dict(row(2, 1000 + interval, "sample"), position=[excess, 0, 0]))
    record.append("right", row(3, 1100, "end"))
    record.close()
    with pytest.raises(ValueError, match="Invalid hand recording"):
        Replay(tmp_path)
