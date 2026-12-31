import json
import sys

import pytest

from resectionlab_tracker.budget import main, recording_window, report


def camera(peak=600, cpu=1.5):
    return [dict(epochMs=1000 + i * 500, peakMiB=peak, cpuS=10 + i * cpu / 2,
                 hands=2, inferenceMs=22) for i in range(3)]


def session(**extra):
    run = dict(caseId="same-start", steeringRevision=2, durationS=1800, tickP95Ms=18,
               overlayHz=25, peakMiB=11687, inputToDrawP95Ms=99, physicsHz=40, completedFps=30,
               trackerHz=31, drawnPoseHz=20)
    return run | extra


def test_comparison_is_inclusive_except_for_the_strict_peak_sum():
    both = report(camera(), session(), session(tickP95Ms=15), optical_ms=150)
    budgets = both["budgets"]
    assert budgets["tickP95RiseMs"]["value"] == 3
    assert budgets["peakSumMiB"]["value"] == 12287
    assert both["capture"]["meanCpuCores"] == 1.5
    assert both["capture"]["inferenceP95Ms"] == 22
    assert all(budgets[k]["status"] == "pass" for k in (
        "durationS", "trackerCpuCores", "trackerPeakMiB", "peakSumMiB",
        "tickP95RiseMs", "overlayHz", "physicsHz", "completedFps", "inputToDrawP95Ms", "opticalP95Ms"))
    assert budgets["perCameraInferenceP95Ms"]["status"] == "unknown"
    assert budgets["socketRoundTripP95Ms"]["status"] == "unknown"

    above = report(camera(601, 1.6), session(durationS=1799, overlayHz=24, physicsHz=39,
                                            completedFps=29, inputToDrawP95Ms=100),
                   session(tickP95Ms=14.99), optical_ms=151)["budgets"]
    assert above["peakSumMiB"]["value"] == 12288
    assert all(above[k]["status"] == "fail" for k in (
        "durationS", "trackerCpuCores", "trackerPeakMiB", "peakSumMiB",
        "tickP95RiseMs", "overlayHz", "physicsHz", "completedFps", "inputToDrawP95Ms", "opticalP95Ms"))


def test_legacy_frame_count_cannot_supply_tick_rate_or_software_latency():
    result = report([], {"engineHz": 60, "inputToDrawP95Ms": None})["budgets"]
    for key in ("physicsHz", "completedFps", "inputToDrawP95Ms"):
        assert result[key]["status"] == "unknown"
    assert report([], session(physicsHz=40.41))["budgets"]["physicsHzUpper"]["status"] == "fail"


@pytest.mark.parametrize("base", [None, session(caseId="other"), session(steeringRevision=1),
                                   session(tickP95Ms=None), session(caseId=None)])
def test_no_tick_comparison_without_matching_start_and_revision(base):
    gate = report(camera(), session(), base)["budgets"]["tickP95RiseMs"]
    assert gate["status"] == "unknown" and gate["value"] is None


def test_missing_measurements_are_not_zero_or_optical_estimates():
    result = report([], session(peakMiB=2000, inputToDrawP95Ms=67, overlayHz=None))
    for name in ("trackerCpuCores", "trackerPeakMiB", "peakSumMiB", "overlayHz", "opticalP95Ms"):
        gate = result["budgets"][name]
        assert gate["value"] is None and gate["status"] == "unknown"
    assert result["session"]["inputToDrawP95Ms"] == 67
    assert report(camera()[:1], session())["budgets"]["trackerCpuCores"]["status"] == "unknown"
    assert report(camera(), session(steeringRevision=1), optical_ms=200)["budgets"]["opticalP95Ms"]["status"] == "pass"
    assert report(camera(), session(steeringRevision=None), optical_ms=100)["budgets"]["opticalP95Ms"]["status"] == "unknown"


def test_restart_of_camera_process_cannot_pass_the_cpu_budget():
    rows = camera()
    rows[-1]["cpuS"] = .5
    result = report(rows, session())
    assert result["capture"]["meanCpuCores"] is None
    assert result["budgets"]["trackerCpuCores"]["status"] == "unknown"
    assert result["budgets"]["trackerPeakMiB"]["value"] == 600


def test_worst_camera_p95_and_socket_round_trip_are_measured_separately():
    rows = camera()
    rows[0].update(handInferenceMs={"primary": 4, "secondary": 13}, socketRoundTripMs=[.5, 1])
    rows[1].update(handInferenceMs={"primary": 12, "secondary": 5}, socketRoundTripMs=[3])
    rows[2].update(handInferenceMs={"primary": 4, "secondary": 13}, socketRoundTripMs=[])
    result = report(rows, session())
    assert result["capture"]["handInferenceP95Ms"] == pytest.approx(dict(primary=11.2, secondary=13))
    inference = result["budgets"]["perCameraInferenceP95Ms"]
    assert inference["value"] == 13 and inference["status"] == "fail"
    socket = result["budgets"]["socketRoundTripP95Ms"]
    assert socket["value"] == pytest.approx(2.8) and socket["status"] == "fail"
    assert "receipt" in socket["note"]
    rows[0].update(handInferenceMs={"primary": 4}, socketRoundTripMs=[.56, .99])
    rows[1].update(handInferenceMs={}, socketRoundTripMs=[])
    rows[2].update(handInferenceMs={}, socketRoundTripMs=[])
    result = report(rows, session())
    assert result["capture"]["handInferenceP95Ms"]["secondary"] is None
    assert result["budgets"]["perCameraInferenceP95Ms"]["status"] == "pass"
    assert result["budgets"]["socketRoundTripP95Ms"]["status"] == "pass"


@pytest.mark.parametrize("fields", [dict(durationS=-1), dict(tickP95Ms=True), dict(peakMiB=float("nan")),
                                    dict(caseId=" "), dict(steeringRevision=3)])
def test_invalid_measurements_cannot_pass(fields):
    with pytest.raises(ValueError):
        report(camera(), session(**fields))


def test_cli_reads_json_lines_and_reports_the_supplied_film_timing(tmp_path, monkeypatch, capsys):
    trace, run, baseline = (tmp_path / name for name in ("camera.jsonl", "run.json", "baseline.json"))
    trace.write_text("\n".join(map(json.dumps, camera())))
    run.write_text(json.dumps(session()))
    baseline.write_text(json.dumps(session(tickP95Ms=19)))
    monkeypatch.setattr(sys, "argv", ["budget", "--camera", str(trace), "--session", str(run),
                                      "--baseline", str(baseline), "--optical-ms", "145"])
    main()
    result = json.loads(capsys.readouterr().out)
    assert result["budgets"]["tickP95RiseMs"]["value"] == -1
    assert result["budgets"]["opticalP95Ms"]["value"] == 145
    assert result["capture"]["frames"] == 3


def test_camera_recording_is_scoped_to_the_episode_and_broken_by_loss():
    rows = [dict(epochMs=i*100, peakMiB=50, cpuS=i/10, hands=2, inferenceMs=5,
                 recording=i != 8) for i in range(14) if i != 4]
    result = report(rows, session(firstFenceMs=100, lastFenceMs=1100), median_ms=80, optical_ms=149)
    assert result["capture"]["frames"] == 10
    assert result["capture"]["continuousRecordingS"] == .2
    assert result["budgets"]["recordingS"]["status"] == "fail"
    assert result["budgets"]["opticalMedianMs"]["status"] == "pass"
    assert report(rows, session(firstFenceMs=9000, lastFenceMs=9500))["capture"]["frames"] == 0
    with pytest.raises(ValueError, match="median"):
        report(rows, session(), median_ms=110, optical_ms=90)


def test_thirty_minutes_of_recorded_acquisitions_cannot_be_assembled_across_a_gap():
    def frames(missing):
        for i in range(54001):
            if i not in missing:
                yield {"epochMs": i * 1000 / 30, "recording": True}

    assert recording_window(frames(())) == 1800
    assert recording_window(frames(range(27000, 27004))) < 901
