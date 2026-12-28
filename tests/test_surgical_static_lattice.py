"""Hex8 revision 4 declared over a displaced but static legacy lattice (opt-in ``staticLatticeRevision: 1``).

Generated scene only: a soft block, one CUSA-exposed cell at x = 8 and the semi-sitting posture. The legacy
Kelvin-Voigt lattice sags the exposed patch under the declared posture weight and comes to an exact
floating-point rest (every velocity exactly zero). Without the option the declaration keeps refusing.
"""
import copy
import json

import numpy as np
import pytest

from resectionlab import surgical_suction_traction as st
from resectionlab import surgical_tissue_mechanics_v4 as hex4
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_physics_v2 import default_profile
from resectionlab.surgical_scene import SurgicalScene

Q = [0., 0., 0., 1.]


def scene(extra=None):
    labels = np.zeros((40, 20, 20), np.uint16)
    labels[2:38, 4:16, 8:16] = 1
    return SurgicalScene(labels, np.eye(4), [{'id': 1, 'name': 'Synthetic brain block', 'material': 'soft_tissue'}],
                         {'kind': 'generated static-lattice coupon; no patient anatomy'},
                         {'tissuePhysicsV2': default_profile(), st.PROPERTY: {'schema': st.SCHEMA}, **(extra or {})})


def act(operation, duration=.1, point=None, slot='left', **kwargs):
    return {'slot': slot, 'operation': operation, 'duration': duration,
            **({'pose': {'position': [float(v) for v in point], 'quaternion': Q}} if point is not None else {}),
            **kwargs}


def run(engine, actions):
    results = [engine.step(a) for a in actions]
    assert all(r['status'] == 'accepted' for r in results), [r.get('reasonCode') or r.get('reason') for r in results]
    return results


def sagged(rest_seconds=32):
    """The exposed patch at x = 8 sagged under the semi-sitting posture; ``rest_seconds`` of waiting."""
    engine = SurgicalEngine(scene())
    run(engine, [act('configure', clockRevision=1, steppingRevision=2, worldClockHz=20),
                 act('exchange', instrument='cusa'), act('place', point=[8., 10., 4.])])
    engine.step(act('apply', point=[8., 10., 9.], duration=.05))
    run(engine, [act('apply', duration=2.), act('withdraw'),
                 act('position', duration=.3, position={'preset': 'semisitting'})])
    run(engine, [act('inspect', duration=1.)] * rest_seconds)
    return engine


@pytest.fixture(scope='module')
def at_rest():
    engine = sagged()
    velocities = engine.state['deformationModel']['velocities']
    assert velocities and not any(any(v) for v in velocities.values())       # an exact rest, not a small velocity
    assert engine.state['deformation']
    return engine


def declare(engine, center=(30., 10., 12.), **options):
    return engine.step(act('configure', tissueMechanics=hex4.default_declaration(
        center, half_width_mm=4., cells_per_element=1, **options)))


def fork(engine):
    other = SurgicalEngine(engine.scene)
    other.state, other.actions = copy.deepcopy(engine.state), copy.deepcopy(engine.actions)
    return other


def test_without_the_option_a_displaced_static_lattice_is_still_refused(at_rest):
    engine = fork(at_rest)
    before = engine.state_id
    result = declare(engine)
    assert result['reasonCode'] == 'TISSUE_MECHANICS_REQUIRES_QUIESCENT_LATTICE' and engine.state_id == before


def test_the_option_is_validated_and_refuses_a_moving_lattice_or_a_box_over_the_sag(at_rest):
    engine = fork(at_rest)
    before = engine.state_id
    for value in (2, True, 1.):
        assert declare(engine, staticLatticeRevision=value)['reasonCode'] == 'INVALID_TISSUE_STATIC_LATTICE_REVISION'
    assert declare(engine, center=(10., 10., 12.), staticLatticeRevision=1)['reasonCode'] == \
        'TISSUE_MECHANICS_STATIC_LATTICE_INSIDE_PATCH'
    assert engine.state_id == before
    moving = sagged(rest_seconds=2)
    assert any(any(v) for v in moving.state['deformationModel']['velocities'].values())
    assert declare(moving, staticLatticeRevision=1)['reasonCode'] == 'TISSUE_MECHANICS_REQUIRES_QUIESCENT_LATTICE'


def test_the_static_sag_is_carried_unchanged_through_the_declaration_and_a_loaded_patch(at_rest):
    engine = fork(at_rest)
    sag = copy.deepcopy(engine.state['deformation'])
    result = declare(engine, staticLatticeRevision=1, persistenceRevision=1)
    assert result['status'] == 'accepted', result
    record = engine.state[hex4.FIELD]['staticLattice']
    assert record['cells'] == sorted(int(c) for c in sag) and record['posture'] == 'semisitting'
    assert record['maxDisplacementMm'] == max(float(np.linalg.norm(v)) for v in sag.values()) > 0.
    assert engine.state['deformation'] == sag                         # no jump at the declaration
    # A Frazier grips and pulls at x = 31 (the patch is loaded), lets go, and a dissector carried along y = 10
    # above the tissue re-centres the box toward the sag at x = 8 and back.
    run(engine, [act('exchange', instrument='frazier_suction'), act('place', point=[31., 10., 3.]),
                 act('activate'), act('move', duration=.5, point=[31., 10., 6.6]),
                 act('move', duration=.3, point=[31., 10., 6.1]), act('inspect', duration=.5)])
    assert engine.state[hex4.FIELD]['lastTick']['maxDisplacementMm'] > 0.
    assert engine.state['deformation'] != sag and {c: engine.state['deformation'][c] for c in sag} == sag
    run(engine, [act('deactivate'), act('withdraw'),
                 act('exchange', instrument='dissector', slot='right'),
                 act('place', point=[29., 10., 3.], slot='right'),
                 act('move', duration=.2, point=[29., 10., 6.], slot='right')])
    covered = False
    for x in [*np.arange(28., 10.9, -1.), *np.arange(12., 29.1, 1.)]:
        run(engine, [act('move', duration=.05, point=[x, 10., 6.], slot='right')])
        state = engine.state[hex4.FIELD]
        lo = np.asarray(state['originIndex']); hi = lo + np.asarray(state['elementCounts'])
        ijk = np.column_stack(np.unravel_index(np.asarray(record['cells']), engine.scene.shape))
        if np.all((ijk >= lo) & (ijk < hi), axis=1).any():
            covered = True                                             # the box covers carried cells
            model, data = hex4.build(engine)
            assert not set(record['cells']) & {int(c) for c in data['cells']}   # outside the patch domain
        assert {c: engine.state['deformation'][c] for c in sag} == sag          # the carried sag is untouched
    assert covered and engine.state[hex4.FIELD]['persistence']['dormantElements'] > 0
    for bucket in engine.state[hex4.FIELD]['persistence']['buckets'].values():
        for row in bucket.values():
            assert not set(row['cells']) & set(record['cells'])      # no dormant record holds a carried cell


def test_save_restore_and_replay_reproduce_the_ids(at_rest):
    engine = fork(at_rest)
    assert declare(engine, staticLatticeRevision=1)['status'] == 'accepted'
    run(engine, [act('exchange', instrument='frazier_suction'), act('place', point=[31., 10., 3.]),
                 act('activate'), act('move', duration=.5, point=[31., 10., 6.6])])
    snapshot = engine.snapshot()
    ids = [r['stateId'] for r in run(engine, [act('move', duration=.3, point=[31., 10., 6.1]), act('inspect', duration=.5)])]
    restored = SurgicalEngine.restore(engine.scene, snapshot)
    assert [r['stateId'] for r in run(restored, [act('move', duration=.3, point=[31., 10., 6.1]),
                                                 act('inspect', duration=.5)])] == ids
    replayed = SurgicalEngine.restore(engine.scene, {k: v for k, v in engine.snapshot().items() if k != 'checkpoint'})
    assert replayed.state_id == engine.state_id                       # replayed from the intact start


def test_a_declaration_without_the_option_is_unchanged():
    """The integrated declaration (cut boundary on a removal field) without the option: accepted, no record."""
    from resectionlab import surgical_cusa_v4 as cusa
    from resectionlab import surgical_removal_field as rf
    engine = SurgicalEngine(scene({cusa.PROPERTY: {'schema': cusa.SCHEMA}}))
    result = engine.step(act('configure', clockRevision=1, steppingRevision=2, worldClockHz=20,
                             removalField=rf.default_declaration(),
                             tissueMechanics=hex4.default_declaration((30., 10., 12.), half_width_mm=4., cells_per_element=1,
                                                                      cutBoundaryRevision=1)))
    assert result['status'] == 'accepted', result
    assert 'staticLattice' not in engine.state[hex4.FIELD]
    assert not any(key.startswith('staticLattice') for key in json.dumps(result['events']).split('"'))
