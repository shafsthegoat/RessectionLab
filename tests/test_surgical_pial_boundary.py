"""Exact pial geometry in a rotated working lattice with deliberately coarse ownership."""
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab import reference_paths, surgical_brain_shift, surgical_pial_boundary as pial, surgical_removal_field as removal
from resectionlab.surgical_cusa_v4 import TIP_RADIUS_MM
from resectionlab.surgical_occupancy import MaterialOccupancy
from resectionlab.surgical_scene import SurgicalScene, metadata_scope


def scene_and_asset(top=5.2, *, open_top=False, distant=False):
    labels = np.zeros((21 if distant else 9, 9, 15), np.uint16)
    labels[2:7, 2:7, 2:6] = 1
    if distant:
        labels[15:18, 2:7, 4:6] = 1
    affine = np.array([[0., -1., 0., 10.], [1.5, 0., 0., 20.], [0., 0., 1., -22.], [0., 0., 0., 1.]])
    regions = [{'id': 1, 'name': 'cortex', 'material': 'soft_tissue'}]
    source = {'caseHash': 'sha256:' + 'a' * 64, 'sourcePialBoundaryBaseCaseHash': 'sha256:' + 'a' * 64}
    host = {'hostCaseHash': 'sha256:' + 'b' * 64, 'layers': [{'name': 'cortex', 'role': 'cortex'}]}
    properties = {'hostRehearsalV1': host, 'operativeExposureV1': {'bodies': {}}}
    legacy = SurgicalScene(labels, affine, regions, source, properties)
    corners = [(1.5, 1.5), (6.5, 1.5), (6.5, 6.5), (1.5, 6.5)]
    positions = np.array([(*xy, z) for z in (1.5, top) for xy in corners])
    positions = (positions @ affine[:3, :3].T + affine[:3, 3]).astype('<f4')
    faces = np.array([[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7],
                      [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5],
                      [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]], dtype='<u4')
    if open_top:
        faces = np.delete(faces, 2, axis=0)
    owners = np.ravel_multi_index(np.array([(*xy, z) for z in (2, 5)
                                            for xy in [(2, 2), (6, 2), (6, 6), (2, 6)]]).T, labels.shape).astype('<i4')
    names = ('positions', 'triangles', 'ownerCells')
    asset = {'header': {'operativeCaseHash': source['caseHash'], 'hostCaseHash': host['hostCaseHash'],
                        'workingGrid': {'shape': list(labels.shape), 'affine': affine.tolist()},
                        'surfaces': [{'name': 'pial', 'workingGridRegistration': {}, 'vertices': len(positions),
                                      'triangles': len(faces), 'arrays': {name: name for name in names},
                                      'provenance': {'origin': 'estimated', 'sha256': 'c' * 64}}]},
             'arrays': dict(zip(names, (positions, faces, owners)))}
    return legacy, asset


def prepare(top=5.2, *, open_top=False, distant=False, tract_cell=None):
    legacy, asset = scene_and_asset(top, open_top=open_top, distant=distant)
    properties = {**legacy.properties, pial.PROPERTY: pial.declaration(asset, legacy)}
    if tract_cell is not None:
        properties['hostTractMembershipV1'] = {'regions': {'tract': [[tract_cell, 1]]}, 'frame': 'source-working-grid'}
    scene = SurgicalScene(legacy.labels, legacy.affine, legacy.regions, legacy.source, properties)
    engine = SimpleNamespace(scene=scene, state={'removed': [], 'holds': {}}, _protected_ids=frozenset())
    pial.initialize(engine)
    return engine, legacy


def at(engine, z, contacts):
    point = engine.scene.affine[:3, :3] @ [4.1, 3.2, z] + engine.scene.affine[:3, 3]
    return pial.refine_contacts(engine, point, point, .04, contacts)


def test_miss_inside_coarse_cell_and_hit_beyond_it():
    engine, legacy = prepare()
    owner = int(np.ravel_multi_index((4, 3, 5), engine.scene.shape))
    assert pial.PROPERTY not in legacy.properties and legacy.identity != engine.scene.identity
    assert at(engine, 5.35, [owner]) == []
    assert at(engine, 5.05, [owner]) == [owner]
    engine._protected_ids = {owner}
    assert at(engine, 5.35, [owner]) == [owner]
    engine, _ = prepare(5.8)
    assert at(engine, 5.81, [])
    assert at(engine, 5.65, [])
    assert not at(engine, 5.95, [])


def test_open_edges_and_local_edits_keep_the_ordinary_contact():
    engine, _ = prepare(open_top=True)
    owner = int(np.ravel_multi_index((4, 3, 5), engine.scene.shape))
    assert at(engine, 5.35, [owner]) == [owner]
    engine, _ = prepare(5.8)
    engine.state['removed'].append(owner)
    assert at(engine, 5.81, []) == []


def test_prepared_contact_faces_follow_edits_and_motion(monkeypatch):
    engine, _ = prepare(5.8)
    surface = pial._surface(engine.scene)
    owner = int(np.ravel_multi_index((4, 3, 5), engine.scene.shape))
    selector = 'pial-contact-face-cache'
    active = reference_paths.REFERENCE_PATHS - {selector}
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', active)

    def probe(z):
        contact = at(engine, z, [])
        with monkeypatch.context() as reference:
            reference.setattr(reference_paths, 'REFERENCE_PATHS', active | {selector})
            assert contact == at(engine, z, [])
        return contact

    assert probe(5.81)
    original = engine._source_pial_contact_faces
    stored = tuple(original[3].values())
    assert len(stored) == 1
    assert probe(5.82)
    assert engine._source_pial_contact_faces is original
    assert next(iter(original[3].values())) is stored[0]

    engine.state['removed'].append(owner)
    assert probe(5.81) == []
    edited = engine._source_pial_contact_faces
    assert edited[2] is not original[2]
    engine.state['deformation'] = {str(int(cell)): [0., 0., .125] for cell in surface.motion_cells}
    probe(5.94)
    moved = engine._source_pial_contact_faces
    assert moved[1] is not edited[1]
    assert moved[2] is edited[2]


def test_contact_face_edit_witnesses_share_vertices_within_one_projection(monkeypatch):
    engine, _ = prepare(5.8)
    surface = pial._surface(engine.scene)
    projection = pial._motion_result(engine, surface)
    selector = 'pial-edit-vertices'
    active = reference_paths.REFERENCE_PATHS - {selector}
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', active)
    edits = [int(surface.owners[4])]
    tree = pial.cKDTree(engine.scene.points(edits))
    covers = [np.array([2, 3]), np.array([3, 4, 5]), np.array([3, 2])]

    def prepare_faces(engine, projection, cover, edits, tree):
        return pial._cached_face_witnesses(engine, surface, projection, cover, edits, tree, projection[3])

    def identical(actual, expected):
        assert all(a.tobytes() == b.tobytes() for a, b in zip(actual, expected, strict=True))

    for cover in covers:
        actual = prepare_faces(engine, projection, cover, edits, tree)
        expected = pial._face_witnesses(surface, projection, cover, edits, tree, projection[3])
        identical(actual, expected)
    memo = engine._source_pial_contact_faces
    flags = np.frombuffer(memo[4].flags, dtype=np.uint8)
    assert not flags.flags.writeable
    assert set(np.flatnonzero(flags)) == set(surface.faces[np.concatenate(covers)].ravel())
    assert np.all(flags[surface.owners == edits[0]] != 1)

    edits = [int(surface.owners[6])]
    tree = pial.cKDTree(engine.scene.points(edits))
    projected = prepare_faces(engine, projection, covers[0], edits, tree)
    assert engine._source_pial_contact_faces is not memo
    engine.state['deformation'] = {str(int(cell)): [0., 0., .25] for cell in surface.motion_cells}
    moved = pial._motion_result(engine, surface)
    old_motion = engine._source_pial_contact_faces
    advanced = prepare_faces(engine, moved, covers[0], edits, tree)
    assert engine._source_pial_contact_faces is not old_motion
    assert projected[1].tobytes() != advanced[1].tobytes()
    with monkeypatch.context() as patch:
        patch.setattr(reference_paths, 'REFERENCE_PATHS', active | {selector})
        identical(advanced, prepare_faces(engine, moved, covers[0], edits, tree))
        assert engine._source_pial_contact_faces[4] is None


def test_deferred_trust_preserves_physical_source_owners_and_protected_contacts(monkeypatch):
    engine, _ = prepare(5.8)
    active = reference_paths.REFERENCE_PATHS - {'pial-contact-face-cache', 'pial-deferred-trust'}
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', active)
    prepare_faces = pial._cached_face_witnesses
    checked_faces = []

    def capture(engine, surface, projection, indices, edits, edit_tree, shift_bound, **kwargs):
        checked_faces.append(len(indices))
        return prepare_faces(engine, surface, projection, indices, edits, edit_tree, shift_bound, **kwargs)

    monkeypatch.setattr(pial, '_cached_face_witnesses', capture)

    def probe(first, last, contacts):
        points = np.array([[4.1, 3.2, first], [4.1, 3.2, last]])
        a, b = points @ engine.scene.affine[:3, :3].T + engine.scene.affine[:3, 3]
        result = pial.refine_contacts(engine, a, b, .04, contacts)
        with monkeypatch.context() as patch:
            patch.setattr(reference_paths, 'REFERENCE_PATHS', active | {'pial-deferred-trust'})
            assert result == pial.refine_contacts(engine, a, b, .04, contacts)
        return result

    assert probe(5.81, 6.1, [])
    assert checked_faces[0] < checked_faces[1]
    assert probe(5.81, 5.81, [])
    assert probe(6.1, 6.1, []) == []
    assert checked_faces[-2] == checked_faces[-1]

    owner = int(np.ravel_multi_index((4, 3, 5), engine.scene.shape))
    engine.state['removed'].append(owner)
    engine._protected_ids = {owner}
    assert probe(5.81, 6.1, []) == []
    assert probe(5.81, 6.1, [owner]) == [owner]


def test_exterior_witness_cannot_clear_remote_or_overlapping_contacts():
    engine, _ = prepare(distant=True)
    affine = engine.scene.affine
    a, b = np.array([[4.1, 3.2, 5.35], [17., 3.2, 5.35]]) @ affine[:3, :3].T + affine[:3, 3]
    near, remote = map(int, np.ravel_multi_index(([4, 16], [3, 3], [5, 5]), engine.scene.shape))
    assert pial.refine_contacts(engine, a, b, .04, [near, remote]) == [remote]
    engine, _ = prepare(tract_cell=near)
    assert at(engine, 5.35, [near]) == [near]


def test_removal_field_admits_true_contact_and_existing_partial_cut(monkeypatch):
    engine, _ = prepare()
    scene = engine.scene
    owner = int(np.ravel_multi_index((4, 3, 5), scene.shape))
    engine.cells = lambda *_: np.array([owner])
    engine.occupancy = lambda: MaterialOccupancy(scene.labels, (), {})
    monkeypatch.setattr(removal, '_kind_table', lambda _: np.array([-1, 0]))
    config = removal.default_declaration()
    field = removal._new_state(config)
    engine.state['cusaV4'] = {removal.PROPERTY: field}
    radius = TIP_RADIUS_MM + config['fragmentationMarginMm']

    def sweep(height):
        tip = scene.affine[:3, :3] @ [4., 3., height + radius] + scene.affine[:3, 3]
        return removal.plan(engine, tip, tip).cells

    receipt = engine.state.pop(pial.PROPERTY)
    assert sweep(5.30) == {owner}
    engine.state[pial.PROPERTY] = receipt
    assert sweep(5.30) == set()
    assert sweep(5.15) == {owner}
    frame = removal._frame(engine, config['subSamplesPerAxis'])
    mask = np.ones(frame.count, bool)
    mask[0] = False
    field['cells'][str(owner)] = removal._pack(mask, frame.words)
    assert sweep(5.30) == {owner}


def test_renderer_packet_and_contact_share_current_vertices():
    import base64
    engine, _ = prepare()
    assert pial.view(engine)['positionsByVertexLE'] == ''
    cells = np.flatnonzero(engine.scene.labels.ravel())
    engine.state['deformation'] = {str(cell): [0., 0., .45] for cell in cells}
    frame = pial._surface(engine.scene)
    packet = pial.view(engine)
    moved = np.frombuffer(base64.b64decode(packet['positionsByVertexLE']), dtype='<u4').reshape(-1, 4)
    assert moved[:, 0].tolist() == list(range(len(frame.rest)))
    ijk = moved[:, 1:].copy().view('<f4')
    assert np.allclose(ijk - frame.ijk, [0., 0., .45], rtol=0, atol=1e-6)
    assert at(engine, 5.65, [])
    assert not at(engine, 5.9, [])
    engine.state['deformation'].clear()
    assert pial.view(engine)['positionsByVertexLE'] == ''
    assert not at(engine, 5.65, [])


def test_sparse_motion_matches_reference_over_later_states(monkeypatch):
    engine, _ = prepare()
    surface = pial._surface(engine.scene)

    class Shift:
        def displacement_mm(self, cells):
            return np.column_stack((.011 * (cells % 7), -.057 * (cells % 5), .12 * (cells % 4)))

    def projection(use_reference):
        monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset(['pial-motion'] if use_reference else []))
        arrays = pial._motion(engine, surface)
        query = at(engine, 5.65, [])
        return [value.tobytes() for value in arrays[:3]], arrays[3].hex(), query, pial.view(engine)

    owners = surface.motion_cells
    local = engine.state['deformation'] = {}
    for shift in (None, Shift(), None):
        monkeypatch.setattr(surgical_brain_shift, 'active_map', lambda _: shift)
        local.update((str(int(cell)), [0., .12, .39]) for cell in owners[::2])
        assert projection(False) == projection(True)
        local[str(int(owners[0]))][2] = .25
        assert projection(True) == projection(False)
        del local[str(int(owners[0]))]
        assert projection(False) == projection(True)
        local.clear()
        assert projection(True) == projection(False)


def test_settled_rows_add_and_revert_without_changing_cached_shift_rows():
    stored = np.array([0, 3, 5, 6, 100])
    local = np.array([1, 2, 3, 5, 7, 8, 100, 101])
    still_moved = np.array([True, True, False, True, True, False, False, True])
    np.testing.assert_array_equal(pial._settled_rows(stored, local, still_moved), [0, 1, 2, 5, 6, 7, 101])
    np.testing.assert_array_equal(stored, [0, 3, 5, 6, 100])


def test_settled_merge_matches_contact_and_packet_when_local_motion_reverts_shift(monkeypatch):
    engine, _ = prepare()
    surface = pial._surface(engine.scene)

    class Shift:
        def displacement_mm(self, cells):
            return np.tile([0., 0., .125], (len(cells), 1))

    shift = Shift()
    monkeypatch.setattr(surgical_brain_shift, 'active_map', lambda _: shift)
    for cells in (surface.motion_cells[::2], surface.motion_cells):
        engine.state['deformation'] = {str(int(cell)): [0., 0., -.125] for cell in cells}
        reference = SimpleNamespace(scene=engine.scene, state=dict(engine.state), _protected_ids=engine._protected_ids)
        with monkeypatch.context() as patch:
            patch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({'pial-shift-row-merge'}))
            expected = pial._motion(reference, surface)
            wire = pial.view(reference)
            contact = at(reference, 5.2, [])
        actual = pial._motion(engine, surface)
        assert tuple(value.tobytes() for value in actual[:3]) == tuple(value.tobytes() for value in expected[:3])
        assert actual[3].hex() == expected[3].hex()
        assert pial.view(engine) == wire
        assert at(engine, 5.2, []) == contact


def test_packed_frame_preserves_affine_projection_and_isolates_materialized_arrays(monkeypatch):
    engine, _ = prepare()
    surface = pial._surface(engine.scene)

    class Shift:
        def displacement_mm(self, cells):
            return np.tile([.03, -.05, .125], (len(cells), 1))

    shift = Shift()
    monkeypatch.setattr(surgical_brain_shift, 'active_map', lambda _: shift)
    engine.state['deformation'] = {str(int(cell)): [-.03, .05, -.125] for cell in surface.motion_cells[::2]}
    reference = SimpleNamespace(scene=engine.scene, state=dict(engine.state), _protected_ids=engine._protected_ids)
    with monkeypatch.context() as patch:
        patch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({'pial-packed-frame'}))
        expected = pial._motion(reference, surface)
        packet = pial.view(reference)
        contact = at(reference, 5.2, [])

    packed = pial._motion_result(engine, surface)
    assert isinstance(packed, pial._PackedMotion)
    actual = pial._motion(engine, surface)
    assert tuple(value.tobytes() for value in actual[:3]) == tuple(value.tobytes() for value in expected[:3])
    assert actual[3].hex() == expected[3].hex()
    for array in actual[:3]:
        array.fill(0)
    assert packed.faces(surface, surface.faces).tobytes() == expected[0][surface.faces].tobytes()
    assert pial.view(engine) == packet
    assert at(engine, 5.2, []) == contact


def test_rounding_tie_reuses_the_full_projection(monkeypatch):
    engine, _ = prepare()
    surface = pial._surface(engine.scene)
    half = float(np.spacing(surface.ijk[4, 2])) / 2
    engine.state['deformation'] = {str(int(cell)): [0., 0., half] for cell in surface.motion_cells}
    original = pial._motion_reference
    calls = []

    def traced(*args):
        calls.append(True)
        return original(*args)

    monkeypatch.setattr(pial, '_motion_reference', traced)
    candidate = pial._motion(engine, surface)
    reference = original(engine, surface, None, engine.state['deformation'])
    assert calls == [True]
    assert [value.tobytes() for value in candidate[:3]] == [value.tobytes() for value in reference[:3]]


def test_missing_foreign_and_replaced_sources_are_rejected():
    legacy, asset = scene_and_asset()
    valid = pial.declaration(asset, legacy)
    properties = {**legacy.properties, pial.PROPERTY: {**valid, 'arrays': {**valid['arrays'], 'triangles': 'eA=='}}}
    with pytest.raises(ValueError, match='source arrays are damaged'):
        SurgicalScene(legacy.labels, legacy.affine, legacy.regions, legacy.source, properties)
    engine, _ = prepare()
    engine.scene._source_pial_arrays = tuple(array.copy() for array in engine.scene._source_pial_arrays)
    with pytest.raises(ValueError, match='binding changed'):
        engine.scene.require_cache_source()
    engine, _ = prepare()
    with pytest.raises(ValueError, match='binding changed'), metadata_scope():
        engine.scene.require_cache_source()
        engine.scene.require_cache_source()
        engine.scene.properties[pial.PROPERTY]['arrays']['triangles'] = 'replaced'

def test_pial_motion_is_shared_only_for_one_world_pin(monkeypatch):
    from resectionlab import surgical_world_clock as clock, surgical_world_state as world

    engine, _ = prepare()
    engine.state[clock.FIELD] = {}
    surface = pial._surface(engine.scene)
    active = reference_paths.REFERENCE_PATHS - {'pial-world-pin', world.PIN}
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', active)
    derive = pial._derive_motion_result
    accesses = []

    def counted(*args):
        accesses.append(args[0].state)
        return derive(*args)

    monkeypatch.setattr(pial, '_derive_motion_result', counted)
    with world.unchanged_world(engine):
        first = pial._motion_result(engine, surface)
        assert first is pial._motion_result(engine, surface)
        assert len(accesses) == 1
        with monkeypatch.context() as reference:
            reference.setattr(reference_paths, 'REFERENCE_PATHS', active | {'pial-world-pin'})
            assert first is pial._motion_result(engine, surface)
        assert len(accesses) == 2
        world.release(engine)
        engine.state['deformation'] = {str(int(cell)): [0., 0., .125] for cell in surface.motion_cells}
        moved = pial._motion_result(engine, surface)
        assert moved is not first
        assert len(accesses) == 3


def test_settled_pial_bound_keeps_exact_projection_and_exhausted_shortlist(monkeypatch):
    engine, _ = prepare()
    surface = pial._surface(engine.scene)

    class Shift:
        def displacement_mm(self, cells):
            return np.tile([0., 0., .125], (len(cells), 1))

    shift = Shift()
    monkeypatch.setattr(surgical_brain_shift, 'active_map', lambda _: shift)
    engine.state['deformation'] = {str(int(cell)): [0., 0., .0625] for cell in surface.motion_cells}
    selected = reference_paths.REFERENCE_PATHS - {'pial-settled-bound', 'pial-motion',
                                                 'pial-packed-frame', 'pial-shift-row-merge'}
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', selected)
    with monkeypatch.context() as reference:
        reference.setattr(reference_paths, 'REFERENCE_PATHS', selected | {'pial-settled-bound'})
        expected = pial._motion_result(engine, surface)
    actual = pial._motion_result(engine, surface)
    assert isinstance(actual, pial._PackedMotion)
    for candidate, reference in zip((actual.ijk, actual.xyz, actual.vertices),
                                    (expected.ijk, expected.xyz, expected.vertices), strict=True):
        assert candidate.tobytes() == reference.tobytes()
    assert actual.bound.hex() == expected.bound.hex()
    assert pial._bound_for_unchanged_membership(shift, surface, actual.vertices, actual.xyz,
                                               np.arange(len(actual.vertices))) is None
