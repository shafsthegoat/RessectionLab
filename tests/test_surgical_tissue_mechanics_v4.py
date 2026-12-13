"""Analytic controls and engine coupling of tissue mechanics revision 4 (opt-in)."""
import json
import math
import sys
import types

import numpy as np
import pytest
from scipy import sparse
from scipy.spatial.transform import Rotation

from resectionlab import reference_paths, surgical_brain_shift
from resectionlab import surgical_mechanics_coupling as seam
from resectionlab import surgical_tissue_mechanics_v3 as hex3
from resectionlab import surgical_tissue_mechanics_v4 as hex4
from resectionlab.surgical_engine import SurgicalEngine
from tests.test_surgical_suction_traction import engage, pose, pull, scene

MU = 600e-6


def _solver(model, extra=None):
    size = 3 * model.n
    return hex4.CoupledSolver(model, extra if extra is not None else sparse.csr_matrix((size, size)),
                              tol=1e-12, max_iter=500)


def _prescribed(model, x0, stopped, extra=None):
    solver = _solver(model, extra)
    u, _, _ = solver.solve(None, model.mu, model.kappa, np.zeros(3 * model.n), x0.ravel(), stopped.ravel())
    return u, solver.operator(u, None, model.mu, model.kappa).reshape(-1, 3)


def _young(mu, kappa):
    return 9 * kappa * mu / (3 * kappa + mu)


# --------------------------------------------------------------------------- element controls

def test_rigid_modes_and_finite_rotation_carry_no_energy():
    model, _ = hex4.unit_block((4, 4, 4), 1., mu=MU, nu=.495)
    k = model.assemble(model.mu, model.kappa)
    assert np.linalg.norm(k @ np.tile([1., -2., .5], model.n)) < 1e-15
    assert np.linalg.norm(k @ np.cross([.3, -.2, .1], model.nodes).ravel()) < 1e-15
    centre = model.nodes.mean(axis=0)
    for degrees in (10, 45, 90, 170):
        r = Rotation.from_rotvec(np.radians(degrees) * np.array([1, 2, -1]) / math.sqrt(6)).as_matrix()
        u = ((model.nodes - centre) @ r.T + centre - model.nodes + [3., 0., -1.]).ravel()
        assert model.energy(u, model.rotations(u), model.mu, model.kappa) < 1e-28


@pytest.mark.parametrize('n,h', [((4, 4, 4), 1.), ((3, 5, 2), .7)])
def test_uniaxial_stress_and_simple_shear_are_exact(n, h):
    model, ijk = hex4.unit_block(n, h, mu=MU, nu=.495)
    stopped = np.zeros((model.n, 3), bool)
    stopped[ijk[:, 0] == 0, 0] = stopped[ijk[:, 1] == 0, 1] = stopped[ijk[:, 2] == 0, 2] = True
    top = ijk[:, 2] == n[2]
    stopped[top, 2] = True
    x0 = np.zeros((model.n, 3)); x0[top, 2] = -.01 * n[2] * h
    u, force = _prescribed(model, x0, stopped)
    area = n[0] * n[1] * h * h
    expected = _young(MU, model.kappa[0]) * -.01 * area
    assert force[top, 2].sum() / expected - 1. == pytest.approx(0., abs=1e-9)
    nu = .495
    lateral = u.reshape(-1, 3)[ijk[:, 0] == n[0], 0].mean() / (n[0] * h)
    assert lateral == pytest.approx(nu * .01, rel=1e-7)
    boundary = np.any((ijk == 0) | (ijk == np.asarray(n)), axis=1)
    stopped = np.repeat(boundary[:, None], 3, axis=1)
    x0 = np.zeros((model.n, 3)); x0[boundary, 0] = .02 * model.nodes[boundary, 2]
    u, _ = _prescribed(model, x0, stopped)
    exact = np.zeros((model.n, 3)); exact[:, 0] = .02 * model.nodes[:, 2]
    assert np.abs(u.reshape(-1, 3) - exact).max() < 1e-12
    energy = model.energy(u, np.repeat(np.eye(3)[None], len(model.elements), 0), model.mu, model.kappa)
    assert energy / (.5 * MU * .02 ** 2 * np.prod(n) * h ** 3) - 1. == pytest.approx(0., abs=1e-9)


def test_confined_compression_at_poisson_0_499_does_not_lock():
    n, h = (3, 3, 3), 1.
    model, ijk = hex4.unit_block(n, h, mu=MU, nu=.499)
    stopped = np.zeros((model.n, 3), bool)
    for axis in (0, 1):
        stopped[(ijk[:, axis] == 0) | (ijk[:, axis] == n[axis]), axis] = True
    stopped[ijk[:, 2] == 0, 2] = True
    top = ijk[:, 2] == n[2]
    stopped[top, 2] = True
    x0 = np.zeros((model.n, 3)); x0[top, 2] = -.001 * n[2]
    _, force = _prescribed(model, x0, stopped)
    modulus = model.kappa[0] + 4. / 3. * MU
    assert abs(force[top, 2].sum() / (modulus * -.001 * 9.) - 1.) < .02


def test_two_branch_relaxation_force_matches_discrete_and_continuous_solid():
    n = (3, 3, 3)
    model, ijk = hex4.unit_block(n, 1., mu=MU, nu=.495)
    law = {'prony': [[1., .3], [.5, 20.]]}
    top = ijk[:, 2] == n[2]
    stopped = np.zeros((model.n, 3), bool)
    stopped[ijk[:, 0] == 0, 0] = stopped[ijk[:, 1] == 0, 1] = stopped[ijk[:, 2] == 0, 2] = True
    stopped[top, 2] = True
    u = np.zeros((model.n, 3)); u[top, 2] = -.03
    u = u.ravel()
    z = np.zeros((2, len(model.elements), 8, 3))
    dt = .025
    solver = _solver(model)
    worst_continuous = 0.
    for k in range(1, 41):
        rot = model.rotations(u)
        mu_eff, rhs, gammas = hex4.equilibrium_terms(model, law, z, rot, dt)
        u, _, _ = solver.solve(rot, mu_eff, model.kappa, rhs, u, stopped.ravel())
        reaction = (model.apply(u, rot, mu_eff, model.kappa) - rhs).reshape(-1, 3)[top, 2].sum()
        z = hex4.update_memory(model, z, u, rot, gammas)
        shear = MU * (1. + gammas[0] ** k + .5 * gammas[1] ** k)
        # The reference ignores the lateral contraction drifting as the effective Poisson ratio
        # relaxes (1e-4 level after 40 ticks).
        assert reaction / (_young(shear, model.kappa[0]) * -.01 * 9.) - 1. == pytest.approx(0., abs=1e-3)
        continuous = MU * (1. + math.exp(-k * dt / .3) + .5 * math.exp(-k * dt / 20.))
        worst_continuous = max(worst_continuous, abs(_young(shear, model.kappa[0]) / _young(continuous, model.kappa[0]) - 1.))
    assert worst_continuous < .03


# --------------------------------------------------------------------------- tip contact

def _half_space(width_mm, h, nu=.48):
    count = int(round(2 * width_mm / h))
    depth = int(round(width_mm / h))
    model, ijk = hex4.unit_block((count, count, depth), h, origin=(-width_mm, -width_mm, -width_mm), mu=MU, nu=nu)
    springs = hex4.robin_springs(model, ijk, (count, count, depth), np.zeros(3), faces=('x0', 'x1', 'y0', 'y1', 'z0'))
    top = ijk[:, 2] == depth
    return model, ijk, springs, top


@pytest.mark.parametrize('h,width,where', [(2., 8., 'node'), (1., 6., 'node'), (1., 6., 'face'), (.5, 4., 'node')])
def test_hertz_indentation_force_and_dimple_with_coarse_elements(h, width, where):
    nu, radius, depth = .48, .5, .2
    model, ijk, springs, top = _half_space(width, h, nu)
    solver = _solver(model, springs)
    centre = np.flatnonzero(top & np.all(np.abs(model.nodes[:, :2]) < 1e-9, axis=1))[0]
    if where == 'node':
        nodes, weights = [centre], np.array([1.])
    else:
        nodes = np.flatnonzero(top & np.all((model.nodes[:, :2] > -1e-9) & (model.nodes[:, :2] < h + 1e-9), axis=1))
        weights = np.full(4, .25)
    row = np.zeros(3 * model.n)
    row[3 * np.asarray(nodes) + 2] = weights          # -normal (normal +z) times weights
    row = -row
    response, _, _ = solver.solve(None, model.mu, model.kappa, row, np.zeros(3 * model.n))
    compliance = row @ response
    mesh = hex4.mesh_compliance(nu, MU, h, model.nodes[nodes], weights)
    e_star = 2. * MU * (1. + nu) / (1. - nu * nu)
    force = hex4.compliant_contact_force(depth, compliance, mesh, e_star, radius)
    assert abs(force / hex4.hertz_force(e_star, radius, depth) - 1.) < .05
    u = (force * response).reshape(-1, 3)
    neighbour = np.flatnonzero(top & (np.abs(model.nodes[:, 0] - 2 * h) < 1e-9) & (np.abs(model.nodes[:, 1]) < 1e-9))[0]
    assert u[neighbour, 2] < 0.          # the surface dimples around the tip


def test_far_field_support_is_size_invariant():
    """Quarter half-space indentation with k = mu A / r on the far faces (December 3 probe geometry)."""
    rows = {}
    for width in (6., 9., 12., 18.):
        n = int(width)
        model, ijk = hex4.unit_block((n, n, n), 1., origin=(0., 0., -width), mu=MU, nu=.48)
        far = ('x1', 'y1', 'z0')
        springs = hex4.robin_springs(model, ijk, (n, n, n), np.zeros(3), faces=far)
        stopped = np.zeros((model.n, 3), bool)
        stopped[ijk[:, 0] == 0, 0] = stopped[ijk[:, 1] == 0, 1] = True
        centre = np.flatnonzero(np.all(ijk == [0, 0, n], axis=1))[0]
        stopped[centre, 2] = True
        x0 = np.zeros((model.n, 3)); x0[centre, 2] = -.1
        u, force = _prescribed(model, x0, stopped, springs)
        surface = np.flatnonzero(np.all(ijk == [4, 0, n], axis=1))[0]
        rows[width] = (-force[centre, 2], u.reshape(-1, 3)[surface, 2])
    reactions = [rows[w][0] for w in (6., 9., 12.)]
    assert (max(reactions) - min(reactions)) / np.mean(reactions) < .05
    for width in (6., 9., 12.):
        assert abs(rows[width][1] / rows[18.][1] - 1.) < .10


# --------------------------------------------------------------------------- engine coupling

def declare4(engine, center=(14., 14., 8.), *, half_width=4., cells=1, rate=20, **options):
    return engine.step({'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'steppingRevision': 2,
                        'worldClockHz': rate,
                        'tissueMechanics': hex4.default_declaration(center, half_width_mm=half_width,
                                                                    cells_per_element=cells, **options)})


def _run(engine, actions):
    results = [engine.step(action) for action in actions]
    assert all(r['status'] == 'accepted' for r in results), [r.get('reason') for r in results]
    return results


def test_revision4_is_opt_in_and_validated():
    engine = SurgicalEngine(scene())
    before = engine.state_id
    for value, reason in (({'poissonRatio': .5}, 'INVALID_TISSUE_MECHANICS_MATERIAL'),
                          ({'modulusScale': 10.}, 'INVALID_TISSUE_MECHANICS_MATERIAL'),
                          ({'recentre': 1}, 'INVALID_TISSUE_MECHANICS_MATERIAL')):
        result = declare4(engine, **value)
        assert result['reasonCode'] == reason and engine.state_id == before
    result = engine.step({'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'steppingRevision': 2,
                          'tissueMechanics': {**hex4.default_declaration([14., 14., 8.]), 'stiffness': 1.}})
    assert result['reasonCode'] == 'INVALID_TISSUE_MECHANICS_DECLARATION'
    assert declare4(engine)['status'] == 'accepted'
    state = engine.state[hex4.FIELD]
    assert state['declaration']['revision'] == 4 and state['schema'] == hex4.SCHEMA
    assert engine.view()['physics']['brain']['model'] == hex3.FIELD


def test_suction_grip_draw_release_is_supported_not_clamped_and_replays():
    engine = SurgicalEngine(scene())
    assert declare4(engine)['status'] == 'accepted'
    _run(engine, engage())
    tick = engine.state[hex4.FIELD]['lastTick']
    assert tick['admission']['stoppedNodes'] == 0 and tick['supportedNodes'] > 0
    hold = tick['holds']['left']
    assert hold['magnitudeN'] > 0.
    # Flat-punch hold stiffness from the mouth radius and the held modulus.
    from resectionlab.surgical_tool_profiles import frazier_suction_mouth
    expected = hex4.suction_hold_stiffness(866., .495, frazier_suction_mouth().inner_radius_mm)
    assert hold['stiffnessNPerMm'] == pytest.approx(expected)
    # The patch's cut faces move: no node is clamped.
    deformation = engine.state['deformation']
    shape = engine.scene.shape
    origin = np.asarray(engine.state[hex4.FIELD]['originIndex'])
    size = np.asarray(engine.state[hex4.FIELD]['elementCounts'])
    edge = [k for k in deformation if np.any(np.isin(np.unravel_index(int(k), shape), []))]
    rim = [np.linalg.norm(v) for k, v in deformation.items()
           if np.any(np.asarray(np.unravel_index(int(k), shape)) == origin + size - 1)]
    assert rim and max(rim) > 0.
    snapshot = json.loads(json.dumps(engine.snapshot()))
    restored = SurgicalEngine.restore(engine.scene, snapshot)
    assert restored.state_id == engine.state_id
    action = pull(6.1, .2)
    preview = engine.preview(action, include_view=False)
    applied = engine.step(action)
    assert preview['stateId'] == applied['stateId'] == restored.step(action)['stateId']
    peak = engine.metrics()['brainMaxDisplacementMm']
    _run(engine, [{'slot': 'left', 'operation': 'deactivate', 'duration': .1},
                  {'slot': 'left', 'operation': 'inspect', 'duration': .6}])
    assert engine.metrics()['brainMaxDisplacementMm'] < peak / 4.
    assert not engine.state['holds']


@pytest.mark.parametrize('calibrated, recorded_id', [
    (False, 'sha256:6efb1c6ea0ffdb5e8a907ba9c84e1104ce8b23c188185b483a5d73afb231ce6a'),  # 53997934
    (True, 'sha256:c38fb0258d6654b0bc5cf93f0c137acfd285233a166016d660379436d2ca25d3'),   # 4fb26e0b
])
def test_standalone_revision4_replays_both_recorded_calibration_formats(calibrated, recorded_id):
    engine = SurgicalEngine(scene())
    assert declare4(engine)['status'] == 'accepted'
    assert 'surfaceGreen' not in engine.state[hex4.FIELD]['material']
    record = engine.snapshot()
    record['stateId'] = record['checkpoint']['stateId'] = recorded_id
    if calibrated:
        record['checkpoint']['state'][hex4.FIELD]['material']['surfaceGreen'] = [
            a.tolist() for a in hex4.surface_green(.495)]
    for saved in (record, {k: v for k, v in record.items() if k != 'checkpoint'}):
        observed = []
        restored = SurgicalEngine.restore(engine.scene, saved, on_boundary=lambda e: observed.append(e.state_id))
        assert observed == [engine.fresh().state_id, recorded_id]
        assert restored.branch(1).state_id == restored.replay(restored.actions).state_id == recorded_id
    if calibrated:
        record['checkpoint']['state'][hex4.FIELD]['material']['surfaceGreen'][1][0] += .1
        with pytest.raises(ValueError, match='Checkpoint differs'):
            SurgicalEngine.restore(engine.scene, record)


def test_surface_calibration_uses_the_exact_declared_poisson_ratio(monkeypatch):
    monkeypatch.setattr(hex4, '_surface_green_cache', {})
    a, b = .4950000001, .4950000002
    cold = hex4.surface_green(a)[1].copy()
    hex4._surface_green_cache.clear()
    nearby = hex4.surface_green(b)[1]
    assert not np.array_equal(nearby, cold)
    assert np.array_equal(hex4.surface_green(a)[1], cold)


def test_bounded_action_only_prefix_distinguishes_standalone_setup_from_upgrade():
    from resectionlab.surgical_prefix_replay import SurgicalPrefixReplay

    for upgrade in (False, True):
        engine = SurgicalEngine(scene())
        if upgrade:
            _run(engine, [{'slot': 'left', 'operation': 'configure', 'clockRevision': 1,
                           'steppingRevision': 2, 'worldClockHz': 20,
                           'tissueMechanics': hex3.default_declaration([14., 14., 8.], half_width_mm=4.)},
                          {'slot': 'left', 'operation': 'configure',
                           'tissueMechanics': hex4.default_declaration([14., 14., 8.], half_width_mm=4.)}])
        else:
            assert declare4(engine)['status'] == 'accepted'
        record = engine.snapshot()
        record.pop('checkpoint')
        read = SurgicalPrefixReplay(engine.scene, record).seek(len(record['actions']))
        if upgrade:
            assert read['position'] == 2 and read['view']['stateId'] == record['stateId']
        else:
            assert read['position'] == 0
            assert 'endpoint checkpoint' in read['verification']['failure']['reason']


def test_revision4_replaces_a_resting_revision3_patch_only_at_rest():
    engine = SurgicalEngine(scene())
    assert engine.step({'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'steppingRevision': 2,
                        'worldClockHz': 20, 'tissueMechanics': hex3.default_declaration([14., 14., 8.], half_width_mm=4.)}
                       )['status'] == 'accepted'
    _run(engine, engage())
    upgrade = {'slot': 'left', 'operation': 'configure',
               'tissueMechanics': hex4.default_declaration([14., 14., 8.], half_width_mm=4.)}
    before = engine.state_id
    assert engine.step(upgrade)['reasonCode'] == 'WITHDRAW_BOTH_TOOLS_BEFORE_SETUP' and engine.state_id == before
    _run(engine, [{'slot': 'left', 'operation': 'deactivate', 'duration': .1},
                  {'slot': 'left', 'operation': 'withdraw', 'duration': .1, 'pose': pose([14, 14, 1])},
                  {'slot': 'left', 'operation': 'inspect', 'duration': .3}])
    dropped = max(np.linalg.norm(v) for v in engine.state['deformation'].values())
    assert dropped > 0.
    result = engine.step(upgrade)
    assert result['status'] == 'accepted', result.get('reason')
    state = engine.state[hex4.FIELD]
    assert state['declaration']['revision'] == 4 and state['upgradedFrom']['revision'] == 3
    assert state['upgradedFrom']['droppedMaxDisplacementMm'] == pytest.approx(dropped)
    assert not engine.state['deformation']
    # The contact calibration is stored with the declaration, so no tick computes it.
    distances, values = hex4.surface_green(.495)
    assert state['material']['surfaceGreen'] == [distances.tolist(), values.tolist()]
    assert engine.step(upgrade)['reasonCode'] == 'TISSUE_MECHANICS_ALREADY_CONFIGURED'
    _run(engine, [{'slot': 'left', 'operation': 'inspect', 'duration': .2}])
    restored = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot())))
    assert restored.state_id == engine.state_id


def test_deformation_is_owned_only_inside_the_patch():
    engine = SurgicalEngine(scene())
    declare4(engine)
    outside = str(int(np.ravel_multi_index((2, 2, 12), engine.scene.shape)))
    engine.state['deformation'][outside] = [0., 0., .01]   # another writer's tissue cell outside the box
    _run(engine, engage())
    assert engine.state['deformation'][outside] == [0., 0., .01]
    assert len(engine.state['deformation']) > 1


def test_local_admission_stops_only_the_offending_cell(monkeypatch):
    def field(flag):
        engine = SurgicalEngine(scene())
        declare4(engine, half_width=6.)
        if flag:
            _, data = hex4.build(engine)
            index = np.ravel_multi_index((17, 14, 8), engine.scene.shape)   # 3 mm from the grip
            row = data['rows'][int(index)]
            original = hex4.crossing_rows

            def crossing(engine_, data_, old, new, rows=None):
                bad = original(engine_, data_, old, new, rows)
                if int(index) in data_['rows']:
                    r = data_['rows'][int(index)]
                    bad[r] |= bool(np.any(new[r] != old[r]))
                return bad
            monkeypatch.setattr(hex4, 'crossing_rows', crossing)
        _run(engine, engage())
        monkeypatch.undo()
        return engine
    free, stopped = field(False), field(True)
    admission = stopped.state[hex4.FIELD]['lastTick']['admission']
    assert admission['obstacleCells'] >= 1 and 0 < admission['stoppedNodes'] <= 8
    shape = free.scene.shape
    far = str(int(np.ravel_multi_index((11, 14, 8), shape)))      # 6 mm from the stopped cell
    a = np.asarray(free.state['deformation'][far]); b = np.asarray(stopped.state['deformation'][far])
    assert np.linalg.norm(a) > 0.
    # A stopped cell is a sticking support: it changes the field 6 mm away by about a quarter
    # (revision 3's global backtrack would have zeroed it).
    assert np.linalg.norm(a - b) <= .35 * np.linalg.norm(a)
    held = str(int(np.ravel_multi_index((14, 14, 8), shape)))
    assert np.linalg.norm(stopped.state['deformation'][held]) > .5 * np.linalg.norm(free.state['deformation'][held])


def test_recentring_keeps_the_held_state_continuous():
    engine = SurgicalEngine(scene())
    declare4(engine, half_width=6.)
    _run(engine, engage())
    origin = list(engine.state[hex4.FIELD]['originIndex'])
    _run(engine, [{'slot': 'left', 'operation': 'inspect', 'duration': 1.},
                  {'slot': 'right', 'operation': 'exchange', 'instrument': 'dissector', 'duration': .1},
                  {'slot': 'right', 'operation': 'place', 'duration': .1,
                   'pose': {'position': [10., 14., 3.], 'quaternion': [0., 0., 0., 1.]}},
                  {'slot': 'right', 'operation': 'move', 'duration': .3,
                   'pose': {'position': [10., 14., 6.], 'quaternion': [0., 0., 0., 1.]}}])
    # An inactive dissector hovering over tissue slides to one side, one world tick per step.
    series = []
    for x in np.arange(9.5, 3.9, -.5):
        _run(engine, [{'slot': 'right', 'operation': 'move', 'duration': .05,
                       'pose': {'position': [float(x), 14., 6.], 'quaternion': [0., 0., 0., 1.]}}])
        tick = engine.state[hex4.FIELD]['lastTick']
        series.append((tick['recentre'], tick['holds']['left']['magnitudeN'],
                       np.asarray(tick['holds']['left']['heldDisplacementMm'])))
    moves = [i for i, row in enumerate(series) if row[0] == 'recentred']
    assert moves and engine.state[hex4.FIELD]['originIndex'] != origin
    for i in moves:
        before, after = series[i - 1], series[i]
        assert after[1] == pytest.approx(before[1], rel=.05)
        # The far-field support is approximate: the held point jumps by about 8 % at a 3 mm shift.
        assert np.linalg.norm(after[2] - before[2]) <= .1 * np.linalg.norm(before[2])


# --------------------------------------------------------------------------- coupling seam

_PROVIDER = types.ModuleType('tests.hex4_toy_structure')
sys.modules['tests.hex4_toy_structure'] = _PROVIDER


def _toy_block(engine, host):
    state = engine.state['toyTether']
    ids, weights = host.locate([state['anchorRas']])
    k_ground = .002
    stiffness = sparse.identity(3, format='csr') * k_ground
    rhs = k_ground * np.asarray(state['pullMm'])
    ties = [] if ids[0] < 0 and not state.get('elementId') else [
        seam.Tie(0, int(state.setdefault('elementId', int(ids[0]))),
                 tuple(state.setdefault('weights', weights[0].tolist())), .01, tag='toy')]
    return seam.Block(np.asarray([state['anchorRas']]), np.asarray([state['displacement']]), stiffness, rhs, ties)


def _toy_commit(engine, host, block, displacement, report):
    engine.state['toyTether'].update(displacement=displacement[0].tolist(), report=report['ties'])


_PROVIDER.mechanics_block = _toy_block
_PROVIDER.mechanics_commit = _toy_commit


def test_coupled_structure_joins_the_solve_and_is_released_when_its_host_empties():
    engine = SurgicalEngine(scene())
    declare4(engine)
    engine.state['toyTether'] = {'anchorRas': [14., 14., 8.], 'pullMm': [0., 0., -.3], 'displacement': [0., 0., 0.]}
    event = seam.declare(engine, 'toyTether', 'tests.hex4_toy_structure')
    assert event['kind'] == 'mechanics_structure_coupled'
    _run(engine, [{'slot': 'left', 'operation': 'inspect', 'duration': .2}])
    toy = engine.state['toyTether']
    tie, = toy['report']
    assert tie['status'] == 'tied' and tie['forceN'][2] > 0.
    cell = str(int(np.ravel_multi_index((14, 14, 8), engine.scene.shape)))
    assert engine.state['deformation'][cell][2] < 0.
    # Ground spring + tie in series with the tissue: the aux node moves less than its free pull.
    assert -.3 < toy['displacement'][2] < 0.
    tick = engine.state[hex4.FIELD]['lastTick']
    assert tick['coupledStructures'] == 1 and tick['coupledTies'] == 1
    _, data = hex4.build(engine)
    row = list(data['globalElementIds']).index(toy['elementId'])
    element_cells = [int(c) for r, c in enumerate(data['cells']) if data['cellElement'][r] == row]
    engine.state['removed'] = sorted(set(engine.state['removed']) | set(element_cells))
    _run(engine, [{'slot': 'left', 'operation': 'inspect', 'duration': .1}])
    tie, = engine.state['toyTether']['report']
    assert tie['status'] == 'released' and tie['reason'] in ('host-absent', 'host-emptied')


def test_one_map_transport_matches_published_cell_displacement():
    engine = SurgicalEngine(scene())
    declare4(engine)
    _run(engine, engage())
    cells = sorted(int(k) for k in engine.state['deformation'])
    expected = np.asarray([engine.state['deformation'][str(c)] for c in cells])
    points = engine.scene.points(cells)
    np.testing.assert_allclose(hex4.displacement_at(engine, points), expected, atol=1e-15)
    np.testing.assert_allclose(hex4.displacement_at(engine, points, cells), expected, atol=1e-15)
    field = hex4.node_field(engine)
    assert len(field['displacementMm']) == 3 * len(field['nodeIndex']) and not field['separatedNodeIndex']
    assert np.isnan(hex4.displacement_at(engine, [[1., 1., 1.]])).all()


def test_held_patch_tear_is_refused_in_guarded_mode_and_recorded_in_injury_mode():
    from resectionlab import surgical_injury as injury
    guarded = SurgicalEngine(scene())
    declare4(guarded)
    _run(guarded, engage())
    refused = guarded.step(pull(5., .3))
    # Guarded mode stops the move at the last admissible substep, like every other guard.
    assert refused['status'] in ('partial', 'rejected') and refused['reasonCode'] == 'MECHANICAL_TENSILE_STRAIN'
    assert 'left' in guarded.state['holds'] and not guarded.state[hex4.FIELD]['exposure']['tears']
    assert guarded.state[hex4.FIELD]['lastTick']['strain']['heldTensileStrain']['left'] <= hex4._LAW['tensileTearStrain']
    recorded = SurgicalEngine(scene(extra={injury.PROPERTY: injury.default_profile(shared_clock=True)}))
    declare4(recorded)
    _run(recorded, engage())
    tick = recorded.state[hex4.FIELD]['lastTick']['strain']
    assert 0. < tick['heldTensileStrain']['left'] < hex4._LAW['tensileTearStrain']
    assert recorded.step(pull(5., .3))['status'] == 'accepted'
    event = recorded.state['injuryV1']['events'][-1]
    assert event['kind'] == 'avulsion' and event['code'] == 'MECHANICAL_TENSILE_STRAIN'
    release = recorded.state['suctionTractionV1']['releases'][-1]
    assert release['reason'] == 'tissue-tensile-limit'
    # The tear happens far below the vacuum release load: the tissue, not the seal, gives way.
    assert release['loadN'] < .05 * release['holdForceN']
    assert not recorded.state['holds'] and recorded.state[hex4.FIELD]['exposure']['tears']


@pytest.mark.parametrize('invalid', [None, True, 0, 2, 1.0, '1'])
def test_shift_membership_revision_rejects_invalid_values(invalid):
    engine = SurgicalEngine(scene())
    before = engine.state_id
    result = declare4(engine, shiftMembershipRevision=invalid)
    assert result['reasonCode'] == 'INVALID_SHIFT_MEMBERSHIP_REVISION'
    assert engine.state_id == before


@pytest.mark.parametrize('invalid', [None, True, 0, 2, 1.0, '1'])
def test_background_shift_revision_rejects_invalid_values(invalid):
    engine = SurgicalEngine(scene())
    before = engine.state_id
    result = declare4(engine, backgroundShiftRevision=invalid)
    assert result['reasonCode'] == 'INVALID_BACKGROUND_SHIFT_REVISION'
    assert engine.state_id == before


def test_background_shift_requires_a_registered_material_transport():
    engine = SurgicalEngine(scene())
    before = engine.state_id
    result = declare4(engine, cutBoundaryRevision=1, backgroundShiftRevision=1)
    assert result['reasonCode'] == 'BACKGROUND_SHIFT_REQUIRES_PIA_AND_MATERIAL_TRANSPORT'
    assert engine.state_id == before


def test_background_shift_revision_is_stored_and_exposed_by_the_cut_transport():
    from resectionlab import surgical_removal_field as removal
    from registered_cortex_coupon import registered_cortex

    coupon, _ = registered_cortex()
    engine = SurgicalEngine(coupon)
    field = {**removal.default_declaration(removal.REVISION_2), 'materialBoundary': 'pia-clipped-v1'}
    configured = engine.step({'slot': 'left', 'operation': 'configure', 'removalField': field})
    assert configured['status'] == 'accepted', configured
    result = declare4(engine, center=(-8., 60., 82.), half_width=1., cells=2,
                      cutBoundaryRevision=1, backgroundShiftRevision=1)
    assert result['status'] == 'accepted', result
    mechanics = engine.state[hex4.FIELD]
    assert mechanics['declaration']['backgroundShiftRevision'] == 1
    transport = hex3.cut_transport(engine)
    assert transport.background.phase == tuple(origin % 2 for origin in mechanics['originIndex'])
    assert not transport.local_corners.any()


def test_background_shift_projection_matches_reference_bits(monkeypatch):
    rng = np.random.default_rng(546)
    shape = (23, 31, 19)
    cells = np.arange(0, math.prod(shape), 3)
    shift = surgical_brain_shift.ShiftMap.__new__(surgical_brain_shift.ShiftMap)
    shift.geometry = types.SimpleNamespace(cells=cells, amplitude=rng.random(len(cells)), affine=np.eye(4))
    shift.geometry.affine[:3, :3] = [[.88, .13, -.2], [-.1, .94, .05], [.23, .02, .82]]
    shift.factor = rng.choice((1., .75, .5, .25, 0.), len(cells))
    shift.scale, shift.unit_vox = 1.3, np.array([.12, -.54, .78])

    queries = rng.uniform(-2., np.asarray(shape) + 2., size=(384, 3)).astype(np.float32)
    queries[:5] = [[-.5, .5, 2.5], [1.5, 2.5, 4.5], [-3., 6., 6.], [22.5, 30.5, 18.5], [-.5, .5, 2.5]]
    # A wide input exercises the legacy path outside the packed key range.
    wide = np.concatenate((queries[:8], [[-2.**23, 0., 0.]]))
    for stride, phase in ((1, (0, 0, 0)), (4, (0, 1, 3))):
        projection = hex3.BackgroundShift(shape, phase, stride, shift)
        for query in (queries, np.asfortranarray(queries[::2]), wide):
            monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset())
            actual = projection.displacement_mm(query)
            monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({'hex-background-shift-projection'}))
            expected = projection.displacement_mm(query)
            assert actual.any()
            np.testing.assert_array_equal(actual.view(np.uint64), expected.view(np.uint64))


def test_shift_membership_revision_survives_save_reopen_and_replay(tmp_path):
    engine = SurgicalEngine(scene())
    declared = declare4(engine, shiftMembershipRevision=1)
    assert declared['status'] == 'accepted'
    tick = {'slot': 'left', 'operation': 'inspect', 'duration': .05}
    assert engine.step(tick)['status'] == 'accepted'
    path = tmp_path / 'shift-membership.json'
    path.write_text(json.dumps(engine.snapshot(), allow_nan=False))
    restored = SurgicalEngine.restore(engine.scene, json.loads(path.read_text()), use_cache=False, force_verify=True)
    assert restored.state_id == engine.state_id
    assert restored.state[hex4.FIELD]['declaration']['shiftMembershipRevision'] == 1
    assert restored.replay(restored.actions).state_id == engine.state_id
    assert restored.step(tick)['stateId'] == engine.step(tick)['stateId']
