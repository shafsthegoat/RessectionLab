"""Opt-in closure readiness: observable criteria, hidden ledger, bound records and guarded refusal."""
import json
import math

import numpy as np
import pytest

from scripts.generated_glioma_walkthrough_case import build_glioma_case
from resectionlab import (surgical_closure_readiness as readiness, surgical_operative_exposure as exposure,
                          surgical_vessel_bleeding as bleeding)
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_scene import SurgicalScene, propagate_original_target_memberships

AIM = [30., 29., 57.]


class OpenCoupon(SurgicalEngine):
    """An opened coupon with a 5 x 5 x 2 resected pit under the aim, so a cavity is open under the craniotomy.

    By default the pit's exposed tumour faces are already coagulated (dry); ``OozingCoupon`` keeps them oozing.
    """
    dry = True

    def __init__(self, scene, **kwargs):
        super().__init__(scene, **kwargs)
        bodies = self.state[exposure.PROPERTY]['bodies']
        bone = scene.properties[exposure.PROPERTY]['bodies']['bone']
        for name in ('scalp', 'dura'):
            bodies[name].update(angleRad=math.pi / 2, status='supported')
        bodies['bone'].update(status='parked', translationMm=np.subtract(bone['parkCenterMm'], bone['restCenterMm']).tolist())
        i, j, _ = np.rint(scene.inverse[:3, :3] @ AIM + scene.inverse[:3, 3]).astype(int)
        pit = []
        for di in range(-2, 3):
            for dj in range(-2, 3):
                ids = np.ravel_multi_index((np.full(scene.shape[2], i + di), np.full(scene.shape[2], j + dj),
                                            np.arange(scene.shape[2])), scene.shape)
                column = np.flatnonzero(np.asarray(self.occupancy()[ids]) != 0)
                pit.extend(int(ids[k]) for k in column[-2:])
        self.state['removed'] = sorted(pit)
        self._occupancy_cache = None
        if self.dry and bleeding.PROPERTY in self.state:
            bleeding._scan_ooze(self, self.state[bleeding.PROPERTY])
            for entry in self.state[bleeding.PROPERTY]['oozeCells'].values():
                entry[1], entry[3] = 0., 1


class OozingCoupon(OpenCoupon):
    dry = False


def _scene(with_bleeding):
    _, source, _ = build_glioma_case()
    declarations = dict(source.properties)
    if with_bleeding:
        declarations[bleeding.PROPERTY] = bleeding.declare(source.labels, source.regions, source.affine)
    else:
        declarations.pop(bleeding.PROPERTY, None)
    return propagate_original_target_memberships(source, SurgicalScene(
        source.labels, source.affine, source.regions, source.source, declarations))


@pytest.fixture(scope='module')
def scene():
    return _scene(True)


def step(engine, **action):
    response = engine.step({'slot': 'right', 'duration': .1, **action})
    assert response['status'] == 'accepted', response.get('reason')
    return response


def stop(engine, reason='goal-reached'):
    step(engine, operation='assessResection', duration=0, assessment={'decision': 'stop', 'reason': reason})


def windows(engine, seconds=20., radius=4., aim=AIM):
    for _ in range(2):
        step(engine, operation='inspect', bedSiteRasMm=aim, fieldOpticsRevision=2, fieldRadiusMm=radius, duration=seconds)


def assess(engine, guarded=True, **extra):
    return engine.step({'slot': 'right', 'operation': 'assessClosure', 'duration': 0,
                        'closureReadiness': {'revision': 1, 'guarded': guarded, **extra}})


def latest(engine):
    return engine.state[readiness.PROPERTY]['records'][-1]


def test_quiet_field_passes_on_observable_criteria_and_hides_the_ledger(scene):
    engine = OpenCoupon(scene)
    assert readiness.cavity_columns(engine)
    stop(engine)
    windows(engine)
    result = assess(engine, residualEstimateMm3='UNKNOWN', note='Planned extent reached.')
    assert result['status'] == 'accepted', result.get('reason')
    event = next(e for e in result['events'] if e['kind'] == 'closure_readiness_assessed')
    record = latest(engine)
    assert event['passed'] and record['passed'] and event['failedCriteria'] == []
    criteria = record['criteria']
    assert set(criteria) == {'stopDecision', 'footprintCoversCavity', 'fieldVisible', 'visibleReturn',
                             'retainedHaemostats', 'itemsCounted'}
    assert criteria['stopDecision']['category'] == 'planned extent reached'
    assert criteria['footprintCoversCavity']['cavityColumns'] == 25
    assert criteria['footprintCoversCavity']['cavityColumnsOutsideFootprint'] == 0
    assert min(criteria['fieldVisible']['footprintSeenFraction']) >= readiness.MIN_ASSESSABLE_FRACTION
    assert criteria['fieldVisible']['cavitySeenFraction'] == [1., 1., 1., 1.]
    assert [w['drainedOutOfViewMm3'] for w in criteria['visibleReturn']['windows']] == [0., 0.]
    assert record['engineLedger']['evidenceClass'] == 'engine-ledger'
    assert record['bindingDigest'].startswith('sha256:')
    assert record['validUntilElapsedSeconds'] == pytest.approx(record['elapsedSeconds'] + readiness.VALIDITY_SECONDS)
    public = engine.view()['operatorObservationV1']['closureReadiness']['records'][-1]
    assert 'engineLedger' not in public and public['passed']
    assert 'engineLedger' in engine.view()['closureReadinessV1']['records'][-1]
    restored = OpenCoupon.restore(scene, json.loads(json.dumps(engine.snapshot())), use_cache=False, force_verify=True)
    assert restored.state_id == engine.state_id and restored.history == engine.history


def test_each_observable_criterion_fails_on_its_own_evidence(scene):
    engine = OpenCoupon(scene)
    windows(engine)
    assess(engine)
    assert not latest(engine)['passed'] and not latest(engine)['criteria']['stopDecision']['passed']
    engine = OpenCoupon(scene)
    stop(engine)
    windows(engine, seconds=10.)
    assess(engine)
    assert 'at least 20' in latest(engine)['criteria']['fieldVisible']['reason']
    # The footprint must contain every cavity column: a footprint beside the pit fails and is not shrunk.
    engine = OpenCoupon(scene)
    stop(engine)
    windows(engine, radius=3., aim=[AIM[0] + 4., AIM[1], AIM[2]])
    assess(engine)
    coverage = latest(engine)['criteria']['footprintCoversCavity']
    assert not coverage['passed'] and coverage['cavityColumnsOutsideFootprint'] > 0
    assert coverage['cavityColumns'] == 25
    # An outstanding cottonoid fails the count.
    engine = OpenCoupon(scene)
    exposure._place_object(engine, 'field', 'cottonoid', [30., 29., 60.])
    stop(engine)
    windows(engine)
    assess(engine)
    items = latest(engine)['criteria']['itemsCounted']
    assert not items['passed'] and items['outstanding'][0]['kind'] == 'cottonoid'


def test_columns_hidden_by_liquid_count_against_the_record(scene):
    engine = OpenCoupon(scene)
    stop(engine)
    step(engine, operation='inspect', bedSiteRasMm=AIM, fieldOpticsRevision=2, fieldRadiusMm=4.)
    for i, j, k in engine.state['observations'][-1]['after']['assessableColumns']:
        engine.state['fluid'][str(int(np.ravel_multi_index((i, j, k + 1), scene.shape)))] = 1.5
    windows(engine)
    assess(engine)
    visible = latest(engine)['criteria']['fieldVisible']
    assert not visible['passed'] and 'were seen' in visible['reason']
    assert max(visible['columnsHiddenByLiquid']) > 0
    assert min(visible['footprintSeenFraction']) < readiness.MIN_ASSESSABLE_FRACTION


def test_gross_gain_and_liquid_leaving_the_view_both_fail_the_return(scene):
    def recorded(change):
        engine = OpenCoupon(scene)
        stop(engine)
        windows(engine)
        window = engine.state['observations'][-1]
        change(window['before'], window['after'])
        assess(engine)
        return latest(engine)['criteria']['visibleReturn']

    def rise(before, after):
        after['pools'] = [{'ij': [1, 2], 'topRasMm': [0., 0., 0.], 'mixedFluidMm3': 1.2}]

    def drain(before, after):
        before['pools'] = [{'ij': [1, 2], 'topRasMm': [0., 0., 0.], 'mixedFluidMm3': .5}]
        after['pools'] = []
    risen = recorded(rise)
    assert not risen['passed'] and risen['windows'][1]['grossGainMm3'] == pytest.approx(1.2)
    drained = recorded(drain)
    assert not drained['passed'] and drained['windows'][1]['drainedOutOfViewMm3'] == pytest.approx(.5)
    assert drained['windows'][1]['grossLossMm3'] == pytest.approx(.5) and 'cannot see' in drained['reason']


def test_hidden_bleeding_never_gates_closure_but_is_recorded_as_a_consequence(scene, monkeypatch):
    engine = OpenCoupon(scene)
    engine.state[bleeding.PROPERTY]['reservoirMm3']['ooze:unreached'] = .3
    stop(engine)
    windows(engine)
    assess(engine, guarded=True)
    record = latest(engine)
    assert record['passed'] and record['engineLedger']['status'] == 'bleeding'
    assert record['engineLedger']['blockedReservoirMm3'] == pytest.approx(.3)
    monkeypatch.setattr(readiness, '_layer_closing', lambda before, after: 'dural stay removed')
    step(engine, operation='inspect')
    began = engine.state[readiness.PROPERTY]['closureBegan']
    assert began['haemostasis'] == 'resolved-by-recorded-criteria'
    assert began['unseenBleedingAtClosure']['status'] == 'bleeding'
    assert 'haematoma' in began['unseenBleedingAtClosure']['consequence']
    public = engine.view()['operatorObservationV1']['closureReadiness']
    assert 'unseenBleedingAtClosure' not in public['closureBegan']


def test_missing_bleeding_model_makes_the_ledger_unknown():
    engine = OpenCoupon(_scene(False))
    stop(engine)
    windows(engine)
    assess(engine)
    ledger = latest(engine)['engineLedger']
    assert ledger['status'] == 'UNKNOWN' and 'openVesselWounds' not in ledger


def test_invalid_requests_are_atomic(scene):
    engine = OpenCoupon(scene)
    before = engine.state_id
    for request in ({'revision': 4, 'guarded': True}, {'revision': 1}, {'revision': 1, 'guarded': 1},
                    {'revision': 1, 'guarded': True, 'residualEstimateMm3': -1.},
                    {'revision': 1, 'guarded': True, 'extra': 0}):
        assert engine.step({'slot': 'right', 'operation': 'assessClosure', 'duration': 0,
                            'closureReadiness': request})['status'] == 'rejected'
    assert engine.step({'slot': 'right', 'operation': 'assessClosure', 'duration': .1,
                        'closureReadiness': {'revision': 1, 'guarded': True}})['status'] == 'rejected'
    assert engine.state_id == before
    assess(engine, guarded=True)
    assert assess(engine, guarded=False)['reasonCode'] == 'CLOSURE_READINESS_GUARD_CANNOT_BE_RELAXED'


def test_guarded_closure_is_bound_to_the_assessed_state_and_its_validity(scene, monkeypatch):
    monkeypatch.setattr(readiness, '_layer_closing', lambda before, after: 'dural stay removed')
    guarded = OpenCoupon(scene)
    assess(guarded, guarded=True)
    before = guarded.state_id
    refused = guarded.step({'slot': 'right', 'operation': 'inspect', 'duration': .1})
    assert refused['reasonCode'] == 'CLOSURE_READINESS_REQUIRED' and guarded.state_id == before
    unguarded = OpenCoupon(scene)
    assess(unguarded, guarded=False)
    step(unguarded, operation='inspect')
    began = unguarded.state[readiness.PROPERTY]['closureBegan']
    assert began['haemostasis'] == 'unresolved' and began['trigger'] == 'dural stay removed'
    assert assess(unguarded, guarded=False)['reasonCode'] == 'CLOSURE_READINESS_AFTER_CLOSURE_BEGAN'
    # Every field-covering transition is checked while the dural opening is uncovered, not only the first.
    passing = OpenCoupon(scene)
    stop(passing)
    windows(passing)
    assess(passing, guarded=True)
    step(passing, operation='inspect')
    step(passing, operation='inspect', duration=1.)
    state = passing.state[readiness.PROPERTY]
    assert state['closureBegan']['haemostasis'] == 'resolved-by-recorded-criteria'
    assert len(state['closureChecks']) == 2
    # The record expires after its declared validity.
    for _ in range(math.ceil((readiness.VALIDITY_SECONDS - 1.1) / 30.)):
        step(passing, operation='inspect', duration=30.)  # Each starts inside the validity window.
    assert passing.step({'slot': 'right', 'operation': 'inspect', 'duration': .1})['reasonCode'] == \
        'CLOSURE_READINESS_REQUIRED'
    # A record is bound to the removed cells it assessed, not to their count.
    swapped = OpenCoupon(scene)
    stop(swapped)
    windows(swapped)
    assess(swapped, guarded=True)
    removed = swapped.state['removed']
    removed[-1] = int(np.flatnonzero(scene.labels.ravel())[0])
    assert len(removed) == len(set(removed))
    assert swapped.step({'slot': 'right', 'operation': 'inspect', 'duration': .1})['reasonCode'] == \
        'CLOSURE_READINESS_REQUIRED'


def test_stop_reasons_have_truthful_categories():
    categories = readiness.STOP_REASONS
    assert categories['declared-budget-spent'] == 'operator time budget'
    assert categories['vascular-risk'] == 'vascular boundary'
    assert categories['field-visibility'] == 'field visibility'
    assert categories['goal-reached'] == 'planned extent reached'
    from resectionlab.surgical_resection_assessment import REASONS
    assert set(categories) == set(REASONS)


def test_layer_closing_detects_returned_sheets_fixtures_and_stays(scene):
    before = OpenCoupon(scene)
    after = before.clone()
    assert readiness._layer_closing(before, after) is None
    after.state[exposure.PROPERTY]['bodies']['dura']['angleRad'] -= .1
    assert readiness._layer_closing(before, after) == 'dura returned'
    after = before.clone()
    after.state[exposure.PROPERTY]['bodies']['bone']['status'] = 'free'
    assert readiness._layer_closing(before, after) == 'bone flap lifted from its rest'
    stayed = before.clone()
    exposure._place_object(stayed, 'dura', 'retaining-stay', [30., 29., 70.])
    after = stayed.clone()
    after.state[exposure.PROPERTY]['objects'][-1]['status'] = 'carried'
    assert readiness._layer_closing(stayed, after) == 'dural stay removed'
    after = before.clone()
    exposure._place_object(after, 'dura', 'suture', [30., 29., 70.])
    assert readiness._layer_closing(before, after) == 'closure fixture placed'


def test_episodes_without_readiness_keep_their_transitions(scene):
    engine = OpenCoupon(scene)
    step(engine, operation='inspect', bedSiteRasMm=AIM, fieldOpticsRevision=2, duration=2.)
    observation = engine.state['observations'][-1]
    assert readiness.PROPERTY not in engine.state and 'assessableColumns' not in observation['after']
    assert 'liningCoveredColumns' not in observation['after'] and observation['radiusMm'] == 3.
    assert 'closureReadiness' not in engine.view()['operatorObservationV1']


def test_tumour_bed_ooze_in_the_seen_cavity_fails_the_windows(scene):
    engine = OozingCoupon(scene)
    stop(engine)
    windows(engine)
    assess(engine)
    record = latest(engine)
    assert not record['passed'] and record['criteria']['fieldVisible']['passed']
    assert not record['criteria']['visibleReturn']['passed']
    assert record['criteria']['visibleReturn']['windows'][1]['grossGainMm3'] >= readiness.RETURN_THRESHOLD_MM3
    assert record['engineLedger']['activeOozeSites'] > 0
