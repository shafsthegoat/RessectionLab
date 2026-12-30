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


CLIP = Path("/Volumes/shafrir/old coding projects/RessectionLabData/qc/"
            "hands-in-sandbox-20261230/phase1/hand-input.jsonl")


@pytest.mark.skipif(not CLIP.is_file(), reason=f"No recorded Phase 1 clip at {CLIP}")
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
