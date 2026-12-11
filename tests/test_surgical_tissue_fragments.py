"""Fracture revision 2 of the revision-4 Hex8 patch: fragments, debris, aspiration and tears.

Generated scene only (tests.test_surgical_suction_traction.scene: tissue at z >= 8, suction at
(14, 14)). An island is cut free by removing the shell of cells around a 2 x 2 x 2 block; a
supplied removal field stands in for CUSA carving through the patch's ``removal_field`` seam.
"""
import json

import numpy as np
import pytest

from resectionlab import surgical_injury as injury
from resectionlab import surgical_removal_field as rf
from resectionlab import surgical_tissue_mechanics_v3 as v3
from resectionlab import surgical_tissue_mechanics_v4 as hex4
from resectionlab.surgical_engine import SurgicalEngine
from tests.test_surgical_suction_traction import engage, pull, scene
from tests.test_surgical_tissue_mechanics_v4 import _run, declare4

N = 4
ISLAND = [(i, j, k) for i in (11, 12) for j in (12, 13) for k in (9, 10)]


def ids(shape, cells):
    return [int(np.ravel_multi_index(c, shape)) for c in cells]


def shell(shape, keep_below=False):
    """Cells around the island; with ``keep_below`` the layer i = 10 (below it under left-lateral) stays."""
    cells = [(i, j, k) for i in range(10, 14) for j in range(11, 15) for k in range(8, 12)
             if (i, j, k) not in ISLAND and not (keep_below and i == 10)]
    return ids(shape, cells)


def islanded(*, cells=1, revision=2, position=None, keep_below=False, **options):
    engine = SurgicalEngine(scene())
    assert declare4(engine, cells=cells, fractureRevision=revision, **options)['status'] == 'accepted'
    if position is not None:
        _run(engine, [{'slot': 'left', 'operation': 'position', 'duration': .1, 'position': {'preset': position}}])
    shape = engine.scene.shape
    engine.state['removed'] = sorted(set(engine.state['removed']) | set(shell(shape, keep_below)))
    if keep_below:
        engine.state['cutEdges'] = sorted([sorted(pair) for pair in zip(
            ids(shape, [(10, j, k) for j in (12, 13) for k in (9, 10)]),
            ids(shape, [(11, j, k) for j in (12, 13) for k in (9, 10)]))])
    _run(engine, engage())
    _run(engine, [pull(6.1, .2)])
    return engine


def fracture(engine):
    return engine.state[hex4.FIELD]['fracture']


@pytest.mark.parametrize('cells', [1, 2])
def test_an_island_becomes_a_fragment_and_no_node_is_held(cells):
    before = islanded(cells=cells, revision=1)
    assert before.state[hex4.FIELD]["lastTick"]["floatingNodes"] > 0          # revision 1 holds the island
    engine = islanded(cells=cells)
    tick = engine.state[hex4.FIELD]['lastTick']
    assert tick['floatingNodes'] == 0
    (fid, record), = fracture(engine)['fragments'].items()
    assert fid.startswith('frag-0:') and record['kind'] == 'free-body' and record['volumeMm3'] == 8.
    assert record['regionsMm3'] == {'Cerebral cortex': 8.} and record['tumourMm3'] == 0.
    assert record['tractsMm3'] is None and record['tractEvidence'].startswith('UNKNOWN')
    assert record['cause']['kind'] == 'separation' and record['motion'] == 'frozen'
    # Without a declared patient position the gravity support is unknown, and reported as such.
    assert record['gravity']['supported'] is None and tick['fragments']['gravityUnknown'] == [fid]
    assert set(map(int, record['subSamples'])) == set(ids(engine.scene.shape, ISLAND))
    model, data = hex4.build(engine)
    assert not set(ids(engine.scene.shape, ISLAND)) & set(data['rows'])
    assert hex4.check_fragment_conservation(engine)['live'] == 8
    # Revision 1 states and replays are unchanged by the revision-2 code (no fragment ledgers).
    assert 'fragments' not in fracture(before)


def test_gravity_support_is_reported_for_every_frozen_fragment():
    floating = islanded(position='left_lateral')
    (fid, record), = fracture(floating)['fragments'].items()
    assert record['gravity']['directionRas'] == pytest.approx([-1., 0., 0.])
    # The removed shell leaves nothing below: the frozen fragment is reported, never silently left.
    assert record['gravity']['supported'] is False
    assert floating.state[hex4.FIELD]['lastTick']['fragments']['unsupportedFrozen'] == [fid]
    resting = islanded(position='left_lateral', keep_below=True)
    (fid, record), = fracture(resting)['fragments'].items()
    assert record['gravity']['supported'] is True and record['gravity']['restsOn'] == 'retained'
    assert record['gravity']['contactSubSamples'] == 4 and record['gravity']['gapMm'] <= record['gravity']['reachMm']
    assert resting.state[hex4.FIELD]['lastTick']['fragments']['unsupportedFrozen'] == []


def _top_cell_field(monkeypatch, shared):
    """Cell (14, 14, 8): a 2 x 2 x 2 sub-sample island at the surface, optionally beside a retained layer."""
    mask = np.zeros((N, N, N), bool)
    mask[1:3, 1:3, 0:2] = True
    if shared:
        mask[:, :, 3] = True                 # touches the cell below; the island is cut off by layer 2
    cell = int(np.ravel_multi_index((14, 14, 8), scene().shape))
    field = {'declaration': {'subSamplesPerAxis': N}, 'revision': 1,
             'cells': {str(cell): rf._pack(mask.ravel(), (N ** 3 + 31) // 32)}}
    monkeypatch.setattr(hex4, 'removal_field', lambda engine: field)
    return cell


@pytest.mark.parametrize('shared', [False, True])
def test_debris_is_declared_and_aspirated_unless_it_shares_a_cell(monkeypatch, shared):
    engine = SurgicalEngine(scene())
    assert declare4(engine, fractureRevision=2)['status'] == 'accepted'
    state = fracture(engine)
    assert state['debrisThresholdMm3'] == .5 and state['parameterProvenance']['debrisThresholdMm3'].startswith(
        'assumed-research')
    cell = _top_cell_field(monkeypatch, shared)
    # Detach while the suction is off: place it, tick once, then switch it on near the debris.
    _run(engine, engage()[:2] + [{'slot': 'left', 'operation': 'inspect', 'duration': .1}])
    (fid, record), = fracture(engine)['fragments'].items()
    assert record['kind'] == 'debris' and record['volumeMm3'] == pytest.approx(8 / 64.)
    results = _run(engine, engage()[2:])
    events = [e for r in results for e in r['events'] if e['kind'].startswith('fragment_')]
    if shared:
        # No removal field is declared (the seam is a stand-in), so there is no sub-sample ledger to take
        # the debris from: it stays and the refusal is recorded once.
        assert [e['kind'] for e in events] == ['fragment_aspiration_blocked']
        assert fid in fracture(engine)['fragments'] and cell not in engine.state['removed']
    else:
        assert [e['kind'] for e in events] == ['fragment_aspirated'] and events[0]['fragmentId'] == fid
        assert not fracture(engine)['fragments'] and cell in engine.state['removed']
        assert fracture(engine)['aspirated'][0]['subSampleCount'] == 8
    totals = hex4.check_fragment_conservation(engine)
    assert totals['detachedSubSamples'] == 8 and totals['aspiratedSubSamples'] == (0 if shared else 8)


def _divided_bridge(monkeypatch):
    """A real removal field carves cell (14, 14, 8) so its top sub-sample island sits on no bridge.

    The bridge (sub-sample layer k = 2) is taken; the island [1:3, 1:3, 0:2] faces only air and the
    layer k = 3 stays with the cell below: one fragment sharing its cell with the retained wall. The
    carve is applied by the first Hex8 tick of an uncarved field (a seam standing in for the CUSA),
    so restore and replay, which re-execute the actions, reproduce it.
    """
    from resectionlab import surgical_cusa_v4 as cusa

    engine = SurgicalEngine(scene(extra={cusa.PROPERTY: {'schema': cusa.SCHEMA}}))
    result = engine.step({'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'steppingRevision': 2,
                          'worldClockHz': 20, 'removalField': rf.default_declaration(),
                          'tissueMechanics': hex4.default_declaration((14., 14., 8.), half_width_mm=4.,
                                                                      cells_per_element=1, fractureRevision=2)})
    assert result['status'] == 'accepted', result
    n = rf.state(engine)['declaration']['subSamplesPerAxis']
    island = np.zeros((n, n, n), bool)
    island[1:3, 1:3, 0:2] = True
    wall = np.zeros((n, n, n), bool)
    wall[:, :, n - 1] = True
    cell = int(np.ravel_multi_index((14, 14, 8), engine.scene.shape))
    tick = hex4.tick

    def carving_tick(engine, dt, *, active_hand=None):
        if rf.state(engine)['removedSubSamples'] == 0:
            emptied, summary = rf.remove_sub_samples(engine, {cell: (~(island | wall)).ravel()})
            assert not emptied and summary['removedSubSamples'] == n ** 3 - island.sum() - wall.sum()
        return tick(engine, dt, active_hand=active_hand)
    monkeypatch.setattr(hex4, 'tick', carving_tick)
    _run(engine, engage()[:2] + [{'slot': 'left', 'operation': 'inspect', 'duration': .1}])
    return engine, cell, island.ravel(), wall.ravel()


def test_a_fragment_sharing_its_cell_with_the_wall_leaves_by_sub_sample_removal(monkeypatch):
    engine, cell, island, wall = _divided_bridge(monkeypatch)
    (fid, record), = fracture(engine)['fragments'].items()
    n3 = island.size
    assert list(record['subSamples']) == [str(cell)] and record['subSampleCount'] == island.sum()
    field = rf.state(engine)
    assert rf._unpack(field['cells'][str(cell)], n3).tolist() == (island | wall).tolist()
    before = {'removed': field['removedSubSamples'], 'byLabel': dict(field['removedByLabel'])}
    checkpoint = json.loads(json.dumps(engine.snapshot()))
    results = _run(engine, engage()[2:])
    events = [e for r in results for e in r['events'] if e['kind'].startswith('fragment_')]
    assert [e['kind'] for e in events] == ['fragment_aspirated'] and events[0]['fragmentId'] == fid
    field = rf.state(engine)
    # The drawn material lost exactly the fragment's sub-samples; the retained wall is untouched.
    assert rf._unpack(field['cells'][str(cell)], n3).tolist() == wall.tolist()
    assert field['removedSubSamples'] - before['removed'] == island.sum()
    label = str(int(engine.scene.labels.ravel()[cell]))
    assert field['removedByLabel'][label] - before['byLabel'][label] == island.sum()
    assert cell not in engine.state['removed'] and cell not in field['emptied']
    row, = fracture(engine)['aspirated']
    assert row['route'] == 'sub-samples' and row['sharedCells'] == 1 and row['emptiedCells'] == 0
    totals = hex4.check_fragment_conservation(engine)
    assert totals['live'] == 0 and totals['aspiratedSubSamples'] == totals['detachedSubSamples'] == island.sum()
    # Save, restore and replay from the carved checkpoint reproduce every state id.
    ids = [r['stateId'] for r in results]
    restored = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot())))
    assert restored.state_id == engine.state_id
    again = SurgicalEngine.restore(engine.scene, checkpoint)
    assert [again.step(action)['stateId'] for action in engine.actions[-len(results):]] == ids


def test_the_cusa_aperture_takes_a_shared_cell_fragment_through_the_same_entry(monkeypatch):
    engine, cell, island, wall = _divided_bridge(monkeypatch)
    (fid, _), = fracture(engine)['fragments'].items()
    centre = engine.scene.points([cell])[0] + np.array([0., 0., -.5])
    assert hex4.aspirate_fragments(engine, 'right', centre, .05) == []          # out of reach: untouched
    events = hex4.aspirate_fragments(engine, 'right', centre, 1.)
    assert [e['kind'] for e in events] == ['fragment_aspirated'] and events[0]['slot'] == 'right'
    assert rf._unpack(rf.state(engine)['cells'][str(cell)], island.size).tolist() == wall.tolist()
    assert hex4.check_fragment_conservation(engine)['aspiratedSubSamples'] == island.sum()


def _torn(revision, aspiration=None, depth=5., step=.3):
    engine = SurgicalEngine(scene(extra={injury.PROPERTY: injury.default_profile(shared_clock=True)}))
    declare4(engine, **({'fractureRevision': revision} if revision else {}))
    _run(engine, engage(aspiration))
    held = list(engine.state['holds']['left']['cells'])
    z = 6.6
    while engine.state['holds']:
        z = max(z - step, depth)
        _run(engine, [pull(z, .2)])
    release = engine.state['suctionTractionV1']['releases'][-1]
    _run(engine, [{'slot': 'left', 'operation': 'inspect', 'duration': .2}] * 3)
    return engine, held, release


def _step_across(engine, held):
    """Mean |published displacement| of the torn patch and of the retained ring around it."""
    shape = engine.scene.shape
    ring = {int(np.ravel_multi_index((i + di, j + dj, k), shape))
            for i, j, k in (np.unravel_index(c, shape) for c in held)
            for di, dj in ((-1, 0), (1, 0), (0, -1), (0, 1))} - set(held)
    value = lambda cells: float(np.mean([np.linalg.norm(engine.state['deformation'].get(str(c), [0., 0., 0.]))
                                         for c in cells]))
    return value(held), value(ring)


@pytest.mark.parametrize('kind,aspiration,step', [('tissue-tensile-limit', None, .3),
                                                  ('hold-force-exceeded', .008, .1)])
def test_a_tear_cuts_the_torn_boundary_and_changes_load_and_geometry(kind, aspiration, step):
    baseline, held, release0 = _torn(None, aspiration, step=step)
    torn, held2, release = _torn(2, aspiration, step=step)
    assert held == held2 and release['reason'] == release0['reason'] == kind
    tear, = fracture(torn)['tears']
    assert tear['cause'] == ('strain-tear' if kind == 'tissue-tensile-limit' else 'suction-over-force')
    assert tear['cutFaces'] > 0 and release['loadN'] > 0. and tear['transmittedBeforeN'] == pytest.approx(release['loadN'])
    # The injury record is kept beside the new topology.
    assert torn.state['injuryV1']['events'][-1]['kind'] == 'avulsion'
    assert len(torn.state['cutEdges']) == tear['cutFaces'] and not baseline.state['cutEdges']
    (fid, record), = fracture(torn)['fragments'].items()
    assert record['cause'] == {'kind': 'tear', 'slot': 'left', 'cause': tear['cause']}
    assert set(map(int, record['subSamples'])) == set(held)
    # Load: the patch carried the load at the tear and carries none after it (no hold, no links).
    assert 'holds' not in torn.state[hex4.FIELD]['lastTick']
    model, data = hex4.build(torn)
    assert not set(held) & set(data['rows'])
    # Geometry seen by contact and the removal field: the torn patch keeps its pulled place while the
    # ring relaxes; without the tear the patch relaxes with the ring.
    patch, ring = _step_across(torn, held)
    patch0, ring0 = _step_across(baseline, held)
    assert patch > 20. * patch0 and patch - ring > 10. * abs(patch0 - ring0)
    transport = v3.CutBoundaryTransport(torn.scene, model, data, np.zeros((model.n, 3)), None)
    assert not set(held) & set(transport.owner_ids.tolist())
    assert hex4.check_fragment_conservation(torn)['live'] == len(held)


def test_fragments_restore_and_replay_the_state_id(monkeypatch):
    # The island is carved through the removal-field seam (every shell sub-sample removed), so the
    # recorded actions alone reproduce it.
    shape = scene().shape
    away = [(i, j, k + 2) for i, j, k in (np.unravel_index(c, shape) for c in shell(shape))]   # below the grip
    field = {'declaration': {'subSamplesPerAxis': N}, 'revision': 1,
             'cells': {str(c): [0, 0] for c in ids(shape, away)}}
    monkeypatch.setattr(hex4, 'removal_field', lambda engine: field)
    engine = SurgicalEngine(scene())
    assert declare4(engine, half_width=6., fractureRevision=2, persistenceRevision=1)['status'] == 'accepted'
    _run(engine, [{'slot': 'left', 'operation': 'position', 'duration': .1, 'position': {'preset': 'left_lateral'}}])
    _run(engine, engage())
    _run(engine, [pull(6.1, .2)])
    assert len(fracture(engine)['fragments']) == 1
    snapshot = json.loads(json.dumps(engine.snapshot()))
    restored = SurgicalEngine.restore(engine.scene, snapshot)
    assert restored.state_id == engine.state_id
    action = pull(5.9, .1)
    assert engine.step(action)['stateId'] == restored.step(action)['stateId']
    assert engine.replay(engine.actions).state_id == engine.state_id


def test_episodes_leave_the_implementation_fingerprint_unchanged(monkeypatch):
    """Run-time memos are lower-case module globals: the verified-cache fingerprint hashes upper-case
    globals as constants, so an episode must not change it."""
    from resectionlab import surgical_verified_cache as verified

    before = verified._fingerprint()
    engine = islanded(cells=2, position='left_lateral', persistenceRevision=1)
    assert fracture(engine)['fragments'] and engine.state[hex4.FIELD]['persistence']
    debris = SurgicalEngine(scene())
    declare4(debris, cells=2, fractureRevision=2, persistenceRevision=1)
    _top_cell_field(monkeypatch, shared=True)          # sub-cell pieces of a split block
    _run(debris, engage())
    assert fracture(debris)['fragments']
    _torn(2, step=.3)
    monkeypatch.undo()               # the seam patch itself is a run-time function, not a memo
    assert before is not None and verified._fingerprint() == before
