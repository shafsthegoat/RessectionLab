"""Native hand-control regressions for the opt-in research punch."""
import numpy as np
import pytest

from resectionlab import physics_world as pw

if not pw.available():
    pytest.skip(pw.unavailable_reason(), allow_module_level=True)

import test_physics_cutting as cut

native = pw.module()


def ledge(*, thickness=1., strength=98., material='bone', caught=False, x=-.4, tool=None):
    """A shelf from x=0, z=0 up. A membrane below the shoe or in the gap."""
    labels = np.zeros((12, 12, 26), np.uint16)
    labels[6:, :, 6:6+round(2 * thickness)] = 1
    labels[6:, :, 5 if caught else 2] = 2
    # RAS cell centres. z=0 at the bottom of the shelf, x=0 at its lip.
    affine = np.diag([.5, .5, .5, 1.])
    affine[:3, 3] = -2.75
    regions = [dict(id=1, material=material, bendingStrengthMPa=strength, cuttingToughnessNPerMm=3.4),
               dict(id=2, material='membrane', cuttingToughnessNPerMm=17.)]
    if strength is None:
        del regions[0]['bendingStrengthMPa']
        regions[0]['platePurchase'] = 1.
    grid = dict(subSamplesPerAxis=4, bandMm=2., pialDistanceQuantumMm=0., law='none', declarationJson='{}',
                piaCells=np.zeros(0, np.int64), piaValues=np.zeros((0, 64), np.int8),
                startEmptied=np.zeros(0, np.int64), startCells=np.zeros(0, np.int64),
                startMasks=np.zeros(0, np.uint64), startRemovedByLabel={})
    scene = native.Scene(labels, affine, regions, [tool or pw.bone_punch_input()], grid)
    hand = cut.hands(right=('bone_punch', (x, 0., -.55 if caught else -.1)))
    world = native.World(scene, hand)
    world.tick()
    assert world.hands()[1]['jawOpeningMm'] == 8.
    assert not world.grid.removed_sub_samples
    return world


def squeeze(w, *, opening=0., kind='apply'):
    w.set_goal(dict(kind=kind, slot='right', parameters={'jawOpeningMm': opening}))
    w.tick()
    return w.cutting.hand('right')


def test_single_bite_is_confined_to_the_throat_and_restores_exactly():
    w = ledge()
    before = w.snapshot()
    h = squeeze(w)
    assert h['law'] == 'jawBite'
    assert h['jawAperture'] == w.hands()[1]['jawOpeningMm'] == 0.
    # Independent centre-in-cylinder predicate on every sample of the plate.
    x, y = (np.arange(24) + .5) / 8., (np.arange(48) + .5) / 8. - 3.
    expected = np.hypot(x[:, None] - .45, y[None, :]) <= .5
    material = cut.occupancy(w, (12, 12, 26), [6, 0, 6], [12, 12, 8])
    assert np.array_equal(~material, np.repeat(expected[:, :, None], 8, axis=2))
    assert w.grid.removed_by_label() == {1: int(expected.sum()) * 8}
    digest = w.digest()
    w.restore(before)
    squeeze(w)
    assert w.digest() == digest
    w.cancel_goal("right")    # apply without a duration is held until released
    w.tick()
    assert w.hands()[1]['jawOpeningMm'] == 8.    # released


@pytest.mark.parametrize('options,reason', [
    ({'thickness': 2.}, 'PUNCH_TOO_THICK'),
    ({'strength': 300.}, 'PUNCH_OVER_CAPACITY'),
    ({'strength': 300., 'material': 'membrane'}, 'PUNCH_OVER_CAPACITY'),
    ({'strength': None}, 'PUNCH_UNKNOWN_RESISTANCE'),
    ({'strength': 0.}, 'PUNCH_UNKNOWN_RESISTANCE'),
    ({'thickness': 8.5}, 'PUNCH_BLOCKED'),
])
def test_unpaid_stroke_stays_open_and_takes_nothing(options, reason):
    w = ledge(**options)
    h = squeeze(w)
    assert h['reason'] == reason
    assert w.hands()[1]['jawOpeningMm'] == 8.
    assert not w.grid.removed_sub_samples


def test_the_shoe_can_catch_the_membrane():
    w = ledge(caught=True)
    squeeze(w)
    assert set(w.grid.removed_by_label()) == {1, 2}


def test_empty_or_idle_jaws_and_default_off():
    w = ledge(x=-2.)
    assert squeeze(w)['reason'] == 'NO_TISSUE_IN_CUTTING_REGION'
    assert not w.grid.removed_sub_samples
    assert not squeeze(ledge(), opening=8.)['removedSubSamples']
    tool = pw.bone_punch_input()
    tool.pop('biteRevision')
    assert not squeeze(ledge(tool=tool))['removedSubSamples']


def test_bad_capacity_is_not_an_unlimited_bite():
    with pytest.raises(ValueError, match='^PHYSICS_CUTTING_INVALID: bite declaration$'):
        ledge(tool=dict(pw.bone_punch_input(), biteForceN=0.))


def test_punch_front_uses_the_bite_radius_above_the_shoe():
    w = ledge()
    squeeze(w)
    # At mid-thickness the closest bound is the wall of the bite.
    cells = np.ravel_multi_index(([6, 7, 8], [6]*3, [7]*3), (12, 12, 26))
    _, raw = w.grid.wall_rows(cells)
    q = w.grid.uncut_quantum
    front = raw[:, 19:].copy().view(np.int8).reshape(12, 4, 4) * q
    x, y = (np.arange(12) + .5) / 8., (np.arange(4) + .5) / 8.
    expected = np.clip(np.hypot(x[:, None] - .45, y[None, :]) - .5, -127*q, 127*q)
    assert np.abs(front - expected[:, :, None]).max() <= q


def test_a_held_press_does_not_mill_and_release_reopens():
    w = ledge()
    w.set_goal(dict(kind='steer', slot='right', velocityMmPerSecond=[0., 0., 0.],
                    apply=True, parameters={'jawOpeningMm': 0.}))
    w.tick()
    lost = w.grid.removed_sub_samples
    assert lost > 0
    w.tick()
    assert w.cutting.hand('right')['reason'] == 'PUNCH_CLOSED'
    assert w.grid.removed_sub_samples == lost
    cut.steer(w, 'right', [0., 0., .5])
    w.tick()
    assert w.hands()[1]['jawOpeningMm'] == 8.


def test_steer_from_air_and_squeeze_off_axis():
    w = ledge(x=-2.)
    cut.steer(w, 'right', [4., 0., 0.])
    for _ in range(15):
        w.tick()
    assert not w.grid.removed_sub_samples
    assert w.contact.hand('right')['position'][0] == pytest.approx(-.5, abs=.01)
    squeeze(w)
    assert set(w.grid.removed_by_label()) == {1}


def test_punch_tray_tracks_the_frozen_scene(monkeypatch):
    from types import SimpleNamespace
    from resectionlab.physics_episode import _native_instruments

    engine = SimpleNamespace(scene=SimpleNamespace(labels=np.ones((3, 3, 3), np.uint16), affine=np.eye(4),
                                                   regions=[dict(id=1, material='bone')], properties={}),
                             tools={}, state={}, _operative=True, _operative_tool_revision=3)
    monkeypatch.delenv('RESECTIONLAB_NATIVE_BONE_PUNCH', raising=False)
    plain = pw.scene_from_engine(engine, material=False)
    monkeypatch.setenv('RESECTIONLAB_NATIVE_BONE_PUNCH', '1')
    declared = pw.scene_from_engine(engine, material=False)
    assert plain.digest != declared.digest
    assert 'bone_punch' not in _native_instruments(engine, plain)
    monkeypatch.delenv('RESECTIONLAB_NATIVE_BONE_PUNCH')
    punch = _native_instruments(engine, declared)['bone_punch']
    assert punch['defaultParameters'] == {'jawOpeningMm': 8.}
    assert punch['parameterLimits'] == {'jawOpeningMm': [0., 8.]}
    assert declared.instruments[0]['numbers']['biteRevision'] == 1
    assert plain.digest == pw.scene_from_engine(engine, material=False).digest
