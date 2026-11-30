"""Shared action contract, skill executor and non-replaying environment forks."""
import numpy as np
import pytest

pytest.importorskip('gymnasium')
from resectionlab import surgical_action_contract as contract
from resectionlab.surgical_engine import SurgicalEngine
from tests.test_surgical_rl_contract import command, env, fixture

QUATERNION = [0., 0., 0., 1.]


def pose(*xyz):
    return {'position': list(map(float, xyz)), 'quaternion': QUATERNION}


def test_schema_matches_the_engine_validator():
    engine = SurgicalEngine(fixture())
    with pytest.raises(ValueError, match='Unsupported action fields'):
        engine._validate({'slot': 'left', 'operation': 'inspect', 'notAField': 1})
    for field in contract.ACTION_FIELDS:
        try:
            engine._validate({'slot': 'left', 'operation': 'inspect', field: None})
        except (ValueError, TypeError, KeyError) as error:
            assert 'Unsupported action fields' not in str(error), field
    for operation in contract.INSTRUMENT_OPERATIONS:
        try:
            engine._validate({'slot': 'left', 'operation': operation})
        except (ValueError, TypeError, KeyError) as error:
            assert 'Unsupported instrument operation' not in str(error), operation
    with pytest.raises(ValueError, match='Unsupported instrument operation'):
        engine._validate({'slot': 'left', 'operation': 'teleport'})
    assert contract.ACTION_SCHEMA['id'] == 'resectionlab.surgical-action.v1' and contract.ACTION_SCHEMA_ID


def test_admit_reproduces_the_historical_rl_checks():
    e = env(); e.reset(seed=1)
    profile = e._admission_profile
    with pytest.raises(ValueError, match='EXTERIOR_PLACEMENT_REQUIRED'):
        contract.admit(e.engine, command('place', pose=pose(9, 9, 9)), profile)
    with pytest.raises(ValueError, match='INSTRUMENT_RADIUS_EXCEEDS_CATALOG'):
        contract.admit(e.engine, command('exchange', instrument='cusa', parameters={'radiusMm': 9.}), profile)
    with pytest.raises(ValueError, match='Action exceeds RL duration limit'):
        contract.admit(e.engine, command(duration=6.), profile)
    with pytest.raises(ValueError, match='INVALID_ACTION'):
        contract.admit(e.engine, [], profile)
    # The bridge profile applies the engine's own validation only.
    assert contract.admit(e.engine, command('place', pose=pose(9, 9, 9)), contract.BRIDGE_PROFILE)[0] == .1
    outcome = e.step_action(command('place', pose=pose(9, 9, 9)))[4]['outcome']
    assert outcome['status'] == 'rejected' and outcome['reasonCode'] == 'EXTERIOR_PLACEMENT_REQUIRED'


def approach(column):
    def expand(engine):
        return [command('place', pose=pose(column, 9, -5), parameters={'radiusMm': 1.5}),
                command('apply', pose=pose(column, 9, 11), duration=1.),
                command('withdraw', duration=1.)]
    return contract.Skill('approach-' + str(column), 'work', expand)


def test_execute_charges_every_primitive_and_keeps_the_accepted_prefix():
    e = env(); e.reset(seed=3)
    e.step_action(command('exchange', instrument='cusa'))
    receipt = contract.execute(e.engine, approach(8), step=e.step_action)
    assert receipt['attempted'] == 3 and [r['status'] for r in receipt['primitives']][0] == 'accepted'
    assert len(e.attempts) == 4 and e.measurements['tumor_removed_mm3'] > 0
    removed = list(e.engine.state['removed'])
    refused = contract.Skill('refused', 'work', lambda engine: [command('place', pose=pose(9, 9, 9)), command()])
    receipt = contract.execute(e.engine, refused, step=e.step_action)
    assert receipt['attempted'] == 1 and receipt['primitives'][0]['status'] == 'rejected'
    assert e.engine.state['removed'] == removed and e.invalid_actions == 1

    def mutating(engine):
        engine.state['elapsedSeconds'] += 1.
        return []
    with pytest.raises(ValueError, match='SKILL_EXPANDER_CHANGED_STATE'):
        contract.execute(e.engine, contract.Skill('bad', 'work', mutating))


def test_fork_matches_replay_and_never_touches_the_parent():
    e = env(); e.reset(seed=3)
    e.step_action(command('exchange', instrument='cusa'))
    e.step_action(command('place', pose=pose(8, 9, -5), parameters={'radiusMm': 1.5}))
    point = e.checkpoint()
    fork = e.fork()
    replayed = e.branch(len(e.attempts))
    before = (e.engine.state_id, dict(e.measurements), e.total_reward, len(e.attempts))
    work = command('apply', pose=pose(8, 9, 11), duration=1.)
    a, b = fork.step_action(work), replayed.step_action(work)
    assert (e.engine.state_id, dict(e.measurements), e.total_reward, len(e.attempts)) == before
    assert a[1:4] == b[1:4] and fork.engine.state_id == replayed.engine.state_id
    assert fork.measurements == replayed.measurements and fork.attempts == replayed.attempts
    for key in a[0]:
        np.testing.assert_array_equal(a[0][key], b[0][key])
    e.step_action(work)
    e.restore_checkpoint(point)
    assert (e.engine.state_id, dict(e.measurements), e.total_reward, len(e.attempts)) == before
    e.step_action(work)
    assert e.engine.state_id == fork.engine.state_id and e.total_reward == fork.total_reward
    with pytest.raises(ValueError, match='different environment'):
        env(max_steps=7).restore_checkpoint(point)
