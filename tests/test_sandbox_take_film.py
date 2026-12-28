import csv
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/sandbox_take_film.py"
pytestmark = pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="needs ffmpeg and ffprobe"
)


def make_film(path, video_filter=None, source="testsrc2=size=128x96:rate=10:duration=2"):
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", source,
        *(["-vf", video_filter] if video_filter else []),
        "-fps_mode", "passthrough", "-enc_time_base", "1/1000",
        "-c:v", "libx264", "-qp", "0", "-threads", "1", str(path),
    ], check=True)
    return path


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], text=True, capture_output=True)


def verify(film, *args):
    result = run("verify", film, *args)
    assert result.stdout, result.stderr
    return result.returncode, json.loads(result.stdout)


def live_receipt(path, epochs):
    path.write_text(json.dumps({"sandboxSession": {
        "recording": {"frames": len(epochs), "seconds": (epochs[-1] - epochs[0]) / 1000},
        "captureTimes": {"epochMs": epochs, "rendererOrigin": epochs[0]},
    }}))
    return path


def test_clean_film_verified_against_capture_times(tmp_path):
    film = make_film(tmp_path / "clean.mp4")
    live = live_receipt(tmp_path / "live.json", [1_000_000 + i * 100 for i in range(20)])
    code, result = verify(film, "--live", live)
    assert code == 0, result["failures"]
    assert result["decodedFrames"] == result["uniqueConsecutiveFrames"] == 20
    assert result["decodedDurationS"] == pytest.approx(2)
    assert result["resolution"] == [128, 96]
    assert len(result["sha256"]) == 64
    assert result["clock"]["status"] == "checked at recorded samples"
    assert result["worstGap"]["ms"] == pytest.approx(100)


def test_10fps_in_30fps_container_is_reported_without_failing(tmp_path):
    film = make_film(tmp_path / "thirty.mp4", "fps=30")
    code, result = verify(film, "--file-only")
    assert code == 0
    assert result["containerAverageFps"] == pytest.approx(30, rel=.02)
    assert result["decodedFrames"] == 60
    assert result["exactDuplicates"] == 40
    assert result["nearDuplicatesExcludingExact"] == 0
    assert result["uniqueFps"] == pytest.approx(10, rel=.02)
    assert result["clock"]["status"].startswith("NOT MEASURED")


def test_exact_and_near_duplicates_are_distinguished(tmp_path):
    film = make_film(tmp_path / "repeated.mp4", "tpad=stop=3:stop_mode=clone")
    code, result = verify(film, "--file-only")
    assert code == 0
    assert result["exactDuplicates"] == 3

    near = make_film(tmp_path / "near.mp4", "drawbox=x=0:y=0:w=2:h=2:color=white:t=fill:enable='gte(n,2)'",
                     source="color=black:size=128x96:rate=10:duration=0.4")
    code, result = verify(near, "--file-only")
    assert code == 0
    assert result["exactDuplicates"] == 2
    assert result["nearDuplicatesExcludingExact"] == 1
    assert result["uniqueConsecutiveFrames"] == 2


@pytest.mark.parametrize("extra, gap, code", [(.15, 250, 0), (.17, 270, 1)])
def test_the_gate_is_no_gap_over_250_ms(tmp_path, extra, gap, code):
    # Matroska: the MP4 muxer marks the last frame after a retimed gap as discarded.
    film = make_film(tmp_path / "gate.mkv", rf"settb=1/1000,setpts=PTS+{extra}/TB*gte(N\,10)")
    got, result = verify(film, "--file-only")
    assert result["worstGap"]["ms"] == pytest.approx(gap)
    assert got == code, result["failures"]
    assert result["failures"] == ([] if code == 0 else ["decoded presentation gap exceeds 250 ms (1 of 19, worst 270.0 ms)"])


@pytest.mark.parametrize("bounds, inside, before", [
    ((3000, 3800), 0, 1),     # the still window before the session
    ((2900, 3800), 1, 0),     # the gap reaches into the session
    ((100, 3800), 1, 0),      # the gap is inside the session
    (None, None, None),       # no session in the receipt
])
def test_a_long_gap_fails_wherever_it_is_and_the_report_says_where(tmp_path, bounds, inside, before):
    # Matroska: the MP4 muxer marks the last frame after a retimed gap as discarded.
    film = make_film(tmp_path / "gap.mkv", r"setpts=PTS+2/TB*gte(N\,10)")
    epochs = [1_000_000 + i * 100 + (2000 if i >= 10 else 0) for i in range(20)]
    live = live_receipt(tmp_path / "live.json", epochs)
    if bounds:
        receipt = json.loads(live.read_text())
        receipt["sandboxSession"] |= {"startedAt": bounds[0], "end": {
            "at": bounds[1], "wallS": (bounds[1] - bounds[0]) / 1000}}
        live.write_text(json.dumps(receipt))
    code, result = verify(film, "--live", live)
    assert code == 1 and result["failures"] == ["decoded presentation gap exceeds 250 ms (1 of 19, worst 2100.0 ms)"]
    assert result["worstGap"] == {"fromS": .9, "ms": 2100}
    if bounds:
        held = result["sessionGaps"]
        assert (held["startFilmS"], held["endFilmS"]) == pytest.approx([ms / 1000 for ms in bounds])
        assert (len(held["over250Ms"]), len(held["beforeOver250Ms"])) == (inside, before)
    else:
        assert result["sessionGaps"] is None


def test_two_second_gap_fails_and_sheets_report_missing_coverage(tmp_path):
    film = make_film(tmp_path / "gap.mp4", r"setpts=PTS+2/TB*gte(N\,10)")
    code, result = verify(film, "--file-only")
    assert code == 1
    assert result["worstGap"] == {"fromS": .9, "ms": 2100}
    assert result["gapsOver250Ms"] == [{"fromS": .9, "toS": 3, "ms": 2100}]
    assert result["gapHistogramMs"]["> 1000"] == 1

    out = tmp_path / "sheets"
    result = run("sheets", film, out, "--dense", ".7:3.1:.1")
    assert result.returncode == 0, result.stderr
    with (out / "samples.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert all(not .9 < float(row["filmS"]) < 3 for row in rows)
    assert any(row["series"] == "dense" for row in rows)
    assert {row["appS"] for row in rows} == {""}
    coverage = json.loads((out / "coverage.json").read_text())
    assert 2 in coverage["missedDenseTargetsS"]
    assert {"series": "combined", "firstSecond": 1, "lastSecond": 2, "shownPerSecond": 0} in (
        coverage["coverageByIntegerSecond"]
    )
    assert (out / "dense-001-window.jpg").is_file()
    assert (out / "dense-001-field.jpg").is_file()


@pytest.mark.parametrize("mapping", [
    "0.5*PTS",  # Whole film plays back too fast.
    r"if(lt(N\,10)\,0.5*PTS\,1.5*PTS-0.95/TB)",  # Same end PTS, locally sped up and slowed down.
])
def test_retimed_film_fails_against_wall_timestamps(tmp_path, mapping):
    film = make_film(tmp_path / "retimed.mkv", f"settb=1/1000,setpts={mapping}")
    live = live_receipt(tmp_path / "live.json", [1_000_000 + 100 * i for i in range(20)])
    code, result = verify(film, "--live", live)
    assert code == 1
    assert result["worstGap"]["ms"] < 1000
    assert "local film PTS drift from recorded capture clock exceeds tolerance" in result["failures"]


@pytest.mark.parametrize("remake", [
    "fps=30",                               # every source frame repeated until the next one
    r"settb=1/1000,setpts=N*160",             # as many frames as the receipt has, evenly spaced
])
def test_a_film_made_again_at_a_steady_rate_cannot_hide_a_gap_of_its_source(tmp_path, remake):
    source = make_film(tmp_path / "source.mkv", r"settb=1/1000,setpts=PTS+1.2/TB*gte(N\,10)")
    epochs = [1_000_000 + i * 100 + (1200 if i >= 10 else 0) for i in range(20)]
    live = live_receipt(tmp_path / "live.json", epochs)
    code, result = verify(source, "--live", live)
    assert code == 1 and result["failures"] == ["decoded presentation gap exceeds 250 ms (1 of 19, worst 1300.0 ms)"]

    # Beside the source's receipt, which `verify` finds by itself: the frames are not the recorder's.
    again = tmp_path / "again.mkv"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(source), "-vf", remake, "-fps_mode", "passthrough",
                    "-enc_time_base", "1/1000", "-c:v", "libx264", "-qp", "0", str(again)], check=True)
    code, result = verify(again)
    assert result["worstGap"]["ms"] < 250, "the gap itself is no longer to be seen"
    assert code == 1 and result["status"] == "FAIL"
    assert set(result["failures"]) & {"per-frame wall times cannot be paired with decoded presentations",
                                      "local film PTS drift from recorded capture clock exceeds tolerance"}

    # Without the receipt nothing tells it from a field at rest: that fails too, and the file alone is never a PASS.
    live.unlink()
    code, result = verify(again)
    assert code == 1 and len(result["failures"]) == 1 and "no capture time of each frame" in result["failures"][0]
    code, result = verify(again, "--file-only")
    assert code == 0 and result["status"] == "FILE ONLY, no acceptance check"


def test_decode_error_fails_and_preserves_receipt(tmp_path):
    film = make_film(tmp_path / "broken.mp4")
    film.write_bytes(film.read_bytes()[:500])
    code, result = verify(film, "--file-only")
    assert code == 1
    assert result["decodeErrors"]
    assert "video decode/probe error" in result["failures"]


def test_events_join_paged_app_command_to_operator_wall_window(tmp_path):
    film = make_film(tmp_path / "session.mp4")
    origin = 1_800_000_000_000
    live = live_receipt(tmp_path / "live.json", [origin + i * 100 for i in range(20)])
    live.write_text(json.dumps({**json.loads(live.read_text()), "viewport": [128, 96]}))
    (tmp_path / "session-trace.json").write_text(json.dumps({
        "poses": {"tracePages": [0, 1], "series": 2, "count": 2},
        "latency": {"episodes": [{"commands": [{"seq": 450, "kind": "grasp", "sentAt": 400,
                                                "outcome": {"status": "done", "at": 500}}]}]},
    }))
    (tmp_path / "trace-2-0.json").write_text(json.dumps([[350, 0, 10, .25, 0], [500, 0, 15, .375, 0]]))
    spool = tmp_path / "room" / "spool"
    spool.mkdir(parents=True)
    (spool / "ended.json").write_text("{}")
    row = {"seq": 3, "cmd": "act", "received": "2027-01-15T08:00:00.200Z",
           "started": "2027-01-15T08:00:00.300Z", "finished": "2027-01-15T08:00:00.600Z",
           "events": [{"ms": 150, "down": "g"}], "why": {"decision": "hold"},
           "observationText": {"screen": {"pane": [30, 12, 100, 90]}},
           "appReceived": .2, "appFinished": .4, "result": {"status": "done"}}
    (spool / "operator-log.jsonl").write_text(json.dumps(row) + "\n")
    result = run("events", tmp_path, "--film", film, "--room", spool.parent)
    assert result.returncode == 0, result.stderr
    with (tmp_path / "timeline.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    matched = next(row for row in rows if row["event"] == "grasp")
    assert matched["operatorSeq"] == "3"
    assert json.loads(matched["appCommand"])["seq"] == 450
    assert json.loads(matched["why"]) == {"decision": "hold"}
    assert float(matched["filmS"]) == pytest.approx(.4)
    assert float(matched["appS"]) == .25

    result = run("sheets", film, tmp_path / "sheets", "--events", tmp_path / "EVENTS.json")
    assert result.returncode == 0, result.stderr
    assert "(30, 12, 100, 90)" in (tmp_path / "sheets" / "INDEX.md").read_text()


def test_short_vfr_spacing_preserves_decoded_frames_and_pts(tmp_path):
    film = make_film(tmp_path / "burst.mkv", r"settb=1/1000,setpts=if(eq(N\,1)\,9\,PTS)")
    code, result = verify(film, "--file-only")
    assert code == 0, result["decodeErrors"]
    assert result["decodedFrames"] == 20
    assert [row["ptsS"] for row in result["presentations"][:3]] == [0, .009, .2]
