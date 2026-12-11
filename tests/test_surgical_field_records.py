"""Dirty-set publication with typed field records (surgical_view_delta, surgical_state_stream); generated scenes only.

At every published state, the view the client holds (its previous view, the JSON view delta and the typed field
records of one FIELD payload, decoded) equals the full view of that state built from scratch (canonical JSON). The
producer builds only the fields whose inputs changed since the acknowledged state; a renderer that acknowledges late
receives one payload whose records are the union of the skipped changes with the latest rows. Arms: the checkpoint
laws (the generated glioma case: injury, bleeding, navigation, brain shift, a dissector press, a CUSA cut, irrigation,
withdrawal) and the integrated declarations (a registered pial coupon with the pia-clipped removal field and Hex8
revision 4, carved and irrigated; an embedded vessel under Hex8 revision 4 gripped and pulled by a Frazier).
"""
import json
import math
from dataclasses import replace

import numpy as np
import pytest

from resectionlab import reference_paths, surgical_bridge, surgical_state_stream as stream
from resectionlab import surgical_removal_field as rf, surgical_view_delta as view_delta
from resectionlab.surgical_engine import SurgicalEngine

from test_surgical_view_delta import ACTIONS, canonical, merge

PUBLISHED = []


def full_view(engine, state_id):
    return surgical_bridge._with_display_fields(engine, engine.view(_state_id=state_id, include_history=False))


def wire(value):
    return json.loads(json.dumps(value, separators=(',', ':'), allow_nan=False))


class Publisher:
    """The producer side of a live loop (the bridge's reply and the FIELD encoder) and a client that decodes it."""

    def __init__(self, engine):
        self.encoder, self.serial, self.buffers = stream.FieldEncoder(), 0, None
        self.built = []
        sid = engine.state_id
        view = full_view(engine, sid)
        self.base = self._remember(engine, view, sid)
        reply = {'view': view, 'viewToken': self.base.token}
        self.client = self._receive(reply)

    def _remember(self, engine, view, sid):
        self.serial += 1
        held = {k: v for k, v in view.items() if k not in ('history', 'observations')}
        observations = engine.state.get('observations')
        return view_delta.Base(f'vd1:test:{self.serial}', 'case', 'episode', engine, None, held,
                               list(observations) if type(observations) is list else None, [], len(engine.actions), {})

    def _receive(self, reply):
        header, sections = stream.decode_field(self.encoder.payload(wire(reply), seq=self.serial, skipped=0, build_ms=0.))
        self.records = sections[stream.RECORD]
        self.ops = getattr(self, 'ops', set()) | {(r['field'], r['op']) for r in self.records}
        decoded, self.buffers = stream.wire_reply(sections, self.buffers)
        return merge(getattr(self, 'client', None), wire(decoded))

    def publish(self, engine):
        sid = engine.state_id
        stock = SurgicalEngine.view
        built = []

        def counted(self_, **options):
            built.append(frozenset(options.get('_omit_fields', ())))
            return stock(self_, **options)
        SurgicalEngine.view = counted
        try:
            held, observations, sent, delta = view_delta.build_view(
                self.base, engine, state_id=sid, display=surgical_bridge._with_display_fields)
        finally:
            SurgicalEngine.view = stock
        self.built.append(built[0])
        prior = self.base
        self.base = self._remember(engine, {**held, 'observations': observations or []}, sid)
        reply = {'view': sent, 'viewToken': self.base.token,
                 'viewDelta': {'schema': view_delta.SCHEMA, 'base': prior.token, 'changed': delta['changed'],
                               'removed': delta['removed'], 'ledgers': delta['ledgers'], 'carried': [],
                               **{k: delta[k] for k in ('removedCells', 'patches', 'removalFieldV1Changed') if k in delta}}}
        self.client = self._receive(reply)
        expected = wire(full_view(engine, sid))
        expected.pop('history', None)
        got = {k: v for k, v in self.client['view'].items() if k != 'history'}
        # JSON values as the desktop reads them: a number is a number (the view delta, like JavaScript, does not
        # tell 0 from 0.0; the engine's own metrics switch between them, e.g. ``debrisMm3`` after its first sum).
        assert got == expected, sorted(k for k in expected.keys() | got.keys() if expected.get(k) != got.get(k))
        PUBLISHED.append(len(self.records))


def run_episode(engine, actions, *, every=1):
    """Step a fork per action (the bridge's lineage); publish every ``every``-th committed state."""
    publisher = Publisher(engine)
    statuses, pending = [], 0
    for action in actions:
        engine = engine.fork()
        statuses.append(engine.step(action)['status'])
        pending += 1
        if pending >= every:
            publisher.publish(engine)
            pending = 0
    if pending:
        publisher.publish(engine)
    return engine, statuses, publisher


# --- the checkpoint-law arm: the generated glioma case ------------------------------------------------------------

def glioma_engine():
    from scripts.generated_glioma_walkthrough_case import build_glioma_case
    from resectionlab import surgical_brain_shift as shift, surgical_navigation as navigation
    from resectionlab import surgical_vessel_bleeding as vb
    from resectionlab.core import thaw_json
    from resectionlab.surgical_injury import PROPERTY as INJURY, default_profile
    from resectionlab.surgical_scene import from_case
    case, base, _ = build_glioma_case()
    metadata = thaw_json(case.metadata)
    metadata['surgical_properties'] = {
        **metadata['surgical_properties'],
        'brainShiftV1': shift.default_property(base, settlingSeconds=2.0, settlingSteps=2),
        'navigationV1': navigation.default_property(seed=11), INJURY: default_profile(),
        vb.PROPERTY: vb.declare(base.labels, base.regions, base.affine)}
    scene = from_case(replace(case, metadata=metadata), base.regions)
    engine = SurgicalEngine(scene)
    bodies = engine.state['operativeExposureV1']['bodies']
    bone = scene.properties['operativeExposureV1']['bodies']['bone']
    bodies['scalp'].update(angleRad=math.pi / 2, status='supported')
    bodies['bone'].update(status='parked', translationMm=np.subtract(bone['parkCenterMm'], bone['restCenterMm']).tolist())
    bodies['dura'].update(angleRad=math.pi / 2, status='supported')
    return engine


IRRIGATE = [{'slot': 'left', 'operation': 'exchange', 'instrument': 'irrigation', 'duration': 1.},
            {'slot': 'left', 'operation': 'place', 'duration': 1., 'path': [{'position': [36., 28., 76.],
                                                                              'quaternion': [1., 0., 0., 0.]}]},
            {'slot': 'left', 'operation': 'apply', 'duration': .5},
            {'slot': 'left', 'operation': 'withdraw', 'duration': .5}]


@pytest.mark.parametrize('every', [1, 3])
def test_checkpoint_laws_published_states_equal_their_full_views(every):
    engine, statuses, publisher = run_episode(glioma_engine(), [*ACTIONS[:-2], *IRRIGATE, *ACTIONS[-2:]], every=every)
    assert engine.state['removed'] and engine.state['fluid']
    assert (stream.FLUID_CELLS, stream.FULL) in publisher.ops
    # Each cut adds few cells to a large removed set, so a publication per action edits it by key; coalesced over
    # three actions the early cuts change more than half of the set, which is sent whole.
    removed_ops = {op for field, op in publisher.ops if field == stream.REMOVED_CELLS}
    assert stream.KEYED in removed_ops if every == 1 else removed_ops
    assert statuses.count('accepted') >= 15, statuses
    # Typed records were published, and fields whose inputs did not change were not built.
    assert any(publisher.built) and sum(PUBLISHED) > 0
    # Without embedded vessels or membranes the view has no declared-models field.
    assert 'declaredModelsV1' not in publisher.client['view']


# --- the integrated arm ---------------------------------------------------------------------------------------------

def pial_coupon_engine():
    from registered_cortex_coupon import registered_cortex
    from resectionlab import surgical_tissue_mechanics_v4 as hex4
    scene, _ = registered_cortex(84.2)
    engine = SurgicalEngine(scene)
    declaration = {**rf.default_declaration(rf.REVISION_2), 'materialBoundary': 'pia-clipped-v1'}
    declaration.pop('suctionAcquisitionMaterial', None)
    for action in ({'slot': 'right', 'operation': 'configure', 'duration': .1, 'removalField': declaration},
                   {'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'steppingRevision': 2, 'worldClockHz': 40,
                    'tissueMechanics': hex4.default_declaration((-8., 60., 82.), half_width_mm=3., cells_per_element=2)}):
        result = engine.step(action)
        assert result['status'] == 'accepted', result.get('reason')
    return engine


def coupon_actions():
    down = [1., 0., 0., 0.]

    def op(name, z=None, slot='right', **extra):
        action = {'slot': slot, 'operation': name, 'duration': .1, **extra}
        if z is not None:
            action['pose'] = {'position': [-8., 60., z], 'quaternion': down}
        return action
    cut = {'amplitude': 1., 'aspiration': .5}
    return [op('exchange', instrument='cusa'), op('place', 86.4), op('move', 84.6), op('activate'),
            *[op('apply', 84.2 - .3 * i, parameters=cut) for i in range(6)],
            op('deactivate'), op('move', 86.4),
            {'slot': 'left', 'operation': 'exchange', 'instrument': 'irrigation', 'duration': .1},
            {'slot': 'left', 'operation': 'place', 'duration': .1, 'pose': {'position': [-7., 60., 87.], 'quaternion': down}},
            {'slot': 'left', 'operation': 'apply', 'duration': .3},
            op('move', 83.6), op('move', 86.4),
            {'slot': 'left', 'operation': 'withdraw', 'duration': .2}, op('withdraw', duration=.2)]


@pytest.mark.parametrize('every', [1, 2])
def test_integrated_pial_coupon_published_states_equal_their_full_views(every):
    engine, statuses, publisher = run_episode(pial_coupon_engine(), coupon_actions(), every=every)
    assert rf.state(engine)['removedSubSamples'] > 0, statuses
    assert 'materialBoundaryV1' in publisher.client['view'] and 'sourcePialBoundaryV1' in publisher.client['view']
    # The pial and material-boundary fields were skipped on states whose inputs did not change.
    assert any('materialBoundaryV1' in omitted for omitted in publisher.built)
    assert any('sourcePialBoundaryV1' in omitted for omitted in publisher.built)


def test_integrated_embedded_vessel_published_states_equal_their_full_views():
    from test_surgical_embedded_vessels import declare, grip_and_pull, vessel_scene
    engine = SurgicalEngine(vessel_scene())
    declare(engine)
    actions = [*grip_and_pull(.5), {'slot': 'right', 'operation': 'deactivate', 'duration': .1},
               {'slot': 'right', 'operation': 'withdraw', 'duration': .2},
               {'slot': 'left', 'operation': 'inspect', 'duration': .2}]
    engine, statuses, publisher = run_episode(engine, actions)
    assert statuses.count('accepted') >= 6, statuses
    # The desktop reads the declaration from the view (state), not from the declaring receipt.
    assert publisher.client['view']['declaredModelsV1'] == {'embeddedVesselsV1': engine.state['embeddedVesselsV1']['declaration']}


def test_reference_selection_builds_the_dirty_set_fields_again(monkeypatch):
    monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name == 'live-full-view')
    _, _, publisher = run_episode(pial_coupon_engine(), coupon_actions()[:6])
    assert not any(omitted & view_delta.DIRTY_SET_FIELDS for omitted in publisher.built)


def test_declared_membranes_are_read_from_state_in_the_view():
    engine = pial_coupon_engine()
    result = engine.step({'slot': 'left', 'operation': 'configure', 'duration': .1,
                          'membranes': {'revision': 1, 'arachnoid': {'centerRasMm': [-8., 60., 84.2], 'radiusMm': 7.}}})
    assert result['status'] == 'accepted', result.get('reason')
    view = engine.view(include_history=False)
    assert view['declaredModelsV1'] == {'membranesV1': engine.state['membranesV1']['declaration']}
    assert 'declaredModelsV1' not in engine.view(include_history=False, _omit_fields={'declaredModelsV1'})
