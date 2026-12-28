"""The segment benchmark places the engine three ways and checks every recorded state id."""
import importlib.util
from pathlib import Path

import numpy as np
import pytest

from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_scene import SurgicalScene
from resectionlab.surgical_verified_cache import VerifiedSurgicalCache

_PATH = Path(__file__).resolve().parents[1] / 'scripts' / 'engine_segment_bench.py'
_spec = importlib.util.spec_from_file_location('engine_segment_bench', _PATH)
bench = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bench)


def recorded(count=5):
    labels = np.zeros((8, 8, 8), np.uint16)
    labels[3:5, 3:5, 3:5] = 1
    scene = SurgicalScene(labels, np.eye(4), [{'id': 1, 'name': 'fixture', 'material': 'tumor', 'target': True}],
                          {'kind': 'explicit-engineering-fixture'}, {})
    engine = SurgicalEngine(scene)
    initial = engine.state_id
    for i in range(count):
        assert engine.step({'slot': 'left', 'operation': 'inspect', 'duration': .1 + i / 100})['status'] == 'accepted'
    expected = {0: initial, **{i + 1: row['stateAfter'] for i, row in enumerate(engine.history)}}
    return scene, engine, expected


def test_source_checkpoint_and_cache_starts_reach_the_recorded_ids(tmp_path):
    scene, full, expected = recorded()
    record = full.snapshot()
    engine = bench.start_from_source(scene, record, 1, expected)
    rows = bench.run_segment(engine, record, 1, 3, expected)
    assert [row['position'] for row in rows] == [2, 3, 4] and all(row['idChecked'] for row in rows)

    partial = full.branch(2).snapshot()
    engine = bench.start_from_state(scene, record, 2, partial['checkpoint']['state'], expected)
    rows = bench.run_segment(engine, record, 2, 10, expected)
    assert [row['position'] for row in rows] == [3, 4, 5] and engine.state_id == record['stateId']

    SurgicalEngine.restore(scene, record, use_cache=True, verified_cache=VerifiedSurgicalCache(tmp_path / 'verified'))
    engine, hit = bench.start_from_cache(scene, record, 3, tmp_path, expected)
    assert hit['position'] == 3
    rows = bench.run_segment(engine, record, 3, 2, expected)
    assert engine.state_id == record['stateId'] and len(rows) == 2


def test_a_differing_state_id_or_start_is_reported():
    scene, full, expected = recorded()
    record = full.snapshot()
    engine = bench.start_from_source(scene, record, 2, expected)
    with pytest.raises(bench.Mismatch, match='position 4'):
        bench.run_segment(engine, record, 2, 3, {**expected, 4: 'sha256:' + '0' * 64})
    with pytest.raises(bench.Mismatch, match='position 1'):
        bench.start_from_source(scene, record, 2, {**expected, 1: 'sha256:' + '0' * 64})
    state = full.branch(2).snapshot()['checkpoint']['state']
    with pytest.raises(bench.Mismatch, match='position 3'):
        bench.start_from_state(scene, record, 3, state, expected)
