"""Assumed loose areolar tissue and pericranium: nothing is elevated before the operation and no scalp is lost."""
import numpy as np
import pytest
from scipy import ndimage

from resectionlab import surgical_host_rehearsal as host, surgical_scalp_layers as scalps
from test_surgical_host_rehearsal import sphere_host

TOUCH = ndimage.generate_binary_structure(3, 2)


@pytest.fixture(scope='module')
def heads():
    options = dict(operative_scenario=True, intact_opening={'schema': 'test'}, above_mm=78.)
    return [host.build_host_rehearsal(sphere_host(), **options, **extra)[1] for extra in ({}, {'scalp_layers': True})]


def cells(scene, *names):
    return np.isin(scene.labels, [r['id'] for r in scene.regions if r['name'] in names])


SCALP = ('Scalp skin', 'Subcutaneous tissue and galea')


def test_the_scalp_is_whole_and_joined_to_the_bone(heads):
    old, new = heads
    layers = cells(new, *SCALP, scalps.AREOLAR, scalps.PERICRANIUM)
    lost = layers & ~cells(old, *SCALP)
    assert lost.any() and (old.labels[lost] == 0).all()         # the old start emptied these cells in advance
    assert not (cells(old, *SCALP) & ~layers).any()
    bone, face = cells(new, 'Skull cortical bone', 'Diploe'), ndimage.generate_binary_structure(3, 1)
    outside = ndimage.binary_dilation(bone, face) & ~bone
    floor = new.properties[scalps.PROPERTY]['vaultFloorRasZMm']
    k = np.argwhere(outside) @ new.affine[2, :3] + new.affine[2, 3]
    over = np.zeros(outside.shape, bool)
    over[tuple(np.argwhere(outside)[k > floor + 20].T)] = True
    assert not (over & (new.labels == 0) & ndimage.binary_dilation(layers, face)).any()


def test_the_layers_lie_in_order_and_seal_the_scalp_from_the_bone(heads):
    new = heads[1]
    pericranium, areolar = cells(new, scalps.PERICRANIUM), cells(new, scalps.AREOLAR)
    bone, scalp = cells(new, 'Skull cortical bone', 'Diploe'), cells(new, *SCALP)
    assert pericranium.any() and areolar.any()
    assert ndimage.binary_dilation(bone, TOUCH)[pericranium].all()
    assert ndimage.binary_dilation(pericranium, TOUCH)[areolar].all() and not ndimage.binary_dilation(bone, TOUCH)[areolar].any()
    free = new.labels == 0
    parts, _ = ndimage.label(free)
    assert not ndimage.binary_dilation(parts == parts[0, 0, -1], TOUCH)[areolar].any()      # ordinary scalp over the plane


def test_other_labels_keep_their_ids_and_the_choice_is_recorded(heads):
    old, new = heads
    assert [(r['id'], r['name']) for r in new.regions][:len(old.regions)] == [(r['id'], r['name']) for r in old.regions]
    assert [r['name'] for r in new.regions][-2:] == [scalps.AREOLAR, scalps.PERICRANIUM]
    assert scalps.PROPERTY not in old.properties and new.properties[scalps.PROPERTY]['schema'] == scalps.SCHEMA
    changed = old.labels != new.labels
    assert set(np.unique(new.labels[changed])) <= {r['id'] for r in new.regions if r['name'] in (*SCALP, scalps.AREOLAR, scalps.PERICRANIUM)}
    with pytest.raises(ValueError, match='SCALP_LAYERS_REQUIRE'):
        host.build_host_rehearsal(sphere_host(), operative_scenario=True, scalp_layers=True)


def role_slab(thickness):
    """Air over skin (1 cell), galea, bone to k 12 and cortex below; the scalp is ``thickness`` cells."""
    shape = (12, 12, 40)
    k = np.broadcast_to(np.arange(40), shape)
    role = {name: np.zeros(shape, bool) for name in ('white', 'cancellous_bone', 'csf', 'extracranial')}
    role.update(cortex=k <= 8, cortical_bone=(k > 8) & (k <= 12), subcutaneous=(k > 12) & (k < 12 + thickness), skin=k == 12 + thickness)
    return role, shape


def test_a_thin_scalp_keeps_ordinary_scalp_and_a_deep_one_gets_no_plane():
    role, shape = role_slab(6)
    record = scalps.correct(role, shape, np.eye(4))
    assert role['pericranium'][:, :, 13].all() and role['areolar'][:, :, 14].all() and role['subcutaneous'][:, :, 15:18].all()
    assert record['pericraniumCells'] == record['areolarCells'] == 144
    role, shape = role_slab(18)
    record = scalps.correct(role, shape, np.eye(4))
    assert role['pericranium'].any() and not role['areolar'].any() and record['cellsTooDeepForAPlane'] == 144
    role, shape = role_slab(3)
    role['skin'][5, 5, 15] = False                  # a hole in the skin: air touches the would-be plane
    record = scalps.correct(role, shape, np.eye(4))
    assert not role['areolar'][5, 5].any() and [5, 5] in record['columnsTooThinForAPlane']
