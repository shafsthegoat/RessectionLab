"""Where every label's material is (``physics/ledger.hpp``, ``resectionlab.physics_ledger``) on a generated head: a
bone box with a craniotomy window, a brain block that runs off the grid (supported) and a tumour in it that carries a
two-cell piece on a one-cell stalk. After every step the identity is exact to one sub-sample (1/64 mm^3 here), the
independent recount agrees and the read changes no state."""
from __future__ import annotations

import numpy as np
import pytest

from resectionlab import physics_world

if not physics_world.available():
    pytest.skip(physics_world.unavailable_reason(), allow_module_level=True)

from resectionlab import physics_ledger  # noqa: E402
from test_physics_contact import DOWN, hands, move, place  # noqa: E402
from test_physics_cutting import steer, tube_tool  # noqa: E402
from test_physics_grasp import goal, jaws  # noqa: E402

native = physics_world.module()
SHAPE = (28, 28, 34)
BRAIN, TUMOUR, BONE = 1, 2, 3
STALK, PIECE = (14, 14, 14), ((14, 14, 15), (14, 14, 16))
FULL = 2 ** 64 - 1


def cell(ijk):
    return int(np.ravel_multi_index(ijk, SHAPE))


def head(kinds=(3., 2.)):
    """(native scene, its arrays). RAS = voxel. The window of the skull's top was cut away before the world began."""
    labels = np.zeros(SHAPE, np.uint16)
    labels[3:25, 3:25, 3:26] = BONE
    labels[5:23, 5:23, 0:24] = 0                    # hollow, open below as the neck is; top two layers stay
    labels[7:21, 7:21, 0:14] = BRAIN
    labels[12:18, 12:18, 10:14] = TUMOUR
    for at in (STALK, *PIECE):
        labels[at] = TUMOUR
    window = np.zeros(SHAPE, bool)
    window[9:19, 9:19, 24:26] = True
    emptied = np.flatnonzero(window.ravel())
    regions = [dict(id=BRAIN, material='soft_tissue', name='brain', fragmentationKind=kinds[0],
                    fragmentationRelativeRate=.5, densityKgPerM3=1040.),
               dict(id=TUMOUR, material='tumor', name='tumour', fragmentationKind=kinds[1], fragmentationRelativeRate=.5,
                    densityKgPerM3=1040.),
               dict(id=BONE, material='bone', name='skull', densityKgPerM3=1920.)]
    material = dict(subSamplesPerAxis=4, bandMm=2., pialDistanceQuantumMm=0., law='none', declarationJson='{}',
                    piaCells=np.zeros(0, np.int64), piaValues=np.zeros((0, 64), np.int8), startEmptied=emptied,
                    startCells=np.zeros(0, np.int64), startMasks=np.zeros(0, np.uint64), startRemovedByLabel={})
    soft = dict(regions=[dict(name='block', labels=[BRAIN, TUMOUR], youngPa=[1000., 1000.], poissonRatio=.45, prony=[],
                              cellsPerElement=2, slidingLabels=[], tensileTearStrain=0.)])
    affine = np.eye(4)
    tools = [jaws(), tube_tool()]
    arrays = dict(labels=labels, affine=affine, label_table=regions, material=material)
    return native.Scene(labels, affine, regions, tools, material, soft), arrays


def check(world, arrays, **options):
    """The ledger, after it has been held to the identity, the recount and the unchanged state."""
    before = world.snapshot()
    ledger = physics_ledger.material_ledger(world, arrays['label_table'], **options)
    again = physics_ledger.recount_material(world, ledger, **arrays, **options)
    assert world.snapshot() == before
    assert ledger['identityExact'], {k: v['identityResidual'] for k, v in ledger['labels'].items()}
    assert again['disagreements'] == []
    return ledger


def amounts(ledger, label):
    row = ledger['labels'][label]
    return {place: row[place] for place in physics_ledger.PLACES if row[place]}


def aspirate(world):
    """The tube on the tumour's top, away from the stalk, powered for a second; then drawn back out of the field."""
    steer(world, 'left', (0., 0., -5.), apply=True)
    for _ in range(40):
        world.tick()
    steer(world, 'left', (0., 0., 15.))
    for _ in range(40):
        world.tick()


def make_world(scene):
    world = native.World(scene, hands(right=('pair', [14., 14., 29.]), left=('tube', [16.3, 16.3, 13.5])))
    world.contact.set_parameters(dict(autoRegion=False))
    return world


def carry(world, to):
    move(world, 'right', to, speed=10.)
    for _ in range(int(40 * abs(to[2] - world.hands()[1]['position'][2]) / 10.) + 8):
        world.tick()


def test_every_step_of_cut_free_carry_return_and_aspirate_conserves_each_label():
    scene, arrays = head()
    world = make_world(scene)
    start = check(world, arrays)
    tumour = start['labels'][TUMOUR]['start']
    brain = start['labels'][BRAIN]['start']
    assert tumour == (6 * 6 * 4 + 3) * 64 and start['sampleVolumeMm3'] == 1 / 64
    assert start['labels'][BONE]['rest'] - start['labels'][BONE]['start'] == 200 * 64   # the window, before this world
    assert amounts(start, TUMOUR) == {'attached': tumour} and amounts(start, BRAIN) == {'attached': brain}
    assert start['lesion']['fractionInside'] == 1. and start['reasons'] == {}

    aspirate(world)
    sucked = check(world, arrays)
    taken = sucked['labels'][TUMOUR]['aspirated']
    assert taken > 0 and sucked['aspiratedTotal'] == taken + sucked['labels'][BRAIN]['aspirated']
    assert sucked['labels'][TUMOUR]['unresolved'] == 0

    # Cutting the stalk: the cell it took is nowhere the world can say, the freed piece is loose, the rest stays.
    world.external_cut([cell(STALK)], np.array([FULL], np.uint64))
    world.tick()
    freed = check(world, arrays, target=[cell(c) for c in PIECE])
    (body, row), = freed['bodies'].items()
    assert row == {'samples': 128, 'state': 'inside'}
    assert amounts(freed, TUMOUR) == {'attached': tumour - taken - 192, 'looseInside': 128, 'aspirated': taken,
                                      'unresolved': 64}
    assert freed['reasons']['cutByOtherLaw'] == {TUMOUR: 64}
    assert freed['target']['insideSamples'] == 128 and freed['target']['fractionInside'] == 1.
    assert freed['lesion']['insideSamples'] == tumour - taken - 64

    place(world, 'right', [14., 14., 16.])
    world.tick()
    goal(world, 'grasp', parameters={'jawOpeningMm': 0.})
    assert world.grasp.hand('right')['body'] == body
    held = check(world, arrays)
    assert held['bodies'][body]['state'] == 'held' and held['labels'][TUMOUR]['inTransit'] == 128

    # Carried beyond the skull and let go: extracted, still a body. Brought back and let go: loose inside, once.
    carry(world, [14., 14., 31.])
    assert check(world, arrays)['bodies'][body]['state'] == 'held'
    goal(world, 'release')
    out = check(world, arrays)
    assert out['bodies'][body]['state'] == 'outside'
    assert amounts(out, TUMOUR)['extractedOutside'] == 128 and 'looseInside' not in amounts(out, TUMOUR)
    goal(world, 'grasp', parameters={'jawOpeningMm': 0.})
    carry(world, [14., 14., 18.])
    goal(world, 'release')
    back = check(world, arrays)
    assert back['bodies'][body]['state'] == 'inside' and amounts(back, TUMOUR)['looseInside'] == 128
    assert amounts(back, TUMOUR) == amounts(freed, TUMOUR) | {'attached': amounts(back, TUMOUR)['attached']}

    # Let go across the skull's outer face it is neither in nor out.
    goal(world, 'grasp', parameters={'jawOpeningMm': 0.})
    carry(world, [14., 14., 25.5])
    goal(world, 'release')
    across = check(world, arrays)
    assert across['bodies'][body]['state'] == 'crossing' and across['reasons']['crossing'] == {TUMOUR: 128}

    # Taken out by ``extract``: counted by the operation, the body gone; the same 128 sub-samples once.
    goal(world, 'grasp', parameters={'jawOpeningMm': 0.})
    carry(world, [14., 14., 31.])
    assert goal(world, 'extract')['outcomes'][0]['status'] == 'accepted'
    world.tick()
    gone = check(world, arrays)
    assert gone['bodies'] == {} and amounts(gone, TUMOUR) == amounts(out, TUMOUR) | {
        'attached': amounts(gone, TUMOUR)['attached']}
    assert gone['nonTargetLostMm3'].get(BRAIN, {}).get('mm3', 0.) == gone['labels'][BRAIN]['aspirated'] / 64

    # A saved and reopened world reads the same.
    saved = world.snapshot()
    other = make_world(scene)
    other.restore(saved)
    assert check(other, arrays)['labels'] == gone['labels']


def test_a_cusa_share_two_labels_of_one_kind_cannot_be_told_apart_is_unresolved():
    scene, arrays = head(kinds=(3., 3.))
    world = make_world(scene)
    place(world, 'left', [11.5, 14.5, 13.5])      # astride the tumour's edge: brain and tumour both in the face
    world.tick()
    aspirate(world)
    ledger = check(world, arrays)
    brain, tumour = (ledger['labels'][label]['aspirated'] for label in (BRAIN, TUMOUR))
    assert brain and tumour and brain + tumour == ledger['aspiratedTotal']   # nothing else took either: exact
    world.external_cut([cell((7, 7, 13))], np.array([FULL], np.uint64))     # brain lost another way as well
    world.tick()
    ledger = check(world, arrays)
    assert ledger['unsplitByKind'] == {3: ledger['aspiratedTotal']}
    assert ledger['reasons']['splitUnknown'] == {BRAIN: brain + 64, TUMOUR: tumour}
    assert ledger['lesion']['unresolvedSamples'] == tumour


def test_a_piece_cut_free_while_held_is_in_transit_and_a_start_flap_needs_a_declaration():
    scene, arrays = head()
    world = make_world(scene)
    place(world, 'right', [14., 14., 16.])
    world.tick()
    goal(world, 'grasp', parameters={'jawOpeningMm': 0.})
    assert world.grasp.hand('right')['holding'] and not world.grasp.hand('right')['body']
    world.external_cut([cell(STALK)], np.array([FULL], np.uint64))
    world.tick()
    held = check(world, arrays)
    assert held['bodies'] == {} and held['reasons']['cutFreeWhileHeld'] == {TUMOUR: 128}
    assert held['labels'][TUMOUR]['inTransit'] == 128
    # A flap the start moved (cells a body id owns that is no rigid body): unresolved until the caller says what it is.
    flap = [cell((3, 10, k)) for k in range(8, 12)]
    for c in flap:
        world.grid.set_owner(c, 2)
    assert check(world, arrays)['reasons']['undeclaredStartBody'] == {BONE: 4 * 64}
    assert check(world, arrays, start_bodies={2: False})['labels'][BONE]['unresolved'] == 0
    assert check(world, arrays, start_bodies={2: True})['labels'][BONE]['extractedOutside'] == 4 * 64
