"""Generated controls for the provenance of the retained liquid display."""

import copy
import json
from types import SimpleNamespace
import zlib

import numpy as np
import pytest

from scripts.generated_glioma_walkthrough_case import build_glioma_case
from resectionlab import surgical_vessel_bleeding as bleeding
from resectionlab import surgical_field_composition as composition
from resectionlab.surgical_effects import tick_fields
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_frame_replay import _ObservedFrames
from resectionlab.surgical_scene import SurgicalScene, propagate_original_target_memberships
from test_surgical_cusa_v4 import contact, coupon
from test_surgical_vascular_graph import advance, cut, engine as graph_coupon


@pytest.fixture(scope='module')
def exposed_material():
    _, base, _ = build_glioma_case()
    return base, bleeding.declare(base.labels, base.regions, base.affine)


def with_revision(exposed_material, revision):
    base, law = exposed_material
    properties = {**base.properties, bleeding.PROPERTY: law}
    if revision is not None:
        properties['operativeExposureV1'] = {**base.properties['operativeExposureV1'], 'fieldCompositionRevision': revision}
    return propagate_original_target_memberships(base, SurgicalScene(
        base.labels, base.affine, base.regions, base.source, properties))


class SampledBed(SurgicalEngine):
    """Begin at a pre-cut generated material coupon, with no initial liquid."""

    def __init__(self, scene, **options):
        super().__init__(scene, **options)
        target_id = next(region['id'] for region in scene.regions if region.get('target'))
        target_cells = np.flatnonzero(scene.labels.ravel() == target_id)
        position = int(target_cells[len(target_cells) // 2])
        self.state['removed'] = [position]
        self._native_initial_state_id = self.state_id


SURVEY = {'slot': 'right', 'operation': 'inspect', 'duration': .3}


def test_witness_replays_at_an_accepted_boundary_and_its_observed_frame(exposed_material):
    scene = with_revision(exposed_material, 1)
    engine = SampledBed(scene)
    assert engine.view()[composition.PROPERTY]['source'] is None
    clean = engine.snapshot()
    preview = engine.preview(SURVEY)
    assert engine.snapshot() == clean
    assert preview['status'] == 'accepted'
    assert engine.step(SURVEY)['stateId'] == preview['stateId']
    assert engine.state['fluid'] and engine.state[bleeding.PROPERTY]['depositedMm3'] > 0.
    evidence = {'revision': 1, 'sceneId': scene.identity, 'stateId': engine.state_id, 'source': composition.MODELED_BLOOD}
    assert engine.view()[composition.PROPERTY] == evidence
    record = engine.snapshot()
    restored = SampledBed.restore(scene, record, force_verify=True)
    assert restored.view()[composition.PROPERTY] == evidence
    assert restored.snapshot() == record
    forged = copy.deepcopy(record)
    forged['checkpoint']['state'][composition.PROPERTY] = None
    with pytest.raises(ValueError, match='Checkpoint|checkpoint'):
        SampledBed.restore(scene, forged, force_verify=True)

    observed = _ObservedFrames.from_engine(engine)
    observed._frames = []
    observed._next_frame_time = engine.state['elapsedSeconds']
    assert observed.step(SURVEY)['status'] == 'accepted'
    frame = observed._frames[0]
    displayed = engine.clone()
    displayed.state = json.loads(zlib.decompress(frame['state']))
    assert displayed.state_id == frame['stateId']
    assert displayed.view()[composition.PROPERTY] == {**evidence, 'stateId': frame['stateId']}

    legacy = SampledBed(with_revision(exposed_material, None))
    assert legacy.step(SURVEY)['status'] == 'accepted'
    assert composition.PROPERTY not in legacy.snapshot()['checkpoint']['state']
    assert composition.PROPERTY not in legacy.view()
    assert legacy.state == {key: value for key, value in engine.state.items() if key != composition.PROPERTY}


def test_invalid_composition_revision_refuses_admission(exposed_material):
    with pytest.raises(ValueError, match='FIELD_COMPOSITION_UNSUPPORTED_DECLARATION'):
        SurgicalEngine(with_revision(exposed_material, True))


def test_rejected_coupled_step_cannot_leave_a_blood_witness(exposed_material):
    class RejectedAfterDeposition(SampledBed):
        def _physical_substep(self, *args):
            super()._physical_substep(*args)
            assert self.state[composition.PROPERTY] == composition.MODELED_BLOOD
            raise ValueError('REJECTED_AFTER_DEPOSITION')

    engine = RejectedAfterDeposition(with_revision(exposed_material, 1))
    before = engine.snapshot()
    result = engine.step(SURVEY)
    assert result['status'] == 'rejected' and result['reason'] == 'REJECTED_AFTER_DEPOSITION'
    assert engine.snapshot() == before
    assert engine.view()[composition.PROPERTY]['source'] is None


def test_cusa_rinse_and_actual_complete_purge_with_positive_ooze_deposit():
    engine, _ = coupon([('Tumour core', 'tumor', [(9, 9, 12)])])
    options = {'operativeExposureV1': {'fieldCompositionRevision': 1}, bleeding.PROPERTY: {}}
    composition.initialize(SimpleNamespace(state=engine.state, scene=SimpleNamespace(properties=options)))
    bed = {'depositedMm3': 0., 'reservoirMm3': {}}
    near = int(np.ravel_multi_index((9, 9, 9), engine.scene.shape))
    far = int(np.ravel_multi_index((3, 3, 3), engine.scene.shape))

    def deposit(cell, amount):
        bleeding._deposit(engine, bed, 'known', [cell], amount, engine.occupancy(), None)

    deposit(near, .2)
    assert engine.state[composition.PROPERTY] == composition.MODELED_BLOOD
    contact(engine, .1, amplitude=0., aspiration=0., irrigation=.6)
    assert engine.state[composition.PROPERTY] is None
    deposit(near, .2)
    assert engine.state[composition.PROPERTY] is None
    assert sum(engine.state['fluid'].values()) == pytest.approx(1.4)
    contact(engine, .1, amplitude=0., aspiration=1., irrigation=.6)
    assert not any(engine.state['fluid'].values())
    assert engine.state['fluidRemovedMm3'] == pytest.approx(2.4)
    deposit(near, .05)
    assert engine.state[composition.PROPERTY] == composition.MODELED_BLOOD

    # A blocked generic reservoir has no free-liquid appearance. Its eventual
    # release, unlike a typed wound deposit, invalidates the certification.
    source = {'cell': far, 'reservoirMm3': .3, 'bleedingActive': False}
    engine.state['sources'].append(source)
    tick_fields(engine, .1)
    assert source['reservoirMm3'] == 0.
    assert engine.state[composition.PROPERTY] is None
    contact(engine, .1, amplitude=0., aspiration=1., irrigation=0.)
    deposit(near, .1)
    assert engine.state['fluid'][str(far)] == .3
    assert engine.state[composition.PROPERTY] is None


def test_verified_graph_blood_has_a_color_source_only_after_a_free_outlet_opens():
    model = graph_coupon()
    model.state[composition.PROPERTY] = None
    physical_occupancy = model.occupancy
    model.occupancy = lambda: np.ones(model.scene.labels.size, dtype=np.uint16)
    cut(model, 'artery')
    advance(model, .4)
    assert not model.state['fluid']
    assert sum(source['reservoirMm3'] for source in model.state['sources']) > 0.
    assert model.state[composition.PROPERTY] is None
    model.occupancy = physical_occupancy
    advance(model, .2)
    assert all(source['reservoirMm3'] == 0. for source in model.state['sources'])
    assert sum(model.state['fluid'].values()) == pytest.approx(model.state['fluidAddedMm3'])
    assert model.state[composition.PROPERTY] == composition.MODELED_BLOOD
