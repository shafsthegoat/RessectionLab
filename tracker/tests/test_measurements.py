import json

import pytest

from resectionlab_tracker.measurements import Measurements, drift, summary, survey, targets


def test_optional_measurements_keep_timings_and_fused_tips_without_video(tmp_path):
    Measurements(None).observe(0, 9, {})
    path = tmp_path / "observations.jsonl"
    metric = Measurements(path)
    for i in range(5):
        metric.observe(100+i*25, 9, dict(calibration=dict(step="check"), hands=[],
                       handInferenceMs=dict(primary=3., secondary=4.), socketRoundTripMs=[.7, .8],
                       tips={"B": dict(pen="B", position=[0, 0, i])},
                       stereo=dict(skewMs=.2, triangulated=["B"], pairedHands=[])))
    metric.close()
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert rows[-1]["positions"] == {"B": [0, 0, 4]}
    assert rows[-1]["handInferenceMs"] == {"primary": 3., "secondary": 4.}
    assert rows[-1]["socketRoundTripMs"] == [.7, .8]
    assert summary(rows)["fps"] == 40
    assert summary(rows)["penAgeAtAdapterMs"] is None
    assert summary(rows)["maxResidualSkewMs"] == pytest.approx(.2)
    assert drift(rows)["belowOneMm"] is None
    with pytest.raises(ValueError):
        summary(rows[::-1])


def test_two_height_survey_cannot_pass_from_monocular_or_incomplete_data():
    rows, windows = [], []
    for index, position in enumerate(targets(40)):
        start = index * 2000
        windows.append(dict(startMs=start, endMs=start+1000, expectedMm=position))
        for i in range(30):
            x, y, z = position
            rows.append(dict(epochMs=start+i*33, positions={"A": [x, y+.2*(-1)**i, z]}, triangulated=["A"]))
    result = survey(rows, windows)
    assert result["withinOneMm"]
    assert result["maxRmsMm"] == pytest.approx(.2)
    assert result["maxDistanceErrorMm"] == pytest.approx(0)
    for row in rows[-30:]:
        row["positions"]["A"][2] += 2
    assert survey(rows, windows)["withinOneMm"] is False
    for row in rows[-30:]:
        row["triangulated"] = []
    assert survey(rows, windows)["withinOneMm"] is None
    with pytest.raises(ValueError):
        survey(rows, windows[:-1])


def test_fixed_pen_needs_thirty_continuous_minutes_and_checks_peak_drift():
    def series(peak, gap=False):
        for i in range(18001):
            if i != 100 or not gap:
                yield dict(epochMs=i*100, triangulated=["B"],
                           positions={"B": [0, peak if i == 500 else 0, 0]})
    assert drift(series(.999))["belowOneMm"]
    assert drift(series(1.0))["belowOneMm"] is False
    assert drift(series(.01, gap=True))["belowOneMm"] is None
    pickup = dict(epochMs=-1000, triangulated=["B"], positions={"B": [0, 40, 30]})
    assert drift([pickup, *series(.5)], start_ms=0)["belowOneMm"]
    assert drift(series(.5), start_ms=-110)["belowOneMm"] is None
