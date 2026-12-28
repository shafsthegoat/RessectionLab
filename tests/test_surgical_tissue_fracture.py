"""Fracture revision 1 of the revision-4 Hex8 patch, part 1: force separation by sub-cell topology.

Generated scene only (tests.test_surgical_suction_traction.scene). The suction grips and pulls at
(14, 14); the plane x = 12 lies between the grip (near side, x >= 13) and the far side (x <= 11).
A sub-cell division removes sub-sample layers 1-2 of 4 along x in every cell of that plane; a
supplied removal field stands in for CUSA carving through the patch's ``removal_field`` seam.
"""
import json

import numpy as np
import pytest

from resectionlab import surgical_removal_field as rf
from resectionlab import surgical_tissue_mechanics_v4 as hex4
from resectionlab.surgical_engine import SurgicalEngine
from tests.test_surgical_suction_traction import engage, pull, scene
from tests.test_surgical_tissue_mechanics_v4 import _run, declare4

N = 4


def plane(shape, x=12):
    return [int(np.ravel_multi_index((x, j, k), shape)) for j in range(20) for k in range(8, 16)]


def mask_words(mask):
    return rf._pack(np.asarray(mask, bool).ravel(), (N ** 3 + 31) // 32)


def divided_mask():
    m = np.ones((N, N, N), bool)
    m[1:3] = False
    return m


def sheet_mask():
    """Divided, bridged by a sheet one sub-sample thick (4 of 16 sub-samples per layer)."""
    m = divided_mask()
    m[1:3, 0, :] = True
    return m


def column_mask():
    """Divided, bridged by a single column of sub-samples (1 of 16 per layer)."""
    m = divided_mask()
    m[1:3, 0, 0] = True
    return m


def carved(monkeypatch, cells):
    field = {'declaration': {'subSamplesPerAxis': N}, 'revision': 1,
             'cells': {str(c): mask_words(mask) for c, mask in cells.items()}}
    monkeypatch.setattr(hex4, 'removal_field', lambda engine: field)


def far(engine, ijk=(11, 14, 9)):
    return float(np.linalg.norm(engine.state['deformation'].get(
        str(int(np.ravel_multi_index(ijk, engine.scene.shape))), [0., 0., 0.])))


def pulled(monkeypatch, *, division=None, removed=(), half_width=4., cells=1, **options):
    engine = SurgicalEngine(scene())
    assert declare4(engine, half_width=half_width, cells=cells, **options)['status'] == 'accepted'
    shape = engine.scene.shape
    if division is not None:
        carved(monkeypatch, {c: division(c) for c in plane(shape)})
    if removed:
        engine.state['removed'] = sorted(set(engine.state['removed']) | set(removed))
    _run(engine, engage())
    _run(engine, [pull(6.1, .2)])
    return engine


# --------------------------------------------------------------------------- element pieces


def test_element_pieces_split_by_retained_connectivity_and_scale_by_section():
    divided = hex4.element_pieces(1, N, (tuple(mask_words(divided_mask())),), ())
    labels, voxels, stiffness, anchors = divided
    assert len(voxels) == 2 and list(voxels) == [16, 16] and list(anchors) == [0, 48]
    assert stiffness == pytest.approx([.25, .25])      # a slab: its volume fraction
    _, voxels, stiffness, _ = hex4.element_pieces(1, N, (tuple(mask_words(sheet_mask())),), ())
    # Series of slabs across x: (1 / 4 + 1 / 4 + 1 / 4 + 1 / 4) = 2.5 -> 0.4; volume fraction 0.625.
    assert len(voxels) == 1 and stiffness[0] == pytest.approx(.4) and voxels[0] / 64 == pytest.approx(.625)
    _, voxels, stiffness, _ = hex4.element_pieces(1, N, (tuple(mask_words(column_mask())),), ())
    assert len(voxels) == 1 and stiffness[0] == pytest.approx(4. / 34.)
    # Two whole cells of a 2-cell block joined only across a cut face are two pieces.
    cells = tuple([True] * 8)
    assert len(hex4.element_pieces(2, 1, cells, ())[1]) == 1
    cut = tuple((0, 0, j, k) for j in range(2) for k in range(2))
    labels, voxels, _, _ = hex4.element_pieces(2, 1, cells, cut)
    assert len(voxels) == 2 and set(labels[0].ravel()) != set(labels[1].ravel())
    # Diagonal (edge) contact alone does not connect.
    diagonal = (True, None, None, True, None, None, None, None)
    assert len(hex4.element_pieces(2, 1, diagonal, ())[1]) == 2


# --------------------------------------------------------------------------- force separation


def test_fracture_revision_is_opt_in_and_validated():
    engine = SurgicalEngine(scene())
    before = engine.state_id
    for value in (3, True):
        assert declare4(engine, fractureRevision=value)['reasonCode'] == 'INVALID_TISSUE_FRACTURE_REVISION'
        assert engine.state_id == before
    # The cut-boundary transport is piece-aware; without a removal field it is refused as before.
    assert declare4(engine, fractureRevision=1, cutBoundaryRevision=1)['reasonCode'] == \
        'CUT_BOUNDARY_TRANSPORT_REQUIRES_REMOVAL_FIELD'
    assert declare4(engine)['status'] == 'accepted' and 'fracture' not in engine.state[hex4.FIELD]
    engine = SurgicalEngine(scene())
    assert declare4(engine, fractureRevision=1)['status'] == 'accepted'
    assert engine.state[hex4.FIELD]['fracture']['minimumLigamentSubSamplePairs'] == 1


@pytest.mark.parametrize('cells', [1, 2])
def test_a_sub_cell_division_carries_no_force(monkeypatch, cells):
    intact = pulled(monkeypatch, cells=cells)
    monkeypatch.undo()
    revision4 = pulled(monkeypatch, division=lambda c: divided_mask(), cells=cells)
    monkeypatch.undo()
    fractured = pulled(monkeypatch, division=lambda c: divided_mask(), cells=cells, fractureRevision=1)
    # Revision 4 links a face if any facing sub-sample pair survives: the far side moved 99 %.
    assert far(revision4) > .95 * far(intact) > 0.
    assert far(fractured) == 0. and far(fractured, (10, 14, 9)) == 0.
    tick = fractured.state[hex4.FIELD]['lastTick']
    assert tick['floatingNodes'] == 0 and tick['fracture']['splitBlocks'] > 0
    near = (13, 14, 9) if cells == 1 else (14, 14, 9)
    assert far(fractured, near) > far(intact, near)


def test_whole_cell_division_is_unchanged_by_the_fracture_revision(monkeypatch):
    shape = scene().shape
    removed = plane(shape)
    for cells in (1, 2):
        before = pulled(monkeypatch, removed=removed, cells=cells)
        after = pulled(monkeypatch, removed=removed, cells=cells, fractureRevision=1)
        assert far(after) == far(before) == 0.
        assert after.state['deformation'] == before.state['deformation']
        intact = pulled(monkeypatch, cells=cells), pulled(monkeypatch, cells=cells, fractureRevision=1)
        assert intact[0].state['deformation'] == intact[1].state['deformation']


def test_a_ligament_one_sub_sample_thick_still_carries_load_scaled_by_its_section(monkeypatch):
    shape = scene().shape
    bridge = int(np.ravel_multi_index((12, 14, 9), shape))

    def only(mask):
        return lambda c: mask if c == bridge else divided_mask()
    response = {}
    for name, mask in (('whole', np.ones((N, N, N), bool)), ('sheet', sheet_mask()), ('column', column_mask())):
        response[name] = far(pulled(monkeypatch, division=only(mask), fractureRevision=1))
        monkeypatch.undo()
    response['sheet-volume-scaled'] = far(pulled(monkeypatch, division=only(sheet_mask())))
    monkeypatch.undo()
    response['none'] = far(pulled(monkeypatch, division=lambda c: divided_mask(), fractureRevision=1))
    assert response['none'] == 0.
    assert 0. < response['column'] < response['sheet'] < response['whole']
    # Revision 4 scales the bridge by its volume (0.625) and links any face: stiffer than the section law.
    assert response['sheet-volume-scaled'] > response['sheet']


def test_patch_size_control_before_and_after_division(monkeypatch):
    rows = {}
    for label, division in (('intact', None), ('divided', lambda c: divided_mask())):
        for half_width in (4., 6.):
            engine = pulled(monkeypatch, division=division, half_width=half_width, fractureRevision=1)
            hold = engine.state[hex4.FIELD]['lastTick']['holds']['left']
            rows[label, half_width] = hold['magnitudeN'], np.linalg.norm(hold['heldDisplacementMm'])
            monkeypatch.undo()
    for label in ('intact', 'divided'):
        force4, held4 = rows[label, 4.]
        force6, held6 = rows[label, 6.]
        # Measured: reaction 2.6 % (intact) and 5.6 % (divided); held displacement 12 % and 20 %.
        assert abs(force4 / force6 - 1.) < .07
        assert abs(held4 / held6 - 1.) < .25
    assert rows['divided', 6.][1] > rows['intact', 6.][1]


def test_factorisation_is_reused_while_topology_is_unchanged_and_renewed_when_it_changes(monkeypatch):
    calls = []
    original = hex4.splu

    def counting(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(hex4, 'splu', counting)
    engine = SurgicalEngine(scene())
    declare4(engine, half_width=4., fractureRevision=1)
    _run(engine, engage())
    _run(engine, [pull(6.1, .2)])
    settled = len(calls)
    _run(engine, [{'slot': 'left', 'operation': 'inspect', 'duration': .5}])      # 10 ticks, same topology
    assert len(calls) == settled
    attached = far(engine)
    field = {'declaration': {'subSamplesPerAxis': N}, 'revision': 1,
             'cells': {str(c): mask_words(divided_mask()) for c in plane(engine.scene.shape)}}
    monkeypatch.setattr(hex4, 'removal_field', lambda engine_: field)
    _run(engine, [{'slot': 'left', 'operation': 'inspect', 'duration': .5}])
    assert len(calls) == settled + 1
    # Cut free, the far side only relaxes its own memory toward rest while the grip keeps pulling.
    released = far(engine)
    _run(engine, [{'slot': 'left', 'operation': 'inspect', 'duration': .5}])
    assert len(calls) == settled + 1
    assert far(engine) < released < .5 * attached


def test_fractured_patch_restores_and_replays_the_state_id(monkeypatch):
    engine = pulled(monkeypatch, division=lambda c: divided_mask(), fractureRevision=1, persistenceRevision=1)
    snapshot = json.loads(json.dumps(engine.snapshot()))
    restored = SurgicalEngine.restore(engine.scene, snapshot)
    assert restored.state_id == engine.state_id
    action = pull(5.9, .1)
    assert engine.step(action)['stateId'] == restored.step(action)['stateId']
    assert engine.replay(engine.actions).state_id == engine.state_id


def test_cut_transport_maps_each_point_with_the_piece_that_holds_it(monkeypatch):
    """The piece-aware transport on a divided, loaded patch, and the integrated declaration."""
    from resectionlab import surgical_cusa_v4 as cusa
    from resectionlab import surgical_tissue_mechanics_v3 as v3

    engine = pulled(monkeypatch, division=lambda c: divided_mask(), fractureRevision=1, persistenceRevision=1)
    model, data = hex4.build(engine)
    offsets, _ = v3._history(engine.state[hex4.FIELD], model, data)
    transport = v3.CutBoundaryTransport(engine.scene, model, data, offsets.reshape(-1, 3), None)
    cell = int(np.ravel_multi_index((12, 14, 9), engine.scene.shape))
    # Far sub-sample layer 0 (x in [11.5, 11.75]) and near layer 3 (x in [12.25, 12.5]) of the same cell.
    points = np.array([[11.6, 14., 9.], [12.4, 14., 9.]])
    ras, supported = transport.points_ras([cell, cell], points)
    moved = np.linalg.norm(ras - points, axis=1)          # identity affine
    assert supported.all()
    assert moved[0] == 0. and moved[1] > 1e-3
    # A point inside the removed gap keeps the cell owner's piece; no extrapolation across the gap.
    assert transport.points_ras([cell], [[12., 14., 9.]])[1].all()
    assert transport.piece_index_base == N ** 3
    split = transport.element_ids[transport.element_ids < 0]
    assert len(split) == len(set(split.tolist())) > 0
    # Unsplit blocks keep their global ids, as without fracture.
    assert set(transport.element_ids[transport.element_ids >= 0].tolist()) <= set(data['globalElementIds'].tolist())

    # The integrated configuration (fracture, cut transport, persistence) is accepted and restores.
    engine = SurgicalEngine(scene(extra={cusa.PROPERTY: {'schema': cusa.SCHEMA}}))
    declaration = hex4.default_declaration((14., 14., 8.), half_width_mm=4., cells_per_element=1,
                                           fractureRevision=1, cutBoundaryRevision=1, persistenceRevision=1)
    result = engine.step({'slot': 'left', 'operation': 'configure', 'clockRevision': 1, 'steppingRevision': 2,
                          'worldClockHz': 20, 'tissueMechanics': declaration,
                          'removalField': rf.default_declaration()})
    assert result['status'] == 'accepted', result
    assert v3.cut_boundary_transport_view(engine) is not None
    restored = SurgicalEngine.restore(engine.scene, json.loads(json.dumps(engine.snapshot())))
    assert restored.state_id == engine.state_id
    assert v3.cut_boundary_transport_view(restored) == v3.cut_boundary_transport_view(engine)


def test_hex_build_reuses_stamped_inputs_and_reads_edits_on_a_fork(monkeypatch):
    from resectionlab import reference_paths
    from resectionlab.surgical_material_native import MaterialField

    engine = SurgicalEngine(scene())
    assert declare4(engine, half_width=4., cells=1, fractureRevision=1)['status'] == 'accepted'
    field = MaterialField({'declaration': {'subSamplesPerAxis': N}, 'cells': {}}, int(np.prod(engine.scene.shape)))
    engine.state['cusaV4'] = {rf.PROPERTY: field}
    monkeypatch.setattr(hex4, 'removal_field', lambda current: current.state['cusaV4'][rf.PROPERTY])
    original, rows = hex4.build(engine)
    source = int(rows['cells'][len(rows['cells']) // 2])
    fork = engine.fork()
    assert hex4.build(fork)[0] is original

    edited = fork.state['cusaV4'][rf.PROPERTY]
    edited['cells'][str(source)] = mask_words(divided_mask())
    cut, cut_rows = hex4.build(fork)
    assert cut is not original
    assert hex4.build(engine)[0] is original
    assert hex4.build(fork)[0] is cut
    fork.state['removed'].append(source)
    removed, removed_rows = hex4.build(fork)
    assert removed is not cut and source not in removed_rows['rows']
    assert source in cut_rows['rows']

    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', reference_paths.REFERENCE_PATHS | {'hex-build-inputs'})
    fork.__dict__.pop('_tissue_v4_model')
    model, data = hex4.build(fork)
    assert model.nodes.tobytes() == removed.nodes.tobytes()
    assert model.elements.tobytes() == removed.elements.tobytes()
    assert model.mu.tobytes() == removed.mu.tobytes()
    assert data['volumes'].tobytes() == removed_rows['volumes'].tobytes()
