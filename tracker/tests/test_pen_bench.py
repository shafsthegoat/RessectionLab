"""Known-motion checks do not need the owner's private camera logs."""
import json

import numpy as np
import pytest

from resectionlab_tracker.pen_bench import bench, first_span, response, TRIALS
from resectionlab_tracker.pens import Pens


def test_first_interval_discards_gaps_and_never_chooses_lower_jitter():
    at = np.r_[np.arange(0, 900, 20), np.arange(1000, 13000, 25)]
    data = np.column_stack([at, np.where(at < 7500, at/100, 0), at*0, at*0])
    run = first_span(data)
    assert run[0, 0] == 1000 and run[-1, 0] == 6000
    assert first_span(data[:150]) is None


def test_archive_is_labelled_as_a_proxy_even_when_the_tip_never_moves(tmp_path):
    file = tmp_path / "camera.jsonl"
    file.write_text("".join(json.dumps(dict(epochMs=i*20, positions={"A": [1., 2., 3.]}))+"\n"
                            for i in range(251)))
    report = bench([file])
    assert report["angleNoise"] == "none"
    for item in (report["source"], *report["firstIntervals"]):
        assert item["role"] == "five-second jitter proxy"
        assert item["stationarity"] == "UNKNOWN"


@pytest.mark.parametrize("rate", [30, 60])
def test_known_input_has_bounded_lag_and_stops(rate):
    at = np.arange(251)*20
    data = np.column_stack([at, .05*np.sin(at*.025), .1*np.sin(at*.05), .03*np.cos(at*.05)])
    result = response(TRIALS['selected'], data, hz=rate)
    assert 0 < result['steady'][30]['equivalentMs'] < 30
    assert 0 < result['turnMs'] < 50
    assert 0 < result['hold']['rmsMm'] < .3
    assert result['stopOvershootMm'] <= result['hold']['rmsMm']
    assert 0 <= result['reversalMs'] <= 1000/rate + 1e-6
    assert result['hold']['withinOneMm']
    p, q = Pens().filters['A']
    assert (p.min_cutoff, p.beta, p.full_gain_speed, q.min_cutoff, q.beta) == TRIALS['selected']


def test_declared_still_uses_wire_quaternions_and_refuses_incomplete_take(tmp_path):
    file = tmp_path / "take.jsonl"
    def packet(i):
        header = dict(v=2, slot="right", source="tracker-right", epochMs=i*20, seq=i+1)
        if i > 250:
            return dict(header, kind="end")
        pose = dict(position=[10, 0, 0], quaternion=[0, 0, 0, (-1)**i], active=False, jawOpeningMm=None)
        if i:
            return dict(header, kind="sample", **pose)
        return dict(header, kind="take", frame="desk", speedMmPerSecond=15, scale=3, **pose)
    rows = [packet(i) for i in range(252)]
    file.write_text("".join(json.dumps(r)+"\n" for r in rows))
    report = bench([], file)
    assert report["source"]["role"] == "declared-hold"
    assert report['original']['withinOneMm'] and report['angleNoise'] == 'measured'
    rows[1]['active'] = True
    file.write_text("".join(json.dumps(r)+"\n" for r in rows))
    with pytest.raises(ValueError, match="uninterrupted"):
        bench([], file)
