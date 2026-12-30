"""Unit Q1: the fast cases of the one reference qualification run (``scripts/physics_reference.py``).

Asserts the gate STATUS each frozen case has today (PASS, FAIL or NOT MEASURED), not that everything passes: a
regression or an improvement changes a status and fails here, and the expected value is then updated on purpose with
the qualification table in docs/simulator-qualification.md. Slow cases (A1d, A2b, A5, D1 and the analytic
indentation block) stay in the script. The tensile cases include refinement. Skipped when the extension is not built.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from resectionlab import physics_world

if not physics_world.available():
    pytest.skip(f'native physics world unavailable: {physics_world.unavailable_reason()}', allow_module_level=True)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import physics_reference as Q  # noqa: E402

PASS, FAIL, NM = Q.PASS, Q.FAIL, Q.NM
STATUS_TODAY = {
    'A1a': FAIL, 'A1b': PASS, 'A1c': FAIL, 'A2a': FAIL, 'A3': FAIL, 'A4a': NM, 'A4b': NM,
    'B1': PASS, 'B2 (a)': PASS, 'B2 (b)': FAIL,
    'C1': PASS, 'C2': PASS, 'C3': PASS, 'C4': PASS,
    'D2': FAIL, 'E1': PASS, 'E2': PASS, 'E3': PASS, 'E4a': PASS, 'E4b': Q.NG,
}


@pytest.fixture(scope='module')
def results():
    keys = {k.split()[0] for k in STATUS_TODAY}
    # Dura passes at baseline but fails under spatial refinement.
    strips = {'A2a', 'A3'}
    rows = Q.run(keys - strips, fast=True, log=lambda *_: None)
    rows += Q.run(strips, log=lambda *_: None)
    return {r['id']: r for r in rows}


@pytest.mark.parametrize('key', sorted(STATUS_TODAY))
def test_status_is_the_recorded_one(results, key):
    r = results[key]
    print(f'[Q1] {key}: {r["status"]} ({r["metric"]}: {r["value"]}); {r["reason"][:240]}')
    assert r['status'] == STATUS_TODAY[key]
    if r.get('converged') is not None:
        assert r['converged'], 'an unconverged run is not a result'


def test_every_manifest_case_has_a_runner():
    assert set(Q.CASES) <= set(Q.RUNNERS)


def test_reference_comparison_preserves_failures_and_checks_more_than_status():
    row = dict(id='A1a', status=FAIL, seconds=3., response={'peak': 1.})
    baseline = dict(results=[row])
    same = Q.compare_reference_rows(baseline, dict(results=[dict(row, seconds=1.)]))
    assert same['before'] == same['after'] == {'A1a': FAIL}
    assert not same['changedFields'] and set(same['missingCases']) == set(Q.CASES) - {'A1a'}
    changed = Q.compare_reference_rows(baseline, dict(results=[dict(row, response={'peak': 2.})]))
    assert changed['changedFields'] == {'A1a': ['response']}
    with pytest.raises(ValueError, match='unique IDs'):
        Q.compare_reference_rows(baseline, dict(results=[row, row]))


def test_steering_check_compares_every_slow_b2_tick_and_reaches_both_caps(tmp_path):
    # One ordinary result suffices here. The command reports omitted cases separately.
    payload = dict(schema='resectionlab.physics-reference-results.v1', manifest=str(Q.MANIFEST_PATH.relative_to(Q.ROOT)),
                   manifestFrozen=Q.MANIFEST['frozen'], gates=Q.gates(), fast=True, brainLaw='linear-corotational',
                   probeContactRevision=3, solverRevision=1, sheetRevision=1, couplingRevision=1,
                   cuttingContactRevision=1, build=physics_world.receipt()['binarySha256'], staleSources=[],
                   results=[dict(id='D2', status=FAIL)])
    before, after = tmp_path / 'before.json', tmp_path / 'after.json'
    before.write_text(json.dumps(dict(payload, build='prior')))
    after.write_text(json.dumps(payload))
    result = Q.main(['--steering-check', str(before), str(after), '--out', str(tmp_path)])
    assert result == json.loads((tmp_path / 'steering-check.json').read_text())
    assert result['selectedChecksPassed'] and result['reference']['after'] == {'D2': FAIL}
    for material, runs in result['sampledB2'].items():
        assert runs['slowIdentical']
        for revision, cap in (('revision1', 15.), ('revision2', 60.)):
            slow, stress = runs[revision]['slow'], runs[revision]['stress']
            assert slow['ticks'] == 800 and slow['through'] == (material == 'scalp')
            assert stress['peakCommandMmPerSecond'] == pytest.approx(cap)
            assert stress['peakForceN'] > 0. and stress['deepestStiffMm'] <= .1
            assert stress['travelMm'] > 0.
            if material == 'bone':
                assert not stress['through']


def test_a1_reference_points_follow_the_quoted_strain_energy():
    """The manifest's A1 curves are dW/dlambda (uniaxial) and dW/dgamma (simple shear) of its quoted W."""
    import numpy as np
    for key in ('A1a', 'A1b', 'A1c'):
        case = Q.CASES[key]
        fit = case['material']['simultaneousFit_protocol1_Table7']
        mode = case['loading']['mode']
        for region, points in case['reference']['allRegionsPoints'].items():
            mu, a = fit[region]['mu'], fit[region]['alpha']
            for x, y in points:
                if mode == 'shear':
                    lam = (x + np.sqrt(x * x + 4)) / 2
                    value = 2 * mu / a * (lam ** a - lam ** -a) / np.sqrt(x * x + 4)
                else:
                    lam = 1 + x
                    value = 2 * mu / a * (lam ** (a - 1) - lam ** (-a / 2 - 1))
                assert abs(value - y) < 1e-5


@pytest.mark.parametrize('key, limit', [('A2a', .11), ('A3', .183)])
def test_strip_tears_then_unloads(results, key, limit):
    assert results[key]['refinement']['status'] == (FAIL if key == 'A2a' else PASS)
    r = results[key]['response']
    assert (max(map(abs, r['errorPercent'].values())) <= Q.gates()['peak']) == (key == 'A2a')
    assert limit < r['firstTear']['principalStrain'] < limit + .002
    assert abs(r['strainAtPeak'] / limit - 1.) < .2
    assert r['outOfPlaneOnsetStrain'] is None
    assert abs(r['finalStressMPa']) < .01 * r['strengthMPa']


@pytest.mark.parametrize('young, compression', [(1000., .1), (70e6, .1), (70e6, -.1)])
def test_two_layer_series_agrees_with_analytic_force_and_releases(young, compression):
    result = Q.layer_series(young, compression, restore=True)
    assert result['layerRows'] == 16 and result['converged']
    assert result['layerResidualMm'] < 2e-6
    assert result['transmittedN'] == pytest.approx(result['analyticN'], rel=.01)
    for key in ('topReactionN', 'baseReactionN'):
        assert result[key] == pytest.approx(result['transmittedN'], abs=1e-10)


def test_bridge_unloads_and_only_the_in_plane_scalpel_gates(results):
    run = results['B1']['response']['runs']['baseline']
    assert run['converged']
    assert abs(run['firstThreeN'][2]) <= .01 * run['preN']
    assert results['B2 (a)']['gating']
    assert not results['B2 (b)']['gating']


@pytest.mark.parametrize('bad, reached', [(1, True), (0, False)])
def test_stack_requires_valid_solves_and_a_measured_bone_peak(monkeypatch, bad, reached):
    """A plausible scalp trend cannot validate a missing bone comparison or a failed sensitivity solve."""
    def stack(*, depth, overrides=None, drop=()):
        scalp = (overrides or {}).get('scalp', {})
        peak = scalp.get('youngPa', Q.physics_world.LAYER_PARAMETERS['scalp']['youngPa'][0])
        return {'trace': [(1., peak)], 'events': [], 'deepestTipMm': 3. if 'tensileTearStrain' in scalp else 4.,
                'unconvergedTicks': bad if drop else 0, 'interface': {'layerForceN': 0.}, 'capped': False,
                'perLayer': {'3:bone': {'reached': reached, 'peakN': float(reached), 'plateau': {'repeatShare': 0.}}}}

    monkeypatch.setattr(Q, 'a5_run', stack)
    row = Q.a5_case()
    assert row['status'] == NM and row['converged'] == (not bad)
    assert not row['response']['materialSpecificByEventForce']
    if not reached:
        assert row['response']['attribution']['baseline']['bonePeakN'] is None


def test_ogden_frozen_shear_moduli_and_anatomical_assignment():
    import numpy as np
    native = Q.native()
    frozen = next(a for a in Q.MANIFEST['amendments'] if a.get('id') == 'q4OgdenDec15')
    fits = Q.CASES['A1a']['material']['simultaneousFit_protocol1_Table7']
    for site, (mu, alpha) in physics_world.OGDEN_1.items():
        assert [mu, alpha] == frozen['muKPa_alpha'][site] == [fits[site]['mu'], fits[site]['alpha']]
        edges = np.eye(3)
        rest = native.hex8_reference(edges)['rest']
        _, k = native.hex8_ogden(edges, rest * 0, mu, alpha, 100 * mu, np.zeros((8, 3, 3)))
        shear = np.zeros_like(rest)
        shear[:, 0] = rest[:, 2]
        assert shear.ravel() @ k @ shear.ravel() == pytest.approx(mu, rel=1e-12)
    labels = [{'id': i, 'material': 'tumor' if i == 4 else 'brain', 'name': name}
              for i, name in enumerate(('Cortex', 'White matter', 'Basal ganglia', 'Corpus callosum', 'Tumour'))]
    region = physics_world.ogden_brain({'labels': range(5), 'poissonRatio': .495}, labels)
    assert region['ogdenAlpha'] == [-19., -24.3, -18.7, -25.3, -19.]
    assert np.asarray(region['youngPa']) / 2990 == pytest.approx([1.43, .66, .7, .35, 1.43 * 1038 / 866])


def test_ogden_brain_and_linear_dura_share_load_and_restore(monkeypatch):
    monkeypatch.setattr(Q, 'BRAIN_LAW', 'ogden-1')
    dura, _ = Q.layer_region('dura', label=1, slidingLabels=[2])
    brain = Q.brain_region([2], slidingLabels=[1])
    scene, _, _ = Q.column_scene([(label, 2., {'material': 'soft_tissue'}) for label in (1, 2)],
                                  lateral=4., h=1., tools=[], soft_regions=[dura, brain])
    world = Q.native().World(scene)
    world.soft.set_parameters({'lawRevision': 4})
    for name, z in [('dura', 0.), ('brain', -4.)]:
        world.soft.declare(name, (0., 0., -2.), (3., 3., 3.))
        world.soft.set_dirichlet(name, 1, (0., 0., z), (3., 3., .001), (0., 0., -.02 if z == 0. else 0.))
    world.tick()
    snap = world.snapshot()
    world.tick()
    other = Q.native().World(scene)
    other.restore(snap)
    other.soft.set_parameters({'workers': 3, 'permuteTasks': True})
    other.tick()
    assert other.snapshot() == world.snapshot()
    top, base = (world.soft.report(name) for name in ('dura', 'brain'))
    assert (top['materialLaw'], base['materialLaw']) == ('linear-corotational', 'ogden-1')
    assert top['converged'] and base['converged'] and top['layerForceN'] > 0
    assert -top['dirichlet'][1][2] == pytest.approx(base['dirichlet'][1][2], rel=1e-5)

    # The hard and soft regions must either both advance or both stop,
    # including an interface whose hard partner solved successfully.
    before = {name: world.soft.nodes(name)['u'].copy() for name in ('dura', 'brain')}
    world.soft.set_parameters({'maxIterations': 1})
    world.soft.set_dirichlet('dura', 1, (0., 0., 0.), (3., 3., .001), (0., 0., -.04))
    world.tick()
    for name, u in before.items():
        report = world.soft.report(name)
        assert report['fallback'] and report['fallbackTicks'] == 1 and not report['converged']
        assert report['layerForceN'] == 0. and not report['dirichlet']
        assert (world.soft.nodes(name)['u'] == u).all() and not world.soft.nodes(name)['v'].any()


def test_ogden_relaxation_and_static_vessel_neighbour(monkeypatch):
    monkeypatch.setattr(Q, 'BRAIN_LAW', 'ogden-1')
    hold = Q.block_checks('HOLD')
    assert hold['converged'] and hold['rows'][0]['maxDiscreteErrorPercent'] < 1e-8
    vessel = Q.vessel_hold()
    assert vessel['status'] == PASS and not vessel['invalidTrials']


def test_elastic_ogden_declaration_preserves_original_and_uses_one_fit_per_region():
    import json
    import numpy as np

    labels = [{'id': i, 'material': 'tumor' if i == 4 else 'brain', 'name': name}
              for i, name in enumerate(('Cortex', 'White matter', 'Basal ganglia', 'Corpus callosum', 'Tumour'))]
    base = dict(labels=list(range(5)), poissonRatio=.495, prony=[[1., .3]], tensileTearStrain=.34)
    original = physics_world.ogden_brain(base, labels)
    elastic = physics_world.ogden_brain(base, labels, brain_law='ogden-elastic-1')
    assert original == physics_world.ogden_brain(base, labels, brain_law='ogden-1')
    assert 'brainLaw' not in json.loads(original['provenanceJson'])
    assert original['prony'] == base['prony'] == [[1., .3]]
    assert elastic['prony'] == [] and elastic['poissonRatio'] == .49
    assert elastic['materialLaw'] == 'ogden-1' and elastic['tensileTearStrain'] == .34
    assert json.loads(elastic['provenanceJson'])['brainLaw'] == 'ogden-elastic-1'
    assert elastic['ogdenAlpha'] == original['ogdenAlpha']
    assert np.asarray(elastic['youngPa']) / 2980 == pytest.approx(
        [1.43, .66 * .7192866084977152, .7, .35, 1.43 * 1038 / 866])


@pytest.mark.parametrize('key,peak,expected', [('A1a', -.763213, 'PARTIAL'), ('A1b', .149120, 'PARTIAL'),
                                               ('A1c', .300400, FAIL)])
def test_elastic_ogden_bonded_peak_and_gate(monkeypatch, key, peak, expected):
    # Short quasi-static regression. The full 40/80 Hz curves stay in the runner.
    monkeypatch.setattr(Q, 'BRAIN_LAW', 'ogden-elastic-1')
    original = Q.a1_curve

    def short(*args, **kwargs):
        curve = original(*args, cycles=1, rate=1., **kwargs)
        if key == 'A1c' and kwargs.get('ideal'):
            # A failed off-gate diagnostic may have lost all its reactions.
            curve['unconvergedTicks'] = 1
            del curve['loading'], curve['unloading']
        return curve

    monkeypatch.setattr(Q, 'a1_curve', short)
    result = Q.a1_case(key, fast=True)
    assert result['materialLaw'] == 'ogden-elastic-1' and result['converged']
    assert result['status'] == expected
    assert max(result['response']['elasticKPa'], key=abs) == pytest.approx(peak, abs=2e-6)
    if key == 'A1c':
        assert result['response']['idealHomogeneousElasticKPa'] is None
        assert result['idealDiagnostic']['status'] == FAIL


def test_elastic_ogden_override_preserves_historical_failure_policy():
    import native_tick_trace as trace
    import numpy as np

    labels = [{'id': 1, 'name': 'Cortex', 'material': 'soft_tissue'}]
    region = dict(name='brain', labels=[1], youngPa=[866.], poissonRatio=.495, prony=[], cellsPerElement=1)
    inputs = [np.ones((2, 2, 2), np.uint16), np.eye(4), labels, [], Q.EMPTY_GRID,
              dict(regions=[region], failureRevision=1)]
    old = Q.native().World(Q.native().Scene(*inputs), None, 40.)
    snapshot = old.snapshot()
    scene, start = trace.override_start(old, inputs, dict(hands=None, rateHz=40.), 'ogden-elastic-1')
    changed = Q.native().World(scene, None, 40.)
    changed.restore(start)
    assert old.snapshot() == snapshot and changed.snapshot() == start != snapshot
    assert changed.soft.parameters == old.soft.parameters
    assert changed.soft.parameters['failureRevision'] == 1
    with pytest.raises(ValueError):
        old.restore(start)


def test_elastic_ogden_no_motion_control():
    import physics_brain_manipulation as probes
    trial = probes.probe('retract', 'ogden-elastic-1', travel=0.)
    assert not trial['detachments']
    assert all(row['converged'] and not row['parted'] and row['openingMm'] == pytest.approx(0.)
               for row in trial['rows'])


def _unload_ogden_cube(monkeypatch, revision):
    import numpy as np
    monkeypatch.setattr(Q, 'BRAIN_LAW', 'ogden-elastic-1')
    monkeypatch.setattr(Q, 'SOLVER_REVISION', revision)
    world, side = Q.cube_world(2, 2.5, 4261.4, .49, [], 40., -19.)
    soft = world.soft
    soft.sync(world)
    rows = [(1000 + i, p) for i, p in enumerate(soft.nodes('brain')['rest'])
            if np.any((p < 1e-9) | (p > side - 1e-9))]
    for x in (1/6000, 2/6000, 1/6000, 0.):
        for key, p in rows:
            soft.set_dirichlet('brain', key, p, (1e-6,) * 3, (x * p[2], 0., 0.))
        world.tick()
    return world, rows


def test_ogden_solver_five_absolute_imbalance_and_restore(monkeypatch):
    old, _ = _unload_ogden_cube(monkeypatch, 1)
    world, rows = _unload_ogden_cube(monkeypatch, 5)
    assert old.soft.report('brain')['fallback']
    report = world.soft.report('brain')
    assert report['converged'] and not report['fallback']
    assert len(report['dirichlet']) == len(rows)
    assert report['residual'] > 1.e-8 and report['newtonResiduals'][-1] <= 1.e-15
    state = world.snapshot()
    world.restore(state)
    assert world.snapshot() == state and world.soft.parameters['solverRevision'] == 5
    with pytest.raises(ValueError):
        old.restore(state)
    with pytest.raises(ValueError, match='solver revision'):
        world.soft.set_parameters(dict(solverRevision=1))
    with pytest.raises(ValueError, match='solver revision'):
        old.soft.set_parameters(dict(solverRevision=5))
    with pytest.raises(ValueError, match='requires an Ogden'):
        Q.cube_world(2, 2.5, 866., .495, [], 40.)


def test_ogden_solver_five_rejects_infeasible_boundary(monkeypatch):
    import numpy as np
    world, rows = _unload_ogden_cube(monkeypatch, 5)
    soft = world.soft
    before = soft.nodes('brain')['u'].copy()
    for key, p in rows:
        soft.set_dirichlet('brain', key, p, (1e-6,) * 3, (0., 0., -2. * p[2]))
    world.tick()
    report = soft.report('brain')
    assert report['invalidTrials'] == 2 and not report['converged'] and report['fallback']
    assert report['coldRestarts'] == 1
    assert np.array_equal(soft.nodes('brain')['u'], before) and not soft.nodes('brain')['v'].any()


def test_ogden_solver_five_retries_recoil_after_parting():
    import physics_brain_manipulation as probes
    trial = probes.probe('twist', 'ogden-elastic-1', solver=5)
    assert all(row['converged'] and not row['fallback'] for row in trial['rows'])
    split, after, recovery = trial['rows'][44:47]
    assert split['parted'] == 16 and after['right']['body']
    assert recovery['solver']['coldRestarts'] == 1
    residuals = recovery['solver']['newtonResiduals']
    assert max(residuals) > 1.e6 and residuals[-1] < 1.e-12
    assert recovery['maxUMm'] < after['maxUMm'] < .01


def test_replay_gauss_audit_reads_oblique_elements_and_detects_a_local_fold():
    import itertools
    import native_tick_trace as trace
    import numpy as np

    edges = np.array([[1., -.3, .4], [.2, 2., 0.], [0., .1, 1.7]])
    rest = np.array(list(itertools.product((0., 1.), repeat=3))) @ edges.T + [1., 2., 3.]
    u = np.ones_like(rest)

    class Field:
        def pieces(self, region):
            return dict(nodes=np.arange(8).reshape(1, 8), gid=[17], anchor=[22])

        def nodes(self, region):
            return dict(rest=rest, u=u)

    assert trace.gauss_audit(Field(), 'brain')['minJ'] == pytest.approx(1.)
    u[-1] -= 2. * edges[:, 2]
    r = trace.gauss_audit(Field(), 'brain')
    assert r['points'] == 8 and r['nonpositive'] == 2 and r['nonfinite'] == 0
    assert r['minJ'] == pytest.approx(1. - 2. * ((1. + 1./3.**.5)/2.)**2)
    assert r['gid'] == 17 and r['anchor'] == 22


def test_replay_gauss_audit_is_read_only():
    import native_tick_trace as trace
    world, _ = Q.cube_world(2, 2.5, 866., .495, [], 40.)
    world.soft.sync(world)
    before = world.snapshot()
    r = trace.gauss_audit(world.soft, 'brain')
    assert r['points'] == 64 and r['nonpositive'] == 0 and r['minJ'] == 1.
    assert world.snapshot() == before


def _gripped_region(revision, shift, lift):
    import physics_brain_manipulation as probes
    # A 4 x 12 x 12 mm tongue. Start just two mm beyond the jaw centre
    # on +Y. The narrow side limits the original active region.
    w, start, _ = probes.fixture('twist', 'ogden-elastic-1', 1., solver=revision, tongue_half_width=6)
    w.soft.declare('brain', (12., 7., 8.), (13., 5.05, 9.))
    w.set_goal(dict(kind='grasp', slot='right', parameters={'jawOpeningMm': 0.}))
    for _ in range(12):
        w.tick()
    x, y, z = start['right']
    w.set_goal(dict(kind='move', slot='right', pose=probes.pose((x, y+shift, z+lift), probes.DOWN),
                    speedMmPerSecond=5., angularDegPerSecond=45.))
    for _ in range(round(8 * (shift**2 + lift**2)**.5) + 5):
        w.tick()
        assert w.soft.report('brain')['converged'] and not w.attach.report()['parted']
    assert w.grasp.hand('right')['holding'] and w.soft.report('brain')['elements'] == 168
    return w


@pytest.mark.parametrize('shift,lift', [(1., 1.), (2., 0.)])
def test_ogden_held_region_growth(shift, lift):
    import numpy as np
    import native_tick_trace as trace

    def expand(world):
        world.soft.declare('brain', (12., 10., 8.), (13., 11., 9.))
        world.tick()
        report = world.soft.report('brain')
        assert report['elements'] == 312 and report['topologyChanged']
        return report

    old = _gripped_region(1, shift, lift)
    assert expand(old)['fallback']
    assert np.linalg.norm(old.grasp.hand('right')['reactionN']) == 0.
    w = _gripped_region(6, shift, lift)
    snapshot = w.snapshot()
    before = np.linalg.norm(w.grasp.hand('right')['reactionN'])
    assert before > .005
    result = expand(w)
    assert result['converged'] and not result['fallback']
    assert trace.gauss_audit(w.soft, 'brain')['minJ'] > 0.
    assert w.grasp.hand('right')['holding']
    assert np.linalg.norm(w.grasp.hand('right')['reactionN']) > .5 * before
    digest = w.digest()
    w.restore(snapshot)
    assert w.snapshot() == snapshot and w.soft.parameters['solverRevision'] == 6
    w.soft.set_parameters({'workers': 2, 'permuteTasks': True})
    assert expand(w)['converged'] and w.digest() == digest
    with pytest.raises(ValueError, match='solver revision'):
        w.soft.set_parameters({'solverRevision': 5})


def test_ogden_rest_region_growth_has_no_load(monkeypatch):
    import numpy as np
    monkeypatch.setattr(Q, 'BRAIN_LAW', 'ogden-elastic-1')
    monkeypatch.setattr(Q, 'SOLVER_REVISION', 6)
    w, side = Q.cube_world(4, 2., 4261.4, .49, [], 40., -19.)
    w.soft.declare('brain', (2., 4., 4.), (2., 4., 4.))
    w.tick()
    assert w.soft.report('brain')['elements'] == 32
    w.soft.declare('brain', (4., 4., 4.), (4., 4., 4.))
    w.tick()
    assert w.soft.report('brain')['elements'] == 64
    assert np.count_nonzero(w.soft.nodes('brain')['u']) == 0


def test_ogden_pending_growth_restores_during_grip():
    import numpy as np
    import physics_brain_manipulation as probes
    w, _, _ = probes.fixture('twist', 'ogden-elastic-1', 1., solver=6, tongue_half_width=6)
    w.contact.set_parameters(dict(autoRegion=True, regionHalfMm=(6., 5., 7.), recentreMm=.5))
    w.set_goal(dict(kind='grasp', slot='right', parameters={'jawOpeningMm': 0.}))
    for _ in range(12):
        w.tick()
    w.set_goal(dict(kind='move', slot='right', pose=probes.pose((12., 13., 15.), probes.DOWN),
                    speedMmPerSecond=5., angularDegPerSecond=45.))
    for _ in range(8):
        w.tick()
    w.contact.set_parameters(dict(regionHalfMm=(14., 14., 16.)))
    for _ in range(4):
        w.tick()
    assert w.soft.report('brain')['installTick'] == 25
    state = w.snapshot()
    w.tick()
    report = w.soft.report('brain')
    assert report['installed'] and report['fringeAdded'] > 0 and report['converged']
    assert np.linalg.norm(w.grasp.hand('right')['reactionN']) > .005
    digest = w.digest()
    w.restore(state)
    w.soft.set_parameters({'workers': 1})
    w.tick()
    assert w.digest() == digest
