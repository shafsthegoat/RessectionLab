"""Display-only fields the desktop bridge adds to a rehearsal view (generated grids, no patient data)."""
from fractions import Fraction

import numpy as np

from resectionlab import surgical_cusa_v4 as v4
from resectionlab.surgical_bridge import _with_display_fields, cusa_progress_display, injury_display
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_injury import PROPERTY as INJURY, default_profile as injury_profile
from resectionlab.surgical_scene import SurgicalScene


def engine_with(properties, material='tumor', name='coupon core'):
    labels = np.zeros((20, 20, 20), np.uint16)
    labels[8:11, 8:11, 8:11] = 1
    regions = [{'id': 1, 'name': name, 'material': material, 'target': material == 'tumor'}]
    return SurgicalEngine(SurgicalScene(labels, np.eye(4), regions, {'kind': 'generated'}, properties))


def test_cusa_v4_progress_uses_the_tissue_kind_threshold():
    engine = engine_with({v4.PROPERTY: {'schema': v4.SCHEMA}}, material='soft_tissue', name='white matter')
    cell = int(np.ravel_multi_index((9, 9, 9), (20, 20, 20)))
    rate = v4.profile(engine)['relativeRate']['white_matter']
    threshold = Fraction(1) / Fraction.from_float(rate)
    worked = threshold / 4
    engine.state[v4.PROPERTY]['progressExact'] = {str(cell): [worked.numerator, worked.denominator]}
    shown = cusa_progress_display(engine)
    assert shown['model'] == 'cusaV4' and shown['cells'] == [cell] and shown['fraction'] == [0.25]


def test_no_pending_work_and_absent_properties_add_nothing():
    engine = engine_with({})
    view = _with_display_fields(engine, {'stateId': 'x'})
    assert view == {'stateId': 'x'}
    assert injury_display(engine) is None


def test_injury_cells_are_passed_through_unchanged():
    engine = engine_with({INJURY: injury_profile()})
    record = engine.state['injuryV1']
    record['contused'] = [5, 3]
    record['lacerated'] = [7]
    record['events'] = [{'kind': 'contusion', 'code': 'SHAFT_COLLISION', 'cells': 2, 'structures': [], 'regions': ['coupon core'],
                         'timeSeconds': 1., 'slot': 'left', 'instrument': 'cusa', 'cellIds': [3, 5]}]
    shown = _with_display_fields(engine, {})['surgicalInjuryV1']
    assert shown['contused'] == [3, 5] and shown['lacerated'] == [7] and shown['eventCount'] == 1
    assert 'cellIds' not in shown['events'][0]
    assert engine.state['injuryV1']['contused'] == [5, 3]


def _vacancy_engine(shape, labels, removed, occupancy, regions):
    from types import SimpleNamespace
    scene = SimpleNamespace(shape=shape, labels=labels, regions=regions, identity='scene-x', inverse=np.eye(4))
    return SimpleNamespace(_operative=True, scene=scene, occupancy=lambda: occupancy)


def test_vacancy_runs_round_trip_including_a_vacant_start():
    from resectionlab.surgical_bridge import decode_runs, encode_runs
    rng = np.random.default_rng(3)
    for flags in (rng.random(5000) < .3, np.ones(300, bool), np.zeros(17, bool), np.r_[np.ones(200, bool), np.zeros(70000, bool)]):
        assert (decode_runs(encode_runs(flags), flags.size) == flags).all()
    with np.testing.assert_raises(ValueError):
        decode_runs(encode_runs(np.ones(10, bool)), 11)


def test_source_vacancy_covers_a_large_resection_and_every_drawn_tissue():
    """A 30 mm resection box (far over the former 32,768-cell cutoff) is sent, exactly, and compactly."""
    from resectionlab.surgical_bridge import SOURCE_VACANCY_SCHEMA, decode_runs, source_vacancy_display
    shape = (64, 64, 64)
    regions = [{'id': 1, 'name': 'Scalp skin', 'material': 'soft_tissue'}, {'id': 4, 'name': 'Skull cortical bone', 'material': 'bone'},
               {'id': 6, 'name': 'Dura (assumed)', 'material': 'membrane'}, {'id': 7, 'name': 'Cerebral cortex', 'material': 'soft_tissue'},
               {'id': 8, 'name': 'Cerebral white matter', 'material': 'soft_tissue'}, {'id': 19, 'name': 'Tumour rim', 'material': 'tumor'}]
    grid = np.indices(shape)
    labels = np.where(grid[2] < 40, 8, 0).astype(np.uint16)
    labels[grid[2] == 38] = 7
    labels[grid[2] == 41] = 4
    radius = np.sqrt(((grid - np.array([32, 32, 30])[:, None, None, None]) ** 2).sum(axis=0))
    labels[(radius < 6) & (labels > 0)] = 19
    flat_labels = labels.ravel()
    removed_mask = (radius.ravel() <= 15) & (flat_labels > 0) & (flat_labels != 4)
    removed = np.flatnonzero(removed_mask)
    # Bone removed far away (a kerf) does not widen the box.
    kerf = np.flatnonzero((flat_labels == 4) & (grid[0].ravel() < 3))
    occupancy = np.where((flat_labels > 0) & ~removed_mask, np.arange(flat_labels.size) + 1, 0)
    occupancy[kerf] = 0
    engine = _vacancy_engine(shape, labels, removed, occupancy, regions)
    view = {'stateId': 'sha256:s', 'removed': [*removed.tolist(), *kerf.tolist()]}
    packet = source_vacancy_display(engine, view)
    assert packet['schema'] == SOURCE_VACANCY_SCHEMA and packet['stateId'] == 'sha256:s' and packet['sceneId'] == 'scene-x'
    low, box = np.array(packet['low']), np.array(packet['shape'])
    assert box.prod() > 32768 and low[0] >= 15 and low[0] + box[0] <= 50
    vacant = decode_runs(packet['vacantRunsLE128'], int(box.prod())).reshape(box)
    expected = occupancy.reshape(shape)[low[0]:low[0] + box[0], low[1]:low[1] + box[1], low[2]:low[2] + box[2]] == 0
    assert (vacant == expected).all()
    assert len(packet['vacantRunsLE128']) < 12000
    # Nothing drawn removed (only bone): no packet.
    assert source_vacancy_display(engine, {'stateId': 'x', 'removed': kerf.tolist()}) is None


def test_navigation_tip_names_the_engine_tissue_or_unknown():
    from types import SimpleNamespace
    from resectionlab.surgical_bridge import navigation_tip_display
    assert navigation_tip_display(SimpleNamespace(state={}), {'stateId': 's'}) is None
    tissue = {'sourceCell': 5, 'regionId': 7, 'name': 'Cerebral cortex', 'material': 'soft_tissue'}
    engine = SimpleNamespace(state={'navigationV1': {'readings': [{'tissueUnderTip': None}, {'tissueUnderTip': tissue}]}})
    shown = navigation_tip_display(engine, {'stateId': 's'})
    assert shown['reading'] == 2 and shown['tissue'] == {'name': 'Cerebral cortex', 'material': 'soft_tissue'} and shown['stateId'] == 's'
    engine.state['navigationV1']['readings'].append({'tissueUnderTip': None})
    assert navigation_tip_display(engine, {'stateId': 's'})['tissue'] is None


def test_field_blood_fraction_is_the_ledger_share_with_provenance():
    from resectionlab.surgical_bridge import field_blood_fraction_display
    shown = field_blood_fraction_display({'stateId': 's', 'metrics': {'fluidAddedMm3': 401.56928, 'depositedBloodMm3': 8.542829, 'fluidPresentMm3': 7.64}})
    assert abs(shown['fraction'] - 8.542829 / 401.56928) < 1e-12 and 'uniformly mixed' in shown['provenance']
    assert field_blood_fraction_display({'stateId': 's', 'metrics': {'fluidAddedMm3': 0}}) is None
    assert field_blood_fraction_display({'stateId': 's'}) is None
