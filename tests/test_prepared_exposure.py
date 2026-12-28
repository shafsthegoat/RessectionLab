"""Tests for opt-in prepared cranial exposure (mode supported-bodies)."""
from __future__ import annotations

import copy
import math
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'scripts')]

import plan_opening_by_rule as rule  # noqa: E402
from resectionlab import surgical_host_rehearsal as hr  # noqa: E402
from resectionlab import surgical_operative_exposure as oe  # noqa: E402
from resectionlab.core import thaw_json  # noqa: E402
from resectionlab.surgical_engine import SurgicalEngine  # noqa: E402
from resectionlab.surgical_rl_protection import GuardConfig, ProtectionAnnotation, ProtectionSet  # noqa: E402
from resectionlab.surgical_scene import from_case  # noqa: E402
from tests.test_surgical_host_rehearsal import sphere_host  # noqa: E402


@pytest.fixture(scope='module')
def host_study():
    return sphere_host()


@pytest.fixture(scope='module')
def prepared_built(host_study):
    derived, scene, landmarks = hr.build_host_rehearsal(
        host_study,
        operative_scenario=True,
        prepared_exposure={
            'mode': 'supported-bodies',
            'rule': {
                'schema': 'resectionlab.opening-by-rule.v1',
                'candidateRank': 0,
                'marginMm': 5.0,
                'extentPercentile': 90.0,
                'normalSource': 'calvarial-fit',
            },
        },
    )
    return derived, scene, landmarks


def _scene_with_prepared_edit(derived, mapping, mutator):
    md = thaw_json(derived.metadata)
    mutator(md['surgical_properties'])
    case2 = replace(derived, metadata=md)
    return from_case(case2, mapping)


def test_prepared_metadata_and_scene_identity_opt_in(host_study, prepared_built):
    plain_case, plain_scene, _ = hr.build_host_rehearsal(
        host_study, operative_scenario=True,
    )
    assert 'integrated_rehearsal' not in plain_case.metadata
    assert 'preparedExposureV1' not in plain_scene.properties
    assert oe.prepared_removed_cells(plain_scene) == frozenset()

    prep_case, prep_scene, landmarks = prepared_built
    ir = prep_case.metadata['integrated_rehearsal']
    assert ir['stage'] == 'prepared_exposure_assumed'
    assert ir['sourceImageRole'] == 'acquired_baseline_before_assumed_exposure'
    assert ir['intact_head_access_supported'] is False
    assert isinstance(ir['assumptions'], (list, tuple)) and ir['assumptions']

    prop = prep_scene.properties['preparedExposureV1']
    assert prop['schema'] == 'resectionlab.prepared-exposure.v1'
    assert prop['mode'] == 'supported-bodies'
    assert prop['provenance'] == 'assumed-research'
    assert prop['openingActions'] == 0
    assert prop['sourceHostCaseHash'] == host_study.semantic_hash
    assert prop['sourceHostRevision'] == host_study.revision
    assert prop['rule']['normalSource'] == 'calvarial-fit'
    assert prep_scene.identity != plain_scene.identity
    assert 'preparedExposure' in landmarks


def test_prepared_engine_state_zero_fabrication_and_replay_invariance(prepared_built):
    _, scene, _ = prepared_built
    eng = SurgicalEngine(scene)
    assert eng.actions == []
    assert eng.history == []
    assert eng.state['elapsedSeconds'] == 0.0
    assert eng.state['travelMm'] == 0.0
    assert eng.state['debrisMm3'] == 0.0
    assert eng.state.get('injuryV1', {}).get('events', []) == []
    assert eng.state.get('vesselEncounters', []) == []
    exp = eng.state[oe.PROPERTY]
    assert exp['bodies']['scalp']['status'] == 'supported'
    assert exp['bodies']['dura']['status'] == 'supported'
    assert exp['bodies']['bone']['status'] == 'parked'
    assert [o['id'] for o in exp['objects']] == ['retaining-stay-1', 'retaining-stay-2']
    assert eng.state['slots']['left']['active'] is False
    assert eng.state['slots']['right']['active'] is False

    view = eng.view()
    assert view['operativeExposureV1']['accessOpen'] is True
    assert view['operativeExposureV1']['preparedExposure']['openingActions'] == 0

    fresh_eng = eng.fresh()
    assert fresh_eng.state_id == eng.state_id
    assert eng.branch(0).state_id == eng.state_id
    reloaded = SurgicalEngine.restore(scene, eng.snapshot(), force_verify=True)
    assert reloaded.state_id == eng.state_id


def test_prepared_patch_publication_reports_the_recorded_work_site(prepared_built):
    from types import SimpleNamespace
    from resectionlab.surgical_patch_centre import publication
    from resectionlab.surgical_tissue_mechanics_v4 import FIELD

    _, scene, marks = prepared_built
    centre = (np.asarray(marks['corticalContactRasMm']) + scene.affine[:3, 0]).tolist()
    engine = SimpleNamespace(state={FIELD: {'declaration': {'centerRasMm': centre}},
                                    'deformationModel': {'velocities': {}}})
    reading = publication(scene, marks, engine)
    assert reading['centreRasMm'] == centre
    assert reading['source'] == 'recorded tissue mechanics centre'


def test_prepared_accounting_excludes_assumed_kerf_and_preserves_injury(host_study, prepared_built):
    plain_case, plain_scene, _ = hr.build_host_rehearsal(
        host_study, operative_scenario=True,
    )
    _, prep_scene, _ = prepared_built
    plain_eng = SurgicalEngine(plain_scene)
    prep_eng = SurgicalEngine(prep_scene)

    assert 'preparationRemovedMm3' not in plain_eng.metrics()
    m0 = prep_eng.metrics()
    assert m0['removedByLabelMm3'] == {}
    assert m0['targetRemovedMm3'] == 0
    assert m0['nonTargetRemovedMm3'] == 0.0
    assert m0['preparationRemovedMm3'] == pytest.approx(
        prep_scene.properties['preparedExposureV1']['carvedVolumesMm3']['kerfMm3'], abs=1e-6)

    # Simulate removing one real target tumour cell and one non-target cortex cell + real laceration.
    tumour_id = next(r['id'] for r in prep_scene.regions if r['target'])
    cortex_id = next(r['id'] for r in prep_scene.regions if r['name'] == 'Cerebral cortex')
    tumour_cell = int(np.flatnonzero(prep_scene.labels == tumour_id)[0])
    cortex_cell = int(np.flatnonzero(prep_scene.labels == cortex_id)[0])
    assert tumour_cell not in oe.prepared_removed_cells(prep_scene)
    prep_eng.state['removed'].extend([tumour_cell, cortex_cell])
    prep_eng.state['injuryV1']['lacerated'] = [tumour_cell]
    prep_eng.state['injuryV1']['contused'] = [cortex_cell]
    m1 = prep_eng.metrics()
    assert m1['preparationRemovedMm3'] == m0['preparationRemovedMm3']
    assert m1['removedByLabelMm3'] == {'Tumour rim': prep_scene.voxel_mm3, 'Cerebral cortex': prep_scene.voxel_mm3}
    # Lacerated tumour cell earns 0 treatment credit and stays counted in injuryLaceratedTargetMm3.
    assert m1['targetRemovedMm3'] == 0
    assert m1['injuryLaceratedTargetMm3'] == pytest.approx(prep_scene.voxel_mm3)
    assert m1['nonTargetRemovedMm3'] == pytest.approx(prep_scene.voxel_mm3)


def test_prepared_validator_refusals(prepared_built):
    prep_case, prep_scene, _ = prepared_built
    mapping = list(prep_scene.regions)

    # 1. Declaration-level refusals (schema / actions / runs / volume / host mismatch)
    cases = [
        ('wrong schema', lambda p: p['preparedExposureV1'].update(schema='wrong')),
        ('null declaration', lambda p: p.update(preparedExposureV1=None)),
        ('wrong mode', lambda p: p['preparedExposureV1'].update(mode='conditional-aperture')),
        ('nonzero openingActions', lambda p: p['preparedExposureV1'].update(openingActions=1)),
        ('host mismatch', lambda p: p['preparedExposureV1'].update(sourceHostCaseHash='sha256:0000')),
        ('planned entry mismatch', lambda p: p['preparedExposureV1']['plannedOpening'].update(entryRasMm=[0., 0., 0.])),
        ('kerfCellRuns mismatch', lambda p: p['preparedExposureV1']['initial']['kerfCellRuns'].pop()),
        ('duralOpening columnRuns mismatch', lambda p: p['preparedExposureV1']['duralOpening']['columnRuns'].pop()),
        ('duralOpening centre mismatch', lambda p: p['preparedExposureV1']['duralOpening'].update(centerRasMm=[0., 0., 0.])),
        ('carvedVolumesMm3 mismatch', lambda p: p['preparedExposureV1']['carvedVolumesMm3'].update(kerfMm3=0.0)),
        ('carved label swapped', lambda p: p['preparedExposureV1']['carvedVolumesMm3'].update(
            byLabelMm3={'Tumour rim': p['preparedExposureV1']['carvedVolumesMm3']['kerfMm3']})),
        ('angle below supported minimum', lambda p: p['preparedExposureV1']['initial'].update(scalpAngleRad=0.5)),
        ('boneRest missing', lambda p: p['operativeExposureV1'].pop('boneRest')),
        ('exterior missing', lambda p: p['operativeExposureV1'].pop('exterior')),
        ('bad bone attachment seam', lambda p: p['operativeExposureV1']['bodies']['bone']['seamEdges'][0].__setitem__(1, 0)),
        ('duplicate attachment', lambda p: p['operativeExposureV1']['bodies']['dura']['hingeEdges'].append(
            p['operativeExposureV1']['bodies']['dura']['hingeEdges'][0])),
    ]
    for label, fn in cases:
        bad_scene = _scene_with_prepared_edit(prep_case, mapping, fn)
        with pytest.raises(ValueError) as err:
            SurgicalEngine(bad_scene)
        msg = str(err.value)
        assert ('PREPARED_EXPOSURE_INCONSISTENT' in msg or 'OPERATIVE_EXPOSURE' in msg
                or 'OPERATIVE_EXTERIOR_PLANE_REQUIRED' in msg), f'{label}: {msg}'

    # 2. Direct validate_prepared_exposure post-init consistency refusals
    eng = SurgicalEngine(prep_scene)
    good_state = copy.deepcopy(eng.state)

    mutations = [
        ('missing seam cut', lambda s: s[oe.PROPERTY]['bodies']['scalp']['cut'].pop()),
        ('mismatched cutEdges', lambda s: s['cutEdges'].pop()),
        ('wrong reflection angle', lambda s: s[oe.PROPERTY]['bodies']['dura'].update(angleRad=1.6)),
        ('wrong moment', lambda s: s[oe.PROPERTY]['bodies']['scalp'].update(momentNmm=0.0)),
        ('stay reaction mismatch', lambda s: s[oe.PROPERTY]['objects'][0].update(reactionMomentNmm=0.0)),
        ('stay identity mismatch', lambda s: s[oe.PROPERTY]['objects'][1].update(id=s[oe.PROPERTY]['objects'][0]['id'])),
        ('stay position shifted', lambda s: s[oe.PROPERTY]['objects'][1].update(positionMm=[0.0, 0.0, 0.0])),
        ('parked bone off support', lambda s: s[oe.PROPERTY]['bodies']['bone'].update(translationMm=[5.0, 0.0, 0.0])),
        ('missing kerf removal', lambda s: s['removed'].pop()),
        ('active parked hand', lambda s: s['slots']['left'].update(active=True)),
        ('inserted parked hand', lambda s: s['slots']['right'].update(inserted=True)),
        ('parked hand violating exterior', lambda s: s['slots']['left'].update(
            position=list(prep_scene.properties['preparedExposureV1']['plannedOpening']['targetRasMm']))),
        ('stay collides with moved bone', lambda s: s[oe.PROPERTY]['objects'][0].update(
            sourceCell=int(prep_scene.properties['operativeExposureV1']['bodies']['bone']['cells'][0]),
            fixedPositionMm=list(eng.scene.points([prep_scene.properties['operativeExposureV1']['bodies']['bone']['cells'][0]])[0]))),
    ]
    for label, mutate in mutations:
        eng.state = copy.deepcopy(good_state)
        mutate(eng.state)
        with pytest.raises(ValueError, match='PREPARED_EXPOSURE_INCONSISTENT'):
            oe.validate_prepared_exposure(eng)

    # 3. Protected membership refusal (kerf or parked hand near protected annotation)
    eng.state = copy.deepcopy(good_state)
    kerf_mask = np.zeros(prep_scene.shape, dtype=bool)
    kerf_mask.flat[int(eng.state['removed'][0])] = True
    ann = ProtectionAnnotation.from_mask(prep_scene, 'prot-kerf', kerf_mask, provenance='assumed-research')
    ps = ProtectionSet(prep_scene, (ann,), clearance_mm=2.0, required=(), strict=False)
    with pytest.raises(ValueError, match='PREPARED_EXPOSURE_INCONSISTENT: protected cells overlap kerf'):
        SurgicalEngine(prep_scene, protection=ps, guard_config=GuardConfig(require_critical_coverage=False))


def test_plan_opening_by_rule_prepared_candidate_mode(host_study, monkeypatch):
    def reject_pilot(*args, **kwargs):
        pytest.fail('Prepared geometry must not require a burr port')

    monkeypatch.setattr(hr, 'burr_hole', reject_pilot)
    settle = rule.settle_opening_candidate
    refused = []

    def validate_candidate(engine, outward):
        if not refused:
            refused.append(engine.scene.identity)
            raise ValueError('PREPARED_EXPOSURE_NOT_PASSIVELY_STABLE: Dura (assumed) and Vein')
        return settle(engine, outward)

    monkeypatch.setattr(rule, 'settle_opening_candidate', validate_candidate)
    roles = hr.host_roles(host_study, include_source_tracts=True)[0]
    axes = rule.corridor_axes(host_study, roles)[:1]
    normal = rule.calvarial_normal(host_study, roles, axes[0])
    attempts = []
    built = rule.evaluate_prepared(
        host_study, axes[0], 22.0, dural_margin_mm=7.0,
        attempts=attempts,
        rule_meta={'schema': 'resectionlab.opening-by-rule.v1', 'candidateRank': 0,
                   'marginMm': 5.0, 'extentPercentile': 90.0, 'normalSource': 'calvarial-fit'},
    )
    case, scene, landmarks = built
    assert 'preparedExposureV1' in scene.properties
    assert landmarks['preparedExposure']['openingActions'] == 0
    assert landmarks['preparedExposure']['plannedOpening']['duralMarginMm'] == 7.0
    assert scene.identity not in refused
    assert any(row.get('reason', '').endswith('Dura (assumed) and Vein') for row in attempts[:-1])
    assert attempts[-1]['status'] == 'feasible'
    proof = landmarks['preparedPassiveSettle']
    assert proof['atRest'] or proof['seconds'] >= 120
    assert not scene.properties[oe.PROPERTY]['bodies']['bone']['portCells']
    engine = SurgicalEngine(scene)
    assert engine.state['elapsedSeconds'] == 0. and not engine.actions
    centre = np.asarray(landmarks['corticalContactRasMm'])
    assert oe.prepared_corridor_blocker(engine, centre, check_vessels=False) is None
    rim = centre + np.asarray(landmarks['lateralRasUnit']) * landmarks['preparedExposure']['duralOpening']['radiusMm']
    assert oe.prepared_corridor_blocker(engine, rim, check_vessels=False) == 'OUTSIDE_DURAL_FOOTPRINT'


@pytest.mark.parametrize(('centre', 'recentre', 'admitted'), [
    ((12., 12., 10.), True, True),
    ((12., 4., 10.), True, False),
    ((12., 12., 6.), False, False),
    ((12., 12., 6.), True, True),
])
def test_prepared_embedding_requires_a_movable_node_in_the_box(centre, recentre, admitted):
    from types import SimpleNamespace
    from rehearse_host_glioma import prepared_vessel_declaration
    from resectionlab import surgical_embedded_vessels as vessels
    from resectionlab import surgical_tissue_mechanics_v4 as hex8
    from resectionlab import surgical_vessel_lumen as lumen
    from tests.test_surgical_embedded_vessels import vessel_scene

    engine = SurgicalEngine(vessel_scene())
    patch = hex8.default_declaration(centre, half_width_mm=4., cells_per_element=2, recentre=recentre)
    setup = engine.step({'slot': 'left', 'operation': 'configure', 'clockRevision': 1,
                         'steppingRevision': 2, 'worldClockHz': 40, 'tissueMechanics': patch})
    assert setup['status'] == 'accepted', setup['reason']
    action = {'slot': 'left', 'operation': 'configure',
              'embeddedVessels': vessels.default_declaration(['path-0'], margin_mm=6.)}
    # The engine allows the margin to include a fully fixed rod. Preparation
    # uses the movable span and retains the original lumen in either case.
    assert engine.preview(action, include_view=False)['status'] == 'accepted'
    before = engine.state_id
    notes = []
    result = prepared_vessel_declaration(SimpleNamespace(engine=engine), action, notes, max_paths=32)
    assert engine.state_id == before and lumen.enabled(engine)
    assert notes[0]['admittedPaths'] == (['path-0'] if admitted else [])
    if admitted:
        assert result == action
    else:
        assert result is None
        assert notes[0]['refusedPaths'] == [
            {'path': 'path-0', 'reason': 'EMBEDDED_VESSELS_NO_MOVABLE_NODE_IN_WORK_COLUMN'},
        ]


def test_prepared_vessel_declaration_keeps_only_paths_admitted_by_the_patch(monkeypatch):
    from types import SimpleNamespace
    import rehearse_host_glioma as driver
    from rehearse_host_glioma import prepared_vessel_declaration
    from resectionlab import surgical_embedded_vessels as vessels

    def step(action):
        if 'edge' in action['embeddedVessels']['paths']:
            return {'status': 'rejected', 'reason': 'EMBEDDED_VESSELS_PATH_OUTSIDE_PATCH'}
        return {'status': 'accepted', 'reason': None}

    engine = SimpleNamespace(fork=lambda: SimpleNamespace(step=step))
    rod = SimpleNamespace(rest=np.array([[0., 0., 0.], [.5, .5, .5], [1., 1., 1.]]), arc_ends=[0, -1])
    monkeypatch.setattr(driver, 'prepared_work_column_box', lambda _: (np.zeros(3), np.ones(3)))
    monkeypatch.setattr(vessels, '_geometry', lambda _: {'inside': rod})
    monkeypatch.setattr(vessels, '_index', lambda _, points: points)
    action = {'slot': 'left', 'operation': 'configure', 'embeddedVessels': {
        'revision': 1, 'paths': ['edge', 'inside'], 'marginMm': 6.}}
    notes = []
    selected = prepared_vessel_declaration(SimpleNamespace(engine=engine), action, notes, max_paths=1)
    assert selected == {**action, 'embeddedVessels': {**action['embeddedVessels'], 'paths': ['inside']}}
    assert action['embeddedVessels']['paths'] == ['edge', 'inside']
    assert notes == [{'item': 'embeddedVessels', 'status': 'admitted-subset', 'admittedPaths': ['inside'],
                      'refusedPaths': [{'path': 'edge', 'reason': 'EMBEDDED_VESSELS_PATH_OUTSIDE_PATCH'}]}]


def test_prepared_corridor_checks_the_proximal_handpiece_against_the_posed_flap():
    from types import SimpleNamespace
    from resectionlab.geometry import GeometryScene, capsule_voxel_indices
    from resectionlab.surgical_occupancy import MaterialOccupancy
    from resectionlab import surgical_removal_field as removal_field
    from resectionlab.surgical_tool_profiles import PROFILE_INDEX

    labels = np.zeros((25, 25, 110), dtype=np.int32)
    site = np.array([12., 12., 5.])
    labels[12, 12, 5] = 1
    labels[0, 0, 10] = 2
    source = np.ravel_multi_index((0, 0, 10), labels.shape)
    posed = np.ravel_multi_index((18, 12, 97), labels.shape)
    i, j = np.mgrid[8:17, 8:17]
    aperture = np.ravel_multi_index((i.ravel(), j.ravel(), np.full(i.size, 15)), labels.shape)
    regions = [{'id': 1, 'name': 'Cerebral cortex', 'material': 'soft_tissue'},
               {'id': 2, 'name': 'Scalp skin', 'material': 'soft_tissue'}]
    scene = SimpleNamespace(
        labels=labels, shape=labels.shape, affine=np.eye(4), inverse=np.eye(4), regions=regions,
        points=lambda ids: np.asarray(np.unravel_index(ids, labels.shape)).T,
        properties={oe.PROPERTY: {'exterior': {'normalRas': [0., 0., 1.]},
                                  'bodies': {'dura': {'cells': aperture}}}},
    )
    grid = GeometryScene(np.zeros_like(labels), scene.affine)
    engine = SimpleNamespace(
        scene=scene, tools={'cusa': {}}, _bone_rest=(), _protected_ids=set(),
        _operative_body_for_cell={source: 'scalp'}, by_label={row['id']: row for row in regions},
        state={'slots': {'right': {'instrument': 'cusa', 'parameters': {}}},
               'cusaV4': {removal_field.PROPERTY: {
                   'revision': removal_field.REVISION_2, 'declaration': {'tipOuterDiameterMm': 2.},
               }},
               oe.PROPERTY: {'objects': [], 'bodies': {'scalp': {'angleRad': 2.}, 'dura': {'angleRad': 2.},
                                                       'bone': {'status': 'parked'}}}},
        parameters=lambda slot: {'radiusMm': 1., 'operativeToolProfileV1': PROFILE_INDEX['cusa_flat_tip'],
                                 'operativeToolAssemblyRevision': 2},
        cells=lambda *query: np.ravel_multi_index(capsule_voxel_indices(grid, *query).T, labels.shape),
        occupancy=lambda: MaterialOccupancy(labels, {source}, {posed: source + 1}),
    )
    assert oe.prepared_corridor_blocker(engine, site, check_vessels=False) is None
    assert oe.prepared_corridor_blocker(engine, site, check_vessels=False, full_profile=True) == (
        'REFLECTED_OR_PARKED:Scalp skin'
    )
    engine.occupancy = lambda: MaterialOccupancy(labels, (), {})
    assert oe.prepared_corridor_blocker(engine, site, check_vessels=False, full_profile=True) is None


@pytest.mark.parametrize('blocked', [False, True])
def test_prepared_standoff_records_only_a_guarded_insertion(monkeypatch, blocked):
    import rehearse_host_glioma as driver
    from resectionlab import surgical_cusa_flat_tip as flat_tip
    from resectionlab import surgical_tissue_mechanics_v4 as hex8

    class FakeEngine:
        state_id = 'state-1'

        def __init__(self, state):
            self.actions = []
            self.state = state

        def fork(self):
            fork = FakeEngine(copy.deepcopy(self.state))
            fork.trial = True
            return fork

        def metrics(self):
            return {'targetRemovedMm3': 0., 'nonTargetRemovedMm3': 0.}

        def step(self, action, **kwargs):
            slot = self.state['slots'][action['slot']]
            if action['operation'] == 'exchange':
                slot['instrument'] = action['instrument']
            if action['operation'] == 'place':
                slot['inserted'] = True
            if 'path' in action:
                if blocked:
                    assert self.trial
                    return {'status': 'rejected', 'reason': 'SHAFT_COLLISION'}
                slot.update(action['path'][-1])
            self.actions.append(action)
            return {'status': 'accepted', 'events': [], 'metrics': self.metrics()}

    class FakeLive:
        check = staticmethod(lambda: None)

        def __init__(self):
            self.scene = type('Scene', (), {
                'identity': 'scene-1',
                'affine': np.eye(4),
                'inverse': np.eye(4),
                'labels': np.zeros((4, 4, 4), dtype=int),
                'shape': (4, 4, 4),
                'regions': [],
                'spacing': np.ones(3),
                'voxel_mm3': 1.,
                'properties': {'hostRehearsalV1': {'entry': {'entryRasMm': [0., 0., 0.]}},
                               'operativeExposureV1': {'bodies': {}}},
                'points': lambda _s, ids: np.zeros((len(ids), 3)),
            })()
            self.rows = []
            self.saved = []
            self.phase = None
            slots = {
                'left': {'instrument': 'cranial_drill', 'position': [-20., 0., 50.],
                         'quaternion': [1., 0., 0., 0.], 'active': False, 'inserted': False, 'parameters': {}},
                'right': {'instrument': 'cusa', 'position': [20., 0., 50.],
                          'quaternion': [1., 0., 0., 0.], 'active': False, 'inserted': False,
                          'parameters': {}, 'contactGeometry': [{'part': 'working', 'radiusMm': 1.}]},
            }
            self.engine = FakeEngine({
                'slots': slots, hex8.FIELD: {'declaration': {'centerRasMm': [0., 0., 0.], 'halfWidthMm': 6.}},
            })
            self.view = {'slots': slots}
            self.last = {'position': 0, 'view': self.view}

        def step(self, _label, action, *, allowed_partial=()):
            return self.engine.step(action)

        def save(self, name):
            self.saved.append((name, self.engine.state['slots']['left']['instrument'],
                               self.engine.state['slots']['right']['instrument']))

    monkeypatch.setattr('resectionlab.surgical_operative_exposure._access', lambda _e: True)
    monkeypatch.setattr(oe, 'prepared_corridor_blocker', lambda *args, **kwargs: None)
    monkeypatch.setattr(flat_tip, 'outer_radius', lambda _e: 1.)
    monkeypatch.setattr(hex8, 'enabled', lambda _e: True)
    monkeypatch.setattr('resectionlab.surgical_patch_centre.registered_sites',
                        lambda _s, _l, engine=None: iter([(np.array([0., 0., 0.]), np.array([0., 0., 1.]))]))
    live = FakeLive()
    out = driver.finish_exposed_field(live, {'sceneId': 'scene-1'}, fixed_patch_column=True)
    assert out['position'] == len(live.engine.actions)
    if blocked:
        assert out['cusaAccess'] == 'view-only' and out['cusaAccessReason'] == 'SHAFT_COLLISION'
        assert out['cusaStandoffPlannedOnly'] is True
        assert out['cusaStandoffRasMm'] == [0., 0., 2.]
        assert not live.engine.actions and not live.saved
        assert not any(slot['inserted'] for slot in live.engine.state['slots'].values())
        return
    assert out['cusaAccess'] == 'clear' and out['standOffAbovePosedPiaMm'] == 2.
    assert live.engine.actions[0] == {
        'slot': 'left', 'operation': 'exchange', 'duration': .1, 'instrument': 'frazier_suction',
    }
    assert live.engine.state['slots']['left']['instrument'] == 'frazier_suction'
    assert live.engine.state['slots']['left']['inserted'] is False
    assert live.saved[0] == ('cusa-approach-start', 'frazier_suction', 'cusa')
