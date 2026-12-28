"""Piece-aware coupled hosts on a fracture patch (``fractureRevision``): ties follow the piece that holds them.

Generated engineering geometry only: the cortical coupon of ``tests.test_surgical_coupling_speed``
(Hex8 revision 4, two cells per element, box index [17.5, 25.5)^3, the generated vessel along x at
index (y, z) = (88, 98), the pial top sheet at index z = 100). A supplied removal field stands in for
CUSA carving through the patch's ``removal_field`` seam, as in ``tests.test_surgical_tissue_fracture``.

``legacy`` replaces the piece lookup by the block lookup (the largest piece of a split block), which
is what a coupled host read before this change; it shows that each control fails without it.
"""
import json

import numpy as np
import pytest

from resectionlab import surgical_mechanics_coupling as seam
from resectionlab import surgical_membranes as mem
from resectionlab import surgical_removal_field as rf
from resectionlab import surgical_tissue_mechanics_v3 as v3
from resectionlab import surgical_tissue_mechanics_v4 as hex4
from resectionlab.surgical_engine import SurgicalEngine
from tests.test_surgical_coupling_speed import CENTRE, coupled_scene, grip_actions
from tests.test_surgical_coupling_speed import declarations as base_declarations

N = 4
AROUND_X, AROUND_Y = range(10, 31), range(80, 98)   # covers every box position of these controls


def ras(index):
    return np.asarray(index, float) + np.array([-30., -28., -16.])


def carve(monkeypatch, masks):
    field = {'declaration': {'subSamplesPerAxis': N}, 'revision': 1,
             'cells': {str(c): [int(w) for w in rf._pack(np.asarray(m, bool).ravel(), (N ** 3 + 31) // 32)]
                       for c, m in masks.items()}}
    monkeypatch.setattr(hex4, 'removal_field', lambda engine: field)


def legacy(monkeypatch):
    real = v3.split_piece_rows

    def block_lookup(tables, elements, t, *, void='keep'):
        return np.asarray(elements, np.int64) if void == 'none' else real(tables, elements, t, void=void)
    monkeypatch.setattr(v3, 'split_piece_rows', block_lookup)


def declarations(*, vessel=True, membranes=False, **options):
    actions = base_declarations(vessel=vessel, membranes=membranes)
    actions[0]['tissueMechanics'] = hex4.default_declaration(CENTRE, half_width_mm=4., cells_per_element=2, **options)
    return actions


def run(engine, actions):
    results = [engine.step(a) for a in actions]
    assert all(r['status'] == 'accepted' for r in results), [r.get('reason') for r in results]
    return results


def cell(shape, ijk):
    return int(np.ravel_multi_index(ijk, shape))


# --------------------------------------------------------------------------- a horizontal division above the vessel

def division_masks(shape):
    """Every box cell at z = 98 loses sub-sample layer 3 (along z): block z-row 2 splits into a lower piece
    (block layers 0-2, holding the vessel at layer face 1|2) and an upper piece. For x < 22 the upper piece
    (layers 4-7) is the larger; for x >= 22 the cells at z = 99 also lose layers 0-1, so the lower piece is.
    The block lookup alone therefore ties the vessel to the upper piece at x < 22 and to the lower at x >= 22."""
    cut = np.ones((N, N, N), bool)
    cut[:, :, 3] = False
    thin = np.ones((N, N, N), bool)
    thin[:, :, :2] = False
    masks = {cell(shape, (i, j, 98)): cut for i in AROUND_X for j in AROUND_Y}
    masks.update({cell(shape, (i, j, 99)): thin for i in AROUND_X if i >= 22 for j in AROUND_Y})
    return masks


def divided(monkeypatch, *, pieces=True, **options):
    scene = coupled_scene()
    carve(monkeypatch, division_masks(scene.shape))
    if not pieces:
        legacy(monkeypatch)
    engine = SurgicalEngine(scene)
    run(engine, declarations(fractureRevision=1, **options))
    run(engine, grip_actions(xy=(-10., 61.), pull_mm=.2))
    return engine


def lower(engine):
    """Largest published displacement of the tissue below the division (the cells at z = 98)."""
    shape = engine.scene.shape
    return max((float(np.linalg.norm(v)) for c, v in engine.state['deformation'].items()
                if np.unravel_index(int(c), shape)[2] == 98), default=0.)


def upper(engine):
    shape = engine.scene.shape
    return max((float(np.linalg.norm(v)) for c, v in engine.state['deformation'].items()
                if np.unravel_index(int(c), shape)[2] == 99), default=0.)


def block_of(engine, index):
    """Block (i, j, k) of the current patch that holds a source index point."""
    state = engine.state[hex4.FIELD]
    s = state['declaration']['cellsPerElement']
    return tuple(int(v) for v in np.floor((np.asarray(index, float) - state['originIndex'] + .5) / s))


def host_view(engine):
    model, data = hex4.build(engine)
    return seam.HostView(engine.scene, model, data, np.zeros(3 * model.n), .025, data['elementFraction']), data


def test_the_host_view_locates_each_point_in_the_piece_that_holds_its_sub_sample(monkeypatch):
    engine = divided(monkeypatch)
    host, data = host_view(engine)
    assert 'pieceKeys' in data and data['fracture']['splitBlocks'] == 16
    points = ras([[20., 88., 98.], [20., 88., 99.], [20., 88., 98.375], [20., 88., 100.25]])
    ids, _ = host.locate(points)
    below, above, gap, whole = ids.tolist()
    # Both sides of the division are pieces of the same block; the cut gap has no host.
    assert below < -1 and above < -1 and below != above and gap == -1 and whole >= 0
    block = block_of(engine, [20., 88., 98.])
    assert block == block_of(engine, [20., 88., 99.])
    assert host.block_ids([below, above]).tolist() == [int(data['globalElementIds'][data['element_index'][block]])] * 2
    rows = host.element_rows([below, above])
    label, piece_rows = data['pieceLabels'][block], data['pieceRows'][block]
    assert [piece_rows[label[2, 2, 1]], piece_rows[label[2, 2, 6]]] == rows.tolist()
    # The block lookup alone is the larger upper piece, for both points.
    assert data['element_index'][block] == rows[1]
    # The key of every resident tie cache reads the piece labels.
    assert host.patch_key[-1][2] == data['pieceKey']


def test_without_fracture_the_host_view_is_the_whole_block_one(monkeypatch):
    scene = coupled_scene()
    carve(monkeypatch, division_masks(scene.shape))
    engine = SurgicalEngine(scene)
    run(engine, declarations())
    host, data = host_view(engine)
    assert 'pieceKeys' not in data and np.array_equal(host.element_ids, np.asarray(data['globalElementIds'], np.int64))
    assert len(host.patch_key) == 7 and host.piece_base is None
    ids, _ = host.locate(ras([[20., 88., 98.375]]))
    assert ids[0] == data['globalElementIds'][data['element_index'][block_of(engine, [20., 88., 98.375])]]


def test_a_vessel_under_a_division_carries_no_force_across_it_through_its_ties(monkeypatch):
    fractured = divided(monkeypatch)
    monkeypatch.undo()
    before = divided(monkeypatch, pieces=False)
    # With the block lookup the vessel is tied to the pulled upper piece at x < 22 and to the lower piece
    # at x >= 22, and the rod carries the pull into the tissue below the division.
    assert lower(before) > 1e-6
    # Tied to the lower pieces that hold them, the vessel and the tissue below stay at rest.
    assert lower(fractured) == 0. and upper(fractured) > 1e-3
    vessel = fractured.state['embeddedVesselsV1']['paths']['path-0']
    assert np.abs(np.asarray(vessel['displacement'])).max() == 0.
    tick = fractured.state[hex4.FIELD]['lastTick']
    assert tick['fracture']['splitBlocks'] == 16


def test_a_divided_patch_with_coupled_hosts_restores_and_replays_the_state_id(monkeypatch):
    engine = divided(monkeypatch, persistenceRevision=1)
    snapshot = json.loads(json.dumps(engine.snapshot()))
    restored = SurgicalEngine.restore(engine.scene, snapshot)
    assert restored.state_id == engine.state_id
    action = grip_actions(xy=(-10., 61.), pull_mm=.3)[-1]
    assert engine.step(action)['stateId'] == restored.step(action)['stateId']
    assert engine.replay(engine.actions).state_id == engine.state_id


# --------------------------------------------------------------------------- a membrane over a detached fragment

ISLAND = (22, 88, 100)


def island_masks(shape):
    """The material of cell (22, 88, 100) under the pia, cut free on every side by removed sub-sample
    layers (its own x/y faces, the top layer of the cell below). The other three cells of its block are
    separated from each other too, so the block stays split after the island leaves it."""
    def mask(**removed):
        m = np.ones((N, N, N), bool)
        for axis, layers in removed.items():
            index = [slice(None)] * 3
            index['xyz'.index(axis)] = layers
            m[tuple(index)] = False
        return m
    return {cell(shape, ISLAND): mask(x=[0, 3], y=[0, 3]),
            cell(shape, (22, 88, 99)): mask(z=[3]),
            cell(shape, (23, 88, 100)): mask(y=[3]),
            cell(shape, (22, 89, 100)): mask(x=[3])}


def islanded(monkeypatch, *, pieces=True):
    scene = coupled_scene(vessel=False)
    carve(monkeypatch, island_masks(scene.shape))
    if not pieces:
        legacy(monkeypatch)
    engine = SurgicalEngine(scene)
    run(engine, declarations(vessel=False, membranes=True, fractureRevision=2))
    run(engine, grip_actions(xy=(-4., 64.), pull_mm=.2))
    return engine


def island_ties(engine):
    """Membrane nodes whose tie point lies on the island's material (the departed fragment): inside its
    retained x/y sub-samples, within the cell in z (the tie points of this scene lie at its top face)."""
    geometry = mem._arachnoid_geometry(engine)
    points = mem._tie_points(geometry, mem._outward_sign(engine, geometry))
    index = points @ engine.scene.inverse[:3, :3].T + engine.scene.inverse[:3, 3]
    local = index - (np.asarray(ISLAND) - .5)
    return np.flatnonzero(np.all((local[:, :2] > .25 + 1e-6) & (local[:, :2] < .75 - 1e-6), axis=1)
                          & (local[:, 2] >= -1e-6) & (local[:, 2] <= 1. + 1e-6))


def test_a_membrane_tied_over_a_detached_fragment_releases_it(monkeypatch):
    engine = islanded(monkeypatch)
    fracture = engine.state[hex4.FIELD]['fracture']
    (record,) = fracture['fragments'].values()
    assert set(map(int, record['subSamples'])) == {cell(engine.scene.shape, ISLAND)}
    over = island_ties(engine)
    assert len(over)
    host, data = host_view(engine)
    geometry = mem._arachnoid_geometry(engine)
    points = mem._tie_points(geometry, mem._outward_sign(engine, geometry))
    ids, _ = host.locate(points[over])
    # The fragment left the patch: the tie points over it have no host and the membrane lets it go.
    assert (ids == -1).all()
    assert data['fracture']['splitBlocks'] >= 1
    tied = engine.state[mem.FIELD]['arachnoid']['lastTick']['tiedNodes']
    monkeypatch.undo()
    before = islanded(monkeypatch, pieces=False)
    assert len(before.state[hex4.FIELD]['fracture']['fragments']) == 1
    # The block lookup binds them (and the nodes on its removed rim) to a retained piece of the block instead.
    assert before.state[mem.FIELD]['arachnoid']['lastTick']['tiedNodes'] >= tied + len(over)


# --------------------------------------------------------------------------- the rod splits at a lumen cut

from resectionlab import surgical_embedded_vessels as ev  # noqa: E402
from resectionlab import surgical_vessel_lumen as lumen  # noqa: E402

CUT_X = -8.


def rest(seconds=.5):
    return {'slot': 'left', 'operation': 'inspect', 'duration': seconds}


CUT_AFTER_S = .3


def supplied_cut(monkeypatch):
    """A lumen transection at x = CUT_X once the world passes CUT_AFTER_S, made where the rods are gathered,
    so a replay of the recorded actions reproduces it (it stands in for a scissors transection)."""
    split = ev.split_cut_rods

    def gathered(engine):
        if engine.state['elapsedSeconds'] > CUT_AFTER_S and 'path-0' not in engine.state[lumen.PROPERTY]['cuts']:
            section = next(s for s in engine.scene._vessel_lumen_sections if s.row['id'] == 'path-0')
            point = np.array([CUT_X, 60., 82.])
            assert lumen.cut_at(engine, section, point, np.array([1., 0., 0.]),
                                [(point - [0., 0., 2.], point + [0., 0., 2.], 1., None)])
        return split(engine)
    monkeypatch.setattr(ev, 'split_cut_rods', gathered)


def cut_engine(monkeypatch, *, split=True, ties=True):
    supplied_cut(monkeypatch)
    if not ties:
        # A host without parenchyma: every tie is dropped (fraction 0), as after carving around the vessel.
        monkeypatch.setattr(ev, '_parenchyma_fraction_resident', lambda engine, g, ids, host=None: np.zeros(len(ids)))
    engine = SurgicalEngine(coupled_scene())
    actions = declarations()
    actions[1]['embeddedVessels'] = ev.default_declaration(['path-0'], rod_split_revision=1 if split else None)
    run(engine, actions)
    run(engine, [rest(.5), rest(2.)])
    assert 'path-0' in engine.state[lumen.PROPERTY]['cuts']
    return engine


def test_the_rod_split_is_opt_in_and_validated(monkeypatch):
    engine = SurgicalEngine(coupled_scene())
    actions = declarations()
    actions[1]['embeddedVessels'] = {**ev.default_declaration(['path-0']), 'rodSplitRevision': 2}
    results = [engine.step(a) for a in actions]
    assert results[1]['status'] != 'accepted'
    whole = cut_engine(monkeypatch, split=False)
    row = whole.state[ev.FIELD]['paths']['path-0']
    assert 'segments' not in row and 'cutAtMm' not in row and 'rodSplitRevision' not in whole.state[ev.FIELD]['declaration']


def test_a_lumen_cut_splits_the_rod_and_the_untied_stumps_retract_by_the_prestretch(monkeypatch):
    engine = cut_engine(monkeypatch, ties=False)
    row = engine.state[ev.FIELD]['paths']['path-0']
    cut = engine.state[lumen.PROPERTY]['cuts']['path-0']['stationMm']
    assert row['cutAtMm'] == cut and [s['arcMm'] for s in row['segments']] == [[row['arcMm'][0], cut], [cut, row['arcMm'][1]]]
    geometry = ev._geometry(engine)
    report = engine.state[ev.FIELD]['lastTick']['path-0']
    for i, (segment, entry) in enumerate(zip(row['segments'], report['segments'], strict=True)):
        g = geometry[f'path-0#{i}']
        held = np.flatnonzero(_held(engine, g))
        # The free part runs from the last held node to the cut end; it relaxes to its stress-free length.
        end = len(segment['displacement']) - 1 if i == 0 else 0
        last = held.max() if i == 0 else held.min()
        free = abs(g.node_stations[end] - g.node_stations[last])
        expected = (1. - 1. / g.rod.prestretch) * free
        assert entry['tiedNodes'] == 0
        assert entry['stumpRetractionMm'] == pytest.approx(expected, rel=1e-3)
        assert abs(entry['cutEndTensionN']) < 1e-6 * g.rod.ea.max()


def _held(engine, g):
    lo, hi = ev._box_index(engine)
    index = ev._index(engine, g.rod.rest)
    held = ~np.all((index >= lo) & (index < hi), axis=1)
    held[g.arc_ends] = True
    return held


def test_tied_stumps_retract_less_and_nothing_crosses_the_cut(monkeypatch):
    tied = cut_engine(monkeypatch)
    monkeypatch.undo()
    untied = cut_engine(monkeypatch, ties=False)
    a = tied.state[ev.FIELD]['lastTick']['path-0']['segments']
    b = untied.state[ev.FIELD]['lastTick']['path-0']['segments']
    for t, u in zip(a, b, strict=True):
        assert t['tiedNodes'] > 0 and 0. < t['stumpRetractionMm'] < u['stumpRetractionMm']
    # The two cut nodes are separate degrees of freedom: they start together and part.
    first, second = tied.state[ev.FIELD]['paths']['path-0']['segments']
    gap = np.asarray(second['displacement'][0]) - np.asarray(first['displacement'][-1])
    assert gap[0] > 0.
    # The lumen follows each stump on its own side of the cut.
    view = ev.view(tied)
    assert [p.get('segment') for p in view['paths']] == ['path-0#0', 'path-0#1']


def test_a_split_rod_restores_and_replays_the_state_id(monkeypatch):
    engine = cut_engine(monkeypatch)
    assert 'segments' in engine.state[ev.FIELD]['paths']['path-0']
    snapshot = json.loads(json.dumps(engine.snapshot()))
    restored = SurgicalEngine.restore(engine.scene, snapshot)
    assert restored.state_id == engine.state_id
    assert engine.step(rest(.2))['stateId'] == restored.step(rest(.2))['stateId']
    assert engine.replay(engine.actions).state_id == engine.state_id


def test_the_split_rod_and_the_piece_lookup_reproduce_the_reference_paths(monkeypatch):
    from resectionlab import reference_paths
    fast = cut_engine(monkeypatch).state_id
    monkeypatch.undo()
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({'membrane-block', 'vessel-block',
                                                                       'coupling-assemble'}))
    assert cut_engine(monkeypatch).state_id == fast
    monkeypatch.undo()
    fractured = divided(monkeypatch).state_id
    monkeypatch.undo()
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({'membrane-block', 'vessel-block',
                                                                       'coupling-assemble'}))
    assert divided(monkeypatch).state_id == fractured
