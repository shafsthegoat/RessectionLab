"""The take scorer on a small synthetic record: known paths, stillness, two hands together and apart, no forces."""
import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

spec = importlib.util.spec_from_file_location(
    "take_scores", Path(__file__).resolve().parents[1] / "scripts" / "sandbox_take_scores.py")
scores = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scores)


def hand(count, instrument="cusa", step=(0., 0., 0.), start=(0., 0., 0.), force=None, active=False, inserted=True):
    out = {"position": np.asarray(start, float) + np.arange(count)[:, None] * np.asarray(step, float),
           "inserted": np.full(count, inserted), "active": np.full(count, active),
           "instrument": [instrument] * count, "holding": np.zeros(count, bool),
           "contact": None, "force": None, "grip": None, "classes": None,
           "powered": np.full(count, active)}
    if force is not None:
        force = np.broadcast_to(np.asarray(force, float), count).copy()
        out.update(force=force, contact=force > 0, grip=np.zeros(count), classes=np.where(force > 0, 1, 0))
    return out


def series(left, right, rate=10.):
    count = len(left["active"])
    return {"source": "every native tick", "rateHz": rate, "t": np.arange(count) / rate,
            "classNames": ["soft_tissue"], "hands": {"left": left, "right": right}}


def rows(report, name):
    found = [r for r in report["measures"] if r["name"] == name]
    assert len(found) == 1, (name, [r["name"] for r in report["measures"]])
    return found[0]


def test_known_paths_have_known_lengths_and_a_still_hand_has_none():
    report = scores.score("t", series=series(hand(11, step=(1., 0, 0), force=0), hand(11, force=0)))
    path = rows(report, "Tip path length")
    assert (path["left"], path["right"], path["take"]) == (10.0, 0.0, 10.0)
    assert rows(report, "Mean tip speed while moving")["left"] == 10.0
    assert rows(report, "Mean tip speed while moving")["right"] is None
    assert rows(report, "Instrument tips average separation distance")["take"] == pytest.approx(5.5)
    assert rows(report, "Idle time (neither tip moves)")["take"] == 0.0


def test_withdrawn_motion_and_an_exchange_are_not_travel():
    left = hand(11, step=(1., 0, 0))
    left["inserted"][:5] = False
    left["instrument"] = ["a"] * 8 + ["b"] * 3
    report = scores.score("t", series=series(left, hand(11)))
    # Steps 6, 7, 9 and 10: both ends inserted with one instrument.
    assert rows(report, "Tip path length")["left"] == 4.0


def test_hands_working_together_and_apart():
    on = np.r_[0, np.ones(10)]
    together = scores.score("t", series=series(hand(11, "frazier_suction", force=on, active=True),
                                               hand(11, "cusa", force=2 * on, active=True)))
    assert rows(together, "Coordination index")["take"] == 1.0
    assert rows(together, "Coordination index")["status"] == scores.PUBLISHED
    assert rows(together, "Both instruments working")["take"] == 1.0
    assert rows(together, "Both instruments working, share of time either does")["take"] == 1.0

    first = np.r_[0, np.ones(5), np.zeros(5)]
    apart = scores.score("t", series=series(hand(11, "frazier_suction", force=first),
                                            hand(11, "cusa", force=np.r_[0, np.zeros(5), np.ones(5)])))
    assert rows(apart, "Coordination index")["take"] == 0.0
    assert rows(apart, "Both instruments working")["take"] == 0.0
    assert rows(apart, "Bimanual forces ratio")["take"] is None  # never pressing together


def test_other_instruments_take_the_published_roles_and_say_which():
    report = scores.score("t", series=series(hand(11, "tumor_forceps", force=np.r_[0, np.ones(10)]),
                                             hand(11, "cusa", force=np.r_[0, np.ones(5), np.zeros(5)])))
    row = rows(report, "Coordination index")
    assert (row["status"], row["take"]) == (scores.ADAPTED, 0.5)
    assert "suction role = left hand (tumor_forceps), aspirator role = right hand (cusa)" in row["how"]


def test_tumour_and_normal_tissue_forces_are_separate():
    left = hand(5, force=np.r_[0, 1., 1., 2., 2.])
    left["classes"] = np.array([0, 1, 1, 3, 3])          # soft tissue, then soft tissue and tumour together
    record = series(left, hand(5, force=0))
    record["classNames"] = ["soft_tissue", "tumor"]
    report = scores.score("t", series=record)
    assert rows(report, "normal tissue (no tumour under the tool)")["left"] == "peak 1 N, mean 1 N, 0.2 s"
    assert rows(report, "tumor")["left"] == "peak 2 N, mean 2 N, 0.2 s"


def test_forces_ratio_and_sums_on_known_values():
    suction = np.r_[0, np.ones(5), np.zeros(5)]
    aspirator = np.r_[0, np.full(5, 3.), np.full(5, 1.)]
    report = scores.score("t", series=series(hand(11, "frazier_suction", force=suction),
                                             hand(11, "cusa", force=aspirator)))
    assert rows(report, "Bimanual forces ratio")["take"] == 3.0
    assert rows(report, "Maximum force applied")["right"] == 3.0
    assert rows(report, "Average force applied (zeros excluded)")["right"] == 2.0
    assert rows(report, "Sum of forces (impulse)")["right"] == 2.0      # 20 N of samples x 0.1 s
    assert rows(report, "Efficiency index (share of time in contact)")["left"] == 0.5
    touched = rows(report, "soft_tissue")
    assert touched["right"] == "peak 3 N, mean 2 N, 1.0 s"


def test_a_record_without_forces_says_so_and_never_zero():
    report = scores.score("t", series=series(hand(11, step=(1., 0, 0)), hand(11)))
    for name in ("Maximum force applied", "Coordination index", "Blood loss", "Tip path length in contact",
                 "Tumour percentage resected (whole starting lesion)"):
        row = rows(report, name)
        assert row["status"] == scores.UNAVAILABLE, name
        assert (row["left"], row["right"], row["take"]) == (None, None, None)
    assert "| Maximum force applied | NOT AVAILABLE IN THIS RECORD |" in scores.markdown(report)


@pytest.mark.parametrize("fluid,status,value", [
    ({"bledMm3": 0., "wounds": 0, "segments": 3}, scores.UNMODELLED, None),
    ({"bledMm3": 12.5, "wounds": 1, "segments": 3}, scores.ADAPTED, 12.5),
])
def test_dry_vessels_are_not_a_measured_zero(fluid, status, value):
    report = scores.score("t", ends={"labels": {}, "removedSamples": {}, "sampleMm3": 1., "fluid": fluid})
    row = rows(report, "Blood loss")
    assert (row["status"], row["take"]) == (status, value)


def test_ledger_volumes_leave_start_loose_material_to_the_start():
    size = 4                     # background, tumour, cortex, dura
    start = np.zeros((6, size), int)
    end = np.zeros((6, size), int)
    start[1, 3] = end[1, 3] = 64 * 20                        # dura loose before anyone touched it
    end[4, 1], end[4, 2], end[3, 1] = 64 * 2, 64 * 3, 64 * 1
    ledger = {"labels": {"1": "Tumour rim", "2": "Cerebral cortex", "3": "Dura"}, "lesionLabels": [1],
              "states": ["attachedInside", "looseInside", "inTransit", "extractedOutside", "aspiratedOut",
                         "unresolved"],
              "originalSamples": [0, 64 * 30, 64 * 100, 64 * 50], "sampleMm3": 1 / 64, "digestMatches": True,
              "ticksWithDisagreements": 0, "phaseRemovalRates": [{"activeMinutes": 2.0}],
              "checkpoints": [{"rows": start.tolist()}, {"rows": end.tolist()}]}
    report = scores.score("t", ledger=ledger)
    assert rows(report, "Tumour percentage resected (whole starting lesion)")["take"] == 10.0
    assert rows(report, "Normal brain volume removed")["take"] == 3.0
    assert rows(report, "Coverings removed (scalp to dura)")["take"] == 0.0
    assert rows(report, "Detached material still inside (start; end)")["take"] == "20.00; 20.00"
    assert rows(report, "Volume removed per active minute")["take"] == 3.0
    assert rows(report, "Of all removal: cut away with no observed exit")["take"] == "none"

    drilled = json.loads(json.dumps(ledger))             # 4 mm3 of dura cut away, its exit never observed
    drilled["checkpoints"][0]["clearedUnresolvedByLabel"] = [0, 0, 0, 0]
    drilled["checkpoints"][1]["clearedUnresolvedByLabel"] = [0, 0, 0, 64 * 4]
    cut = scores.score("t", ledger=drilled)
    assert rows(cut, "Coverings removed (scalp to dura)")["take"] == 4.0
    assert rows(cut, "Of all removal: cut away with no observed exit")["take"] == "Dura 4"
    name = "Tracked pieces that separated during the take"
    assert rows(report, name)["status"] == scores.UNAVAILABLE

    ledger["checkpoints"][-1]["bodies"] = {
        "7": {"samplesByState": {"looseInside": {"3": 64 * 5}}},
        "8": {"samplesByState": {"extractedOutside": {"2": 64 * 2}}}}
    report = scores.score("t", ledger=ledger, ends={"entered": [7], "fluid": None})
    assert rows(report, name)["take"] == "Cerebral cortex 2.00 in 1 piece(s) outside the head"
    assert rows(report, "Tracked pieces unsupported before the take (not the operator's)")["take"] == (
        "Dura 5.00 in 1 piece(s) still inside")


def frame(tick, position, episode="e"):
    slot = {"position": position, "active": False, "inserted": True, "instrument": "cusa"}
    return {"episodeId": episode, "poseRevision": tick, "slots": {"left": slot, "right": slot}, "cards": {}}


def test_frames_are_read_inline_and_from_pages_without_loading_the_trace(tmp_path):
    inline = [frame(1, [0, 0, 0]), frame(2, [3, 4, 0]), frame(3, [3, 4, 0], "other")]
    path = tmp_path / "session-trace.json"
    path.write_text(json.dumps({"inputs": [{"responseClassification": "applied"}],
                                "latency": {"episodes": [{"completed": inline, "inputs": {"a": 1}}]}}))
    assert len(list(scores.stream_rows(path, "completed", chunk=7))) == 3
    assert [r["responseClassification"] for r in scores.stream_rows(path, "inputs", chunk=7)] == ["applied"]
    drawn = scores.score("t", series=scores.series_from_frames(inline, 10., "e"))
    for name in ("Powered time", "Pedal (power) activations", "Both instruments working"):
        assert rows(drawn, name)["status"] == scores.UNAVAILABLE, name
    got = scores.series_from_frames(scores.stream_rows(path, "completed"), 10., "e")
    assert got["t"].tolist() == [.1, .2]
    assert rows(scores.score("t", series=got), "Tip path length")["left"] == 5.0

    (tmp_path / "trace-5-0.json").write_text(json.dumps(inline[:2]))
    (tmp_path / "trace-5-1.json").write_text(json.dumps(inline[2:]))
    path.write_text(json.dumps({"latency": {"episodes": [
        {"completed": {"tracePages": [0, 2], "count": 3, "series": 5}}]}}))
    assert list(scores.stream_rows(path, "completed", chunk=7)) == inline


def test_saved_ticks_round_trip(tmp_path):
    record = series(hand(3, force=1.), hand(3, force=0))
    record["meta"] = {"goals": {"refused X": 1}}
    scores.save_ticks(tmp_path / "ticks.npz", record)
    got = scores.load_ticks(tmp_path / "ticks.npz")
    assert got["classNames"] == ["soft_tissue"] and got["meta"] == record["meta"]
    assert got["hands"]["left"]["force"].tolist() == [1., 1., 1.]
    assert got["hands"]["right"]["instrument"] == ["cusa"] * 3


def test_a_blocked_hand_is_a_contact_stop_not_an_applied_force():
    left = hand(11, "tumor_forceps", force=np.r_[0, np.full(4, 10.), np.full(6, 2.)])
    left["stop"] = np.r_[0, np.full(4, 9.99), np.zeros(6)]
    right = hand(11, force=0)
    right["stop"] = np.zeros(11)
    report = scores.score("t", series=series(left, right))
    assert rows(report, "Time at the hand's 10 N stop limit")["left"] == 0.4
    assert "not a force a hand chose" in rows(report, "Maximum force applied")["how"]
    # Ticks without the stop force: a force under the limit still proves no time at it; one at it proves nothing.
    del left["stop"], right["stop"]
    old = scores.score("t", series=series(left, right))
    assert rows(old, "Time at the hand's 10 N stop limit")["status"] == scores.UNAVAILABLE
    quiet = scores.score("t", series=series(hand(11, force=1.), hand(11, force=0)))
    assert rows(quiet, "Time at the hand's 10 N stop limit")["left"] == 0.0


def test_a_per_tick_hand_file_gives_forces_but_no_tissue_class(tmp_path):
    base = {"tool": "cusa", "grip": {"holding": False}, "reaction": [0, 0, 0], "active": False, "powered": False}
    lines = [{**base, "tick": 1, "slot": "left", "tip": [0, 0, 0], "contact": True, "stop": 0., "soft": .5},
             {**base, "tick": 2, "slot": "left", "tip": [3, 4, 0], "contact": True, "stop": 10., "soft": 0.}]
    path = tmp_path / "hands.jsonl"
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))
    report = scores.score("t", series=scores.series_from_hands(path, 40))
    assert rows(report, "Tip path length")["left"] == 5.0
    assert rows(report, "Maximum force applied")["left"] == 10.0
    assert rows(report, "Force by tissue class")["status"] == scores.UNAVAILABLE


def test_a_ratio_is_not_taken_over_numerical_residue():
    aspirator = np.r_[0, np.full(5, .5), np.full(5, 1e-9)]
    report = scores.score("t", series=series(hand(11, "frazier_suction", force=np.r_[0, np.ones(5), np.zeros(5)]),
                                             hand(11, "cusa", force=aspirator)))
    row = rows(report, "Bimanual forces ratio")
    assert row["take"] is None and "no ratio is given" in row["how"]
