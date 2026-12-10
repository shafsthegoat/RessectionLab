"""The live-tick profile driver (scripts/live_tick_profile.py) on a generated case; no patient data.

With real-time pacing off the driver is deterministic (the same state id after every quantum on two runs), and the
stage timers change no state id.
"""
import sys
from pathlib import Path

from test_surgical_view_delta import ACTIONS, realism_package  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import live_tick_profile  # noqa: E402

# Up to the placed CUSA on the right (the steered loop needs an inactive instrument).
SETUP = ACTIONS[:next(i for i, a in enumerate(ACTIONS) if a.get('operation') == 'activate')]
CONFIG = {'resume': {'steppingRevision': 2, 'worldClockHz': 40}, 'setup': SETUP, 'slot': 'right'}


def test_a_seeded_profile_is_deterministic_and_the_timers_change_no_state(realism_package, tmp_path):
    first = live_tick_profile.profile(realism_package, CONFIG, quanta=24, seed=5, work_dir=tmp_path / 'a')
    second = live_tick_profile.profile(realism_package, CONFIG, quanta=24, seed=5, work_dir=tmp_path / 'b')
    untimed = live_tick_profile.profile(realism_package, CONFIG, quanta=24, seed=5, timers=False,
                                        work_dir=tmp_path / 'c')
    assert first['quanta'] >= 10 and first['worldTicks'] >= 10
    assert first['stateIds'] == second['stateIds'] == untimed['stateIds']
    assert len(set(first['stateIds'])) > 5
    # The split names the engine step and the world tick, per quantum, and nothing without the timers.
    assert {'bridgeExecute', 'worldTick', 'stateIdentity'} <= set(first['stages'])
    assert all(row['stagesMs'] for row in first['rows']) and not untimed['stages']
    assert first['quantumMs']['n'] == first['quanta'] and first['ticksPerWallSecond'] > 0
    table = live_tick_profile.stage_table(first)
    assert 'worldTick' in table
    other = live_tick_profile.profile(realism_package, CONFIG, quanta=24, seed=6, work_dir=tmp_path / 'd')
    assert other['stateIds'] != first['stateIds']
