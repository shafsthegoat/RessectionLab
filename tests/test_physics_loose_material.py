"""Loose tissue among bone, attached tissue and other pieces: separation revision 4, support revision 4, grip revision 3.

What stands where is checked here from the published poses and masks, with none of the engine's contact or flood."""
import itertools

import numpy as np
import pytest

from resectionlab import physics_world

if not physics_world.available():
    pytest.skip(physics_world.unavailable_reason(), allow_module_level=True)

from test_physics_contact import DOWN, hands, move, pose
from test_physics_grasp import CENTRE, G, close, coupon, goal, grasp, jaws, nozzle, opening, ridge

native = physics_world.module()
FULL = (1 << 64) - 1
SOFT, BONE, VESSEL = 1, 2, 3


def scene(labels, gravity=None, tied=False, vessel=False, start=None):
    affine = np.eye(4)
    affine[:3, 3] = -1.5
    material = dict(subSamplesPerAxis=4, bandMm=2., pialDistanceQuantumMm=0., law='none', declarationJson='{}',
                    piaCells=np.zeros(0, np.int64), piaValues=np.zeros((0, 64), np.int8),
                    startEmptied=np.zeros(0, np.int64), startCells=np.zeros(0, np.int64),
                    startMasks=np.zeros(0, np.uint64), startRemovedByLabel={})
    if start is not None:
        material.update(start)
    soft = dict(regions=[dict(name='block', labels=[SOFT], youngPa=[1000.], poissonRatio=.45, prony=[], cellsPerElement=2,
                              slidingLabels=[], tensileTearStrain=0., **(dict(tiedLabels=[BONE], tiedPenaltyRatio=1.) if tied else {}))])
    table = [dict(id=SOFT, material='coupon', gripFriction=.5, densityKgPerM3=1040.), dict(id=BONE, material='bone', densityKgPerM3=1900.)]
    if vessel:
        table.append(dict(id=VESSEL, material='vessel', densityKgPerM3=1060.))
    return native.Scene(labels, affine, table, [jaws(), {**nozzle(), 'aspirationCapacityMm3PerSecond': 4.}], material, soft, gravity)


def world(labels, at=None, separation=4, support=4, grip=3, tool='pair', **kind):
    w = native.World(scene(labels, **kind), hands(right=(tool, at, DOWN) if at is not None else None))
    w.contact.set_parameters(dict(autoRegion=False))
    w.attach.set_parameters(dict(separationRevision=separation, supportRevision=support))
    w.grasp.set_grip_revision(grip)
    return w


def box(w, centre, half):
    return w.grid.clear_solid(dict(kind='box', centre=list(map(float, centre)), axes=np.eye(3).tolist(), half=list(map(float, half))))


def name(labels, *at):
    return int(np.ravel_multi_index(at, labels.shape))


def turned(state, x):
    q = np.array(state['quaternion'])
    return x + 2 * np.cross(q[:3], np.cross(q[:3], x) + q[3] * x)


def bone_in_piece(w, labels, dims, body=7):
    """How deep the deepest retained bone sample stands in the block (its distance to the nearest face; negative: outside)."""
    state = w.rigid.state(body)
    cells = np.flatnonzero(labels.ravel() == BONE)
    masks = np.array([int(m) for m in w.grid.mask(cells)], dtype=object)
    middle = np.stack(np.unravel_index(cells, labels.shape), 1) - 1.5
    near = (np.abs(middle - state['position']).max(1) < max(dims)) & (masks != 0)
    offsets = np.array([[a, b, c] for a in range(4) for b in range(4) for c in range(4)]) * .25 - .375
    deepest = -np.inf
    for at, mask in zip(middle[near], masks[near]):
        x = at + offsets[[(mask >> s) & 1 == 1 for s in range(64)]]
        back = dict(quaternion=[*(-np.array(state['quaternion'][:3])), state['quaternion'][3]])
        local = turned(back, x - state['position'])
        deepest = max(deepest, (np.array(dims) / 2 - np.abs(local)).min(1).max())
    return deepest


def plate(thick, dims, low=18):
    labels = np.zeros((28, 28, 40), np.uint16)
    labels[:, :, 0:6] = SOFT
    a, b, c = dims
    labels[14 - a // 2:14 + a // 2, 14 - b // 2:14 + b // 2, 13 - c:13] = SOFT
    labels[:, :, low:low + thick] = BONE               # to the edge of the scene, which holds it
    return labels, [name(labels, i, j, k) for i in range(14 - a // 2, 14 + a // 2) for j in range(14 - b // 2, 14 + b // 2) for k in range(13 - c, 13)]


# A layer of a sixth of the thickness, whole samples: 3 mm thick .5, 4 mm .5, 8 x 8 x 4 .5. A bone sample's middle lies half a
# sample behind the bone's face, and at an edge the layers of two sides meet.
ALLOWED = .5


def pull(separation, thick, dims, slot):
    """A piece in the jaws drawn up at a bone plate with a slot (half widths) in it."""
    labels, cells = plate(thick, dims)
    w = world(labels, [12., 12., 9.2], separation=separation)
    box(w, [12., 12., 16. + thick / 2], [*slot, thick / 2 + .6])
    w.rigid.make_body_from_cells(7, cells, {SOFT: 1040.}, position=(12., 12., 11.5 - dims[2] / 2), friction=.5)
    goal(w, 'grasp', parameters={'jawOpeningMm': 0.})
    for _ in range(12):
        w.tick()
    assert grasp(w)['body'] == 7
    w.set_goal(dict(kind='move', slot='right', pose=pose([12., 12., 26. + thick], DOWN), speedMmPerSecond=15., parameters={'jawOpeningMm': 0.}))
    peak = deepest = 0.
    for _ in range(90):
        lost = w.tick()['holdEnds']
        peak = max(peak, 1e3 * np.linalg.norm(grasp(w)['reactionN']))
        deepest = max(deepest, bone_in_piece(w, labels, dims))
        if lost:
            break
    z = w.rigid.state(7)['position'][2]
    print('separation', separation, 'plate', thick, 'slot', slot, 'peak mN', peak, 'deepest', deepest, 'z', z, 'lost', bool(lost))
    return z - dims[2] / 2 > 16. + thick, deepest, peak


@pytest.mark.parametrize('thick', [1, 2, 4, 7])
def test_a_pull_draws_no_soft_piece_through_bone(thick):
    """4 mm of tissue at a slot of 1.2 mm. The jaws go through and the piece does not."""
    through, deepest, peak = pull(4, thick, (4, 4, 3), (2.2, .6))
    assert not through and deepest <= ALLOWED and peak > 20.


def test_revision_3_lets_it_through():
    through, deepest, _ = pull(3, 2, (4, 4, 3), (2.2, .6))
    assert through and deepest > .9


@pytest.mark.parametrize('slot,fits', [((2.2, 2.2), True), ((2.2, 1.75), True), ((2.2, 1.2), False)])
def test_a_piece_passes_a_gap_that_it_fits_or_nearly_fits(slot, fits):
    """4 mm through 4.4, through 3.5 (a squeeze of an eighth) and at 2.4 mm, which the layer of .5 mm on each side does not make up for."""
    through, deepest, peak = pull(4, 3, (4, 4, 3), slot)
    assert through == fits and deepest <= ALLOWED


@pytest.mark.parametrize('speed', [200., 950.])
@pytest.mark.parametrize('thick', [1, 2, 4, 7])
def test_no_soft_piece_is_thrown_through_a_plate_of_bone(thick, speed):
    dims = (4, 4, 3)
    labels, cells = plate(thick, dims)
    w = world(labels)
    w.rigid.make_body_from_cells(7, cells, {SOFT: 1040.}, position=(12., 12., 10.), velocity=(0., 0., speed), friction=.5)
    deepest, highest = -1., 0.
    for _ in range(12):
        w.tick()
        deepest = max(deepest, bone_in_piece(w, labels, dims))
        highest = max(highest, w.rigid.state(7)['position'][2])
    print(thick, speed, 'highest', highest, 'deepest', deepest)
    assert highest < 16. - 1.5 + ALLOWED + .125 and deepest <= ALLOWED


@pytest.mark.parametrize('floor', ['flat', 'curved'])
@pytest.mark.parametrize('size', [2, 4, 8])
def test_a_soft_piece_rests_on_bone_and_not_in_it(floor, size):
    labels = np.zeros((28, 28, 40), np.uint16)
    labels[:, :, 0:12] = BONE
    labels[10:10 + size, 10:10 + size, 20:20 + size] = SOFT
    cells = [name(labels, i, j, k) for i in range(10, 10 + size) for j in range(10, 10 + size) for k in range(20, 20 + size)]
    w = world(labels, gravity=G)
    if floor == 'curved':                                # a groove along y, 6 mm in radius
        for i in range(28):
            deep = np.sqrt(max(0., 36. - (i - 13.5) ** 2)) - 3.
            if deep > 0:
                box(w, [i - 1.5, 12., 10.5 - deep / 2], [.5, 13., deep / 2])
    w.rigid.make_body_from_cells(7, cells, {SOFT: 1040.}, position=(12., 12., 10.5 + size), friction=.5)
    for _ in range(120):
        w.tick()
    state, depth = w.rigid.state(7), bone_in_piece(w, labels, (size,) * 3)
    print(floor, size, 'asleep', state['asleep'], 'z', state['position'][2], 'bone in piece mm', depth + .125)
    # A bone sample's middle is half a sample behind the bone's face.
    assert state['asleep'] and depth + .125 < .01


@pytest.mark.parametrize('degrees', [20, 25, 28, 35, 45])
def test_a_piece_lies_on_a_slope_below_the_angle_of_friction_and_leaves_the_field_above_it(degrees):
    """Friction .5 holds up to 26.6 degrees. Beyond, the piece slides off the scene and is held there, not falling for ever."""
    labels = np.zeros((28, 28, 40), np.uint16)
    labels[:, :, 0:12] = BONE
    labels[12:16, 12:16, 20:24] = SOFT
    cells = [name(labels, i, j, k) for i in range(12, 16) for j in range(12, 16) for k in range(20, 24)]
    a = np.radians(degrees)
    w = world(labels, gravity=np.linalg.norm(G) * np.array([np.sin(a), 0., -np.cos(a)]))
    w.rigid.make_body_from_cells(7, cells, {SOFT: 1040.}, position=(12., 12., 12.0005), friction=.5)
    slid = []
    for _ in range(80):
        w.tick()
        slid.append(w.rigid.state(7)['position'][0] - 12.)
    state = w.rigid.state(7)
    print(degrees, slid[:12], state['position'], state['asleep'])
    assert state['asleep'] and abs(state['position'][2]) < 200.
    if degrees < 26:
        assert slid[-1] < .05
    else:                                                       # the edge of the scene is at 26.5 and the piece 3.5 mm in radius
        assert 14.5 + 3. < slid[-1] < 60.


def test_nothing_falls_asleep_in_the_air():
    """A slab of bone that nothing holds and a piece that lands on it as it falls. Both leave the scene; neither stands in it."""
    labels = np.zeros((28, 28, 40), np.uint16)
    labels[2:26, 2:26, 2:12] = BONE
    labels[10:18, 10:18, 20:28] = SOFT
    cells = [name(labels, i, j, k) for i in range(10, 18) for j in range(10, 18) for k in range(20, 28)]
    w = world(labels, gravity=G)
    box(w, [12., 12., 9.], [3., 13., 1.5])
    w.rigid.make_body_from_cells(7, cells, {SOFT: 1040.}, position=(12., 12., 18.5), friction=.5)
    for _ in range(40):
        w.tick()
    (slab,) = [d['body'] for d in w.attach.detachments()]
    for body in (7, slab):
        assert w.rigid.state(body)['position'][2] < -3.


# --- support ----------------------------------------------------------------------------------------------------------------


def arch(x):
    labels = np.zeros((28, 28, 32), np.uint16)
    labels[:, :, 0:10] = SOFT
    for at in (np.s_[8:20, 12:14, 24:26], np.s_[8:10, 12:14, 16:24], np.s_[18:20, 12:14, 16:24], np.s_[8:20, 12:14, 14:16], np.s_[x, 12, 10:14]):
        labels[at] = SOFT
    return labels


def attached(fine):
    """The samples that hang together by faces with the floor of the scene."""
    seen = np.zeros_like(fine)
    seen[:, :, 0] = fine[:, :, 0]
    while True:
        more = seen.copy()
        for axis in range(3):
            a, b = [np.s_[:]] * 3, [np.s_[:]] * 3
            a[axis], b[axis] = np.s_[1:], np.s_[:-1]
            more[tuple(a)] |= seen[tuple(b)]
            more[tuple(b)] |= seen[tuple(a)]
        more &= fine
        if (more == seen).all():
            return seen
        seen = more


@pytest.mark.parametrize('separation', [1, 4])
@pytest.mark.parametrize('stem', [1, 2])                 # samples
@pytest.mark.parametrize('x', [8, 11, 14, 17])
def test_tissue_on_a_thin_stem_stays_attached(x, stem, separation):
    labels = arch(x)
    w = world(labels, separation=separation, grip=2)
    fine = (labels > 0).repeat(4, 0).repeat(4, 1).repeat(4, 2)
    keep = sum(1 << (16 * a + 4 * b + c) for a in range(stem) for b in range(stem) for c in range(4))
    for k in range(10, 14):
        w.grid.clear(name(labels, x, 12, k), FULL & ~keep)
        fine[4 * x:4 * x + 4, 48:52, 4 * k:4 * k + 4] = False
        fine[4 * x:4 * x + stem, 48:48 + stem, 4 * k:4 * k + 4] = True
    w.tick()
    for j, k in itertools.product((12, 13), (24, 25)):   # the arch is cut at its top: two halves, and both hang on the stem
        w.grid.clear(name(labels, 13, j, k), FULL)
        fine[52:56, 4 * j:4 * j + 4, 4 * k:4 * k + 4] = False
    for _ in range(3):
        w.tick()
    assert attached(fine).sum() == fine.sum() and not w.attach.detachments()
    w.grid.clear(name(labels, x, 12, 12), FULL)          # and now the stem
    fine[4 * x:4 * x + 4, 48:52, 48:52] = False
    w.tick()
    free = fine.sum() - attached(fine).sum()
    freed = sum(d['samples'] for d in w.attach.detachments()) + sum(n for *_, n in w.attach.crumbs()[0])
    if separation == 1:                                  # which clears the stump's shared cells
        assert freed > .9 * free
    else:
        assert freed == free


@pytest.mark.parametrize('separation', [1, 4])
@pytest.mark.parametrize('how', ['bone cut', 'tie released'])
def test_a_layer_that_loses_its_only_tie_is_free(how, separation):
    labels = np.zeros((28, 28, 24), np.uint16)
    labels[:, :, 0:8] = BONE
    labels[13:15, 13:15, 8:14] = BONE
    labels[12:16, 12:16, 14:17] = SOFT
    w = world(labels, separation=separation, tied=True, gravity=G)
    w.soft.declare('block', (12., 12., 14.), (4., 4., 4.))
    w.tick()
    island = name(labels, 13, 13, 15)
    assert not w.grid.owner(island) and not w.attach.start_islands(w)
    if how == 'bone cut':
        box(w, [11.5, 12., 11.2], [.6, 1.2, .5])         # half of the pillar: the rest still bears it
        w.tick()
        assert not w.grid.owner(island) and not w.attach.detachments()
        box(w, [12., 12., 9.], [1.2, 1.2, .75])          # through, and not next to it: what it is tied to is loose itself
    else:
        w.soft.release_ties('block', (12., 12., 13.), (3., 3., 3.))
    w.tick()
    assert w.grid.owner(island) and [d['samples'] for d in w.attach.detachments() if d['soft']] == [64 * 48]


def rows(w, revision, full):
    publication = native.Publication()
    w.publish(publication, revision, full)
    return {r['name']: dict(zip(r['keys'].tolist(), r['rows'].tolist())) for r in publication.take()}


def test_start_islands_keep_separate_pial_parts_and_ignore_later_cuts(monkeypatch):
    labels = np.zeros((12, 12, 12), np.uint16)
    labels[5, 5, 2:8] = SOFT
    first, split, _, _, empty, partial = map(int, np.flatnonzero(labels))
    # One of the two disconnected corners touches a full cell. The other
    # touches two full cells, taking it over the 65-sample support limit.
    values = np.full((1, 64), -1, np.int8)
    values[0, [0, 63]] = 1
    start = dict(law='pia-clipped-v1', pialDistanceQuantumMm=.01,
                 piaCells=np.array([split], np.int64), piaValues=values,
                 startEmptied=np.array([empty], np.int64), startCells=np.array([partial], np.int64),
                 startMasks=np.array([7], np.uint64), startRemovedByLabel={SOFT: 125})

    def run(reference):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', reference)
        w = world(labels, start=start, support=5)
        w.attach.set_parameters(dict(farSamples=65))
        w.grid.clear(first, FULL)
        named = w.attach.start_islands(w)
        assert [(c, i, bits) for c, i, bits in named] == [(first, 1, FULL), (split, 1, 1), (partial, 2, 7)]
        return rows(w, 1, True)['startIslandsV1'], w.snapshot()

    assert run('') == run('attach-cell-islands')


def test_islands_of_the_start_are_named_and_free_once_they_are_touched():
    labels = np.zeros((28, 28, 24), np.uint16)
    labels[2:26, 2:26, 0:8] = BONE
    labels[4:8, 4:8, 8:10] = SOFT                        # lies on bone and is not tied to it: held by nothing
    labels[14:18, 14:18, 8:12] = SOFT
    labels[14:18, 14:18, 12:24] = SOFT                   # goes on beyond the scene
    w = world(labels)
    named = w.attach.start_islands(w)
    assert {c for c, *_ in named} == set(np.flatnonzero((labels == SOFT) & (np.indices(labels.shape)[0] < 10)).tolist())
    assert {i for _, i, _ in named} == {1} and all(bits == FULL for *_, bits in named)
    sent = rows(w, 1, True)['startIslandsV1']
    assert sent == {c: [1, 0xffffffff, 0xffffffff] for c, *_ in named} and 'startIslandsV1' not in rows(w, 2, False)
    w.tick()
    assert not w.attach.detachments()
    w.grid.clear(name(labels, 4, 4, 9), FULL)
    w.tick()
    (d,) = w.attach.detachments()
    assert d['entered'] and d['samples'] == 64 * 31


@pytest.mark.parametrize('tied', [False, True])
def test_start_islands_exclude_the_bed_of_a_folded_flap(tied):
    labels = np.zeros((14, 14, 14), np.uint16)
    # The only two same-layer neighbours of the corner belong to a flap that has
    # been reflected. At rest their strips run to the far field.
    labels[:8, 7, 7] = labels[7, :8, 7] = SOFT
    if tied:
        labels[7, 7, :7] = BONE  # an independent, retained tie supports the corner
    corner = name(labels, 7, 7, 7)
    folded = [name(labels, i, 7, 7) for i in range(7)] + [name(labels, 7, i, 7) for i in range(7)]
    w = world(labels, tied=True)
    for c in folded:
        w.grid.set_owner(c, 3)
    old = w.snapshot()
    assert not w.attach.start_islands(w)  # support 4 counted the folded cells at rest
    w.attach.set_parameters({'supportRevision': 5})
    expected = [] if tied else [(corner, 1, FULL)]
    assert w.attach.start_islands(w) == expected
    assert rows(w, 1, True).get('startIslandsV1', {}) == ({} if tied else {corner: [1, 0xffffffff, 0xffffffff]})
    # Reset and restore on this same world must not reuse a cached list from another declaration.
    new = w.snapshot()
    w.restore(old)
    assert w.snapshot() == old and not w.attach.start_islands(w)
    attached = world(labels, support=5, tied=True)
    w.restore(attached.snapshot())
    assert not w.attach.start_islands(w)
    w.restore(new)
    assert w.snapshot() == new and w.attach.start_islands(w) == expected
    w.soft.declare('block', (5.5, 5.5, 5.5), (4., 4., 4.))
    w.tick()
    assert bool(w.grid.owner(corner)) == (not tied)
    if not tied:
        assert w.attach.detachments()[0]['entered']
        # A later loose body has a different owner range. Its samples belong in
        # the inventory of the start even on a fresh restore after detachment.
        replay = world(labels, tied=True)
        replay.restore(w.snapshot())
        assert replay.attach.start_islands(replay) == expected


TIES = {'vesselLabels': [VESSEL], 'tiedLabels': [SOFT]}


def vessel_bed(anchored=True, declared=True):
    labels = np.zeros((14, 14, 14), np.uint16)
    labels[0 if anchored else 4:9, 7, 7] = SOFT
    labels[7:9, 7, 8] = VESSEL
    w = world(labels, support=5, vessel=True)
    if declared:
        w.attach.set_parameters(dict(supportRevision=6, **TIES))
    return w, labels, [name(labels, i, 7, 7) for i in (7, 8)], [name(labels, i, 7, 8) for i in (7, 8)]


def test_vessel_bed_opt_in_and_restore(monkeypatch):
    from resectionlab.physics_episode import _edited_start
    w, labels, bed, vessel = vessel_bed(declared=False)
    old = w.snapshot()
    assert {c for c, *_ in w.attach.start_islands(w)} == set(vessel)
    monkeypatch.setenv('RESECTIONLAB_NATIVE_SUPPORT', '6')
    monkeypatch.delenv('RESECTIONLAB_NATIVE_START_EDITS', raising=False)
    for declaration in (None, TIES):
        data, _ = _edited_start(native, scene(labels, vessel=True), hands(), 40., vessel_ties=declaration)
        w.restore(data)
        assert w.snapshot() == data
        assert bool(w.attach.start_islands(w)) == (declaration is None)
    assert w.attach.parameters['vesselLabels'] == [VESSEL]
    w.restore(old)
    assert w.snapshot() == old and {c for c, *_ in w.attach.start_islands(w)} == set(vessel)
    with pytest.raises(ValueError, match='PHYSICS_ATTACH_INVALID'):
        w.attach.set_parameters(dict(supportRevision=6, vesselLabels=[VESSEL], tiedLabels=[VESSEL]))


@pytest.mark.parametrize('reference', [False, True])
@pytest.mark.parametrize('loss', ['clear', 'part', 'remote'])
def test_vessel_bed_last_contact(monkeypatch, reference, loss):
    if reference:
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', 'attach-hash-flood,attach-sample-flood')
    w, labels, bed, vessel = vessel_bed()
    assert not w.attach.start_islands(w)
    if loss == 'remote':
        w.grid.clear(name(labels, 3, 7, 7), FULL)
    elif loss == 'part':
        w.grid.part([(bed[1], 2)])
        w.tick()
        assert not w.grid.owner(vessel[0])
        w.grid.part([(bed[0], 2)])
    else:
        w.grid.clear(bed[1], FULL)
        # One column of four samples still reaches the underlying held bed.
        w.grid.clear(bed[0], FULL & ~0xf)
        w.tick()
        assert not w.grid.owner(vessel[0])
        w.grid.clear(bed[0], 0x8)
    w.tick()
    assert w.grid.owner(vessel[0]) and w.grid.owner(vessel[0]) == w.grid.owner(vessel[1])
    assert not w.attach.start_islands(w)
    if loss == 'remote':
        assert w.grid.owner(bed[0]) and w.grid.owner(bed[0]) != w.grid.owner(vessel[0])
    assert not any(d['entered'] for d in w.attach.detachments())


def test_vessel_bed_two_loose_pieces_cannot_support_each_other():
    w, labels, bed, vessel = vessel_bed(anchored=False)
    groups = {cell: group for cell, group, mask in w.attach.start_islands(w)}
    assert groups[vessel[0]] == groups[vessel[1]] != groups[bed[0]]
    w.grid.clear(vessel[0], 1)
    w.tick()
    assert w.grid.owner(vessel[0]) and w.grid.owner(bed[0]) != w.grid.owner(vessel[0])
    assert all(d['entered'] for d in w.attach.detachments())


def test_vessel_bed_sample_faces_must_match():
    w, labels, bed, vessel = vessel_bed()
    # The only retained column (i=0,j=0) is supported from cell 6. A vessel
    # sample at (0,1,0) still touches its cell, but not this column.
    w.grid.clear(bed[1], FULL)
    w.grid.clear(bed[0], FULL & ~0xf)
    w.grid.clear(vessel[0], 1)
    w.tick()
    assert not w.grid.owner(bed[0])
    assert w.grid.owner(vessel[0]) and w.grid.owner(vessel[0]) == w.grid.owner(vessel[1])


def test_vessel_bed_unlisted_contact_and_far_field():
    w, labels, bed, vessel = vessel_bed()
    w.attach.set_parameters({'tiedLabels': [BONE]})
    assert {cell for cell, *_ in w.attach.start_islands(w)} == set(vessel)
    labels[:7, 7, 8] = VESSEL
    w = world(labels, support=6, vessel=True)
    w.attach.set_parameters(TIES)
    for c in range(9):
        w.grid.clear(name(labels, c, 7, 7), FULL)
    w.tick()
    assert not w.grid.owner(vessel[0]) and not w.grid.owner(vessel[1])
    assert not w.attach.detachments()


def test_remote_bed_that_remains_deformable_after_detachment(monkeypatch):
    monkeypatch.setenv('RESECTIONLAB_NATIVE_FREE_SOFT', '2')
    labels = np.zeros((16, 16, 16), np.uint16)
    labels[0:12, 7:9, 7:9] = SOFT
    labels[10:12, 7, 9] = VESSEL
    w = world(labels, support=6, vessel=True)
    w.attach.set_parameters(TIES)
    assert not w.attach.start_islands(w)
    for j, k in itertools.product((7, 8), repeat=2):
        w.grid.clear(name(labels, 4, j, k), FULL)
    w.attach.check(w)
    # A mobile soft piece keeps its grid cells. Losing support still matters.
    assert not w.grid.owner(name(labels, 10, 7, 8))
    assert w.grid.owner(name(labels, 10, 7, 9))

# --- crumbs -----------------------------------------------------------------------------------------------------------------


def test_a_crumb_lies_on_a_piece_and_falls_when_it_goes_and_is_counted_all_the_way():
    labels = np.zeros((28, 28, 24), np.uint16)
    labels[2:26, 2:26, 2:8] = SOFT
    labels[12:16, 12:16, 12:15] = SOFT                   # the piece
    labels[13, 13, 18] = SOFT
    cells = [name(labels, i, j, k) for i in range(12, 16) for j in range(12, 16) for k in (12, 13, 14)]
    w = world(labels, gravity=G)
    w.rigid.make_body_from_cells(7, cells, {SOFT: 1040.}, position=(12., 12., 8.), friction=.5)
    for _ in range(20):
        w.tick()
    w.grid.clear(name(labels, 13, 13, 18), FULL & ~0x33)  # four samples left in the air: an island of the start until now
    w.tick()
    on, floor = name(labels, 13, 13, 11), name(labels, 13, 13, 8)
    assert w.attach.crumbs() == ([(on, SOFT, 4)], {})
    sent = rows(w, 1, True)
    assert sent['crumbsV1'] == {on: [4, SOFT]} and sent['looseLedgerV1'] == {SOFT: [4, 0]}
    w.rigid.remove(7)
    for c in cells:
        w.grid.clear(c, FULL)
    w.tick()
    assert w.attach.crumbs() == ([(floor, SOFT, 4)], {})
    assert rows(w, 2, False)['crumbsV1'] == {floor: [4, SOFT]}
    with pytest.raises(ValueError, match='separationRevision cannot change'):
        w.attach.set_parameters(dict(separationRevision=1))
    digest = w.digest()
    w.restore(w.snapshot())
    assert w.digest() == digest and w.attach.crumbs()[0] == [(floor, SOFT, 4)]


# --- jaws -------------------------------------------------------------------------------------------------------------------

COUPON = (28, 28, 24)


def beside(attached_mm, *loose, revision=3):
    """Open jaws round a ridge on one side of x = 12, with loose slabs (thickness, x of the middle) on the other. 4 mm deep, 3 high."""
    w = ridge(attached_mm / 2., offset=attached_mm / (-2. if loose[0][1] > 12. else 2.), opened=6.)
    w.grasp.set_grip_revision(revision)
    w.attach.set_parameters(dict(separationRevision=4))
    first = 3
    for body, (thick, x) in enumerate(loose, 7):
        cells = [int(np.ravel_multi_index((i, j, k), COUPON)) for i in range(first, first + thick) for j in range(3, 7) for k in range(5, 8)]
        first += thick
        w.rigid.make_body_from_cells(body, cells, {1: 1040.}, position=(x, 12., 14.4), friction=.5)
    return w


@pytest.mark.parametrize('attached_mm,loose', [(2, [(2, 13.02)]), (1, [(3, 13.52)]), (3, [(1, 12.52)]), (2, [(1, 12.52), (1, 13.54)]),
                                               (2, [(2, 10.98)])])
def test_jaws_press_attached_tissue_and_loose_pieces_together(attached_mm, loose):
    solid = attached_mm + sum(t for t, _ in loose)
    alone = close(ridge(solid / 2., offset=0., opened=6.))[-1][0]    # one ridge as thick as all of them
    w = beside(attached_mm, *loose)
    close(w)
    g = grasp(w)
    print(attached_mm, loose, 'opening', opening(w), 'alone', alone, [(l['body'], round(l['clampN'], 3), round(l['stiffnessNPerMm'], 3)) for l in g['layers']])
    assert [l['body'] for l in g['layers']] == [0, *range(7, 7 + len(loose))]
    assert opening(w) == pytest.approx(alone, abs=.15) and opening(w) - .7 > .5 * solid
    assert all(.5 < l['clampN'] <= 1. for l in g['layers']) and g['bearsN'] == pytest.approx(1., rel=1e-3)
    before = [np.array(w.rigid.state(b)['position']) for b in range(7, 7 + len(loose))]
    snap = w.snapshot()
    move(w, 'right', CENTRE + [0, 0, 1.])
    for _ in range(16):
        w.tick()
    rise = [w.rigid.state(b)['position'][2] - p[2] for b, p in zip(range(7, 7 + len(loose)), before)]
    drawn = w.soft.displacement_at('block', np.array([[12. + attached_mm / (-2. if loose[0][1] > 12. else 2.), 12., 15.]]))[0, 2]
    print('rise', rise, 'attached', drawn, grasp(w)['holding'])
    assert grasp(w)['holding'] and min(rise) > 1.5 and drawn > .3
    digest = w.digest()
    w.restore(snap)
    move(w, 'right', CENTRE + [0, 0, 1.])
    for _ in range(16):
        w.tick()
    assert w.digest() == digest


def test_revision_2_closes_through_the_loose_piece():
    w = beside(2, (2, 13.02), revision=2)
    close(w)
    assert opening(w) < 2.2


def between_jaws(*bodies):
    """Pieces (x from, x to in cells of the 4 mm block, x of the middle) between jaws that close on them."""
    labels, cells = plate(1, (4, 4, 3), low=30)
    w = world(labels, [12., 12., 9.2])
    for body, (low, high, x) in enumerate(bodies, 7):
        half = [c for c in cells if low <= np.unravel_index(c, labels.shape)[0] - 12 < high]
        w.rigid.make_body_from_cells(body, half, {SOFT: 1040.}, position=(x, 12., 10.), friction=.5)
    goal(w, 'activate', parameters={'jawOpeningMm': 6.})
    close(w)
    return w


def test_hand_view_distinguishes_the_layers_in_a_jaw_grip():
    def held(world):
        return next(h for h in world.hands() if h['slot'] == 'right').get('gripContents')

    attached = ridge(1., offset=0., opened=6.)
    close(attached)
    assert held(attached) == 1
    goal(attached, 'release')
    assert held(attached) is None
    assert held(between_jaws((0, 4, 12.))) == 2
    for width, loose in [(1, (3, 13.52)), (3, (1, 12.52))]:
        mixed = beside(width, loose)
        close(mixed)
        assert held(mixed) == 3  # free piece larger or smaller than the attached layer


def test_two_loose_pieces_are_held_together_and_as_thick_as_one():
    one, w = between_jaws((0, 4, 12.)), between_jaws((0, 2, 10.95), (2, 4, 13.05))
    assert [l['body'] for l in grasp(w)['layers']] == [7, 8]
    assert opening(w) == pytest.approx(opening(one), abs=.15)
    move(w, 'right', [12., 12., 13.2])
    for _ in range(20):
        w.tick()
    assert all(w.rigid.state(b)['position'][2] > 13.5 for b in (7, 8)) and len(grasp(w)['layers']) == 2


def test_a_single_owner_is_pressed_as_under_revision_2():
    ways = []
    for revision in (2, 3):
        w = ridge(1.5)
        w.grasp.set_grip_revision(revision)
        ways.append(([x for x, _ in close(w)], grasp(w)))
    assert ways[0][0] == pytest.approx(ways[1][0], abs=1e-9)
    assert ways[0][1]['stiffnessNPerMm'] == pytest.approx(ways[1][1]['stiffnessNPerMm'], rel=1e-6)
    assert ways[0][1]['samples'] == ways[1][1]['samples']


def by_a_shaft(revision, x):
    """Open jaws in the air about x = 12 and a thin upright shaft at ``x``."""
    blade = jaws()['toolShape']['parts'][0]
    stick = dict(id='stick', toolShape={**jaws()['toolShape'], 'profileId': 'stick', 'distalCount': 1, 'maxAperture': 0., 'defaultAperture': 0.,
                                        'parts': [{**blade, 'a0': [0, 0, -8], 'a1': [0, 0, 0], 'b1': [0, 0, 0]}]})
    w = native.World(coupon(jaws(gripForceCapN=1., couplingStiffnessNPerMm=2.), stick),
                     hands(right=('pair', [12., 12., 21.], DOWN), left=('stick', [x, 12., 17.], DOWN)))
    w.contact.set_parameters(dict(autoRegion=False))
    w.grasp.set_grip_revision(revision)
    goal(w, 'activate', parameters={'jawOpeningMm': 5.})
    return w


def test_a_blade_that_meets_a_shaft_pushes_its_hand_aside_and_does_not_pass():
    """The shaft stands .9 mm beside the middle. 1 N on a hand of 2 N/mm is .5 mm, so the opening ends 1 mm below the first touch."""
    least = {}
    for revision in (2, 3):
        w = by_a_shaft(revision, 12.9)
        w.set_goal(dict(kind='grasp', slot='right', parameters={'jawOpeningMm': 0.}))
        ways = []
        for _ in range(12):
            w.tick()
            ways.append((opening(w), w.contact.hand('right')['position'][0] - 12.))
        least[revision] = min(ways)
    assert least[2] == pytest.approx((.5, 0.), abs=1e-6)          # through the shaft in 9 ticks
    assert least[3] == pytest.approx((2 * (.9 + .35 + .35) - 1., .5), abs=1 / 6.)   # to one step of the sweep, an opening of 1/6 mm


def test_a_reach_along_a_shaft_that_it_touches_goes_on():
    reached = {}
    for revision in (2, 3):
        w = by_a_shaft(revision, 12. + 2.5 + .7 - .05)             # .05 mm in the way of the outside of a blade
        move(w, 'right', [12.05, 12., 21.])
        for _ in range(8):
            w.tick()
        w.set_goal(dict(kind='grasp', slot='right', pose=pose([12.05, 12., 17.], DOWN), speedMmPerSecond=8., parameters={'jawOpeningMm': 0.}))
        openings = []
        for _ in range(16):                                      # 3.2 of the 4 mm
            w.tick()
            openings.append(opening(w))
        reached[revision] = min(openings)
    assert reached[2] < 5. and reached[3] == 5.


# --- suction ----------------------------------------------------------------------------------------------------------------


def free_bodies(w):
    return rows(w, 9, True).get('rigidBodies', {})


def sucked(size, grip=3, aspiration=1.):
    """A cube on a floor of tissue under a mouth that is switched on. The bore is about 1 mm in radius."""
    labels = np.zeros((28, 28, 24), np.uint16)
    labels[:, :, 0:6] = SOFT
    labels[12:12 + size, 12:12 + size, 12:12 + size] = SOFT
    cells = [name(labels, *(12 + i for i in at)) for at in itertools.product(range(size), repeat=3)]
    w = world(labels, [12., 12., 5.1 if size == 1 else 7.9], tool='tube', grip=grip, gravity=G)
    w.rigid.make_body_from_cells(7, cells, {SOFT: 1040.}, position=(12., 12., 4. + size / 2), friction=.5)
    w.tick()
    goal(w, 'activate', parameters={'aspiration': aspiration})
    return w


def test_a_mouth_takes_up_a_piece_that_fits_it_in_the_time_its_volume_takes_and_books_it():
    w = sucked(1)
    assert grasp(w)['body'] == 7
    ticks = 1
    while 7 in free_bodies(w) and ticks < 40:
        ended = w.tick()['holdEnds']
        ticks += 1
    assert ticks == 10 and [e['reason'] for e in ended] == ['ASPIRATED']   # 1 mm3 at 4 mm3/s, 40 ticks/s
    assert w.attach.crumbs() == ([], {SOFT: 64}) and rows(w, 1, True)['looseLedgerV1'] == {SOFT: [0, 64]}
    digest = w.digest()
    w.restore(w.snapshot())
    assert w.digest() == digest and w.attach.crumbs() == ([], {SOFT: 64})


def test_a_mouth_holds_a_piece_too_large_for_it_and_gives_it_back():
    w = sucked(4)
    for _ in range(40):
        w.tick()
    assert grasp(w)['kind'] == 'suction' and grasp(w)['body'] == 7 and w.attach.crumbs() == ([], {})
    move(w, 'right', [12., 12., 14.])
    for _ in range(20):
        w.tick()
    assert w.rigid.state(7)['position'][2] > 11. and w.rigid.state(7)['position'][2] < 12.5
    goal(w, 'deactivate')
    for _ in range(40):
        w.tick()
    assert not grasp(w)['holding'] and w.rigid.state(7)['position'][2] == pytest.approx(5.81, abs=.02)


@pytest.mark.parametrize('how', [dict(grip=2), dict(aspiration=0.)])
def test_nothing_is_taken_without_the_declaration_or_without_suction(how):
    w = sucked(1, **how)
    for _ in range(10):
        w.tick()
    assert 7 in free_bodies(w) and w.attach.crumbs() == ([], {})


# --- many pieces ------------------------------------------------------------------------------------------------------------


def pile(count, separation=4):
    """Cubes of 2 mm thrown into a pit of 5.2 mm, and one far from them that has a long way to fall."""
    labels = np.zeros((28, 28, 64), np.uint16)
    labels[:, :, 0:14] = SOFT
    labels[:, :, 60:64] = SOFT
    w = world(labels, separation=separation, gravity=G)
    box(w, [8., 8., 10.], [2.6, 2.6, 5.])
    rng = np.random.default_rng(3)
    cube = lambda m: [name(labels, 2 * (m % 12) + a, 2 + 2 * (m // 12) + b, 61 + c) for a in (0, 1) for b in (0, 1) for c in (0, 1)]
    for m in range(count):
        x, y = 6.7 + 2.3 * (m % 2), 6.7 + 2.3 * (m // 2 % 2)
        w.rigid.make_body_from_cells(100 + m, cube(m), {SOFT: 1040.}, position=(x + rng.uniform(-.2, .4), y + rng.uniform(-.2, .4), 6.2 + 2.1 * (m // 4)),
                                     velocity=tuple(rng.uniform(-30., 30., 3)), friction=.5)
    w.rigid.make_body_from_cells(7, cube(40), {SOFT: 1040.}, position=(19., 19., 50.), friction=.5)
    return w


@pytest.mark.parametrize('count', [8, pytest.param(16, marks=pytest.mark.xfail(
    strict=True, reason='16 pieces slump again at ticks 20 to 40 and are all asleep at tick 70; awake they also cost more than a tick'))])
def test_a_pile_comes_to_rest_and_costs_a_bounded_number_of_lookups(count):
    w = pile(count)
    lookups, asleep = [], None
    for tick in range(120):
        w.tick()
        lookups.append(w.rigid.work()['lookups'])
        if asleep is None and all(w.rigid.state(100 + m)['asleep'] for m in range(count)):
            asleep = tick
    print(count, 'asleep at', asleep, 'lookups a tick: median', np.median(lookups[:asleep]), 'most', max(lookups))
    assert asleep is not None and asleep < 60


def test_a_busy_pile_does_not_stop_a_piece_that_falls_elsewhere():
    ways = []
    for count in (0, 16):
        w = pile(count)
        ways.append([])
        for _ in range(3):
            w.tick()
            ways[-1].append(w.rigid.state(7)['position'][2])
    assert ways[0] == ways[1]


# --- a rigid plate ----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize('degrees', [-10, 0])
@pytest.mark.parametrize('grip,aperture', [(2, 1), (2, 2), (3, 1), (3, 2)])
def test_whole_jaws_take_a_rigid_plate_by_its_edge(monkeypatch, grip, aperture, degrees):
    """A bone flap of 3.7 g on its bed, its edge free. With grip 2 and aperture 2 the hold had no clamp force and raised."""
    from scipy.spatial.transform import Rotation
    from test_physics_bone import _plate_with_free_edge, _to_edge
    monkeypatch.setenv('RESECTIONLAB_NATIVE_APERTURE', str(aperture))
    w = _plate_with_free_edge(monkeypatch, 3)
    w.grasp.set_grip_revision(grip)
    tilt = Rotation.from_euler('y', degrees, degrees=True)
    q = (tilt * Rotation.from_matrix([[0, 0, 1], [0, -1, 0], [1, 0, 0]])).as_quat()
    p = np.array([14.1, 19.5, 13.1])
    goal(w, 'exchange', instrument='bone_flap_holder')
    goal(w, 'place', pose=pose(p - [6, 0, 0], q), parameters={'jawOpeningMm': 12.})
    _to_edge(w, 'right', p, q)
    w.set_goal(dict(kind='grasp', slot='right', pose=pose(p + tilt.apply([4, 0, 0]), q), speedMmPerSecond=2., parameters={'jawOpeningMm': 0.}))
    for _ in range(110):
        w.tick()
        if grasp(w)['body']:
            break
    assert grasp(w)['body'] == 7 and grasp(w)['clampN'] == pytest.approx(1.)
    hand, start = np.array(w.hands()[1]['position']), w.rigid.state(7)
    held = Rotation.from_quat(start['quaternion']).inv().apply(hand - start['position'])   # the point of the plate in the jaws
    move(w, 'right', hand + [0, 0, 10.], speed=8., q=q)
    edge = []
    for _ in range(100):
        w.tick()
        now = w.rigid.state(7)
        edge.append((Rotation.from_quat(now['quaternion']).apply(held) + now['position'] - hand)[2])
    print(grip, aperture, degrees, grasp(w)['reason'], 'edge', edge[59], edge[-1], 'centre', now['position'][2] - start['position'][2])
    if grip == 3:                                                # under 2 its far edge, still on the bed, stops it for the tick
        # Measured 9.38 (level) and 8.84 (tilted) of 10: it hinges on its far edge, so its centre rises half that. It must not creep out.
        assert grasp(w)['body'] == 7 and edge[59] > 8. and abs(edge[-1] - edge[59]) < .05
