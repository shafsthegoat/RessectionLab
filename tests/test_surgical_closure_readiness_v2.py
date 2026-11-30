"""Closure readiness revision 2: angled wall sightlines, one bound record, the unseeable cap and clear irrigation."""
import json
import math
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab import surgical_closure_readiness as readiness, surgical_vessel_bleeding as bleeding
from tests.test_surgical_closure_readiness import AIM, OozingCoupon, OpenCoupon, _scene, latest, step, stop


@pytest.fixture(scope='module')
def scene():
    return _scene(True)


def _direction(tilt_deg, azimuth_deg):
    t, a = math.radians(tilt_deg), math.radians(azimuth_deg)
    return [math.sin(t) * math.cos(a), math.sin(t) * math.sin(a), -math.cos(t)]


def window(engine, direction, seconds=20., radius=4., aim=AIM):
    return step(engine, operation='inspect', bedSiteRasMm=aim, fieldOpticsRevision=2, fieldRadiusMm=radius,
                duration=seconds, closureReadiness={'revision': 2, 'viewDirectionRas': direction})


def pair(engine, direction, **kwargs):
    for _ in range(2):
        window(engine, direction, **kwargs)


def assess(engine, guarded=True):
    return engine.step({'slot': 'right', 'operation': 'assessClosure', 'duration': 0,
                        'closureReadiness': {'revision': 2, 'guarded': guarded}})


# --- Geometry on a hand-built grid -------------------------------------------------------------------

def _grid(occupied_cells, shape=(12, 12, 12)):
    """A unit-spaced grid with identity affine and the given occupied (i, j, k) cells."""
    scene = SimpleNamespace(shape=shape, spacing=np.ones(3), affine=np.eye(4), inverse=np.eye(4), voxel_mm3=1.)
    scene.points = lambda ids: np.column_stack(np.unravel_index(np.asarray(ids), shape)).astype(float)
    occupied = np.zeros(int(np.prod(shape)), dtype=bool)
    for ijk in occupied_cells:
        occupied[np.ravel_multi_index(ijk, shape)] = True
    return SimpleNamespace(scene=scene), occupied


def test_a_sightline_passes_through_vacated_cells_only():
    # A floor at k=2 with a lid at k=6 over i < 6: the floor under the lid sees out only at a tilt.
    floor = [(i, j, 2) for i in range(12) for j in range(12)]
    lid = [(i, j, 6) for i in range(6) for j in range(12)]
    engine, occupied = _grid(floor + lid)
    cell = np.ravel_multi_index((5, 5, 2), (12, 12, 12))
    starts = readiness.face_starts(engine, np.array([cell]), np.array([0]), np.array([[0, 0, 1]]))
    up = np.array([0., 0., 1.])
    blocked, _, _ = readiness.march(engine, occupied, starts, up)
    assert blocked.all()  # Straight up meets the lid.
    tilt = np.array([math.sin(math.radians(30.)), 0., math.cos(math.radians(30.))])
    blocked, _, _ = readiness.march(engine, occupied, starts, tilt)
    assert not blocked.any()  # Toward +i the line clears the lid's edge through vacated cells.
    # Liquid on the line is measured as a thickness of fill along it.
    liquid = (np.array([np.ravel_multi_index((5, 5, 3), (12, 12, 12))]), np.array([1.]))
    _, thickness, pairs = readiness.march(engine, occupied, starts, tilt, liquid=liquid)
    assert thickness[0] > 0 and len(pairs) == 1


def test_wall_no_admissible_direction_sees_is_unseeable():
    # An undercut: a pocket under a ledge reaching 5 cells beyond the opening cannot be seen within 30 degrees.
    shape = (16, 16, 12)
    solid = {(i, j, k) for i in range(16) for j in range(16) for k in range(10)}
    pocket = {(i, j, k) for i in range(4, 12) for j in range(6, 10) for k in range(4, 6)}
    shaft = {(i, j, k) for i in range(4, 6) for j in range(6, 10) for k in range(6, 10)}
    engine, occupied = _grid(sorted(solid - pocket - shaft), shape)
    vacated = pocket | shaft
    walls = sorted({(i + a, j + b, k + c) for i, j, k in vacated
                    for a, b, c in readiness._FACE_NORMALS.tolist()} - vacated)
    wall = np.array(sorted(np.ravel_multi_index(w, shape) for w in walls))
    hidden = readiness.unseeable(engine, occupied, wall)
    lost = {np.unravel_index(c, shape) for c in wall[hidden]}
    assert all(i >= 6 for i, _, _ in lost)  # Only wall under the ledge is lost.
    assert (11, 7, 3) in lost and (12, 7, 4) in lost  # The far floor and end wall of the pocket.
    assert not hidden[np.searchsorted(wall, np.ravel_multi_index((5, 7, 3), shape))]  # Floor under the shaft.


# --- Tint of the field-wide mixture -----------------------------------------------------------------

def _ledger_engine(deposited, added, removed, present):
    state = {'vesselBleedingV1': {'depositedMm3': deposited}, 'fluidAddedMm3': added, 'fluidRemovedMm3': removed,
             'fluidEscapedMm3': 0., 'fluid': {'1': present}, 'sources': []}
    return SimpleNamespace(state=state)


def test_irrigation_dilutes_the_tint_and_new_blood_raises_it():
    engine = _ledger_engine(1000., 5000., 4600., 400.)
    first = readiness._update_tint(engine)
    assert first['bloodShareUpperBound'] == 1.  # Nothing is known: the liquid reads as whole blood.
    # Suction to 20 mm3, then 400 mm3 of irrigant: at most 20 mm3 of blood in 420 mm3.
    engine.state.update(fluidRemovedMm3=4980., fluid={'1': 20.})
    assert readiness._update_tint(engine)['bloodShareUpperBound'] == 1.
    engine.state.update(fluidAddedMm3=5400., fluid={'1': 420.})
    diluted = readiness._update_tint(engine)['bloodShareUpperBound']
    assert diluted == pytest.approx(20. / 420.)
    # Two mm3 of new blood enters: the share rises by at least that blood.
    engine.state['vesselBleedingV1']['depositedMm3'] += 2.
    engine.state.update(fluidAddedMm3=5402., fluid={'1': 422.})
    assert readiness._update_tint(engine)['bloodShareUpperBound'] == pytest.approx(22. / 422.)
    # Liquid that appears without any recorded addition is counted as blood.
    engine.state.update(fluid={'1': 432.})
    assert readiness._update_tint(engine)['bloodShareUpperBound'] == pytest.approx(32. / 432.)
    # A bleeding source outside the vessel-bleeding ledger leaves the tint unknown (whole blood).
    engine.state['sources'] = [{'kind': 'legacy'}]
    assert readiness._update_tint(engine)['bloodShareUpperBound'] == 1.


# --- The record on the opened coupon ----------------------------------------------------------------

AXIAL = _direction(0., 0.)


def test_union_of_directions_covers_the_wall_the_axial_pair_cannot(scene):
    engine = OpenCoupon(scene)
    stop(engine)
    pair(engine, AXIAL)
    assess(engine)
    alone = latest(engine)
    visible = alone['criteria']['fieldVisible']
    assert alone['revision'] == 2 and not visible['passed']
    assert visible['wallSeenFraction'] < readiness.MIN_ASSESSABLE_FRACTION  # Pit sides are grazing from above.
    engine = OpenCoupon(scene)
    stop(engine)
    pair(engine, AXIAL)
    pair(engine, _direction(30., 45.))
    pair(engine, _direction(30., 225.))
    result = assess(engine)
    assert result['status'] == 'accepted', result.get('reason')
    record = latest(engine)
    criteria = record['criteria']
    assert set(criteria) == {'stopDecision', 'footprintCoversCavity', 'fieldVisible', 'visibleReturn',
                             'wallSeeable', 'retainedHaemostats', 'itemsCounted'}
    assert criteria['fieldVisible']['passed'], criteria['fieldVisible']
    assert len(criteria['fieldVisible']['directions']) == 3
    assert criteria['wallSeeable']['passed'] and criteria['wallSeeable']['unseeableCount'] == 0
    assert record['passed'], {k: v.get('reason') for k, v in criteria.items()}
    public = engine.view()['operatorObservationV1']['closureReadiness']['records'][-1]
    assert 'engineLedger' not in public and 'fieldTintLedger' in record['engineLedger']
    restored = OpenCoupon.restore(scene, json.loads(json.dumps(engine.snapshot())), use_cache=False, force_verify=True)
    assert restored.state_id == engine.state_id


def test_windows_must_be_bound_to_one_state_and_admissible(scene):
    engine = OpenCoupon(scene)
    stop(engine)
    pair(engine, AXIAL)
    removed = engine.state['removed']
    engine.state['removed'] = removed[:-1]  # The tissue state changes between the pairs.
    engine._occupancy_cache = None
    pair(engine, _direction(30., 45.))
    assess(engine)
    visible = latest(engine)['criteria']['fieldVisible']
    assert not visible['passed'] and 'state this record assesses' in visible['reason']
    engine = OpenCoupon(scene)
    outcome = engine.step({'slot': 'right', 'operation': 'inspect', 'bedSiteRasMm': AIM, 'fieldOpticsRevision': 2,
                           'fieldRadiusMm': 4., 'duration': 20.,
                           'closureReadiness': {'revision': 2, 'viewDirectionRas': _direction(40., 0.)}})
    assert outcome['status'] == 'rejected' and outcome['reasonCode'] == 'CLOSURE_WINDOW_DIRECTION_OUTSIDE_ADMISSIBLE_CONE'
    assert engine.actions == []
    # A short look ends the run of windows and is not judged.
    engine = OpenCoupon(scene)
    stop(engine)
    pair(engine, AXIAL)
    window(engine, AXIAL, seconds=.1)
    assess(engine)
    assert 'immediately precede' in latest(engine)['criteria']['fieldVisible']['reason']


def _pit_floor_liquid(engine, amount):
    for i, j, k in engine.state['observations'][-1]['after']['assessableColumns']:
        engine.state['fluid'][str(int(np.ravel_multi_index((i, j, k + 1), engine.scene.shape)))] = amount


def test_clear_liquid_is_seen_through_and_tinted_liquid_hides_the_wall(scene):
    def record(deposited):
        engine = OpenCoupon(scene)
        engine.state[bleeding.PROPERTY]['depositedMm3'] = deposited
        stop(engine)
        step(engine, operation='inspect', bedSiteRasMm=AIM, fieldOpticsRevision=2, fieldRadiusMm=4.)
        _pit_floor_liquid(engine, 1.)
        pair(engine, AXIAL)
        pair(engine, _direction(30., 45.))
        pair(engine, _direction(30., 225.))
        assess(engine)
        return latest(engine)['criteria']
    clear = record(0.)  # No blood has entered this field: the liquid is irrigant.
    assert clear['fieldVisible']['passed'] and clear['visibleReturn']['passed']
    assert max(clear['visibleReturn']['windows'][0]['visibleLiquidMm3']) > 0
    tinted = record(1e6)  # Every drop may be blood: one voxel-equivalent per column hides the floor.
    assert not tinted['fieldVisible']['passed']
    assert max(d['hiddenByLiquid'][0] for d in tinted['fieldVisible']['byDirection']) > 0


def test_a_rising_level_or_blood_content_fails_the_pair(scene):
    def recorded(change):
        engine = OpenCoupon(scene)
        stop(engine)
        pair(engine, AXIAL)
        pair(engine, _direction(30., 45.))
        pair(engine, _direction(30., 225.))
        change(engine.state['observations'][-1]['closureWindow'])
        assess(engine)
        return latest(engine)['criteria']['visibleReturn']

    def level(row):
        row['after']['liquidColumns'] = [[1, 2, 1.2]]

    def blood(row):
        row['before'].update(liquidColumns=[[1, 2, .5]], visibleLiquidMm3=.5)
        row['after'].update(liquidColumns=[[1, 2, .5]], visibleLiquidMm3=.5)
        row['after']['tint'] = {**row['after']['tint'], 'bloodShareUpperBound': .9}
        row['before']['tint'] = {**row['before']['tint'], 'bloodShareUpperBound': .1}
    risen = recorded(level)
    assert not risen['passed'] and risen['windows'][-1]['grossGainMm3'] == pytest.approx(1.2)
    tinted = recorded(blood)
    assert not tinted['passed'] and tinted['windows'][-1]['bloodContentRiseMm3'] == pytest.approx(.4)
    assert 'blood content' in tinted['reason']


def test_an_oozing_bed_fails_the_windows(scene):
    engine = OozingCoupon(scene)
    stop(engine)
    pair(engine, AXIAL)
    pair(engine, _direction(30., 45.))
    pair(engine, _direction(30., 225.))
    assess(engine)
    record = latest(engine)
    assert not record['passed'] and not record['criteria']['visibleReturn']['passed']
    assert record['engineLedger']['activeOozeSites'] > 0


def test_revision_one_records_are_unchanged_by_revision_two(scene):
    from tests.test_surgical_closure_readiness import assess as assess_v1, windows
    engine = OpenCoupon(scene)
    stop(engine)
    windows(engine)
    assess_v1(engine)
    record = latest(engine)
    assert record['revision'] == 1 and record['passed'] and 'wallSeeable' not in record['criteria']
    assert readiness.TINT_PROPERTY not in engine.state
    assert all('closureWindow' not in row for row in engine.state['observations'])


# --- Revision 3: wall under a cover is not seen ------------------------------------------------------

def window3(engine, direction, revision=3, **kwargs):
    return step(engine, operation='inspect', bedSiteRasMm=AIM, fieldOpticsRevision=2, fieldRadiusMm=4.,
                duration=20., closureReadiness={'revision': revision, 'viewDirectionRas': direction})


def assess3(engine, revision=3):
    return engine.step({'slot': 'right', 'operation': 'assessClosure', 'duration': 0,
                        'closureReadiness': {'revision': revision, 'guarded': True}})


def _line_the_wall(engine, share=1.):
    """A retained revision-3 haemostatic lining over ``share`` of the wall's source cells (as conform() records)."""
    wall = readiness.wall_cells(engine, readiness._occupied(engine))
    owner = engine.occupancy()
    sources = sorted({int(c) for cell in wall.tolist() for c in owner.material_ids([int(cell)])})
    covered = sources[:max(1, int(len(sources) * share))]
    objects = engine.state['operativeExposureV1']['objects']
    centre = engine.scene.points([covered[0]])[0]
    objects.append({'id': f'hemostat-{len(objects) + 1}', 'body': 'field', 'kind': 'hemostat',
                    'positionMm': centre.tolist(), 'status': 'intended-retained', 'heldBy': None, 'radiusMm': 1.25,
                    'sourceCell': covered[0], 'anchorOffsetRasMm': [0., 0., 0.], 'fieldDressingRevision': 3,
                    'fieldObservationIndex': 0, 'sheetAreaMm2': float(len(covered)), 'coveredCells': covered,
                    'coveredAreaMm2': float(len(covered)), 'pressDwellSeconds': 1., 'coverReachMm': 30.})
    return len(covered)


def _directions(engine, revision):
    stop(engine)
    for direction in (AXIAL, _direction(30., 45.), _direction(30., 225.)):
        for _ in range(2):
            window3(engine, direction, revision)
    assess3(engine, revision)
    return latest(engine)


def test_revision_3_does_not_see_a_lined_bleeding_wall_that_revision_2_counts_as_seen(scene):
    records = {}
    for revision in (2, 3):
        engine = OozingCoupon(scene)
        _line_the_wall(engine)
        records[revision] = _directions(engine, revision)
        assert records[revision]['engineLedger']['activeOozeSites'] > 0  # The bed beneath is still bleeding.
    old, new = records[2]['criteria']['fieldVisible'], records[3]['criteria']['fieldVisible']
    # The recorded revision-2 defect: the lined wall counts as seen.
    assert old['passed'] and old['wallSeenFraction'] >= readiness.MIN_ASSESSABLE_FRACTION
    assert not records[3]['passed'] and not new['passed']
    assert new['coveredWallCells'] == new['wallCells'] > 0 and new['wallSeenFraction'] == 0.
    assert new['bedBeneathCovered'] == 'UNKNOWN' and 'covered wall cells' in new['reason']
    assert records[3]['revision'] == 3 and records[3]['engineLedger']['activeOozeSites'] > 0
    sample = engine.state['observations'][-1]['closureWindow']['after']
    assert sample['coveredWallCells'] == new['wallCells'] and sample['seenCells'] == 0
    assert sample['bedBeneathCovered'] == 'UNKNOWN'


def test_revision_3_counts_covered_wall_against_coverage_like_unseen_wall(scene):
    engine = OpenCoupon(scene)
    covered = _line_the_wall(engine, share=.3)
    record = _directions(engine, 3)
    visible = record['criteria']['fieldVisible']
    assert visible['coveredWallCells'] > 0 and not visible['passed']
    assert visible['wallSeenFraction'] <= 1 - visible['coveredWallCells'] / visible['wallCells'] + 1e-12
    unlined = _directions(OpenCoupon(scene), 3)
    assert unlined['passed'] and unlined['criteria']['fieldVisible']['coveredWallCells'] == 0
    assert 'coveredWallCells' not in _directions(OpenCoupon(scene), 2)['criteria']['fieldVisible']
    assert covered > 0


def test_records_consume_only_windows_of_their_own_revision(scene):
    engine = OpenCoupon(scene)
    stop(engine)
    for _ in range(2):
        window3(engine, AXIAL, 2)
    assess3(engine, 3)
    assert 'only revision-3' in latest(engine)['criteria']['fieldVisible']['reason']
    engine = OpenCoupon(scene)
    stop(engine)
    for _ in range(2):
        window3(engine, AXIAL, 3)
    assess3(engine, 2)
    assert 'only revision-2' in latest(engine)['criteria']['fieldVisible']['reason']
    outcome = OpenCoupon(scene).step({'slot': 'right', 'operation': 'inspect', 'bedSiteRasMm': AIM,
                                      'fieldOpticsRevision': 2, 'fieldRadiusMm': 4., 'duration': 20.,
                                      'closureReadiness': {'revision': 1, 'viewDirectionRas': AXIAL}})
    assert outcome['status'] == 'rejected' and outcome['reasonCode'] == 'INVALID_CLOSURE_WINDOW_REQUEST'
