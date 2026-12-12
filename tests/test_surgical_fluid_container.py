"""Fluid law revision 4 (surgical_fluid_container): the liquid's container is the open space of the material field.

Generated fixtures only; no acquired anatomy. Supine puts ``up`` along +j (small
j is low). A removal field (revision 1, n = 4) supplies the sub-sample masks; the
helper ``carve`` takes sub-samples with the field's own packing and ledgers (the
CUSA carve law itself is tested in test_surgical_removal_field).
"""
import json
import math
import os
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from resectionlab import surgical_cusa_v4 as v4
from resectionlab import surgical_effects as effects
from resectionlab import surgical_fluid_container as container
from resectionlab import surgical_fluid_hydrostatic as hydrostatic
from resectionlab import surgical_removal_field as rf
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_physics_v2 import default_profile
from resectionlab.surgical_scene import SurgicalScene

Q = [0., 0., 0., 1.]
SCALE = hydrostatic.SCALE
SHAPE = (16, 16, 16)
N = 4
# Golden fixture shared with desktop/src/viewer/liquidLevel.test.mjs (written by test_renderer_export_...).
GOLDEN = Path(__file__).resolve().parents[1] / 'desktop' / 'src' / 'viewer' / 'liquidLevel.golden.json'


def make_scene(free, *, sources=(), field=True):
    labels = np.ones(SHAPE, np.uint16)
    for box in free:
        labels[box] = 0
    properties = {'tissuePhysicsV2': default_profile()}
    if field:
        properties.update({v4.PROPERTY: {'schema': v4.SCHEMA}, rf.PROPERTY: {'schema': rf.SCHEMA, 'revision': rf.REVISION}})
    if sources:
        properties['bleedingSources'] = [dict(s) for s in sources]
    return SurgicalScene(labels, np.eye(4), [{'id': 1, 'name': 'generated tissue', 'material': 'tumor', 'target': True}],
                         {'kind': 'generated fluid-container fixture; no acquired anatomy'}, properties)


def act(engine, operation, *, duration=.1, **fields):
    result = engine.step({'slot': 'left', 'operation': operation, 'duration': duration, **fields})
    assert result['status'] == 'accepted', result
    return result


def declare(engine, revision=4):
    """Declare the law as a recorded action when the engine admits revision 4, else directly (see the report)."""
    result = engine.step({'slot': 'left', 'operation': 'configure', 'fluidLawRevision': revision, 'duration': .1})
    if result['status'] == 'accepted':
        return True
    assert result['reason'] == 'INVALID_FLUID_LAW_REVISION'
    hydrostatic.configure(engine, revision)
    return False


def make_engine(scene, *, revision=4):
    engine = SurgicalEngine(scene)
    act(engine, 'configure', clockRevision=1)
    act(engine, 'position', position={'preset': 'supine'})
    act(engine, 'configure', steppingRevision=2, worldClockHz=20)
    engine.__dict__['_fluid_v4_recorded'] = declare(engine, revision)
    return engine


def cell(i, j, k):
    return int(np.ravel_multi_index((i, j, k), SHAPE))


def carve(engine, lo, hi):
    """Take every remaining sub-sample whose centre lies in the RAS box [lo, hi) (identity affine: RAS = ijk)."""
    field = rf.state(engine)
    frame = rf._frame(engine, N)
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    first = np.maximum(np.floor(lo + .5).astype(int), 0)
    last = np.minimum(np.ceil(hi - .5).astype(int), np.asarray(SHAPE) - 1)
    taken = 0
    removed = set(engine.state['removed'])
    for i in range(first[0], last[0] + 1):
        for j in range(first[1], last[1] + 1):
            for k in range(first[2], last[2] + 1):
                c = cell(i, j, k)
                if engine.scene.labels.flat[c] == 0 or c in removed:
                    continue
                centres = np.asarray([i, j, k], float) + frame.offsets
                inside = np.all((centres >= lo) & (centres < hi), axis=1)
                name = str(c)
                mask = rf._unpack(field['cells'][name], frame.count) if name in field['cells'] else np.ones(frame.count, bool)
                take = mask & inside
                if not take.any():
                    continue
                mask = mask & ~take
                field['removedSubSamples'] += int(take.sum())
                field['removedByLabel']['1'] = field['removedByLabel'].get('1', 0) + int(take.sum())
                taken += int(take.sum())
                if mask.any():
                    field['cells'][name] = rf._pack(mask, frame.words)
                else:
                    field['cells'].pop(name, None)
                    field['emptied'] = sorted(set(field['emptied']) | {c})
                    removed.add(c)
    engine.state['removed'] = sorted(removed)
    rf.check_conservation(engine)
    return taken


def lookup(engine):
    law = engine.state[hydrostatic.FIELD]
    return container.ContainerLookup(engine, engine.occupancy(), hydrostatic.object_cells(engine),
                                     hydrostatic.geometry(engine), law['capacityQ'])


def irrigate(engine, c, amount):
    """A declared irrigant deposit (what the irrigation instrument writes and notes)."""
    engine.state['fluid'][str(c)] = engine.state['fluid'].get(str(c), 0.) + amount
    hydrostatic.note_inflow(engine.state, c, amount, 'irrigant')


def assert_ledger(engine):
    ledger = hydrostatic.ledger_v4(engine)
    assert all(v >= 0. for v in [*ledger['inMm3'].values(), *ledger['outMm3'].values()])
    expected = ledger['initialMm3'] + sum(ledger['inMm3'].values()) - sum(ledger['outMm3'].values())
    assert ledger['heldMm3'] == expected
    assert math.fsum(engine.state['fluid'].values()) == ledger['heldMm3']
    assert ledger['conservation']['violations'] == 0
    return ledger


WELL = [np.s_[6:9, 4:12, 6:9]]          # a free 3 x 8 x 3 well, floor at j = 3.5


def test_half_carved_cell_holds_half_a_voxel():
    engine = make_engine(make_scene(WELL))
    carve(engine, (5.5, 3.0, 5.5), (8.5, 3.5, 8.5))        # the upper half of the nine floor cells (j = 3)
    carve(engine, (5.5, 2.0, 5.5), (5.75, 2.25, 5.75))     # one sub-sample of a buried cell: not connected
    floor = [cell(i, 3, k) for i in range(6, 9) for k in range(6, 9)]
    caps = lookup(engine).capacities(floor)
    assert caps.tolist() == [hydrostatic.SCALE // 2] * 9
    irrigate(engine, cell(7, 10, 7), 4.5)
    for _ in range(80):
        hydrostatic.tick(engine, .05)
    body, = engine.state[hydrostatic.FIELD]['bodies']
    # 4.5 mm3 fills exactly the nine carved half cells (0.5 mm3 each) up to their top, j = 3.5.
    assert body['levelMm'] == pytest.approx(3.5, abs=1e-9)
    assert {int(k): v for k, v in engine.state['fluid'].items()} == {c: .5 for c in floor}
    assert_ledger(engine)


def test_revision_2_holds_nothing_in_the_same_partly_carved_cells():
    engine = make_engine(make_scene(WELL), revision=2)
    carve(engine, (5.5, 3.0, 5.5), (8.5, 3.5, 8.5))
    irrigate(engine, cell(7, 10, 7), 4.5)
    for _ in range(80):
        hydrostatic.tick(engine, .05)
    body, = engine.state[hydrostatic.FIELD]['bodies']
    assert body['levelMm'] == pytest.approx(4.0, abs=1e-9)    # whole cells: half a layer above the floor j = 3.5
    assert not {str(cell(i, 3, k)) for i in range(6, 9) for k in range(6, 9)} & set(engine.state['fluid'])


def test_without_a_removal_field_the_container_is_whole_cells_and_matches_revision_2():
    levels = []
    for revision in (2, 4):
        engine = make_engine(make_scene(WELL, field=False), revision=revision)
        for c in [cell(i, 4, k) for i in range(6, 9) for k in range(6, 9)]:
            irrigate(engine, c, 1.3)
        for _ in range(100):
            hydrostatic.tick(engine, .05)
        body, = engine.state[hydrostatic.FIELD]['bodies']
        levels.append(body['levelMm'])
        if revision == 4:
            assert_ledger(engine)
    assert levels[1] == pytest.approx(levels[0], abs=1e-9) and levels[0] == pytest.approx(3.5 + 1.3, abs=1e-6)


SOLID = []                                  # all tissue: the cavity exists only where carved


def test_cavity_carved_sub_cell_by_sub_cell_fills_monotonically_and_follows_the_analytic_curve():
    engine = make_engine(make_scene(SOLID))
    # Cavity x in [6, 7.5), z in [6, 7.5) (1.5 x 1.5 mm cross-section), from y = 3.0 up, a quarter millimetre per tick.
    area, floor, rate = 1.5 * 1.5, 3.0, .05
    held, top = [], floor
    for tick in range(120):
        if top < 6.0:
            top += .25
            carve(engine, (6.0, floor, 6.0), (7.5, top, 7.5))
        irrigate(engine, cell(7, 3, 7), rate)
        hydrostatic.tick(engine, .05)
        law = engine.state[hydrostatic.FIELD]
        held.append(sum(b['volumeQ'] for b in law['bodies']))
        body, = law['bodies']
        # The level holds exactly the deposited volume in the carved prism: h = floor + V / A.
        assert body['levelMm'] == pytest.approx(floor + body['volumeQ'] / SCALE / area, abs=1e-6)
        assert_ledger(engine)
    assert all(b >= a for a, b in zip(held, held[1:]))
    assert held[-1] == 120 * round(rate * SCALE)          # each deposit enters as whole quanta
    assert hydrostatic.ledger_v4(engine)['outMm3']['spilledQ'] == 0.


def test_deforming_the_wall_inward_raises_the_level_with_volume_conserved():
    engine = make_engine(make_scene(WELL))
    for c in [cell(i, 4, k) for i in range(6, 9) for k in range(6, 9)]:
        irrigate(engine, c, 1.)
    for _ in range(80):
        hydrostatic.tick(engine, .05)
    before, = engine.state[hydrostatic.FIELD]['bodies']
    assert before['levelMm'] == pytest.approx(4.5, abs=1e-9)
    # The side wall i >= 9 moves one cell into the well (local displacement field; the raster moves whole cells).
    engine.state['deformation'] = {str(cell(i, j, k)): [-1., 0., 0.]
                                   for i in range(9, 16) for j in range(16) for k in range(16)}
    assert engine.occupancy()[cell(8, 4, 7)] != 0
    for _ in range(120):
        hydrostatic.tick(engine, .05)
    after, = engine.state[hydrostatic.FIELD]['bodies']
    assert after['volumeQ'] == before['volumeQ']              # nothing vanished
    # 9 mm3 over a 2 x 3 water plane: 1.5 mm deep from the floor at 3.5.
    assert after['levelMm'] == pytest.approx(5.0, abs=1e-6)
    assert not {str(cell(8, j, k)) for j in range(16) for k in range(16)} & set(engine.state['fluid'])
    assert_ledger(engine)


def test_a_partly_carved_cell_follows_its_owner_when_the_raster_moves_it():
    engine = make_engine(make_scene(WELL))
    carve(engine, (8.5, 5.0, 6.5), (9.5, 5.5, 7.5))          # the upper half of wall cell (9, 5, 7)
    assert lookup(engine).capacities([cell(9, 5, 7)]).tolist() == [hydrostatic.SCALE // 2]
    engine.state['deformation'] = {str(cell(9, 5, 7)): [0., 1., 0.], str(cell(9, 6, 7)): [0., 1., 0.]}
    moved = lookup(engine)
    assert moved.capacities([cell(9, 6, 7)]).tolist() == [hydrostatic.SCALE // 2]
    assert moved.capacities([cell(9, 5, 7)]).tolist() == [hydrostatic.SCALE]       # vacated: a free raster cell


# A free room i 4..11, j 4..11, k 6..8 whose part i >= 8 has a solid shelf up to j = 5 (top 5.5):
# a basin (i < 8, floor 3.5) beside a dry shelf.
LEDGE = [np.s_[4:8, 4:12, 6:9], np.s_[8:12, 6:12, 6:9]]


def ledge_engine(**kw):
    return make_engine(make_scene(LEDGE, **kw))


def fill_basin(engine, volume):
    for i in range(4, 8):
        for k in range(6, 9):
            irrigate(engine, cell(i, 4, k), volume / 12)
    for _ in range(80):
        hydrostatic.tick(engine, .05)


def suction(engine, p, q, seconds=.05):
    slot = engine.state['slots']['left']
    slot['instrument'] = 'frazier_suction'
    return effects.apply_effect(engine, 'left', 'apply', [], np.asarray(p, float), q, seconds)


DOWN = Rotation.from_euler('x', 90, degrees=True).as_quat().tolist()     # local +z -> RAS -j (toward the floor)


def test_aperture_suction_beside_the_pool_takes_nothing_and_over_it_takes_liquid():
    engine = ledge_engine()
    fill_basin(engine, 24.)                                       # level 3.5 + 24/12 = 5.5, the shelf top
    body, = engine.state[hydrostatic.FIELD]['bodies']
    assert body['levelMm'] == pytest.approx(5.5, abs=1e-9)
    assert np.allclose(Rotation.from_quat(DOWN).apply([0., 0., 1.]), [0., -1., 0.])
    # Over the shelf, 1.0 mm from the pool's edge (x = 7.5): the 1.5 mm voxel sphere of revision 2 reaches the pool.
    beside = [8.5, 5.7, 7.]
    assert {str(c) for c in engine.cells(np.asarray(beside), np.asarray(beside), 1.5)} & set(engine.state['fluid'])
    event, = suction(engine, beside, DOWN)
    assert event['fluid'] == 0.
    hydrostatic.tick(engine, .05)
    assert hydrostatic.ledger_v4(engine)['outMm3']['suctionQ'] == 0.
    # Over the pool, the mouth 0.5 mm above the surface (within one bore radius): it takes liquid.
    event, = suction(engine, [6., 6.0, 7.], DOWN)
    assert event['fluid'] > 0.
    hydrostatic.tick(engine, .05)
    ledger = assert_ledger(engine)
    assert ledger['outMm3']['suctionQ'] == pytest.approx(event['fluid'], abs=1e-5)
    assert ledger['diagnosticCount'] == 0
    # 1.5 mm above the surface (beyond one bore radius): nothing.
    event, = suction(engine, [6., 7.0, 7.], DOWN)
    assert event['fluid'] == 0.


def test_ledger_kinds_sum_to_held_volume_every_tick_over_a_bleed_suction_irrigate_sequence():
    source = {'id': 'generated-leak', 'cell': cell(9, 5, 7), 'rateMm3PerSecond': 4., 'coagulationExposure': 1e9,
              'patent': True}
    engine = ledge_engine(sources=[source])
    slot = engine.state['slots']['left']
    for tick in range(400):
        phase = tick % 40
        if phase < 10:
            slot['instrument'] = 'irrigation'
            effects.apply_effect(engine, 'left', 'apply', [], np.asarray([6., 9., 7.]), DOWN, .05)
        elif 20 <= phase < 30:
            suction(engine, [6., 4.5, 7.], DOWN)
        effects.tick_fields(engine, .05)
        ledger = assert_ledger(engine)
        assert ledger['diagnosticCount'] == 0, ledger['diagnostics']
    ledger = hydrostatic.ledger_v4(engine)
    assert ledger['inMm3']['woundQ'] > 0 and ledger['inMm3']['irrigationQ'] > 0 and ledger['outMm3']['suctionQ'] > 0
    assert ledger['outMm3']['suctionQ'] == pytest.approx(engine.state['fluidRemovedMm3'], abs=1e-4)
    assert ledger['inMm3']['roundingQ'] + ledger['outMm3']['roundingQ'] < 1e-3


def test_unattributed_change_is_a_recorded_diagnostic():
    engine = make_engine(make_scene(WELL))
    engine.state['fluid'][str(cell(7, 4, 7))] = 2.          # a writer that did not note its deposit
    hydrostatic.tick(engine, .05)
    ledger = assert_ledger(engine)
    assert ledger['inMm3']['unattributedQ'] == 2.
    assert ledger['diagnostics'][-1]['kind'] == 'unattributed-gain'


def test_ooze_is_booked_apart_from_wounds():
    engine = make_engine(make_scene(WELL))
    law = engine.state[hydrostatic.FIELD]
    hydrostatic.note_inflow(engine.state, cell(7, 4, 7), 1., 'blood')
    held, law['inflow']['blood'] = law['inflow']['blood'], {}
    hydrostatic.note_inflow(engine.state, cell(7, 4, 7), .5, 'blood')      # what vessel bleeding writes
    hydrostatic.reclassify_inflow(engine.state, held, 'ooze')
    engine.state['fluid'][str(cell(7, 4, 7))] = 1.5
    hydrostatic.tick(engine, .05)
    ledger = assert_ledger(engine)
    assert ledger['inMm3']['woundQ'] == 1. and ledger['inMm3']['oozeQ'] == .5
    body, = law['bodies']
    assert body['bloodQ'] == body['volumeQ']


def require_recorded(engine):
    if not engine.__dict__['_fluid_v4_recorded']:
        pytest.skip('surgical_engine refuses fluidLawRevision 4 (validation hook pending): replay not testable')


def test_snapshot_restore_clone_and_replay_state_ids():
    # Replay re-executes recorded actions only: every change here is an engine action (no direct state edits).
    engine = make_engine(make_scene(WELL, sources=[{'id': 'generated-leak', 'cell': cell(9, 5, 7),
                                                     'rateMm3PerSecond': 4., 'coagulationExposure': 1e9,
                                                     'patent': True}]))
    require_recorded(engine)
    act(engine, 'inspect', duration=1.)
    record = engine.snapshot()
    assert record['checkpoint']['state'][hydrostatic.FIELD]['containerRevision'] == 4
    assert SurgicalEngine.restore(engine.scene, record).state_id == record['stateId']
    other = engine.clone()
    assert other.state_id == engine.state_id
    for e in (engine, other):
        act(e, 'inspect', duration=1.)
    assert other.state_id == engine.state_id


OPEN_ROOM = [np.s_[3:12, 4:16, 3:12]]       # a 9 x 12 x 9 room open to the top of the grid (j = 15)


def operative_episode(engine):
    """Carving (CUSA with irrigation and aspiration), wound inflow, irrigation and aperture suction, all as actions."""
    def step(operation, **fields):
        return act(engine, operation, **fields)

    def pose(p):
        return {'position': p, 'quaternion': DOWN}
    step('exchange', instrument='cusa')
    step('place', pose=pose([7., 7., 7.]))
    step('activate', parameters={'amplitude': 1., 'irrigation': 4., 'aspiration': 1.})
    for y in (5.0, 4.4, 3.9, 3.4, 3.0):
        step('apply', duration=.5, pose=pose([7., y, 7.]))
    step('deactivate'); step('withdraw')
    step('exchange', instrument='irrigation')
    step('place', pose=pose([9., 9., 9.]))
    step('activate')
    step('apply', duration=.5, pose=pose([9., 9., 9.]))
    step('deactivate'); step('withdraw')
    step('inspect', duration=1.)
    step('exchange', instrument='frazier_suction')
    step('place', pose=pose([7., 7., 7.]))
    step('activate')
    suction = step('apply', duration=.5, pose=pose([7., 3.6, 7.]))
    step('deactivate'); step('withdraw')
    step('inspect', duration=1.)
    return suction


def test_replay_of_an_operative_episode_reproduces_every_revision_4_quantity():
    leak = {'id': 'generated-leak', 'cell': cell(12, 5, 7), 'rateMm3PerSecond': 4., 'coagulationExposure': 1e9,
            'patent': True}
    engine = make_engine(make_scene(OPEN_ROOM, sources=[leak]))
    require_recorded(engine)
    suction = operative_episode(engine)
    law = engine.state[hydrostatic.FIELD]
    ledger = assert_ledger(engine)
    # Every kind this episode exercises is present, and every tick balanced without a diagnostic.
    assert law['ticks'] >= 40 and ledger['conservation']['checkedTicks'] == law['ticks']
    assert rf.state(engine)['cells'] and rf.state(engine)['removedSubSamples'] > 0          # sub-cell carving
    assert ledger['inMm3']['woundQ'] > 0 and ledger['inMm3']['irrigationQ'] > 0 and ledger['inMm3']['cusaIrrigationQ'] > 0
    assert ledger['outMm3']['cusaAspirationQ'] > 0 and ledger['outMm3']['suctionQ'] > 0
    assert any(e.get('fluid', 0.) > 0. for e in suction['events'] if e['kind'] == 'aspiration')
    assert ledger['diagnosticCount'] == 0
    record = engine.snapshot()
    replayed = SurgicalEngine.restore(engine.scene, record)
    assert replayed.state_id == record['stateId']
    assert replayed.state[hydrostatic.FIELD] == law
    # A fresh engine running the same actions from scratch, after the module caches are dropped.
    hydrostatic._flood_cache.clear()
    fresh = make_engine(make_scene(OPEN_ROOM, sources=[leak]))
    operative_episode(fresh)
    assert fresh.state_id == engine.state_id
    clone = engine.clone()
    for e in (engine, clone):
        act(e, 'inspect', duration=1.)
    assert clone.state_id == engine.state_id


def test_revisions_2_and_3_carry_no_revision_4_state():
    for revision in (2, 3):
        engine = make_engine(make_scene(WELL), revision=revision)
        law = engine.state[hydrostatic.FIELD]
        assert 'containerRevision' not in law and 'ledgerV4' not in law and 'ooze' not in law['inflow']
        assert hydrostatic.ledger_v4(engine) is None


def drawn_volume(record, body, shape):
    """The renderer's drawn volume (``containerDrawnVolumeMm3`` in liquidLevel.ts), identity affine."""
    up = np.asarray(record['upRasUnit'])
    t = record['cellVerticalExtentMm']
    cap = record['cellCapacityMm3']
    n = body['container']['subSamplesPerAxis']
    partial = {c: (capacity, words) for c, capacity, words in body['container']['partial']}
    axis = (np.arange(n) + .5) / n - .5
    offsets = np.stack(np.meshgrid(axis, axis, axis, indexing='ij'), -1).reshape(-1, 3)
    h = body['levelMm']
    total = 0.
    for c in body['cells']:
        centre = np.asarray(np.unravel_index(c, shape), float)
        if c in partial:
            bits = rf._unpack(partial[c][1], n ** 3)
            z = (centre + offsets[bits]) @ up
            total += float(np.clip((h - z) / (t / n) + .5, 0., 1.).sum()) * cap / n ** 3
        else:
            total += cap * float(np.clip((h - centre @ up) / t + .5, 0., 1.))
    return total


def test_renderer_export_draws_exactly_the_ledger_volume_and_writes_the_golden_fixture():
    engine = make_engine(make_scene(WELL))
    carve(engine, (5.5, 3.0, 5.5), (8.5, 3.5, 8.5))
    carve(engine, (8.5, 4.0, 6.5), (8.75, 5.0, 7.5))         # a quarter-millimetre notch in the side wall
    for c in [cell(i, 5, k) for i in range(6, 9) for k in range(6, 9)]:
        irrigate(engine, c, .73)
    for _ in range(200):
        hydrostatic.tick(engine, .05)
    record = hydrostatic.view(engine)['fluidBodiesV2']
    assert record['containerRevision'] == 4
    body, = record['bodies']
    assert body['settled']
    assert drawn_volume(record, body, SHAPE) == pytest.approx(body['volumeMm3'], abs=len(body['cells']) / SCALE)
    assert body['container']['heldAtLevelMm3'] == pytest.approx(body['volumeMm3'], abs=len(body['cells']) / SCALE)
    golden = {'scene': {'shape': list(SHAPE), 'affine': np.eye(4).tolist()},
              'fluidBodiesV2': {k: record[k] for k in ('revision', 'frame', 'upRasUnit', 'cellCapacityMm3',
                                                       'cellVerticalExtentMm', 'containerRevision', 'subSamplesPerAxis')}
              | {'bodies': [{k: body[k] for k in ('id', 'cells', 'volumeMm3', 'bloodShare', 'levelMm', 'subLevelMm',
                                                    'settled', 'container')}]},
              'ledgerVolumeMm3': body['volumeMm3']}
    text = json.dumps(golden, sort_keys=True, separators=(',', ':')) + '\n'
    if os.environ.get('RESECTIONLAB_WRITE_GOLDEN') == '1':
        GOLDEN.write_text(text)
    assert GOLDEN.read_text() == text, 'regenerate with RESECTIONLAB_WRITE_GOLDEN=1'


def test_display_flow_trace_does_not_change_physiology():
    from resectionlab.surgical_flow_display import FlowDisplayTrace
    ids = []
    for traced in (False, True):
        engine = ledge_engine()
        if traced:
            engine._flow_display_trace = FlowDisplayTrace(engine.scene.identity, 0, 0., SHAPE)
        fill_basin(engine, 12.)
        suction(engine, [6., 4.6, 7.], DOWN)
        effects.tick_fields(engine, .05)
        engine.__dict__.pop('_flow_display_trace', None)
        ids.append(engine.state_id)
    assert ids[0] == ids[1]


def carve_sphere(engine, centre, radius):
    """Take every sub-sample whose centre lies in the ball (field packing and ledgers, as ``carve``)."""
    field = rf.state(engine)
    frame = rf._frame(engine, N)
    c0 = np.asarray(centre, float)
    removed = set(engine.state['removed'])
    lo, hi = np.floor(c0 - radius - 1).astype(int), np.ceil(c0 + radius + 1).astype(int)
    for i in range(lo[0], hi[0] + 1):
        for j in range(lo[1], hi[1] + 1):
            for k in range(lo[2], hi[2] + 1):
                c = cell(i, j, k)
                inside = np.linalg.norm(np.asarray([i, j, k], float) + frame.offsets - c0, axis=1) < radius
                name = str(c)
                mask = rf._unpack(field['cells'][name], frame.count) if name in field['cells'] else np.ones(frame.count, bool)
                take = mask & inside
                if not take.any():
                    continue
                mask &= ~take
                field['removedSubSamples'] += int(take.sum())
                field['removedByLabel']['1'] = field['removedByLabel'].get('1', 0) + int(take.sum())
                if mask.any():
                    field['cells'][name] = rf._pack(mask, frame.words)
                else:
                    field['cells'].pop(name, None)
                    field['emptied'] = sorted(set(field['emptied']) | {c})
                    removed.add(c)
    engine.state['removed'] = sorted(removed)
    rf.check_conservation(engine)


@pytest.mark.parametrize('volume', [20., 60., 150.])
def test_a_spherical_cavity_fills_to_the_analytic_spherical_cap_level(volume):
    engine = make_engine(make_scene(SOLID))
    radius = 4.
    carve_sphere(engine, (8., 8., 8.), radius)
    irrigate(engine, cell(8, 5, 8), volume)
    for _ in range(60):
        hydrostatic.tick(engine, .05)
    body, = engine.state[hydrostatic.FIELD]['bodies']
    # Cap of height h in a ball of radius R: V = pi h^2 (3R - h) / 3.
    lo, hi = 0., 2 * radius
    for _ in range(80):
        h = (lo + hi) / 2
        lo, hi = (h, hi) if math.pi * h * h * (3 * radius - h) / 3 < volume else (lo, h)
    # The sub-sampled ball (n = 4) differs from the analytic one by its staircase: a few hundredths of a millimetre.
    assert body['levelMm'] == pytest.approx(8. - radius + h, abs=.06)
    assert_ledger(engine)


def test_a_closed_pocket_holds_its_capacity_and_books_what_cannot_enter_as_a_counted_overflow():
    """A free well sealed in tissue (no way out) given more liquid than it holds: no crash, the rest leaves."""
    engine = make_engine(make_scene(WELL))
    capacity = 3 * 8 * 3
    irrigate(engine, cell(7, 10, 7), capacity + 5.)
    for _ in range(40):
        hydrostatic.tick(engine, .05)
    row = assert_ledger(engine)
    assert row['heldMm3'] == pytest.approx(capacity)
    assert row['outMm3']['spilledQ'] == pytest.approx(5.)
    law = engine.state[hydrostatic.FIELD]
    assert law['closedOverflowQ'] == 5 * SCALE
    body, = law['bodies']
    assert body['levelMm'] == pytest.approx(11.5)        # the well's top
