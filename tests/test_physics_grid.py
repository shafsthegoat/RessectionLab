"""Unit U1 of the resident native physics world: the material grid (``MaterialGrid`` in ``physics/grid.hpp``).

Synthetic scenes check the queries, edits, journal, archive and publication; the real Sandbox starts (optional local
data) check the grid against the Python removal field and ``MaterialWall``: the initial pia-clipped material, the
same sub-sample removals giving the same masks, emptied order, label ledger and wall rows, and restore. Skipped when
the extension is not built (``python -m resectionlab.build_physics_native``).
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import tempfile
import time
from collections import defaultdict, deque
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab import physics_world

if not physics_world.available():
    pytest.skip(f'native physics world unavailable: {physics_world.unavailable_reason()}', allow_module_level=True)

from sandbox_start import SANDBOX_START  # noqa: E402

native = physics_world.module()
ROOT = Path(__file__).resolve().parents[1]
INTACT = ROOT / 'testcases/outputs/sandbox-20261213/world/ptnt9458-intact/intact-start.ressectionlab'
CACHE = ROOT / 'testcases/outputs/physics-material-cache'   # git-ignored: the scene-static pia table
BITS = np.arange(64, dtype=np.uint64)


def _bools(mask):
    return ((np.uint64(mask) >> BITS) & np.uint64(1)).astype(bool)


def _u64(bools):
    return int(np.sum(np.asarray(bools, np.uint64) << BITS, dtype=np.uint64))


def _popcount(mask):
    return bin(int(mask)).count('1')


# --- synthetic scene ------------------------------------------------------------------------------------------------
SHAPE = (9, 8, 7)


def _material(**changes):
    labels = _labels()
    flat = labels.ravel()
    pia_cells = np.asarray([c for c in (100, 101, 160, 200) if flat[c]], np.int64)
    rng = np.random.default_rng(3)
    values = rng.integers(-127, 128, size=(len(pia_cells), 64)).astype(np.int8)
    values[-1] = -127                      # an exterior cell: no material at rest
    out = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': .001, 'law': 'pia-clipped-v1',
           'declarationJson': '{"schema": "test"}', 'piaCells': pia_cells, 'piaValues': values,
           'startEmptied': np.asarray([250, 120], np.int64), 'startCells': np.asarray([], np.int64),
           'startMasks': np.asarray([], np.uint64), 'startRemovedByLabel': {}}
    out.update(changes)
    return out


def _labels():
    labels = np.zeros(SHAPE, np.uint16)
    labels[1:8, 1:7, 1:6] = 1
    labels[4:7, 2:5, 2:4] = 2
    return labels


def _scene(material=None):
    affine = np.array([[0., .9, 0., -3.], [1.1, 0., 0., 2.], [0., 0., -1., 5.], [0., 0., 0., 1.]])
    regions = [{'id': 1, 'material': 'soft_tissue'}, {'id': 2, 'material': 'tumor'}]
    return native.Scene(_labels(), affine, regions, [], material)


def _world(material=None):
    return native.World(_scene(_material() if material is None else material))


def _centres(scene, cells):
    """Sub-sample centres (k, 64, 3) by the native formula, elementwise: A @ (ijk + offset) + t."""
    idx = np.column_stack(np.unravel_index(np.asarray(cells), scene.shape)).astype(float)
    axis = (np.arange(4) + .5) / 4 - .5
    off = np.stack(np.meshgrid(axis, axis, axis, indexing='ij'), -1).reshape(-1, 3)
    v = idx[:, None, :] + off[None]
    A = scene.affine
    return np.stack([A[r, 0] * v[..., 0] + A[r, 1] * v[..., 1] + A[r, 2] * v[..., 2] + A[r, 3] for r in range(3)], -1)


def test_scene_without_material_has_no_grid_and_n_other_than_four_is_refused():
    assert native.World(_scene()).grid is None
    assert not _scene().has_material
    with pytest.raises(ValueError, match='subSamplesPerAxis 8 is not supported'):
        _scene(_material(subSamplesPerAxis=8))
    with pytest.raises(ValueError, match='start mask outside'):
        _scene(_material(startCells=np.asarray([200]), startMasks=np.asarray([1], np.uint64)))   # exterior: no rest material


def test_rest_material_queries_and_time_zero():
    world = _world()
    grid = world.grid
    scene_values = _material()['piaValues']
    cells = np.arange(np.prod(SHAPE))
    labels = _labels().ravel()
    masks = grid.mask(cells)
    pia = list(_material()['piaCells'])
    for cell in cells:
        if cell in (250, 120):
            assert masks[cell] == 0
        elif cell in pia:
            assert masks[cell] == _u64(scene_values[pia.index(cell)] > 0)
        else:
            assert masks[cell] == (2**64 - 1 if labels[cell] else 0)
    assert list(grid.removed_cells()) == [250, 120]
    assert grid.material_classes == ['soft_tissue', 'tumor']
    tumour = int(np.flatnonzero(labels == 2)[0])
    assert grid.material_class(tumour) == 1 and grid.material_class(0) == -1
    assert grid.solid_fraction(5) == 0. and grid.solid_fraction(tumour) == 1.
    np.testing.assert_array_equal(grid.sample_centre(tumour, 37), _centres(world_scene := _scene(), [tumour])[0, 37])
    box = grid.cells_with_material([2, 2, 2], [5, 5, 4])
    expected = [c for c in cells if all(2 <= i <= h for i, h in zip(np.unravel_index(c, SHAPE), (5, 5, 4))) and masks[c]]
    assert list(box) == expected
    assert world_scene.digest != _scene(_material(bandMm=3.)).digest


def test_clear_emptied_order_counters_and_journal():
    grid = _world().grid
    labels = _labels().ravel()
    r0 = grid.revision
    a, b = int(np.flatnonzero(labels == 2)[0]), int(np.flatnonzero(labels == 1)[5])
    assert grid.clear(a, (1 << 5) | (1 << 40)) == {2: 2}
    assert grid.revision == r0 + 1
    assert grid.clear(a, 1 << 5) == {} and grid.revision == r0 + 1        # nothing retained there: no edit
    counts = grid.clear_cells(np.asarray([b, a]), np.asarray([2**64 - 1, 2**64 - 1], np.uint64))
    assert counts == {1: 64, 2: 62}
    assert list(grid.removed_cells())[2:] == sorted([a, b])                  # one call empties in cell order
    assert grid.removed_by_label() == {1: 64, 2: 64} and grid.removed_sub_samples == 128
    cells, overflow = grid.changes_since(r0)
    assert not overflow and list(cells) == sorted([a, b])
    cells, _ = grid.changes_since(r0 + 1)
    assert list(cells) == sorted([a, b])
    assert list(grid.changes_since(grid.revision)[0]) == []
    grid.set_owner(b, 7)
    assert grid.owner(b) == 7 and list(grid.changes_since(r0 + 2)[0]) == [b]
    # A bounded journal: a reader older than the oldest held edit resamples.
    grid.set_journal_limit(4)
    r1 = grid.revision
    free = [int(c) for c in np.flatnonzero(labels == 1)[10:16]]
    for cell in free:
        grid.clear(cell, 1)
    assert grid.changes_since(r1)[1]
    assert list(grid.changes_since(grid.revision - 2)[0]) == free[-2:]


def _apply(fields, deltas):
    for delta in deltas:
        held = fields.setdefault(delta['name'], {})
        if delta['full']:
            held.clear()
        for key in delta['deleted'].tolist():
            held.pop(key, None)
        for key, row in zip(delta['keys'].tolist(), delta['rows']):
            held[key] = row.tobytes()
    return fields


def _wall_dict(grid):
    keys, rows = grid.wall_rows()
    return {int(k): r.tobytes() for k, r in zip(keys, rows)}


def test_native_head_start_edits_round_trip_through_episode_field(monkeypatch):
    from resectionlab import physics_episode, surgical_state_stream as stream
    from resectionlab.surgical_live_loop import EpisodeConsumer, FieldPublisher

    labels = np.array([1, 2, 3], np.uint16).reshape(3, 1, 1)
    regions = [{'id': i, 'material': name} for i, name in enumerate(('soft_tissue', 'bone', 'membrane'), 1)]
    scene = native.Scene(labels, np.eye(4), regions, [], _material(
        piaCells=np.empty(0, np.int64), piaValues=np.empty((0, 64), np.int8), startEmptied=np.empty(0, np.int64)))
    edits = [{'kind': 'box', 'centre': [1, 0, .25], 'axes': np.eye(3).tolist(), 'half': [2, 1, .25]},
             {'kind': 'capsule', 'a': [0, 0, 0], 'b': [2, 0, 0], 'radius': 1, 'classes': ['bone']}]
    monkeypatch.setenv('RESECTIONLAB_NATIVE_START_EDITS', json.dumps(edits))
    snapshot, count = physics_episode._edited_start(native, scene, None, 40)
    assert count == 2
    fields, publisher, consumer = physics_episode.NativeFields(), FieldPublisher(), EpisodeConsumer()
    with native.Runner(scene, None, 40, False, snapshot) as runner:
        for delta in runner.take_fields():
            field = fields.take(delta)
            if field is not None:
                publisher.current[field] = (1, fields.buffer(field), None)
    base, records = publisher.records(1)
    assert consumer.take(physics_episode._field_payload(1, base, records, {}, False, None)) == 1
    keys, rows = consumer.buffers[stream.WALL][1]
    # A second bore crosses the two neighbours. Its companion rows must
    # coexist with the first edit's own material fronts on the wire.
    gaps = (keys < 0) & ((rows[:, 0] & 65535) == 2)
    assert sorted((-1-keys[gaps]) % 3) == [0, 2]
    assert (rows[gaps, 19:].copy().view(np.int8) < 0).all()
    assert len(keys[keys < 0]) == 6  # three separate labels, two neighbours each
    keys, rows = keys[keys >= 0], rows[keys >= 0]
    assert keys.tolist() == [0, 1, 2] and rows.shape == (3, 35)
    assert rows[:, 0].tolist() == [0x20001, 0x20002, 0x20003]
    assert rows[:, 1:3].tolist() == [[0x33333333] * 2, [0, 0], [0x33333333] * 2]
    assert np.all(rows[:, 3:19] == 0x7f7f7f7f)
    front = rows[:, 19:].copy().view(np.int8)
    assert (front[0] > 0).tolist() == _bools(0x3333333333333333).tolist()
    assert (front[1] < 0).all() and np.array_equal(front[0], front[2])
    assert consumer.buffers[stream.REMOVED_CELLS][1][0].tolist() == [1]


@pytest.mark.parametrize('end', [[4., 4., 3.], [6., 3., 3.]], ids=['sphere', 'capsule'])
def test_gap_distances_cross_empty_and_other_label_without_cutting_them(end):
    labels = np.ones(SHAPE, np.uint16)
    labels[:, :, 4] = 0
    labels[:, :, 5:] = 2
    scene = native.Scene(labels, np.eye(4), [{'id': 1, 'material': 'soft_tissue'}, {'id': 2, 'material': 'bone'}],
                         [], _material(startEmptied=np.empty(0, np.int64), piaCells=np.empty(0, np.int64),
                                       piaValues=np.empty((0, 64), np.int8)))
    world = native.World(scene)
    grid, pub, fields = world.grid, native.Publication(), {}
    baseline = world.snapshot()
    world.publish(pub, 0, True)
    _apply(fields, pub.take())
    a, b, radius = np.array([4., 4., 3.]), np.array(end), 2.12
    grid.clear_solid({'kind': 'capsule', 'a': a.tolist(), 'b': b.tolist(), 'radius': radius}, ['soft_tissue'])
    world.publish(pub, 1, False)
    _apply(fields, pub.take())
    assert fields['materialBoundaryV1'] == _wall_dict(grid)
    keys, rows = grid.wall_rows()
    cells = np.arange(labels.size)
    p, d = _centres(scene, cells), b-a
    t = np.clip((p-a) @ d / max(d @ d, 1e-12), 0., 1.)
    sdf = np.linalg.norm(p-a-t[..., None]*d, axis=-1)-radius
    q = grid.uncut_quantum
    near = np.abs(sdf) < 127*q
    assert set(labels.ravel()[near.any(axis=1)]) == {0, 1, 2}
    front = np.full(sdf.shape, np.nan)
    for key, row in zip(keys, rows):
        if (row[0] & 65535) != 1 or row[0] & (1 << 18):
            continue
        cell = (-1-key) % labels.size if key < 0 else key
        assert (key < 0) == (labels.ravel()[cell] != 1)
        front[cell] = row[19:].view(np.int8)*q
    assert np.max(np.abs(front[near] - sdf[near])) <= q + 1e-12
    other = cells[labels.ravel() != 1]
    np.testing.assert_array_equal(grid.mask(other), grid.rest_mask(other))
    assert all(labels.ravel()[c] == 1 for c in grid.changes_since(0)[0])
    saved, wall = world.snapshot(), _wall_dict(grid)
    world.restore(baseline)
    world.publish(pub, 2, False)
    assert not _apply(fields, pub.take())['materialBoundaryV1']
    world.restore(saved)
    assert _wall_dict(grid) == wall and world.snapshot() == saved


def test_native_wall_wire_matches_the_archived_band_through_overlap_and_reset(monkeypatch):
    from resectionlab import physics_episode, surgical_state_stream as stream
    from resectionlab.surgical_live_loop import EpisodeConsumer, FieldPublisher

    labels = np.ones((15, 14, 12), np.uint16)
    labels[7:] = 2
    labels[:, :, 6:] = 0
    labels[:, :, 8:] = 3
    regions = [dict(id=1, name='Cortex', material='soft_tissue'), dict(id=2, name='Tumour', material='tumor'),
               dict(id=3, name='Skull', material='bone')]
    scene = native.Scene(labels, np.eye(4), regions, [], _material(
        piaCells=np.array([812], np.int64), piaValues=np.full((1, 64), 31, np.int8),
        startEmptied=np.empty(0, np.int64)))
    world, pub = native.World(scene), native.Publication()
    start = world.snapshot()
    fields = physics_episode.NativeFields(SimpleNamespace(labels=labels, regions=regions))
    publisher, consumer = FieldPublisher(), EpisodeConsumer()
    frames, old = [], {}
    # The registered pia over the block, for the wall the engine builds itself (physics/wall.hpp) and for the page's. The
    # patient's grid is oblique: both take the sheet from RAS to voxels in their own code.
    affine = [[.96, -.28, 0., 12.5], [.28, .96, 0., -31.7], [0., 0., 1., 4.1]]
    ras = np.array([[-1, -1, 6], [15, -1, 6], [15, 14, 6], [-1, 14, 6]]) @ np.array(affine)[:, :3].T + np.array(affine)[:, 3]
    pial = dict(positions=ras.tolist(), normals=[[0, 0, 1]]*4, triangles=[[0, 1, 2], [0, 2, 3]])
    cavity_args = (labels, affine, .001, [1, 2], [1, 2], [(1, 1), (2, 2)], *(
        np.array(pial[key], kind) for key, kind in (('positions', np.float32), ('normals', np.float32), ('triangles', np.uint32))))
    # Each builder reads its selection once. Compare every section, including slot order and padding.
    with monkeypatch.context() as paths:
        paths.setenv('RESECTIONLAB_REFERENCE_PATHS', '')
        cavity = native.CavityWall(*cavity_args)
        paths.setenv('RESECTIONLAB_REFERENCE_PATHS', 'other, native-wall-rebuild')
        reference = native.CavityWall(*cavity_args)
    assert cavity.fits(labels.shape) and not cavity.fits((400, 400, 400))   # sample indices are 32 bits wide
    builds = []

    def body(record):
        section = stream._record_section(record)
        return base64.b64encode(section[16:16+int.from_bytes(section[4:8], 'little')]).decode()

    # Overlapping, then crossing cuts. The second donor cannot erase a nearer first donor. After the Reset, a cut that
    # leaves one wall tile a vertex and no triangle, and one at each x face of the grid, where a sample's neighbour is no cell.
    for revision, (a, b, y, radius) in enumerate([(5, 5, 7, 2.42), (8, 8, 7, 2.35), (4, 10, 8, 1.9), (0, 0, 0, 0), (4, 4, 7.5, 2.2),
                                                  (0, 4, 7.5, .7), (10, 14, 7.5, 1.3)], 1):
        if radius:
            world.grid.clear_solid(dict(kind='capsule', a=[a, y, 5.2], b=[b, y, 5.2], radius=radius),
                                   ['soft_tissue', 'tumor'])
        else:
            world.restore(start)
        world.publish(pub, revision, revision == 1)
        for delta in pub.take():
            if fields.take(delta) == stream.WALL:
                publisher.current[stream.WALL] = (revision, fields.buffer(stream.WALL), None)
        base, records = publisher.records(revision)
        payload = physics_episode._field_payload(revision, base, records, {}, False, None)
        assert consumer.take(payload) == revision
        publisher.ack(revision)
        keys, rows = consumer.buffers[stream.WALL][1]
        full_keys, full_rows = world.grid.wall_rows()
        assert np.array_equal(rows[keys >= 0], full_rows[full_keys >= 0])
        if radius:
            assert 0 < (keys < 0).sum() < (full_keys < 0).sum()
        else:
            assert not len(keys)
        for key, row in zip(keys[keys < 0], rows[keys < 0]):
            cell = (-1-int(key)) % labels.size
            assert labels.flat[cell] in (0, 3)
            donors = (full_keys < 0) & ((-1-full_keys) % labels.size == cell)
            expected = full_rows[donors, 19:].view(np.int8).min(axis=0)
            np.testing.assert_array_equal(row[19:].view(np.int8), expected)
        record, = records
        assert record['packedWall']
        current = {k: r.tobytes() for k, r in zip(keys, rows)}
        if old:
            assert record['op'] == stream.KEYED
            assert set(record['keys']) == {k for k, r in current.items() if old.get(k) != r}
        old = current
        edits = *(record['buffer'] if record['op'] == stream.FULL else (record['keys'], record['data'])), record.get('deleted', [])
        built = cavity.build(*edits)
        assert reference.build(*edits) == built
        builds.append((edits, built))
        frames.append([body(stream.record(stream.WALL, revision, (full_keys, full_rows))), body(record),
                       base64.b64encode(built).decode()])
    for builder in (cavity, reference):
        builder.restart()
        assert [builder.build(*edits) for edits, _ in builds] == [built for _, built in builds]
    # The same wall through a page: its units, a page that receives one without a record and asks for a wall from nothing,
    # an opening in the skull, a record it rejects while that opening is there, and a Reset (a new episode).
    class Units(physics_episode._Publication):
        def __init__(self, episode):
            self.publisher, self.input_seq, self.emit_binary, self.cavity_rows = FieldPublisher(), 0, None, 0
            self.unit_window, self.outstanding, self.frame, self.rate = 1, set(), None, 40
            self.stats, self.window = defaultdict(int), defaultdict(int)
            self.owner = SimpleNamespace(episode_id=episode, cavity=cavity, clock=time.monotonic, _measure_latency=False,
                                         _lock=nullcontext(), _pymail=deque())

    units = []
    for episode, cuts in (('first', [(5, 7, 'brain'), (8, 7, 'brain'), (4, 10, 'brain'), (6, 4, 'brain'),
                                     (6, 6, 'bone'), (8, 8, 'bone'), (9, 9, 'brain'), (10, 9, 'bone')]), ('second', [(6, 7, 'brain')])):
        world.restore(start)
        out, pub = Units(episode), native.Publication()
        fields = physics_episode.NativeFields(SimpleNamespace(labels=labels, regions=regions))
        for revision, (x, y, kind) in enumerate(cuts, 1):
            z = 10 if kind == 'bone' else 5.2
            world.grid.clear_solid(dict(kind='capsule', a=[x, y, z-2], b=[x, y, z+2 if kind == 'bone' else z], radius=2.12),
                                   ['bone'] if kind == 'bone' else ['soft_tissue', 'tumor'])
            world.publish(pub, revision, revision == 1)
            for delta in pub.take():
                if fields.take(delta) == stream.WALL:
                    out.publisher.current[stream.WALL] = (revision, fields.buffer(stream.WALL), None)
            lost = episode == 'first' and revision == 2
            out.owner.cavity = None if lost else cavity
            pose = out._pose(dict(revision=revision, hands=[], outcomes=[], worldTicks=revision, simSeconds=revision/40,
                                  behindTicks=0), 0, 0)
            unit = stream.frame(stream.UNIT, episode, revision, revision, 0, pose + out._send_fields(revision, bundled=True))
            units.append([episode, revision, base64.b64encode(unit).decode()])
            assert out.publisher.ack(revision)
            out.outstanding.add(revision)
            # The page finds the lost one out at the next record, whose wall before it is not there, and rejects record 7.
            reason = dict(reason='refused') if episode == 'first' and revision in (3, 7) else {}
            out.owner._pymail.append((revision, 'episodeAck', dict(revision=revision, **reason), None))
            out._mail()
            assert not out.outstanding
            assert (out.cavity_rows == 0) == bool(reason)
    # The desktop reader must produce the same installed meshes as the unreduced rows, and the engine's own wall must
    # be the page's incremental one bit for bit.
    node = shutil.which('node')
    if node:
        subprocess.run([node, '--experimental-strip-types', 'desktop/src/viewer/nativeWallCrossStack.mjs'],
                       input=json.dumps(dict(labels=labels.ravel().tolist(), shape=labels.shape, regions=regions,
                                             affine=[*affine, [0, 0, 0, 1]], pial=pial, frames=frames, units=units)), text=True, cwd=ROOT, check=True)


def test_pre_gap_grid_archives_load_without_companions():
    import struct
    world = _world()
    world.grid.clear(65, 1)
    snapshot = world.snapshot()
    # A v2 payload ends before the empty gap table, v1 before both front tables.
    for version in (2, 1):
        legacy = bytearray(snapshot)
        header = legacy.index(b'materialGrid') + len(b'materialGrid')
        parent = legacy.index(b'families') + len(b'families')
        size = struct.unpack_from('<Q', legacy, header+4)[0]
        end = header + 12 + size
        n = (3-version)*8
        assert legacy[end-n:end] == bytes(n)
        del legacy[end-n:end]
        struct.pack_into('<I', legacy, header, version)
        for offset in (parent+4, header+4):
            struct.pack_into('<Q', legacy, offset, struct.unpack_from('<Q', legacy, offset)[0]-n)
        world.restore(bytes(legacy))
        # An existing recording continues in its declared format, including after edits.
        assert world.snapshot() == bytes(legacy)
        world.grid.clear(65, 2)
        edited = world.snapshot()
        assert struct.unpack_from('<I', edited, header)[0] == version
        world.restore(edited)
        assert world.snapshot() == edited
    world.restore(snapshot)
    assert world.snapshot() == snapshot


def test_continuous_front_sphere_capsule_union_archive_and_dirty_halo():
    scene = _scene(_material(startEmptied=np.empty(0, np.int64), piaCells=np.empty(0, np.int64),
                             piaValues=np.empty((0, 64), np.int8)))
    world = native.World(scene)
    grid, pub, fields = world.grid, native.Publication(), {}
    baseline, initial = world.snapshot(), world.digest()
    world.publish(pub, 0, True)
    _apply(fields, pub.take())
    cells = np.flatnonzero(_labels().ravel())
    p = _centres(scene, cells)
    q = grid.uncut_quantum
    assert q == pytest.approx(.55 / 127.)
    union = np.full(p.shape[:2], 127*q)
    for step, (a, b, radius) in enumerate([([0., 6., 2.], [0., 6., 2.], 1.54),
                                           ([.1, 6., 2.], [1.6, 8., 1.], .83)], 1):
        solid = {'kind': 'capsule', 'a': a, 'b': b, 'radius': radius}
        if step == 1:
            grid.clear_solid(solid)
        else:
            ids, masks = grid.samples_inside(solid)
            grid.clear_cells(ids, masks, solid)
        d = np.subtract(b, a)
        t = np.clip((p-a) @ d / max(d @ d, 1e-12), 0., 1.)
        union = np.minimum(union, np.linalg.norm(p-a-t[..., None]*d, axis=-1) - radius)
        _, rows = grid.wall_rows(cells)
        front = rows[:, 19:].copy().view(np.int8)
        assert np.max(np.abs(front*q - np.maximum(-127*q, union))) <= q + 1e-12
        assert np.array_equal(front > 0, np.array([_bools(m) for m in grid.mask(cells)]))
        world.publish(pub, step, False)
        _apply(fields, pub.take())
        assert fields['materialBoundaryV1'] == _wall_dict(grid)
    final, digest, wall = world.snapshot(), world.digest(), _wall_dict(grid)
    world.restore(baseline)
    assert world.digest() == initial and not _wall_dict(grid)
    world.restore(final)
    assert world.digest() == digest and _wall_dict(grid) == wall


def test_publication_is_journal_driven_and_restore_republishes():
    world = _world()
    grid = world.grid
    pub, fields = native.Publication(), {}
    world.publish(pub, 1, True)
    _apply(fields, pub.take())
    assert fields['materialBoundaryV1'] == _wall_dict(grid)
    assert sorted(fields['removed']) == [120, 250]
    assert np.frombuffer(fields['removed'][250], '<i4')[0] == 0
    world.publish(pub, 2, False)
    assert pub.take() == []                                              # nothing changed: nothing staged
    baseline, digest, wall = world.snapshot(), world.digest(), _wall_dict(grid)
    labels = _labels().ravel()
    rng = np.random.default_rng(11)
    for step in range(30):
        cell = int(rng.choice(np.flatnonzero(labels)))
        grid.clear(cell, int(rng.integers(0, 2**63)) | (2**64 - 1 if step % 5 == 0 else 0))
        world.publish(pub, 3 + step, False)
        deltas = pub.take()
        assert all(not d['full'] and not len(d['deleted']) for d in deltas)
        _apply(fields, deltas)
        assert fields['materialBoundaryV1'] == _wall_dict(grid)
        assert sorted(fields['removed']) == sorted(grid.removed_cells().tolist())
    edited_digest = world.digest()
    world.restore(baseline)
    assert world.digest() == digest and _wall_dict(grid) == wall
    assert grid.changes_since(0)[1]                                      # every earlier reader resamples
    world.publish(pub, 100, True)
    deltas = pub.take()
    assert all(d['full'] for d in deltas)
    _apply(fields, deltas)
    assert fields['materialBoundaryV1'] == wall
    # The restored world continues identically.
    rng = np.random.default_rng(11)
    for step in range(30):
        cell = int(rng.choice(np.flatnonzero(labels)))
        grid.clear(cell, int(rng.integers(0, 2**63)) | (2**64 - 1 if step % 5 == 0 else 0))
    assert world.digest() == edited_digest
    with pytest.raises(ValueError):
        world.restore(baseline[:-3])
    assert world.digest() == edited_digest


def test_clear_solid_and_nearest_equal_brute_force():
    scene = _scene(_material())
    world = native.World(scene)
    grid = world.grid
    cells = np.flatnonzero(grid.mask(np.arange(np.prod(SHAPE))))
    centres = _centres(scene, cells)
    masks = np.asarray([_bools(m) for m in grid.mask(cells)])
    rng = np.random.default_rng(5)
    labels = _labels().ravel()
    tumour = scene.label_table  # noqa: F841 (classes come from the label table)
    for case in range(40):
        a, b = rng.uniform([-2, 1, -3], [6, 10, 5], size=(2, 3))
        r = float(rng.uniform(.3, 2.5))
        classes = ['tumor'] if case % 4 == 0 else None
        d = b - a
        t = np.clip(np.einsum('kij,j->ki', centres - a, d) / np.dot(d, d), 0., 1.)
        q = centres - (a + t[..., None] * d)
        inside = (np.einsum('kij,kij->ki', q, q) <= r * r) & masks
        if classes:
            inside &= (labels[cells] == 2)[:, None]
        got_cells, got_bits = grid.samples_inside({'kind': 'capsule', 'a': list(a), 'b': list(b), 'radius': r}, classes)
        expected = {int(c): _u64(row) for c, row in zip(cells, inside) if row.any()}
        assert dict(zip(got_cells.tolist(), [int(v) for v in got_bits])) == expected
    # A box and a slab.
    axes = np.linalg.qr(rng.normal(size=(3, 3)))[0]
    centre, half = np.array([2., 5., 1.]), np.array([1.5, .7, np.inf])
    local = np.einsum('kij,aj->kia', centres - centre, axes)
    inside = np.all(np.abs(local) <= half, axis=2) & masks
    got_cells, got_bits = grid.samples_inside({'kind': 'box', 'centre': list(centre), 'axes': axes.tolist(),
                                               'half': list(half)})
    assert dict(zip(got_cells.tolist(), [int(v) for v in got_bits])) == \
        {int(c): _u64(row) for c, row in zip(cells, inside) if row.any()}
    # clear_solid books exactly those sub-samples per label.
    before = grid.removed_by_label()
    counts = grid.clear_solid({'kind': 'box', 'centre': list(centre), 'axes': axes.tolist(), 'half': list(half)})
    assert sum(counts.values()) == int(inside.sum())
    assert not len(grid.samples_inside({'kind': 'box', 'centre': list(centre), 'axes': axes.tolist(),
                                        'half': list(half)})[0])
    assert {k: v - before.get(k, 0) for k, v in grid.removed_by_label().items() if v - before.get(k, 0)} == counts
    # Nearest retained sub-sample.
    masks = np.asarray([_bools(m) for m in grid.mask(cells)])
    for _ in range(20):
        p = rng.uniform([-2, 1, -3], [6, 10, 5])
        d2 = np.where(masks, np.sum((centres - p) ** 2, axis=2), np.inf)
        found = grid.nearest(list(p), 3.)
        k, s = np.unravel_index(np.argmin(d2), d2.shape)
        if d2[k, s] > 9.:
            assert found is None
        else:
            assert (found[0], found[1]) == (int(cells[k]), int(s))
            assert found[2] == pytest.approx(np.sqrt(d2[k, s]), abs=1e-12)


def _pia_fixture(monkeypatch, labels, rest, faces):
    from types import SimpleNamespace
    from scipy.spatial import cKDTree
    from resectionlab import surgical_pial_boundary

    centres = rest[faces].mean(axis=1)
    surface = SimpleNamespace(rest=rest, faces=faces, trusted=np.ones(len(faces), bool), regions={1},
                              tree=cKDTree(centres), extent=np.linalg.norm(rest[faces] - centres[:, None], axis=2).max())
    monkeypatch.setattr(surgical_pial_boundary, '_surface', lambda scene: surface)
    scene = SimpleNamespace(labels=labels, shape=labels.shape, affine=np.eye(4), spacing=np.ones(3))
    return SimpleNamespace(scene=scene), surface


def test_pia_centroid_cutoff_tie_uses_registered_tree_order(monkeypatch):
    """18 equally distant faces, only 16 candidates. Which face lacks support changes the far cell's status."""
    from resectionlab import surgical_material_boundary as boundary

    labels = np.zeros((11, 1, 1), np.uint16)
    labels[10] = 1
    triangles = np.tile([[5., -.5, -.5], [5., .5, -.5], [5., 0., 1.]], (18, 1, 1))
    triangles[:, :, 1] += np.tile([3., -3.], 9)[:, None]
    engine, surface = _pia_fixture(monkeypatch, labels, triangles.reshape(-1, 3), np.arange(54).reshape(-1, 3))
    exterior = 0
    for face in range(18):
        surface.trusted[:] = True
        surface.trusted[face] = False
        tab = boundary._Table(engine.scene, 4)
        expected, values = physics_world._pia_rows_reference(engine, tab)
        cells, rows = physics_world._pia_rows(engine, tab, workers=1)
        np.testing.assert_array_equal(cells, expected)
        np.testing.assert_array_equal(rows, values)
        exterior += len(cells)
    assert exterior == 2  # only when the untrusted face is outside the 16


@pytest.mark.parametrize('tilted', [True, False])
def test_native_pia_table_matches_plane_and_python_across_workers(tilted, monkeypatch):
    from resectionlab import surgical_material_boundary as boundary

    # Several disjoint grid chunks, with supported interior faces, near and far cells and a non-pial label.
    labels = np.zeros((17, 32, 32), np.uint16)
    labels[::4, :4, :10] = 1
    labels[1, 2, 3] = 2
    x, y = np.mgrid[-2:19:2, -2:7:2]
    sx, sy, intercept = (.25, -.125, 2.) if tilted else (0., 0., 2.0625)
    rest = np.stack([x, y, intercept + sx * x + sy * y], axis=-1).reshape(-1, 3)
    a = np.arange(x.size).reshape(x.shape)[:-1, :-1].ravel()
    b, c, d = a + x.shape[1], a + x.shape[1] + 1, a + 1
    faces = np.vstack([np.column_stack([a, b, c]), np.column_stack([a, c, d])])
    if tilted:
        faces = faces[:, ::-1]  # negative orientation
    engine, surface = _pia_fixture(monkeypatch, labels, rest, faces)
    tab = boundary._Table(engine.scene, 4)
    expected, values = physics_world._pia_rows_reference(engine, tab)
    assert tab.orientation == (-1 if tilted else 1)
    for workers in (1, 2, 4):
        cells, rows = physics_world._pia_rows(engine, tab, workers)
        np.testing.assert_array_equal(cells, expected)
        np.testing.assert_array_equal(rows, values)

    pial = np.flatnonzero(labels == 1)
    xyz = _centres(engine.scene, pial)
    signed = (intercept + sx * xyz[..., 0] + sy * xyz[..., 1] - xyz[..., 2]) / np.sqrt(1 + sx**2 + sy**2)
    full = np.full(signed.shape, 127, np.int8)
    full[np.searchsorted(pial, cells)] = rows
    np.testing.assert_allclose(full * tab.quantum, np.clip(signed, -tab.clamp, tab.clamp), atol=tab.quantum, rtol=0)
    if not tilted:  # z = 2.125 lies exactly 63.5 quanta outside
        assert np.all(full[xyz[..., 2] == 2.125] == -64)
    surface.trusted[:] = False
    unknown = boundary._Table(engine.scene, 4)
    keys, untrusted = physics_world._pia_rows(engine, unknown)
    ref_keys, ref_values = physics_world._pia_rows_reference(engine, unknown)
    np.testing.assert_array_equal(keys, ref_keys)
    np.testing.assert_array_equal(untrusted, ref_values)
    assert len(keys) and np.all(untrusted > 0) and np.any(untrusted == 1)


# --- the real Sandbox starts -----------------------------------------------------------------------------------------
def _open(package):
    from resectionlab.desktop_bridge import BridgeSession, _Request
    session = BridgeSession(Path(tempfile.mkdtemp()))
    try:
        ident = session.execute('loadCase', {'path': str(Path(package).resolve())}, _Request('t'),
                                lambda *a, **k: None)['caseHash']
        session.execute('surgicalRehearsal', {'caseHash': ident, 'command': 'resumeSavedState',
                                              'practiceHistory': 'selected'}, _Request('t'), lambda *a, **k: None)
        return session.surgical_sessions[ident][1].fork()
    finally:
        session.close()


_opened = {}


def _start(package):
    if not Path(package).exists():
        pytest.skip(f'local Sandbox start absent: {package}')
    key = str(package)
    if key not in _opened:
        engine = _open(package)
        t = time.perf_counter()
        scene = physics_world.scene_from_engine(engine, cache=False)
        build_s = time.perf_counter() - t
        print(f'[N1] {Path(package).name} uncached scene {build_s:.3f} s, load {os.getloadavg()[0]:.2f}')
        _opened[key] = (engine, scene, build_s)
    return _opened[key]


STARTS = [pytest.param(SANDBOX_START, id='prepared'), pytest.param(INTACT, id='intact')]


def test_intact_display_fixture_clears_only_the_intended_layers():
    _, scene, _ = _start(INTACT)
    world = native.World(scene)
    edits = json.loads((ROOT / 'tests/fixtures/native-head-cuts.json').read_text())
    # Scalp and cortex share the soft_tissue class. No clearance cut may reach the cortex.
    expected = [{1, 2}, {1, 2}, {4}, {1, 2}, {4}, {6}, {7, 8, 12}]
    assert [set(world.grid.clear_solid(e, e['classes'])) for e in edits] == expected


def _python_wall(engine):
    from resectionlab.surgical_live_loop import MaterialWall
    return MaterialWall(engine)


def _python_wall_dict(wall):
    keys, rows = wall.buffer
    return {int(k): np.ascontiguousarray(r, '<u4').tobytes() for k, r in zip(keys, rows)}


@pytest.mark.parametrize('package', STARTS)
def test_real_start_uncached_pia_table_equals_every_python_row(package, monkeypatch, capsys):
    from resectionlab import reference_paths, surgical_material_boundary as boundary

    with capsys.disabled():
        engine, scene, _ = _start(package)
    # Only the reference builder populates CACHE. The native scene above bypasses both caches.
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', reference_paths.REFERENCE_PATHS | {'pia-table'})
    reference = physics_world.material_input(engine, cache=CACHE)
    world = native.World(scene)
    pial = np.flatnonzero(np.isin(engine.scene.labels, boundary.table(engine).regions))
    indices = np.searchsorted(pial, reference['piaCells'])
    np.testing.assert_array_equal(pial[indices], reference['piaCells'])
    for start in range(0, len(pial), 32768):
        cells = pial[start:start + 32768]
        expected = np.full((len(cells), 64), 127, np.int8)
        lo, hi = np.searchsorted(indices, [start, start + len(cells)])
        expected[indices[lo:hi] - start] = reference['piaValues'][lo:hi]
        masks = np.packbits(expected > 0, axis=1, bitorder='little').view('<u8').ravel()
        np.testing.assert_array_equal(world.grid.rest_mask(cells), masks)
        _, rows = world.grid.wall_rows(cells)
        np.testing.assert_array_equal(np.ascontiguousarray(rows[:, 3:19], '<u4').view(np.int8), expected)
    assert scene.digest == physics_world.scene_from_engine(engine, cache=CACHE).digest


@pytest.mark.parametrize('package', STARTS)
def test_real_start_initial_material_equals_the_python_field(package):
    from resectionlab import surgical_material_boundary as boundary
    engine, scene, _ = _start(package)
    world = native.World(scene, physics_world.hands_from_engine(engine))
    grid = world.grid
    tab = boundary.table(engine)
    # The native rest masks and pia bytes against the engine's own table on: every labelled cell of a 24-cell box
    # at the registered site, 4000 of the scene's pia rows and 3000 pial-region cells anywhere.
    rng = np.random.default_rng(9)
    labels = engine.scene.labels.ravel()
    pial = np.flatnonzero(np.isin(labels, tab.regions))
    pia_rows = physics_world.material_input(engine, cache=CACHE, reference=True)['piaCells']
    site_box, _ = _site_cells(engine, grid, rng, reach=12)
    held = [c for c, entry in tab.cells.items() if entry[1] is not None and np.any(entry[1] != 127)]
    check = np.unique(np.concatenate([site_box, rng.choice(pia_rows, 4000, replace=False),
                                      rng.choice(pial, 3000, replace=False), np.asarray(held, np.int64)]))
    status, initial, values = tab.info(check)
    assert np.count_nonzero(np.any(values != 127, axis=1)) > 4000
    assert np.count_nonzero(status == boundary.EXTERIOR) and np.count_nonzero(status == boundary.CLIPPED)
    np.testing.assert_array_equal(grid.rest_mask(check), [_u64(m) for m in initial])
    keys, rows = grid.wall_rows(check)
    np.testing.assert_array_equal(np.ascontiguousarray(rows[:, 3:19]).view(np.int8), values)
    # Solid-fraction totals agree with the table's initial counts.
    assert sum(_popcount(m) for m in grid.rest_mask(check)) == int(boundary.initial_counts(engine, check).sum())
    assert grid.removed_cells().tolist() == [int(c) for c in engine.state['removed']]
    field = engine.state['cusaV4']['removalFieldV1']
    assert grid.removed_by_label() == {int(k): int(v) for k, v in field['removedByLabel'].items() if v}
    # The wall at time zero and its declaration.
    wall = _python_wall(engine)
    assert _wall_dict(grid) == _python_wall_dict(wall)
    declaration = grid.wall_declaration(world)
    assert declaration == {k: v for k, v in wall.metadata.items()}


def _site_cells(engine, grid, rng, reach=4):
    """Cells with material within ``reach`` cells of the prepared start's registered site, and their rest masks."""
    import json
    site = Path(SANDBOX_START).parent / 'registered-site.json'
    point = np.asarray(json.loads(site.read_text())['posedPiaRasMm'], float)
    voxel = np.linalg.solve(engine.scene.affine, np.r_[point, 1.])[:3]
    centre = np.rint(voxel).astype(int)
    cells = grid.cells_with_material((centre - reach).tolist(), (centre + reach).tolist())
    rest = grid.rest_mask(cells)
    return cells, rest


@pytest.mark.parametrize('package', STARTS)
def test_real_start_edit_parity_with_the_python_field(package):
    from resectionlab import surgical_removal_field as rf
    from resectionlab.surgical_material_boundary import current_masks_and_radii
    engine, scene, _ = _start(package)
    engine = engine.fork()
    world = native.World(scene, physics_world.hands_from_engine(engine))
    grid = world.grid
    wall = _python_wall(engine)
    pub, fields = native.Publication(), {}
    world.publish(pub, 1, True)
    _apply(fields, pub.take())
    rng = np.random.default_rng(20261214)
    cells, rest = _site_cells(engine, grid, rng)
    assert len(cells) > 100 and any(m != 2**64 - 1 for m in rest)        # full and pia-clipped cells
    baseline, digest = world.snapshot(), world.digest()
    edited, emptied_any, script = set(), 0, []
    for step in range(300):
        chosen = rng.choice(cells, size=int(rng.integers(1, 4)), replace=False)
        current = grid.mask(chosen)
        request = {}
        for cell, mask in zip(chosen.tolist(), current.tolist()):
            if not mask:
                continue
            bits = _bools(mask)
            take = bits & (rng.random(64) < (1. if rng.random() < .15 else .2))
            if take.any():
                request[cell] = take
        if not request:
            continue
        script.append(request)
        emptied, summary = rf.remove_sub_samples(engine, request)
        engine.state['removed'].extend(emptied)
        counts = grid.clear_cells(np.asarray(list(request), np.int64),
                                  np.asarray([_u64(v) for v in request.values()], np.uint64))
        assert sum(counts.values()) == summary['removedSubSamples']
        emptied_any += len(emptied)
        edited.update(request)
        wall.sample_mask(engine)
        world.publish(pub, 2 + step, False)
        _apply(fields, pub.take())
        if step % 25 == 0 or step == 299:
            assert fields['materialBoundaryV1'] == _python_wall_dict(wall)
    assert emptied_any > 5
    field = rf.state(engine)
    order = np.asarray(sorted(edited), np.int64)
    frame = rf._frame(engine, 4)
    masks, _ = current_masks_and_radii(engine, field, frame, order)
    removed = set(engine.state['removed'])
    masks[np.isin(order, list(removed))] = False
    np.testing.assert_array_equal(grid.mask(order), [_u64(m) for m in masks])
    assert grid.removed_cells().tolist() == [int(c) for c in engine.state['removed']]
    assert grid.removed_by_label() == {int(k): int(v) for k, v in field['removedByLabel'].items() if v}
    assert grid.removed_sub_samples == field['removedSubSamples']
    assert fields['materialBoundaryV1'] == _python_wall_dict(wall) == _wall_dict(grid)
    assert fields['materialBoundaryV1'] == _python_wall_dict(_python_wall(engine))   # a fresh wall agrees too
    assert sorted(fields['removed']) == sorted(int(c) for c in engine.state['removed'])
    # Restore gives the baseline; the restored world repeats the same edits to the same digest.
    after, after_wall = world.digest(), _wall_dict(grid)
    world.restore(baseline)
    assert world.digest() == digest
    assert _wall_dict(grid) == _python_wall_dict(_python_wall(_start(package)[0]))
    for request in script:
        grid.clear_cells(np.asarray(list(request), np.int64), np.asarray([_u64(v) for v in request.values()], np.uint64))
    assert world.digest() == after and _wall_dict(grid) == after_wall


def test_real_start_timing(capsys):
    """Reported, not gated: a 2 mm capsule sweep and a full wall resample on the prepared start."""
    import json
    engine, scene, build_s = _start(SANDBOX_START)
    world = native.World(scene, physics_world.hands_from_engine(engine))
    grid = world.grid
    site = json.loads((Path(SANDBOX_START).parent / 'registered-site.json').read_text())
    a = np.asarray(site['posedPiaRasMm'], float)
    axis = a - np.asarray(site['cusaStandoffRasMm'], float)
    axis /= np.linalg.norm(axis)
    sweeps, walls = [], []
    for step in range(20):
        start, end = a + axis * (.25 * step), a + axis * (.25 * (step + 1))
        t = time.perf_counter()
        grid.clear_solid({'kind': 'capsule', 'a': list(start), 'b': list(end), 'radius': 2.})
        sweeps.append((time.perf_counter() - t) * 1e6)
        t = time.perf_counter()
        keys, _ = grid.wall_rows()
        walls.append((time.perf_counter() - t) * 1e6)
    with capsys.disabled():
        print(f'\n[U1 timing] load {os.getloadavg()[0]:.2f}; scene build {build_s:.1f} s; '
              f'clear_solid 2 mm capsule 0.25 mm step: median {np.median(sweeps):.0f} us, max {max(sweeps):.0f} us; '
              f'full wall resample ({len(keys)} rows): median {np.median(walls):.0f} us')
    assert grid.removed_sub_samples > 0


def test_runner_publishes_the_grid_fields_and_ticks_without_python():
    with native.Runner(_scene(_material()), real_time=False) as runner:
        runner.step(3)
        deltas = {d['name']: d for d in runner.take_fields()}
        assert deltas['materialBoundaryV1']['full'] and deltas['materialBoundaryV1']['width'] == 35
        assert deltas['removed']['type'] == 'i32' and sorted(deltas['removed']['keys'].tolist()) == [120, 250]
        world = native.World(_scene(_material()))
        assert {int(k): r.tobytes() for k, r in zip(deltas['materialBoundaryV1']['keys'],
                                                     deltas['materialBoundaryV1']['rows'])} == _wall_dict(world.grid)
        runner.step(2)
        assert runner.take_fields() == []                   # an idle grid publishes nothing
        assert runner.stats()['pythonEntries'] == 0


def test_mask_index_matches_search_across_sparse_pages_edits_and_owner_restore(monkeypatch):
    labels = np.ones((17, 32, 32), np.uint16)
    cells = np.arange(labels.size)
    pia = np.asarray([0, 1, 63, 64, 65, 127, 819, 4032, 4095, 4096, 8191, 12288, labels.size-1], np.int64)
    values = np.random.default_rng(14).integers(-127, 128, size=(len(pia), 64)).astype(np.int8)
    material = _material(piaCells=pia, piaValues=values, startCells=np.asarray([66, 8200], np.int64),
                         startMasks=np.asarray([5, 93], np.uint64), startEmptied=np.asarray([4033, 10001], np.int64))
    scene = native.Scene(labels, np.eye(4), [{'id': 1, 'material': 'soft_tissue'}], [], material)

    def sample(paths):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        world = native.World(scene)
        grid = world.grid
        start = world.snapshot()
        frames = []

        def capture():
            frames.append((grid.rest_mask(cells).tobytes(), grid.mask(cells).tobytes(),
                           grid.wall_rows(cells)[1].tobytes(), [grid.owner(i) for i in (64, 65, 8192)], world.snapshot()))

        capture()
        grid.clear_cells(np.asarray([63, 4096, 4097, 8192, 12287, 12288]), np.full(6, 255, np.uint64))
        grid.set_owner(64, 5)
        grid.set_owner(65, 7)
        grid.set_owner(8192, 8)
        grid.set_owner(64, 0)
        capture()
        saved = world.snapshot()
        world.restore(start)
        capture()
        world.restore(saved)
        capture()
        assert frames[0] == frames[2] and frames[1] == frames[3]
        assert frames[1][3] == [0, 7, 8]
        return frames

    assert sample('') == sample('grid-search-masks')
