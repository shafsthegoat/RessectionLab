"""Native cut transport on the generated divided Hex8 patch."""
from copy import copy

import numpy as np
import pytest

from resectionlab import reference_paths
from resectionlab import surgical_material_boundary as boundary
from resectionlab import surgical_material_native as native
from resectionlab import surgical_removal_field as rf
from resectionlab import surgical_tissue_mechanics_v3 as mechanics
from tests import test_surgical_coupling_pieces as pieces
from tests.test_surgical_material_v3 import V3, _same_polytopes


@pytest.fixture
def split(monkeypatch):
    binary = native.module()
    if binary is None:
        pytest.skip('_material_cpp not built or not qualified')
    original = pieces.base_declarations

    def declarations(**options):
        actions = original(**options)
        actions[0]['removalField'] = V3
        return actions

    monkeypatch.setattr(pieces, 'base_declarations', declarations)
    engine = pieces.divided(monkeypatch, cutBoundaryRevision=1)
    transport = mechanics.cut_transport(engine)
    assert transport._split is not None and len(transport._split[1]) == 16
    frame = rf._frame(engine, rf.state(engine)['declaration']['subSamplesPerAxis'])
    return binary, engine, frame, transport


def test_split_map_uses_native_on_faces_void_follow_and_location(split):
    _, _, frame, transport = split
    block_of_row, labels, rows = transport._split
    m = labels.shape[1]
    patch = transport.owner_ids
    owners = np.column_stack(np.unravel_index(patch, frame.shape))
    lows = transport.element_low[rows[:, 0]]
    # Face, then the centre of an actually removed sub-sample in each block.
    centres = np.stack([np.argwhere(block < 0)[0] + .5 for block in labels])
    faces = centres.copy()
    faces[:, 2] = np.floor(faces[:, 2])
    voxel = np.concatenate([owners, lows + faces / m * transport.cells_per_element,
                            lows + centres / m * transport.cells_per_element])
    # Nearest unowned point beside an outer patch owner, and a relocated non-patch cell far from the patch.
    edge = owners[np.argmin(owners[:, 0])].astype(float) - [.6, 0., 0.]
    outside = np.array([1., 1., 1.])
    voxel = np.vstack((voxel, edge, outside))
    edge_cell, outside_cell = np.ravel_multi_index(np.rint([edge, outside]).astype(int).T, frame.shape)
    assert edge_cell not in patch and outside_cell not in patch
    moved_to = int(np.ravel_multi_index((1, 2, 3), frame.shape))
    moved = (np.array([outside_cell]), np.array([moved_to]))
    points = (voxel + .5) * frame.n - .5
    assert (block_of_row[transport.owner_elements] >= 0).any()
    before = native.counters().get('transportReference', 0)
    for follow in (False, True):
        expected = boundary.lattice_map_reference(frame, points, transport, patch, moved, follow)
        actual = boundary.lattice_map(frame, points, transport, patch, moved, follow)
        assert actual.tobytes() == expected.tobytes()
    assert native.counters()['transportReference'] == before
    assert boundary._plain_transport(transport)


def test_split_fused_and_cached_gathers_equal_the_python_builder(split, monkeypatch):
    binary, engine, frame, transport = split
    assert native._context(binary, boundary, engine, frame, transport, transport.owner_ids, None) is not None
    _, _, rows = transport._split
    row = int(rows[len(rows) // 2, 1])
    centre = boundary.affine_rows(transport.element_low[[row]] + 1., frame.affine)[0]
    original_reference = reference_paths.use_reference
    original = transport
    changed = copy(transport)
    changed.corners = transport.corners.copy()
    changed.corners[row] += [.125, -.125, .25]
    changed.motion_bound_mm = float(np.linalg.norm(changed.corners, axis=-1).max())

    previous = None
    for transport in (original, changed, original):
        monkeypatch.setattr(mechanics, 'cut_transport', lambda engine: transport)
        before = native.counters()['transportReference']
        got = native.polytopes(engine, centre, centre, 1.5)
        assert native.counters()['transportReference'] == before
        with monkeypatch.context() as ref:
            ref.setattr(reference_paths, 'use_reference', lambda name: name in {
                boundary.POLYTOPE_BUILDER, 'material-polytope-memo'} or original_reference(name))
            want = boundary.polytopes(engine, centre, centre, 1.5)
        assert len(want) and _same_polytopes(got, want)
        if previous is not None:
            assert not _same_polytopes(got, previous)
        previous = got


def test_equal_split_transports_compare_by_content(split):
    _, _, _, transport = split
    clone = copy(transport)
    clone._split = tuple(array.copy() for array in transport._split)
    assert native._same_transport(transport, clone)
    label = np.argwhere(clone._split[1] >= 0)[0]
    clone._split[1][tuple(label)] = -1
    assert not native._same_transport(transport, clone)
    clone._split = transport._split
    clone.piece_index_base += 1
    assert not native._same_transport(transport, clone)
