"""The visible P1 measurement a person starts (scripts/shown_rehearsal.py)."""
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import realtime_clock, shown_rehearsal

ROOT = Path(__file__).resolve().parents[1]
LOG = '1000.0 OFF:0.50 P1:0.10 P8:0.40\n1250.0 OFF:0.70 P1:0.30\n1500.0 OFF:1.00\n'


def test_the_share_at_each_clock_state_counts_working_time_only(tmp_path):
    (tmp_path / 'log').write_text(LOG)
    shares, idle = shown_rehearsal.clock_shares(tmp_path / 'log')
    assert shares == pytest.approx(dict(P1=.5, P8=.5)) and list(shares) == ['P1', 'P8']
    assert idle == pytest.approx(2.2 / 3)
    assert shown_rehearsal.clock_shares(tmp_path / 'log', 900, 1100)[0] == pytest.approx(dict(P1=.2, P8=.8))


def test_a_measured_log_names_the_state_of_a_frame(tmp_path):
    (tmp_path / 'log').write_text('1000.0 P8:1.00\n1250.0 P1:1.00\n1500.0 P1:0.50 P8:0.50\n1750.0 OFF:1.00\n')
    state = realtime_clock.measured_states(tmp_path / 'log', offset=900.)
    assert [state(at) for at in (50., 300., 550., 800., 2000.)] == ['fast', 'slow', 'between', 'unknown', 'unknown']


def test_automation_cannot_show_a_window():
    for command in ([sys.executable, '-m', 'scripts.shown_rehearsal', 'a', 'b', 'c'],):
        answer = subprocess.run(command, cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        assert answer.returncode == 2 and 'Start it yourself, from a terminal' in answer.stderr
    harness = (ROOT / 'desktop/electron/verify-live-practice.cjs').read_text()
    assert "assert(!shown || (sessionMode && process.stdin.isTTY)" in harness
