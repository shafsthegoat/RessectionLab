"""The smooth skull behind its voxels (``physics/bone_surface.hpp``, instrument number ``boneSurfaceRevision`` 2) and the two
other opt-in numbers of a scalp incision: the thin blade and the exact balance of an edge's load (``edgeBalanceRevision`` 2).

A label grid shows a sloping skull as steps one voxel high. A blade drawn along it with a firm hand stops dead at the first
step up; on the smooth surface it goes on and leaves the scalp parted down to the bone. Controls: on a level plate nothing
changes, and a real ledge three voxels high still stops the blade.
"""
from __future__ import annotations

import numpy as np
import pytest

from resectionlab import physics_world

if not physics_world.available():
    pytest.skip(f'native physics world unavailable: {physics_world.unavailable_reason()}', allow_module_level=True)

from test_physics_cutting import DOWN, drive, hands, native, params, scalpel_entry, scalpel_pose  # noqa: E402

SHAPE = (40, 14, 22)


def slab(height, *, scalp=4, cover=0, thick=99, tools=(), **numbers):
    """Bone up to ``height(i)`` cells (its uppermost ``thick`` of them), ``cover`` cells of pericranium and ``scalp`` cells of scalp on it; 1 mm cells, x along i."""
    labels = np.zeros(SHAPE, np.uint16)
    for i in range(2, SHAPE[0] - 2):
        top = int(height(i))
        labels[i, 2:-2, max(1, top - thick):top] = 2
        labels[i, 2:-2, top:top + cover] = 3
        labels[i, 2:-2, top + cover:top + cover + scalp] = 1
    affine = np.eye(4)
    regions = [{'id': 1, 'material': 'soft_tissue', **params('scalp', **numbers)}, {'id': 2, 'material': 'bone', **params('bone')}]
    if cover:
        regions.append({'id': 3, 'material': 'soft_tissue', 'boneCover': 1., **params('scalp')})
    material = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none',
                'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8),
                'startEmptied': np.zeros(0, np.int64), 'startCells': np.zeros(0, np.int64),
                'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}
    return native.Scene(labels, affine, regions, list(tools), material, None), labels


def knife(**numbers):
    entry = scalpel_entry(stiffness=4., cap=20., **{'bladeRevision': 2, **numbers})
    for part in entry['toolShape']['parts']:
        if part['form'] in physics_world.BLADE_FORMS:
            part['radius'] = physics_world.BLADE_2['radiusMm'][0]
    return entry


def stroke(height, *, cover=0, scalp=3, thick=99, seconds=7., reach=26., down=1.5, q=None, **numbers):
    """The blade pressed to the bone and drawn along +x at 5 mm/s, its command never more than ``down`` mm under it."""
    scene, labels = slab(height, scalp=scalp, cover=cover, thick=thick, tools=[knife(**numbers)])
    top = float(height(6)) + cover + scalp
    world = native.World(scene, hands(right=('scalpel', (6., 7., top + .4), q or scalpel_pose(45))))
    for n in range(int((1. + seconds) * world.rate_hz)):
        p = world.contact.hand('right')['position']
        x = 6. + max(0., n / world.rate_hz - 1.) * 5.
        drive(world, 'right', (min(x, 6. + reach, p[0] + 4.), 7., p[2] - down))
        world.tick()
    p = np.asarray(world.contact.hand('right')['position'])
    return world, labels, float(p[0] - 6.)


def reached(world, labels, i):
    """Whether a passage in slab ``i`` runs from the air over the scalp down to bone (six-connected)."""
    from scipy import ndimage
    sub = np.zeros((4, 4 * SHAPE[1], 4 * SHAPE[2]), bool)
    for j in range(SHAPE[1]):
        cells = [int(np.ravel_multi_index((i, j, k), SHAPE)) for k in range(SHAPE[2])]
        masks = np.asarray(world.grid.mask(np.asarray(cells)), np.uint64)
        bits = ((masks[:, None] >> np.arange(64, dtype=np.uint64)) & np.uint64(1)).astype(bool).reshape(-1, 4, 4, 4)
        sub[:, 4 * j:4 * j + 4, :] = np.concatenate(list(bits), axis=2)
    bone = np.repeat(np.repeat(labels[i] == 2, 4, 0), 4, 1)
    inner = np.zeros_like(sub); inner[:, 12:-12, :] = True       # not round the slab's own ends
    free, _ = ndimage.label(~sub & inner)
    top = set(np.unique(free[:, :, -1])) - {0}
    touch = ndimage.binary_dilation(np.broadcast_to(bone, sub.shape)) & ~sub
    return bool(top & (set(np.unique(free[touch])) - {0}))


def slope(i):
    return 4 + (i - 6) // 4 if i >= 6 else 4


@pytest.mark.parametrize('cover', [0, 1])
def test_a_blade_on_sloping_bone_goes_on_over_the_voxel_steps(cover):
    _, _, raw = stroke(slope, cover=cover)
    world, labels, smooth = stroke(slope, cover=cover, boneSurfaceRevision=2)
    print(f'cover {cover}: raw {raw:.1f} mm, smooth {smooth:.1f} mm')
    assert smooth > 20. and raw < smooth - 5.
    assert world.cutting.ledger()['removedByLabel'].get(2, 0) == 0
    through = [reached(world, labels, i) for i in range(9, 25)]
    print('through', through)
    assert np.mean(through) >= .9


def test_level_bone_is_the_same_with_and_without_the_smooth_surface():
    a, _, raw = stroke(lambda i: 5)
    b, _, smooth = stroke(lambda i: 5, boneSurfaceRevision=2)
    assert abs(raw - smooth) < .1
    ra, rb = (w.cutting.ledger()['removedByLabel'].get(1, 0) for w in (a, b))
    assert abs(ra - rb) <= .05 * ra


def test_a_real_ledge_still_stops_the_blade():
    _, _, travel = stroke(lambda i: 5 if i < 18 else 9, scalp=6, boneSurfaceRevision=2)
    assert travel < 14.


@pytest.mark.parametrize('height', [slope, lambda i: 7 + round(1.4 * np.sin(i / 3.))], ids=['slope', 'waves'])
def test_the_inner_face_of_thin_bone_does_not_stop_a_blade_on_its_outer_face(height):
    """The post behind a face of the smooth surface ends inside the bone, however thin that is."""
    _, _, thick = stroke(height, boneSurfaceRevision=2)
    world, _, thin = stroke(height, thick=2, boneSurfaceRevision=2)
    print(f'thick {thick:.1f} mm, thin {thin:.1f} mm')
    assert thick > 20. and thin > 20. and world.cutting.ledger()['removedByLabel'].get(2, 0) == 0


def test_a_blade_pays_for_what_its_body_meets_and_nothing_beside_it_is_lost():
    """``bladeRevision`` 2: all that goes lies within the blade's own thickness of its path, one sample's rounding aside."""
    world, labels, travel = stroke(lambda i: 5, boneSurfaceRevision=2)
    assert travel > 20.
    cells, masks = (np.asarray(x) for x in world.grid.edited())
    gone = np.asarray(world.grid.rest_mask(cells), np.uint64) & ~masks.astype(np.uint64)
    bits = ((gone[:, None] >> np.arange(64, dtype=np.uint64)) & np.uint64(1)).astype(bool)
    at, sub = np.nonzero(bits)
    y = np.array(np.unravel_index(cells[at], SHAPE))[1] + (sub // 4 % 4 + .5) / 4 - .5
    assert np.abs(y - 7.).max() <= .19 + .125


def test_an_unknown_revision_is_refused():
    scene, _ = slab(lambda i: 5, tools=[knife(boneSurfaceRevision=3)])
    with pytest.raises(ValueError, match='boneSurfaceRevision'):
        world = native.World(scene, hands(right=('scalpel', (6., 7., 9.4), scalpel_pose(45))))
        world.tick()


@pytest.mark.parametrize('height', [slope, lambda i: 5], ids=['slope', 'level'])
def test_the_edge_search_measures_no_more_than_it_must_with_the_same_result(height, monkeypatch):
    digests = []
    for paths in ('', 'cutting-kerf-rescan'):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', paths)
        world, _, _ = stroke(height, seconds=3.)
        assert world.cutting.ledger()['removedByLabel'].get(1, 0) > 0
        digests.append(world.digest())
    assert digests[0] == digests[1]


def test_the_exact_balance_of_an_edge_takes_what_the_sweeps_take():
    """Same stroke, same tissue, clear of the bone: the converged balance (revision 2) opens the same cut for the same work.
    On bone, whose rows are a hundred times stiffer, the sweeps do not converge and the two part ways."""
    a, _, first = stroke(lambda i: 5, scalp=10, down=.5, seconds=3.)
    b, _, second = stroke(lambda i: 5, scalp=10, down=.5, seconds=3., edgeBalanceRevision=2)
    assert a.cutting.hand('right')['areaTotalMm2'] > 5.
    assert abs(first - second) < .5
    wa, wb = a.cutting.hand('right'), b.cutting.hand('right')
    assert abs(wa['areaTotalMm2'] - wb['areaTotalMm2']) <= .05 * wa['areaTotalMm2']


@pytest.mark.parametrize('cover', [0, 1])
def test_cover_cut_only_invalidates_dependent_placements(monkeypatch, cover):
    """Share a placement through a cut, invalidate it at a bone edit, then restore."""
    scene, _ = slab(slope, cover=cover, scalp=2, tools=[knife(boneSurfaceRevision=2)])
    worlds = []
    for path in ('bone-clear-placements', ''):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', path)
        worlds.append(native.World(scene, hands(right=('scalpel', (6., 7., 6.4 + cover), scalpel_pose(45)))))
    for step in range(70):
        for world in worlds:
            if step == 20 and cover:
                world.grid.clear(int(np.ravel_multi_index((7, 7, 4), SHAPE)), 0xff)
            if step == 40:
                world.grid.clear(int(np.ravel_multi_index((6, 7, 3), SHAPE)), 0xffff)
            if step == 55:
                world.restore(saved)
            p = world.contact.hand('right')['position']
            drive(world, 'right', (6. + step * .06, 7., p[2] - 1.5))
            world.tick()
        first, second = worlds
        assert first.digest() == second.digest(), step
        assert first.snapshot() == second.snapshot(), step
        if step == 39:
            assert first.cutting.ledger()['removedByLabel'].get(1, 0) > 0
            saved = first.snapshot()
