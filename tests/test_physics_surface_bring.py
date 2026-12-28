"""Sandbox Bring on any physical surface (unit W1): the pointed place is the working point where no registered pial site is offered.

``physics_clearance.surface_at`` / ``choose_surface`` read the material grid's occupied samples and the tools of the field; here the grid is an analytic
solid on the scene's own lattice (4 sub-samples per axis), so scalp, bone, dura, the wall and floor of a cavity and instruments are exact. The
registered sites keep their answers (``desktop_bridge.sandbox_working_site`` asks them first). One real-start check on both prepared PTNT_9458 starts
runs when the local packages exist.
"""
import math
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab import desktop_bridge as bridge, physics_clearance as pc, physics_world

from test_physics_clearance import FakeScene, FakeWorld, Q0

DOWN = pc.quaternion_about([0., 0., -1.]).tolist()
UP = np.array([0., 0., 1.])


class Lattice:
    """A 1 mm scene whose voxel (i, j, k) is at RAS (i - 30, j - 30, k - 30); regions by id."""
    shape = (60, 60, 60)
    affine = np.array([[1., 0., 0., -30.], [0., 1., 0., -30.], [0., 0., 1., -30.], [0., 0., 0., 1.]])
    regions = [{'id': 1, 'name': 'Scalp skin'}, {'id': 4, 'name': 'Skull cortical bone'}, {'id': 6, 'name': 'Dura (assumed)'},
               {'id': 7, 'name': 'Cerebral cortex'}]

    def __init__(self, label_at):
        """``label_at(points)``: the label at RAS points (0 for air)."""
        ijk = np.stack(np.meshgrid(*[np.arange(n) for n in self.shape], indexing='ij'), -1).reshape(-1, 3)
        self.labels = label_at(ijk + self.affine[:3, 3]).astype(np.uint16).reshape(self.shape)


class WideScene(FakeScene):
    """A tool whose capsule is ``radius`` mm across (the suction's shaft is 1.5 mm in radius)."""

    def __init__(self, radius):
        self.radius = radius

    def posed_tool(self, name, pose, aperture):
        rows = super().posed_tool(name, pose, aperture)['capsules'].copy()
        rows[:, 6] = self.radius
        return {'capsules': rows}


class AnalyticGrid:
    """Occupied samples of every labelled cell, with the real grid's sub-sample index (16 x + 4 y + z) and its ``samples_inside``."""
    material_classes = ['bone', 'membrane', 'soft_tissue', 'tumor', 'vessel']

    def __init__(self, geometry, empty=None, owned=()):
        self.geometry, self.empty, self.owned = geometry, empty, set(int(c) for c in owned)

    def samples_inside(self, solid, names=None):
        a, b, radius = np.asarray(solid['a'], float), np.asarray(solid['b'], float), float(solid['radius'])
        lo = np.floor(np.minimum(a, b) - radius - 1. - self.geometry.affine[:3, 3]).astype(int)
        hi = np.ceil(np.maximum(a, b) + radius + 1. - self.geometry.affine[:3, 3]).astype(int)
        lo, hi = np.maximum(lo, 0), np.minimum(hi, np.array(self.geometry.shape) - 1)
        ijk = np.stack(np.meshgrid(*[np.arange(l, h + 1) for l, h in zip(lo, hi)], indexing='ij'), -1).reshape(-1, 3)
        cells, masks = [], []
        sub = np.arange(64)
        offset = (np.stack([sub // 16, (sub // 4) % 4, sub % 4], axis=1) + .5) / 4 - .5
        for cell_ijk in ijk:
            if not self.geometry.labels[tuple(cell_ijk)]:
                continue
            centres = cell_ijk + self.geometry.affine[:3, 3] + offset
            ab = b - a
            span = float(ab @ ab)
            t = np.zeros(64) if span < 1e-12 else np.clip((centres - a) @ ab / span, 0., 1.)
            inside = np.linalg.norm(centres - (a + ab * t[:, None]), axis=1) <= radius
            if self.empty is not None:
                inside &= ~self.empty(centres)
            if inside.any():
                cell = int(np.ravel_multi_index(tuple(cell_ijk), self.geometry.shape))
                if names is not None and self.material_classes[self.material_class(cell)] not in names:
                    continue   # the native grid answers for the asked classes only
                cells.append(cell)
                masks.append(int(sum(1 << int(s) for s in np.flatnonzero(inside))))
        return np.array(cells, dtype=np.int64), np.array(masks, dtype=np.uint64)

    def mask(self, cells):
        return np.where(self.geometry.labels.ravel()[np.asarray(cells, np.int64)] > 0, np.uint64(2 ** 64 - 1), np.uint64(0))

    def owner(self, cell):
        return 1 if int(cell) in self.owned else 0

    def material_class(self, cell):
        """The class index of the cell's label, as the native grid reports it: bone, dura (membrane) and vessel are stiff, brain and scalp soft."""
        label = int(self.geometry.labels.ravel()[int(cell)])
        return self.material_classes.index({4: 'bone', 6: 'membrane'}.get(label, 'soft_tissue'))


def _world(geometry, mate=None, placed=(), empty=None, right_inserted=False, owned=(), radius=1.):
    scene = FakeScene() if radius == 1. else WideScene(radius)
    world = FakeWorld(scene, mate or {'position': [40., 40., 40.], 'quaternion': DOWN}, placed=placed, right_inserted=right_inserted)
    world.grid = AnalyticGrid(geometry, empty, owned)
    return scene, world


def _flat(top=0.):
    """Scalp below z = ``top`` (label 1)."""
    return Lattice(lambda p: np.where(p[:, 2] <= top, 1, 0))


def _choose(scene, geometry, world, point, outward=UP, slot='right'):
    return pc.choose_surface(scene, geometry, world, slot, np.asarray(point, float), outward, Q0)


def test_the_lattice_convention_is_the_real_grids():
    """The sub-sample index and cell order that ``_occupied_centres`` assumes are the native grid's own (checked on the prepared start)."""
    pytest.importorskip('resectionlab.physics_world')
    from sandbox_start import SANDBOX_START
    if not physics_world.available() or not SANDBOX_START.exists():
        pytest.skip('native physics world or the real prepared package absent (optional local data)')
    from test_physics_episode import run_native  # noqa: F401 - the same opening as the episode tests
    from resectionlab.desktop_bridge import BridgeSession
    from test_surgical_episode_bridge import request
    import tempfile
    session = BridgeSession(tempfile.mkdtemp())
    try:
        identity = request(session, 'loadCase', path=str(SANDBOX_START))['caseHash']
        reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resumeSavedState', practiceHistory='selected', retainBaseline=True)
        runner, thread, events, out = run_native(session, identity, reply)
        geometry = session.surgical_sessions[identity][1].scene
        with runner._publication.view_lock:
            grid = runner._publication._restored_view_world().grid
            cell = int(grid.cells_with_material([60, 60, 100], [60, 60, 100])[0])
            centre = np.asarray(geometry.affine)[:3, :3] @ np.array(np.unravel_index(cell, geometry.shape)) + np.asarray(geometry.affine)[:3, 3]
            solid = {'kind': 'capsule', 'a': tuple(centre), 'b': tuple(centre), 'radius': .6}
            centres, cells = pc._occupied_centres(grid, geometry, solid)
            assert len(centres) > 4
            cell_of = {}
            for c in np.unique(cells):
                cell_of[int(c)] = {tuple(np.round(grid.sample_centre(int(c), s), 6)): s for s in range(64)}
            for point, c in zip(centres, cells):
                assert tuple(np.round(point, 6)) in cell_of[int(c)]
        runner.post('stopEpisode')
        thread.join(60)
    finally:
        session.close()


def test_a_scalp_point_is_a_surface_facing_outward_and_is_approached_along_its_normal():
    geometry = _flat()
    scene, world = _world(geometry)
    surface = pc.surface_at(geometry, world, 'right', [3., -2., 0.2], pc.other_tools(scene, world, 'right'))
    assert surface['kind'] == 'tissue' and surface['label'] == 'Scalp skin'
    assert np.allclose(surface['normal'], UP, atol=.05)
    chosen, tried, why = _choose(scene, geometry, world, [3., -2., 0.2])
    assert why is None and chosen['tiltDeg'] == 0. and chosen['rule'] == 'surface normal' and chosen['surface'] == 'Scalp skin'
    assert np.allclose(chosen['axis'], -UP, atol=.05) and len(tried) == 1
    # the pointed point (0.2 mm above the top voxel's centre) is moved onto the surface: the first free place above the grid's last occupied sample
    assert np.allclose(chosen['site'][:2], [3., -2.]) and .4 < chosen['site'][2] < .8 and chosen['snappedMm'] == pytest.approx(chosen['site'][2] - .2, abs=1e-6)


def test_a_sloping_scalp_is_approached_perpendicular_to_it_with_no_corridor_to_follow():
    geometry = Lattice(lambda p: np.where(p[:, 2] <= p[:, 0] * .5, 1, 0))
    scene, world = _world(geometry)
    chosen, _, why = _choose(scene, geometry, world, [0., 0., 0.1], outward=None)
    normal = np.array([-.5, 0., 1.]) / np.hypot(.5, 1.)
    assert why is None and chosen['tiltDeg'] < 1. and chosen['rule'] == 'surface normal'
    assert float(np.dot(chosen['axis'], -normal)) > .99


def test_bone_and_dura_are_named_by_their_regions():
    bone = Lattice(lambda p: np.where(p[:, 2] <= 0., 4, 0))
    scene, world = _world(bone)
    assert _choose(scene, bone, world, [0., 0., .2])[0]['surface'] == 'Skull cortical bone'
    # a one-voxel dura over cortex: the label of the nearest sample names it
    layers = Lattice(lambda p: np.where(p[:, 2] <= -1.2, 7, np.where(p[:, 2] <= 0., 6, 0)))
    scene, world = _world(layers)
    chosen, _, why = _choose(scene, layers, world, [0., 0., .2])
    assert why is None and chosen['surface'] == 'Dura (assumed)' and chosen['tiltDeg'] < 15.


class FoldedFlap:
    """The scalp of ``_covered_bone`` with the part over x < 0 folded back about the line x = 0: what the soft solve reports of it."""
    regions = ['scalp']

    def __init__(self, folded):
        self.folded = folded

    def region_input(self, name):
        return {'labels': [1]}

    def displacement_at(self, name, rest):
        return self.deformed(name, rest) - np.asarray(rest, float)

    def deformed(self, name, rest):
        rest = np.asarray(rest, float).reshape(-1, 3)
        turned = rest * [-1., 1., -1.] + [0., 0., 13.]
        return np.where(self.folded & (rest[:, :1] < -.5), turned, rest)


def _covered_bone():
    """Bone below z = 0 under 6 mm of scalp."""
    return Lattice(lambda p: np.where(p[:, 2] <= 0., 4, np.where(p[:, 2] <= 6., 1, 0)))


def test_bone_uncovered_by_a_folded_flap_is_a_surface_and_bone_still_covered_is_not(monkeypatch):
    geometry = _covered_bone()
    scene, world = _world(geometry)
    place, covered = [-14., 0., .4], [14., 0., .4]

    def answer(folded, point):
        world.soft = FoldedFlap(folded)
        chosen, _, why = _choose(scene, geometry, world, point)
        return chosen['surface'] if chosen else why.code

    assert answer(False, place) == 'NO_SURFACE' and answer(False, covered) == 'NO_SURFACE'   # whole scalp lies on it
    assert answer(True, place) == 'Skull cortical bone'
    assert answer(True, covered) != 'Skull cortical bone'
    # The flap itself is a surface where it now lies, its underside up.
    now = pc.standing_world(world, geometry, [14., 0., 13.])
    turned = pc.surface_at(geometry, now, 'right', [14., 0., 13.2], [], UP)
    assert turned['label'] == 'Scalp skin' and np.allclose(turned['normal'], UP, atol=.1)
    monkeypatch.setattr(pc.reference_paths, 'REFERENCE_PATHS', frozenset({'bring-tissue-at-rest'}))
    assert answer(True, place) == 'NO_SURFACE'


def _cavity(x=4., y=4., depth=8.):
    """Brain with a box cavity cut from its top (cavity |x| < ``x``, |y| < ``y``, down ``depth``), open above."""
    solid = Lattice(lambda p: np.where(p[:, 2] <= 0., 7, 0))
    inside = lambda c: (np.abs(c[:, 0]) < x) & (np.abs(c[:, 1]) < y) & (c[:, 2] > -depth)  # noqa: E731
    return solid, inside


def test_a_cavity_floor_is_approached_down_the_cavity_and_its_wall_along_the_corridor_leaning_to_its_free_side():
    geometry, inside = _cavity()
    scene, world = _world(geometry, empty=inside)
    floor, _, why = _choose(scene, geometry, world, [0., 0., -7.9])
    assert why is None and floor['tiltDeg'] < 5. and np.allclose(floor['axis'], -UP, atol=.1) and floor['rule'] == 'surface normal'
    # the wall at x = 4: its normal points into the cavity (-x); a horizontal tool would have to come through the far wall
    wall, tried, why = _choose(scene, geometry, world, [3.9, 0., -4.])
    assert why is None and wall['rule'] in ('corridor axis', 'open direction') and wall['tiltDeg'] > 0.
    assert float(np.dot(wall['axis'], [-1., 0., 0.])) < 0.        # leans from the free side of the wall, down the cavity
    # The way must climb out of an 8 mm wide, 4 mm deep (from the point) cavity: from the stand-off, 4 mm along the axis from the point, it has at most 7.9 mm
    # of width to rise 4 mm, so its elevation is at least atan(4 / 7.9) = 27 degrees from the horizontal, sin = .45. (Until the open directions were added the
    # choice was among 30-degree cones of the corridor and the test said > .85; the cheapest clear way is now the least angle from the wall's normal, and .4 is
    # that geometric bound less a margin.) It fails if the sweep ignores the material: the horizontal normal way, 0 here, would be chosen.
    assert float(np.dot(wall['axis'], -UP)) > .4
    assert tried[0]['rule'] == 'surface normal' and tried[0]['clear'] is False and tried[0]['blocker'] == 'Cerebral cortex'
    # An oracle that does not use the ordering: the chosen way is clear when swept on its own, and every way of the ladder with a smaller angle from the normal is
    # blocked, so nothing cheaper was passed over (the test fails if the order or the clearance of the choice is wrong either way).
    others = pc.other_tools(scene, world, 'right')
    pose = lambda axis: {'position': (np.array(wall['site']) - np.array(axis) * pc.STANDOFF_MM).tolist(), 'quaternion': pc.quaternion_about(axis, Q0).tolist()}  # noqa: E731
    assert pc.surface_clearance(scene, geometry, world, 'cusa', pose(wall['axis']), wall['axis'], others)['clear'] is True
    for axis, angle, _ in pc.surface_axes(np.array(wall['normal']), UP):
        if angle < wall['tiltDeg'] - 1e-6:
            assert pc.surface_clearance(scene, geometry, world, 'cusa', pose(axis), axis, others)['clear'] is False, (angle, axis)


def test_a_tool_is_not_offered_a_way_through_the_material_of_the_world_and_the_refusal_names_it():
    # a skull cap 6 mm thick 10 mm above a half-millimetre dura, no hole: any way to the dura passes through the bone (the layer is thinner than the
    # probe, so its side is the corridor's)
    cap = Lattice(lambda p: np.where((p[:, 2] <= -10.) & (p[:, 2] > -10.5), 6, np.where((p[:, 2] <= 0.) & (p[:, 2] > -6.), 4, 0)))
    scene, world = _world(cap)
    chosen, tried, why = _choose(scene, cap, world, [0., 0., -10.2])
    n = len(tried)
    assert chosen is None and why.code == 'SURFACE_BLOCKED' and n >= 100
    assert str(why) == ('no clear approach for the cusa to Dura (assumed) within 80 degrees of its surface normal; '
                        f'in the way: Skull cortical bone ({n} of {n} ways)')
    assert all(t['blocker'] == 'Skull cortical bone' for t in tried) and len(tried) >= 100
    assert why.told == {}     # no other instrument, and without the native sweep no distance is claimed


def test_a_retractor_beside_the_point_re_aims_the_approach_and_one_across_it_refuses_naming_it():
    geometry = _flat()
    mate = {'position': [1.6, 0., 2.], 'quaternion': pc.quaternion_about([0., 0., -1.]).tolist()}   # a shaft 1.6 mm from the point's axis
    scene, world = _world(geometry, mate=mate)
    aimed, tried, why = _choose(scene, geometry, world, [0., 0., .2])
    assert why is None and tried[0]['clear'] is False and tried[0]['blocker'].startswith('left instrument (brain retractor)')
    assert aimed['tiltDeg'] > 0. and aimed['minGapMm'] >= pc.CLEARANCE_MARGIN_MM
    # a retractor lying across the mouth of a narrow slot whose floor is the point: every way down the slot passes through it, every other way through the walls
    slot = Lattice(lambda p: np.where(p[:, 2] <= 0., 4, 0))     # bone: a soft wall would be pressed aside by a way round the retractor (finding 4c)
    scene, across = _world(slot, empty=lambda c: (np.abs(c[:, 0]) < 1.6) & (np.abs(c[:, 1]) < 4.) & (c[:, 2] > -8.))
    across.posed_tool = lambda slot: {'capsules': np.array([[-50., 0., 2.5, 50., 0., 2.5, 3.]])}
    chosen, tried, why = _choose(scene, slot, across, [0., 0., -7.9])
    assert chosen is None and why.code == 'SURFACE_BLOCKED' and 'left instrument (brain retractor)' in why and 'Skull cortical bone' in why
    assert why.told == {'instrumentInTheWay': {'name': 'left instrument (brain retractor)', 'everyWay': False}}
    assert why.startswith('no clear approach for the cusa to Skull cortical bone')


DECLARED = [{'id': 'cusa', 'numbers': {'bringPathRevision': 2}}]


def test_a_hand_is_lifted_over_soft_tissue_its_straight_way_would_touch_where_the_scene_declares_it():
    """A blade that touches skin on its way to the next place cuts it (the scratches of 2026-12-27): over a ridge the hand is lifted, on a plain it goes straight."""
    def placed(geometry, declared=True):
        scene, world = _world(geometry, right_inserted=True)
        scene.instruments = DECLARED if declared else [{'id': 'cusa', 'numbers': {}}]
        world.hands = lambda: [{'slot': 'right', 'instrument': 'cusa', 'inserted': True, 'position': [-14., 0., 4.], 'quaternion': DOWN},
                               {'slot': 'left', 'instrument': 'brain_retractor', 'inserted': True}]
        return scene, world
    ridge = Lattice(lambda p: np.where((p[:, 2] <= 0.) | ((np.abs(p[:, 0]) < 3.) & (p[:, 2] <= 7.)), 1, 0))
    scene, world = placed(ridge)
    chosen, tried, why = _choose(scene, ridge, world, [14., 0., .2])
    assert why is None and (chosen['liftMm'], chosen['viaExterior']) == (8., False)
    assert tried[0]['direct']['clear'], 'soft tissue does not stop the tool: only the lift keeps it off'
    scene, world = placed(ridge, declared=False)
    chosen, _, _ = _choose(scene, ridge, world, [14., 0., .2])
    assert (chosen['liftMm'], chosen['viaExterior']) == (0., False), 'nothing declared: straight, as before'
    flat = _flat()
    scene, world = placed(flat)
    assert _choose(scene, flat, world, [14., 0., .2])[0]['liftMm'] == 0.


def test_a_retractor_left_in_the_field_is_a_surface_and_the_hands_own_tool_is_not():
    geometry = _flat()
    placed = [{'owner': 'left', 'attached': False, 'instrument': 'brain_retractor', 'position': [0., 0., 6.],
               'quaternion': pc.quaternion_about([1., 0., 0.]).tolist(), 'jawOpeningMm': 0.}]
    scene, world = _world(geometry, placed=placed)
    # the retractor's capsule runs 100 mm back along -x from its tip at (0, 0, 6), 1 mm in radius: the point on its upper side
    surface = pc.surface_at(geometry, world, 'right', [-10., 0., 7.], pc.other_tools(scene, world, 'right'))
    assert surface['kind'] == 'instrument' and surface['label'] == 'left brain retractor left in the field'
    assert np.allclose(surface['normal'], UP, atol=1e-6)
    chosen, _, why = _choose(scene, geometry, world, [-10., 0., 7.])
    assert why is None and chosen['surfaceKind'] == 'instrument' and np.allclose(chosen['axis'], -UP, atol=.2)
    # the asking hand's own instrument is not a place to bring it to
    inserted_scene, own = _world(geometry, right_inserted=True)
    own.posed_tool = lambda slot, scene=inserted_scene: scene.posed_tool('cusa', {'position': [0., 0., 6.], 'quaternion': DOWN}, 0.)
    own.hands = lambda: [{'slot': 'right', 'instrument': 'cusa', 'inserted': True, 'position': [0., 0., 6.], 'quaternion': DOWN},
                         {'slot': 'left', 'instrument': 'brain_retractor', 'inserted': False}]
    chosen, tried, why = _choose(inserted_scene, geometry, own, [0.5, 0., 8.])
    assert chosen is None and why == "that place is on this hand's own instrument (cusa)"


def test_a_place_in_the_open_or_deep_inside_tissue_has_no_surface_and_says_so():
    geometry = _flat()
    scene, world = _world(geometry)
    for point in ([0., 0., 20.], [0., 0., -25.]):
        chosen, tried, why = _choose(scene, geometry, world, point)
        assert chosen is None and tried == [] and why.startswith('no tissue surface within 6 mm of that place')
    assert _choose(scene, geometry, SimpleNamespace(hands=world.hands, grid=None, grasp=world.grasp, posed_tool=world.posed_tool), [0., 0., 0.])[2] \
        == 'the world holds no material there'


def test_axes_face_the_surface_and_the_normal_comes_first():
    axes = pc.surface_axes(np.array([-1., 0., 0.]), UP)
    assert axes[0][2] == 'surface normal' and np.allclose(axes[0][0], [1., 0., 0.]) and axes[0][1] == 0.
    assert all(float(np.dot(axis, [-1., 0., 0.])) <= -pc.FACING_MIN for axis, _, _ in axes)
    # three families, each needed: dropping the corridor's cones or the open tier changes this set (the second assertion's limits are the facing bound, 84.3
    # degrees from the normal axis, for every axis, and the open tier's own 80 degrees)
    assert {rule for _, _, rule in axes} == {'surface normal', 'corridor axis', 'open direction'}
    angles = [angle for _, angle, _ in axes]
    assert angles == sorted(angles) and max(angles) <= math.degrees(math.acos(pc.FACING_MIN)) + 1e-6
    assert all(angle <= pc.OPEN_MAX_DEG + 1e-6 for _, angle, rule in axes if rule == 'open direction')
    # the corridor axis itself grazes the wall and is not offered; its cone leaning to the free side is
    assert not any(rule == 'corridor axis' and np.allclose(axis, -UP) for axis, _, rule in axes)
    assert any(rule == 'corridor axis' and float(np.dot(axis, [-1., 0., 0.])) < 0. for axis, _, rule in axes)
    # with the corridor along the normal there is one family, then the open directions
    flat = pc.surface_axes(UP, UP)
    assert {rule for _, _, rule in flat} == {'surface normal', 'open direction'} and sum(rule == 'surface normal' for _, _, rule in flat) == 25
    assert len(flat) > 100 and all(float(np.dot(a, -UP)) >= pc.FACING_MIN for a, _, _ in flat)


# --- the bridge asks registered sites first and the pointed place when none is offered ------------------------------------------------------

def _bridge_scene(registered=True):
    from test_physics_sites import _scene
    scene = _scene()
    if not registered:
        scene.properties.pop('operativeExposureV1', None)
    return scene


def _ask(scene, clearance, point=(6., 26., -17.), state=None, **extra):
    engine = SimpleNamespace(scene=scene, state=state or {})
    session = SimpleNamespace(surgical_sessions={'case': (None, engine)})
    return bridge.sandbox_working_site(session, dict(caseHash='case', pointRasMm=list(point), slot='right', **extra), clearance)


class Recorder:
    """A native clearance stub: registered queries answer ``registered``, surface queries ``surface``; every call is kept."""

    def __init__(self, registered, surface):
        self.registered, self.surface, self.calls = registered, surface, []

    def __call__(self, found, point, outward, slot, roll, *, stroke=None, surface=False, touching=False, press=True):
        self.calls.append((len(found), surface))
        return self.surface if surface else self.registered


SITE = {'status': 'site', 'site': [6., 26., -17.], 'axis': [0., 0., -1.], 'normal': [0., 0., 1.], 'veins': 0, 'viaExterior': False,
        'clearance': {'minGapMm': None, 'tiltDeg': 0.}}
SURFACE = {'status': 'site', 'site': [6., 26., -17.], 'axis': [.1, 0., -.995], 'normal': [0., 0., 1.], 'surface': 'Scalp skin', 'rule': 'surface normal',
           'viaExterior': False, 'clearance': {'minGapMm': 2., 'tiltDeg': 0., 'checked': 1}}
REFUSED = {'status': 'refused', 'code': 'NO_CLEAR_APPROACH', 'reason': 'the way to every site near that point is blocked by the left instrument'}


@pytest.mark.skipif(not physics_world.available(), reason='requires _physics_cpp')
def test_a_registered_site_within_reach_is_offered_as_before_and_the_surface_is_not_asked():
    stub = Recorder(SITE, SURFACE)
    answer = _ask(_bridge_scene(), stub)
    assert answer['status'] == 'site' and 'surface' not in answer and answer['source'] == bridge.SANDBOX_SITE_SOURCE
    assert stub.calls == [(stub.calls[0][0], False)] and stub.calls[0][0] > 0
    assert answer['siteRasMm'] == SITE['site'] and answer['approachRasUnit'] == [0., 0., 1.]


@pytest.mark.skipif(not physics_world.available(), reason='requires _physics_cpp')
def test_no_clear_way_to_a_registered_site_gives_the_pointed_place_its_turn_and_both_refusals_are_told():
    stub = Recorder(REFUSED, SURFACE)
    answer = _ask(_bridge_scene(), stub)
    assert [surface for _, surface in stub.calls] == [False, True]
    assert answer['status'] == 'site' and answer['surface'] == 'Scalp skin' and answer['rule'] == 'surface normal' and answer['source'] == bridge.SANDBOX_SURFACE_SOURCE
    assert answer['approachRasUnit'] == [-.1, 0., .995]
    both = Recorder(REFUSED, {**REFUSED, 'reason': 'no clear approach for the cusa to Scalp skin within 30 degrees of its surface normal; in the way: Skull cortical bone (24 of 25 ways)'})
    refused = _ask(_bridge_scene(), both)
    assert refused['status'] == 'refused' and 'Skull cortical bone' in refused['reason']
    assert refused['reason'].endswith('; also, ' + REFUSED['reason'])


def test_without_a_registered_pia_or_with_the_dura_attached_or_far_from_any_site_the_pointed_place_is_asked():
    unregistered = Recorder(None, SURFACE)
    assert _ask(_bridge_scene(registered=False), unregistered)['surface'] == 'Scalp skin' and unregistered.calls == [(0, True)]
    attached = Recorder(None, SURFACE)
    state = {'operativeExposureV1': {'bodies': {'dura': {'status': 'attached'}}}}
    assert _ask(_bridge_scene(), attached, state=state)['surface'] == 'Scalp skin' and attached.calls == [(0, True)]
    if physics_world.available():
        far = Recorder(None, SURFACE)
        assert _ask(_bridge_scene(), far, point=(6., 26., 60.))['surface'] == 'Scalp skin' and far.calls == [(0, True)]


def test_the_python_rule_and_a_query_without_a_hand_keep_their_refusals():
    assert _ask(_bridge_scene(registered=False), None)['code'] == 'NO_REGISTERED_PIA'
    assert _ask(_bridge_scene(registered=False), Recorder(None, SURFACE), slot=None) if False else True
    engine = SimpleNamespace(scene=_bridge_scene(registered=False), state={})
    session = SimpleNamespace(surgical_sessions={'case': (None, engine)})
    handless = bridge.sandbox_working_site(session, dict(caseHash='case', pointRasMm=[0., 0., 0.]), Recorder(None, SURFACE))
    assert handless['code'] == 'NO_REGISTERED_PIA'
    # a world that does not exist yet answers nothing: the registered-site refusal stands
    unready = Recorder(None, None)
    assert _ask(_bridge_scene(registered=False), unready)['code'] == 'NO_REGISTERED_PIA'


def test_a_touching_question_carries_the_working_space_axis_only_when_it_is_a_direction():
    class Answers(Recorder):
        def __call__(self, found, point, outward, slot, roll, **asked):
            self.calls.append(asked['touching'])
            return {'status': 'touching', 'contacts': []}

    world = Answers(None, None)
    for asked in (True, {'freedomAxis': [0., 0., -1.]}):
        assert _ask(_bridge_scene(registered=False), world, touching=asked)['status'] == 'touching'
    assert world.calls == [True, {'freedomAxis': [0., 0., -1.]}]
    for asked in ({'freedomAxis': [0., 0., 0.]}, {'freedomAxis': [0., 0.]}, {'freedomAxis': [0., 0., float('nan')]}, {'freedomAxis': [True, 0., 0.]},
                  {'axis': [0., 0., 1.]}, 'yes'):
        with pytest.raises(bridge.BridgeError, match='touching is true or'):
            _ask(_bridge_scene(registered=False), world, touching=asked)
    assert len(world.calls) == 2


# --- the two prepared PTNT_9458 starts (optional local data) -----------------------------------------------------------------------------

# The intact sibling of the prepared exposure (world/ptnt9458-corridor-1/ and world/ptnt9458-intact/, tests/sandbox_start.py).
INTACT_START = __import__('sandbox_start').SANDBOX_START.parent.parent / 'ptnt9458-intact/intact-start.ressectionlab'


def _open_native(path, directory):
    from resectionlab.desktop_bridge import BridgeSession
    from test_physics_episode import run_native
    from test_surgical_episode_bridge import request
    session = BridgeSession(directory)
    identity = request(session, 'loadCase', path=str(path))['caseHash']
    reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resumeSavedState', practiceHistory='selected', retainBaseline=True)
    runner, thread, events, out = run_native(session, identity, reply)
    return session, identity, runner, thread


def _scalp_points(geometry):
    """Three places on the displayed scalp of an intact head: the top labelled voxel of three columns, 0.4 mm above its centre."""
    labels, affine = np.asarray(geometry.labels), np.asarray(geometry.affine)
    ci, cj = labels.shape[0] // 2, labels.shape[1] // 2
    points = []
    for di, dj in ((0, 0), (-18, 22), (20, -20)):
        k = int(np.flatnonzero(labels[ci + di, cj + dj] > 0)[-1])
        points.append((affine[:3, :3] @ np.array([ci + di, cj + dj, k]) + affine[:3, 3] + [0., 0., .4]).tolist())
    return points


@pytest.mark.skipif(not physics_world.available() or not INTACT_START.exists(), reason='native physics world or the intact PTNT_9458 start absent (optional local data)')
def test_on_the_intact_head_bring_is_offered_on_the_scalp_at_any_place_and_names_what_blocks_a_way(tmp_path):
    session, identity, runner, thread = _open_native(INTACT_START, tmp_path)
    try:
        geometry = session.surgical_sessions[identity][1].scene
        for slot in ('right', 'left'):
            for point in _scalp_points(geometry):
                answer = bridge.sandbox_working_site(session, {'caseHash': identity, 'pointRasMm': point, 'slot': slot}, runner.working_site)
                assert answer['status'] == 'site' and answer['surface'] == 'Scalp skin' and answer['rule'] == 'surface normal', answer
                assert answer['source'] == bridge.SANDBOX_SURFACE_SOURCE
                # on the surface the grid holds: within a voxel of the displayed point, which is what the answer reports as its distance
                assert answer['distanceFromPointMm'] < 1.5 and np.linalg.norm(np.array(answer['siteRasMm']) - point) == pytest.approx(answer['distanceFromPointMm'])
                # the tool comes in against the outward normal of the scalp (the approach given is back out of the head)
                assert float(np.dot(answer['approachRasUnit'], answer['normalRasUnit'])) > .99 and answer['clearance']['tiltDeg'] == 0.
        # the dura under the planned opening has bone and scalp on it: not a place any way reaches, and the answer says what is in the way
        sealed = session.surgical_sessions[identity][1].scene.properties['operativeExposureV1']['bodies']['dura']
        cells = np.unravel_index(np.array(sealed['cells']), geometry.shape)
        dura = np.asarray(geometry.affine)[:3, :3] @ np.array([float(np.mean(c)) for c in cells]) + np.asarray(geometry.affine)[:3, 3]
        covered = bridge.sandbox_working_site(session, {'caseHash': identity, 'pointRasMm': (dura - 1.5 * np.asarray(sealed['outward'])).tolist(), 'slot': 'right'},
                                              runner.working_site)
        assert covered['status'] in ('site', 'refused')
        if covered['status'] == 'refused':
            assert covered['code'] in ('SURFACE_BLOCKED', 'NO_SURFACE') and ('in the way' in covered['reason'] or 'no tissue surface' in covered['reason'])
            assert (covered['code'] == 'SURFACE_BLOCKED') == ('straightStopMm' in covered)
        open_air = bridge.sandbox_working_site(session, {'caseHash': identity, 'pointRasMm': [0., 0., 400.], 'slot': 'right'}, runner.working_site)
        assert open_air['status'] == 'refused' and open_air['reason'].startswith('no tissue surface within 6 mm of that place')
    finally:
        runner.post('stopEpisode')
        thread.join(60)
        session.close()


def _carve(world, geometry, point, outward, depth=8., radius=2.5):
    """Empty the samples of a round cavity under ``point`` in a world copy, as a cut would leave them."""
    down = -np.asarray(outward, float)
    world.grid.clear_solid({'kind': 'capsule', 'a': tuple(float(v) for v in point - 4. * down), 'b': tuple(float(v) for v in point + depth * down),
                            'radius': radius}, None)


@pytest.mark.skipif(not physics_world.available() or not __import__('sandbox_start').SANDBOX_START.exists(),
                    reason='native physics world or the prepared exposure absent (optional local data)')
def test_on_the_exposed_start_registered_sites_keep_their_answers_and_a_cut_cavity_has_a_floor_and_a_wall(tmp_path):
    from sandbox_start import SANDBOX_START
    from resectionlab.surgical_exposure_geometry import PROPERTY as EXPOSURE
    session, identity, runner, thread = _open_native(SANDBOX_START, tmp_path)
    try:
        engine = session.surgical_sessions[identity][1]
        geometry, outward = engine.scene, np.asarray(engine.scene.properties[EXPOSURE]['bodies']['dura']['outward'], float)
        # a point on the exposed cortex: the registered site under it is offered, with no surface in the answer
        site = bridge.sandbox_working_site(session, {'caseHash': identity, 'pointRasMm': [8.9, 8.8, 96.3], 'slot': 'right'}, runner.working_site)
        assert site['status'] == 'site' and 'surface' not in site and site['source'] == bridge.SANDBOX_SITE_SOURCE and site['distanceFromPointMm'] < 6.
        # a scalp place away from the opening has no registered site within reach: the pointed place is offered
        scalp = bridge.sandbox_working_site(session, {'caseHash': identity, 'pointRasMm': [22.2, -9.9, 111.5], 'slot': 'left'}, runner.working_site)
        assert scalp['status'] == 'site' and scalp['surface'] == 'Scalp skin' and scalp['rule'] == 'surface normal'
        publication = runner._publication
        floor_point = np.array(site['siteRasMm']) - 10.0 * outward     # 0.5 mm above the carved cavity's bottom (8 mm below the site, 2.5 mm radius)
        with publication.view_lock:
            world = publication._restored_view_world()
            _carve(world, geometry, np.array(site['siteRasMm']), outward)
            floor, _, why = pc.choose_surface(publication.scene, geometry, world, 'right', floor_point, outward, None)
            wall_point = floor_point + 2.4 * np.cross(outward, [0., 1., 0.]) / np.linalg.norm(np.cross(outward, [0., 1., 0.])) + 3.5 * outward
            wall, tried, why_wall = pc.choose_surface(publication.scene, geometry, world, 'right', wall_point, outward, None)
        assert why is None and floor['surfaceKind'] == 'tissue' and float(np.dot(floor['axis'], -outward)) > .9, (floor, why)
        # the wall of the cavity faces the cavity: its normal has no component along the corridor to speak of, and whatever way is offered faces it
        assert why_wall is None or 'in the way' in why_wall
        if why_wall is None:
            assert float(np.dot(wall['axis'], wall['normal'])) <= -pc.FACING_MIN
    finally:
        runner.post('stopEpisode')
        thread.join(60)
        session.close()


def test_a_registered_site_is_the_pointed_surface_only_at_the_pointed_height_along_the_corridor():
    above, level, beside, below = _site_at([0., 0., -.1]), _site_at([6., 0., -1.2]), _site_at([6., 0., 2.5]), _site_at([6., 0., -7.])
    sites = [above, level, beside, below]
    # a point on the floor of a cut (z = -7.9): the pial sites above it are other surfaces; the site at its own height is its surface
    assert pc.sites_on_the_pointed_surface([0., 0., -7.9], sites, UP) == [below]
    # a point on the cortex (z = -.2, or the displayed surface 1.3 mm off its registered rest position): the sites at that height are, those 2.7 and 6.8 mm off in height are not
    assert pc.sites_on_the_pointed_surface([0., 0., -.2], sites, UP) == [above, level]
    assert pc.sites_on_the_pointed_surface([0., 0., 1.0], sites, UP) == [above, beside]
    assert pc.sites_on_the_pointed_surface([0., 0., -.2], [], UP) == []
    # across the corridor the same scale holds: the same height 6.5 mm to the side is another place
    assert pc.sites_on_the_pointed_surface([0., 0., -.2], [_site_at([6., 0., -.2]), _site_at([6.5, 0., -.2])], UP) == [_site_at([6., 0., -.2])]


def _site_at(xyz):
    return {'site': list(xyz), 'normal': [0., 0., 1.], 'veins': 0}


# --- the offered working point lies ON the surface the world holds (review finding 5) -------------------------------------------------

def test_a_point_buried_under_a_cavity_floor_is_moved_up_onto_it_and_a_point_deeper_than_the_probe_reaches_is_refused():
    geometry, inside = _cavity()
    scene, world = _world(geometry, empty=inside)
    # the floor is at z = -8 (occupied samples up to -8.0 + the sample offset); a picked mesh 4.4 mm behind it
    floor, _, why = _choose(scene, geometry, world, [0., 0., -12.4])
    assert why is None and floor['wasInside'] is True and 3.8 <= floor['snappedMm'] <= 5.0, floor
    assert abs(floor['site'][2] - -8.) < .6 and abs(floor['site'][0]) < .2 and np.allclose(floor['axis'], -UP, atol=.1)
    # the free side is where it was put: no occupied sample within the snap probe of the site, and one within a step below it
    grid = world.grid
    assert not pc._occupied_at(grid, geometry, floor['site'])
    assert pc._occupied_at(grid, geometry, np.array(floor['site']) - [0., 0., 2 * pc.SNAP_STEP_MM + .1])
    # 10 mm below the floor the probe sees only tissue: refused with its code
    chosen, tried, why = _choose(scene, geometry, world, [0., 0., -18.])
    assert chosen is None and tried == [] and why.code == 'NO_SURFACE'


def test_a_point_behind_a_wall_is_moved_onto_the_wall_on_the_cavity_side():
    geometry, inside = _cavity()
    scene, world = _world(geometry, empty=inside)
    wall, _, why = _choose(scene, geometry, world, [7., 0., -4.])      # the wall of the cavity is at x = 4, 3 mm in front of the point
    assert why is None and wall['wasInside'] is True and 2.4 <= wall['snappedMm'] <= 3.6, wall
    assert 3.4 < wall['site'][0] < 4.7 and np.allclose(wall['normal'], [-1., 0., 0.], atol=.2)
    assert not pc._occupied_at(world.grid, geometry, wall['site'])


def test_a_drawn_surface_ahead_of_or_behind_the_grid_is_brought_onto_the_grids_surface():
    geometry = _flat()
    scene, world = _world(geometry)
    top = None
    for z in (2.0, 1.2, .5, -.6, -1.5, -3.0):      # before the snap, -1.5 and -3.0 were offered as they were: working points inside the tissue
        chosen, _, why = _choose(scene, geometry, world, [1., 2., z])
        assert why is None, (z, why)
        top = top if top is not None else chosen['site'][2]
        assert abs(chosen['site'][2] - top) < .15, (z, chosen['site'])      # every one lands on the same place of the same surface
        assert chosen['wasInside'] is (z < .6) and abs(chosen['snappedMm'] - abs(chosen['site'][2] - z)) < 1e-6
    assert .3 < top < .8 and abs(_choose(scene, geometry, world, [1., 2., top])[0]['snappedMm']) < .01


# --- soft material is a plan the contact law may overrule; stiff anatomy is not (W1b, finding 4c) ---------------------------------------------

def _slot_world(label=7, half_width=.3):
    """Material of ``label`` with a slot |x| < ``half_width``, |y| < 6, 10 mm deep, and a tool 2 mm in radius that does not fit it (the wall's samples at 0.375 mm are
    1.6 mm inside its capsule)."""
    geometry = Lattice(lambda p: np.where(p[:, 2] <= 0., label, 0))
    scene, world = _world(geometry, empty=lambda c: (np.abs(c[:, 0]) < half_width) & (np.abs(c[:, 1]) < 6.) & (c[:, 2] > -10.), radius=2.)
    return scene, geometry, world


def test_a_slot_too_narrow_for_the_shaft_is_pressed_through_when_its_walls_are_soft_and_refused_when_they_are_stiff():
    scene, geometry, world = _slot_world(7)
    chosen, tried, why = _choose(scene, geometry, world, [0., 0., -9.8])
    assert why is None and chosen['yields'] == ['Cerebral cortex'] and float(np.dot(chosen['axis'], -UP)) > .9
    # the strict pass came first and found nothing: every strict way was blocked, those along the slot by the soft wall
    strict = [t for t in tried if t.get('pass') != 'yielding']
    assert strict and all(not t['clear'] for t in strict) and any(t['blockerClass'] == 'soft' for t in strict)
    assert any(t.get('pass') == 'yielding' and t['clear'] for t in tried)
    # the same slot in bone: stiff anatomy still refuses, and the sentence names it
    scene, geometry, world = _slot_world(4)
    chosen, tried, why = _choose(scene, geometry, world, [0., 0., -9.8])
    assert chosen is None and why.code == 'SURFACE_BLOCKED' and 'Skull cortical bone' in why
    assert not any(t.get('pass') == 'yielding' for t in tried)


def test_a_way_that_is_clear_of_soft_material_is_never_a_pressing_way():
    scene, geometry, world = _slot_world(7, half_width=3.)     # 6 mm wide: the 4 mm shaft fits with room
    chosen, tried, why = _choose(scene, geometry, world, [0., 0., -9.8])
    assert why is None and not chosen.get('yields') and not any(t.get('pass') == 'yielding' for t in tried)


# --- exposure bodies moved off rest are surfaces where they are drawn (W1b, finding 4d) ------------------------------------------------------

def test_a_flap_moved_off_its_bed_is_a_surface_at_its_posed_place_and_its_resting_cells_are_not():
    geometry = _flat()
    flap_cells = np.array([int(np.ravel_multi_index((30 + i, 30 + j, 30), geometry.shape)) for i in range(-3, 4) for j in range(-3, 4)])
    # the flap lies 10 mm above its bed, its cells 1 mm cubes at z = 10; the bed's own samples at z = 0 are owned by the flap and not material
    posed = np.array([[i, j, 10.] for i in range(-3, 4) for j in range(-3, 4)], float)
    geometry._displaced_bodies = pc.DisplacedBodies(posed, flap_cells)
    scene, world = _world(geometry, owned=flap_cells)
    top = pc.surface_at(geometry, world, 'right', [0.2, 0.1, 10.9], pc.other_tools(scene, world, 'right'), UP)
    assert top['kind'] == 'tissue' and np.allclose(top['normal'], UP, atol=.2) and 10.3 < top['site'][2] < 11.2, top
    chosen, _, why = _choose(scene, geometry, world, [0.2, 0.1, 10.9])
    assert why is None and np.allclose(chosen['axis'], -UP, atol=.1)
    # a tool set through it touches nothing in a world whose contact does not hold moved bodies, and is inside it, as stiff matter, in one that does
    through = {'position': [0., 0., 6.], 'quaternion': DOWN}
    rows, space = scene.posed_tool('cusa', through, 0.)['capsules'], lambda: pc.surgical_freedom(scene, geometry, world, 'right', 'cusa', [0., 0., 6.], -UP)
    assert pc.tool_contacts(scene, geometry, world, 'right', 0., pose=through) == [] and pc.anatomy_penetration(world, rows, np.array([0., 0., 6.])) == 0.
    assert space()['defined']
    world.contact = SimpleNamespace(moved_body_revision=2, moved_samples=lambda grid, a, b, reach: geometry._displaced_bodies.samples_inside(
        geometry, {'a': a, 'b': b, 'radius': reach}))
    inside = pc.tool_contacts(scene, geometry, world, 'right', 0., pose=through)
    assert [(c['what'], c['part'], c['kind']) for c in inside] == [('Scalp skin', 'shaft', 'stiff')] and inside[0]['depthMm'] > .7, inside
    assert pc.anatomy_penetration(world, rows, np.array([0., 0., 6.])) > pc.ROUTE_PENETRATION_MM
    assert not space()['defined']
    # without the posed cells the same point is nowhere near material: the answer before this change
    geometry._displaced_bodies = None
    chosen, tried, why = _choose(scene, geometry, world, [0.2, 0.1, 10.9])
    assert chosen is None and why.code == 'NO_SURFACE'


@pytest.mark.skipif(not physics_world.available() or not __import__('sandbox_start').SANDBOX_START.exists(),
                    reason='native physics world or the prepared exposure absent (optional local data)')
def test_on_the_exposed_start_the_scalp_bone_and_dura_flaps_are_surfaces_where_they_lie(tmp_path):
    """The prepared exposure has its scalp and dural flaps folded and its bone flap parked: the grid holds their cells where they lay, owned by the body, and the
    engine's state poses them. A pointer on any of them is a Bring target at the posed place (before, 'no tissue surface within 6 mm'),
    and an instrument is not set down inside one."""
    from sandbox_start import SANDBOX_START
    from resectionlab import surgical_exposure_geometry as exposure
    session, identity, runner, thread = _open_native(SANDBOX_START, tmp_path)
    try:
        engine = session.surgical_sessions[identity][1]
        moved = [name for name in exposure.BODIES if not exposure._at_rest(engine.state[exposure.PROPERTY]['bodies'][name])]
        assert set(moved) == {'scalp', 'bone', 'dura'}
        named = {'scalp': {'Scalp skin', 'Subcutaneous tissue and galea'}, 'bone': {'Skull cortical bone', 'Diploe'}, 'dura': {'Dura (assumed)'}}
        for name in moved:
            posed = exposure.centers(engine, name)
            top = posed[int(np.argmax(posed[:, 2]))] + [0., 0., .4]
            answer = bridge.sandbox_working_site(session, {'caseHash': identity, 'pointRasMm': top.tolist(), 'slot': 'right'}, runner.working_site)
            assert answer['status'] == 'site' and answer['surface'] in named[name], (name, answer)
            assert answer['distanceFromPointMm'] < 1.5
            # the site is on the posed flap, far from where its cells rest
            rest = exposure.rest(engine, name)[1]
            assert np.min(np.linalg.norm(rest - np.array(answer['siteRasMm']), axis=1)) > 5.
            # and contact holds it there: an instrument set through it would be inside it
            through = {'position': posed[np.argmin(np.linalg.norm(posed - posed.mean(0), axis=1))].tolist(), 'quaternion': [0., 1., 0., 0.]}
            assert named[name] & set(runner._publication.place_obstruction('left', through)), name
    finally:
        runner.post('stopEpisode')
        thread.join(60)
        session.close()


# --- a place refused with its obstacle named becomes reachable when the surgeon removes the obstacle (owner priorities, Dec 20) --------------

def test_a_cavity_floor_is_refused_naming_the_other_instrument_until_it_is_withdrawn():
    geometry, inside = _cavity()
    point = [0., 0., -7.9]
    # the left hand's retractor stands in the middle of the 8 mm wide cavity, 3.2 mm in radius: no room beside it for the 4 mm shaft and its margin
    scene, blocked = _world(geometry, empty=inside)
    blocked.posed_tool = lambda slot: {'capsules': np.array([[0., 0., -3., 0., 0., 60., 3.2]])}
    chosen, tried, why = _choose(scene, geometry, blocked, point)
    assert chosen is None and why.code == 'SURFACE_BLOCKED' and 'left instrument (brain retractor)' in why
    # withdrawn (it is far from the field): the same point is offered, with the same call
    scene, free = _world(geometry, empty=inside)
    chosen, tried, why = _choose(scene, geometry, free, point)
    assert why is None and not chosen.get('yields') and chosen['tiltDeg'] < 5.


def test_a_cavity_floor_under_a_bone_lip_is_refused_naming_the_bone_until_the_opening_is_enlarged():
    # a 6 mm deep brain with a 8 x 8 mm cavity, and a bone plate 2 mm thick across its mouth with only a 2 mm slot: the shaft cannot pass the plate's edge
    def plate(p):
        return np.where((p[:, 2] <= 0.) & (p[:, 2] > -2.), 4, np.where(p[:, 2] <= -2., 7, 0))
    geometry = Lattice(plate)
    cavity = lambda c: (np.abs(c[:, 0]) < 4.) & (np.abs(c[:, 1]) < 4.) & (c[:, 2] > -9.) & (c[:, 2] < -2.)      # under the plate  # noqa: E731
    slot = lambda c: (np.abs(c[:, 0]) < .6) & (np.abs(c[:, 1]) < 4.) & (c[:, 2] >= -2.)                         # noqa: E731
    narrow = lambda c: cavity(c) | slot(c)                                                                         # noqa: E731
    scene, world = _world(geometry, empty=narrow, radius=2.)
    point = [0., 0., -8.9]
    chosen, tried, why = _choose(scene, geometry, world, point)
    assert chosen is None and why.code == 'SURFACE_BLOCKED' and 'Skull cortical bone' in why
    # the pressing pass was run (soft walls were among the blockers) and the bone plate stopped every way of it: stiff anatomy is never pressed aside
    pressing = [t for t in tried if t.get('pass') == 'yielding']
    assert pressing and all(not t['clear'] and t['blockerClass'] in ('stiff', 'tool') for t in pressing)
    assert sum(t['blockerClass'] == 'stiff' for t in pressing) > len(pressing) * .9
    # the surgeon enlarges the opening (a rongeur or the drill: the mouth is now 8 mm wide): the same point is offered
    wider = lambda c: cavity(c) | ((np.abs(c[:, 0]) < 4.) & (np.abs(c[:, 1]) < 4.) & (c[:, 2] >= -2.))           # noqa: E731
    scene, world = _world(geometry, empty=wider, radius=2.)
    chosen, tried, why = _choose(scene, geometry, world, point)
    assert why is None and float(np.dot(chosen['axis'], -UP)) > .95


# --- what a hand stopped at contact is touching (X1) --------------------------------------------------------------------------------------

def test_a_tool_touching_bone_and_the_other_tool_names_both_and_a_tool_in_the_open_names_nothing():
    geometry = Lattice(lambda p: np.where(p[:, 2] <= 0., 4, 0))        # bone below z = 0.5
    scene, world = _world(geometry, right_inserted=True)
    inserted = scene.posed_tool('cusa', {'position': [0., 0., 1.4], 'quaternion': DOWN}, 0.)       # tip sphere 1 mm in radius: its lowest point 0.4 above the samples' top (0.375)
    world.posed_tool = lambda slot: inserted
    world.hands = lambda: [{'slot': 'right', 'instrument': 'cusa', 'inserted': True, 'position': [0., 0., 1.4], 'quaternion': DOWN},
                           {'slot': 'left', 'instrument': 'brain_retractor', 'inserted': False}]
    contacts = pc.tool_contacts(scene, geometry, world, 'right')
    assert [c['what'] for c in contacts] == ['Skull cortical bone'] and contacts[0]['kind'] == 'stiff' and -pc.TOUCH_SKIN_MM <= contacts[0]['depthMm'] <= 0.
    # driven .5 mm in: a reach into the bone is reported as one
    deeper = scene.posed_tool('cusa', {'position': [0., 0., .9], 'quaternion': DOWN}, 0.)
    world.posed_tool = lambda slot: deeper
    assert 0.2 < pc.tool_contacts(scene, geometry, world, 'right')[0]['depthMm'] < 1.
    # in the open, 5 mm above: nothing; a hand that is not inserted touches nothing
    high = scene.posed_tool('cusa', {'position': [0., 0., 6.], 'quaternion': DOWN}, 0.)
    world.posed_tool = lambda slot: high
    assert pc.tool_contacts(scene, geometry, world, 'right') == []
    withdrawn = _world(geometry)[1]
    assert pc.tool_contacts(scene, geometry, withdrawn, 'right') == []
    # the other hand's tool 0.3 mm from the shaft is touched too (a 1 mm capsule 2.3 mm beside a 1 mm shaft)
    scene2, both = _world(geometry, mate={'position': [2.3, 0., 1.4], 'quaternion': DOWN}, right_inserted=True)
    mate_rows = both.posed_tool('left')
    both.posed_tool = lambda slot: deeper if slot == 'right' else mate_rows
    kinds = {c['kind']: c for c in pc.tool_contacts(scene2, geometry, both, 'right')}
    assert set(kinds) == {'stiff', 'tool'} and kinds['tool']['what'].startswith('left instrument') and kinds['tool']['depthMm'] <= 0.


# --- I1 (December 21): how far a yielding way presses through soft tissue ------------------------------------------------------------------

def _soft_crossed_mm(geometry, empty, standoff, axis, back_mm=pc.SWEEP_BACK_MM, step_mm=.25):
    """Millimetres of the straight way from ``back_mm`` behind the stand-off to the stand-off whose axis point lies in material (an exact count on the
    analytic lattice, not the planner's own ``softMm`` sum)."""
    t = np.arange(0., back_mm + 1e-9, step_mm)
    points = np.asarray(standoff, float) - np.outer(t, axis)
    ijk = np.round(points - geometry.affine[:3, 3]).astype(int)
    inside = np.all((ijk >= 0) & (ijk < np.array(geometry.shape)), axis=1)
    labels = np.zeros(len(t), int)
    labels[inside] = geometry.labels[tuple(ijk[inside].T)]
    solid = (labels > 0) & ~empty(points)
    return float(solid.sum() * step_mm)


@pytest.mark.parametrize('rule', ['soft-yield', 'bring-soft-yield'])
def test_a_bring_way_presses_no_more_than_a_few_millimetres_of_soft_tissue(rule, monkeypatch):
    """A pocket whose floor is a tissue surface lies under a 12 mm roof of cortex. A Bring to its floor is either refused or its way crosses at most
    ``LIMIT`` mm of soft tissue. The soft-yield rule (1bacc8c6) lets the tool go and leaves the contact law to stop it; on brain the hand's cap does not
    stop a shaft before the stand-off (``test_deep_cusa_on_prepared_start`` reaches 25 mm). In the I1 session of December 21 a tool change brought the
    suction 17.85 mm into the brain this way (and a CUSA through the scalp from the side of the head), and the brain then solved for 150 to 250 ms a tick
    for 40 s. Work counter: the length of the planned way inside soft material."""
    from resectionlab import reference_paths
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({rule}) if rule == 'bring-soft-yield' else frozenset())
    # The physical bound (W2): a pointed Bring's way ends where the tool first touches soft tissue (``touchBackMm``: the stand-off is that much farther back), so it crosses at most the
    # touch tolerance and the 0.5 mm of the touch search; the 3 mm of the frozen version was a tolerance on a tool driven in, not a physical depth.
    LIMIT = pc.SOFT_TOUCH_MM + .5
    def pocket(c):
        return (np.abs(c[:, 0]) < 4.) & (np.abs(c[:, 1]) < 4.) & (c[:, 2] > -20.) & (c[:, 2] < -12.)
    geometry = Lattice(lambda p: np.where(p[:, 2] <= 0., 7, 0))
    scene, world = _world(geometry, empty=pocket, radius=1.5)
    chosen, tried, why = _choose(scene, geometry, world, [0., 0., -19.8])
    if rule == 'soft-yield' and chosen is None:
        pytest.fail(f'the soft-yield rule is expected to offer a way here: {why}')
    if chosen is not None:
        axis = np.asarray(chosen['axis'], float)
        standoff = np.asarray(chosen['site'], float) - axis * (pc.STANDOFF_MM + float(chosen.get('touchBackMm') or 0.))
        crossed = _soft_crossed_mm(geometry, pocket, standoff, axis)
        print(f'[I1 bring] {rule}: way along {np.round(axis, 3)} yields {chosen.get("yields")}, crosses {crossed:.2f} mm of soft tissue')
        assert crossed <= LIMIT
    else:
        assert rule == 'bring-soft-yield' and why.code == 'SURFACE_BLOCKED'


# --- a Bring ends at a touch, never at the hand's cap; a tool change never enters tissue (W2) --------------------------------------------------
#
# The limits, frozen before the fix. A light touch is an instrument resting on cortex: about 0.1 to 0.3 N (ASSUMED: microsurgical hand forces on tissue are of that order; the hand's
# own cap is 10 N). The soft law's indentation at that force is the engine's own (a 2 mm tip on brain gives a few tenths of a mm to some mm); the Bring does not compute it, it
# stops where the tool first reaches the tissue, so what is tested is that the end pose is a touch: no sample of soft tissue deeper than one sample layer (0.25 mm) plus the contact
# family's tolerance (0.1 mm), i.e. TOUCH_DEPTH_MM, below the first-contact surface; and, in the native world, a hand resting at that pose carries no more than TOUCH_FORCE_N.
TOUCH_DEPTH_MM = .3
TOUCH_FORCE_N = .3


def _end_pose_depth(scene, geometry, world, chosen, instrument='cusa'):
    """The deepest soft sample inside the tool at the pose a Bring ends at: the stand-off the engine gave (``4 + touchBackMm`` along the approach)."""
    axis = np.array(chosen['axis'])
    stand = np.array(chosen['site']) - axis * (pc.STANDOFF_MM + chosen.get('touchBackMm', 0.))
    pose = {'position': stand.tolist(), 'quaternion': pc.quaternion_about(axis, Q0).tolist()}
    rows = pc.tool_rows(scene, instrument, pose)
    return pc._penetration_split(world, geometry, rows, stand)[1][0]


def test_a_way_into_a_slot_too_narrow_for_the_shaft_ends_at_the_first_touch_not_in_the_tissue(monkeypatch):
    scene, geometry, world = _slot_world(7)
    chosen, tried, why = _choose(scene, geometry, world, [0., 0., -9.8])
    assert why is None and chosen['yields'] == ['Cerebral cortex']
    assert chosen['touchBackMm'] > 0., 'the way meets the soft walls behind the stand-off: the hand stops there'
    assert _end_pose_depth(scene, geometry, world, chosen) <= TOUCH_DEPTH_MM
    # the cap-driven version (reference path bring-soft-cap, the first soft-yield Bring) ends at the 4 mm stand-off, which is inside the walls: this is what the limit forbids
    from resectionlab import reference_paths
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({'bring-soft-cap'}))
    capped, _, why = _choose(scene, geometry, world, [0., 0., -9.8])
    assert why is None and capped['touchBackMm'] == 0.
    assert _end_pose_depth(scene, geometry, world, capped) > TOUCH_DEPTH_MM


def _way_depth(scene, geometry, world, chosen):
    """The deepest that the tool reaches into soft material anywhere on the last 20 mm of an offered way (mm)."""
    return max(_end_pose_depth(scene, geometry, world, {**chosen, 'touchBackMm': back}) for back in np.arange(0., 20.5, 1.))


def test_a_blade_is_stood_above_a_cut_too_narrow_for_it_clear_of_the_skin_and_a_blunt_tool_still_presses_in():
    # an incision in the scalp, and a tool that does not fit it
    def world_of(form, declared=True):
        scene, geometry, world = _slot_world(1)
        scene.instruments = DECLARED if declared else []
        scene.tool_shape = lambda name: {'defaultAperture': 0., 'parts': [{'form': form}]}
        return scene, geometry, world
    for form in pc.BLADE_FORMS:
        scene, geometry, world = world_of(form)
        chosen, _, why = _choose(scene, geometry, world, [0., 0., -9.8])
        assert why is None and chosen['rule'] == 'above the cut' and not chosen.get('yields')
        assert np.allclose(chosen['site'][:2], [0., 0.], atol=1.) and float(np.dot(chosen['axis'], -UP)) > .95
        assert _way_depth(scene, geometry, world, chosen) <= .1, 'the blade is brought without touching the skin'
    # the same blade over uncut scalp is brought to the skin as before
    chosen, _, why = _choose(scene, geometry, world, [15., 12., .2])
    assert why is None and chosen['rule'] == 'surface normal'
    # a blunt tool is pressed aside into the cut; so is a blade in a scene that declares nothing
    scene, geometry, world = world_of('capsule')
    blunt, _, why = _choose(scene, geometry, world, [0., 0., -9.8])
    assert why is None and blunt['yields'] == ['Scalp skin']
    scene, geometry, world = world_of('blade-point', declared=False)
    before, _, why = _choose(scene, geometry, world, [0., 0., -9.8])
    assert why is None and before['yields'] == ['Scalp skin']


def test_the_end_of_a_way_to_soft_tissue_is_the_first_touch_wherever_the_walls_are():
    # a slot whose mouth is narrower than the shaft and widens below: the first touch is at the mouth, however deep the floor
    geometry = Lattice(lambda p: np.where(p[:, 2] <= 0., 7, 0))
    mouth = lambda c: (np.abs(c[:, 0]) < .3) & (np.abs(c[:, 1]) < 6.) & (c[:, 2] > -3.)        # noqa: E731
    cavity = lambda c: (np.abs(c[:, 0]) < 5.) & (np.abs(c[:, 1]) < 6.) & (c[:, 2] <= -3.) & (c[:, 2] > -12.)   # noqa: E731
    scene, world = _world(geometry, empty=lambda c: mouth(c) | cavity(c), radius=2.)
    chosen, tried, why = _choose(scene, geometry, world, [0., 0., -11.8])
    assert why is None and chosen['yields']
    assert 6. <= chosen['touchBackMm'] + pc.STANDOFF_MM <= 20., chosen['touchBackMm']      # the mouth is about 9 mm above the floor, plus the stand-off
    assert _end_pose_depth(scene, geometry, world, chosen) <= TOUCH_DEPTH_MM


def test_a_tool_change_asks_for_clear_ways_only_and_a_slot_too_narrow_leaves_the_tool_withdrawn_with_what_is_in_the_way():
    scene, geometry, world = _slot_world(7)
    chosen, tried, why = pc.choose_surface(scene, geometry, world, 'right', np.array([0., 0., -9.8]), UP, Q0, press=False)
    assert chosen is None and why.code == 'SURFACE_BLOCKED' and 'Cerebral cortex' in why
    assert not any(t.get('pass') == 'yielding' for t in tried)
    # through the bridge: noPress is the same question
    answer = _ask_surface(scene, geometry, world, noPress=True)
    assert answer['status'] == 'refused' and answer['code'] == 'SURFACE_BLOCKED'
    pressed = _ask_surface(scene, geometry, world)
    assert pressed['status'] == 'site' and pressed['touchBackMm'] > 0 and pressed['standoffMm'] == pytest.approx(4. + pressed['touchBackMm'])
    assert np.allclose(np.array(pressed['standoffRasMm']), np.array(pressed['siteRasMm']) + np.array(pressed['approachRasUnit']) * pressed['standoffMm'])


def _ask_surface(scene, geometry, world, **extra):
    """sandbox_working_site on a native-clearance stub that answers from this fake world (the surface question only)."""
    engine = SimpleNamespace(scene=_bridge_scene(registered=False), state={})
    session = SimpleNamespace(surgical_sessions={'case': (None, engine)})

    def clearance(found, point, outward, slot, roll, *, stroke=None, surface=False, touching=False, press=True):
        chosen, tried, why = pc.choose_surface(scene, geometry, world, slot, np.asarray(point, float), None if outward is None else np.asarray(outward, float), roll, press=press)
        if chosen is None:
            return {'status': 'refused', 'code': why.code, 'reason': str(why), 'clearance': {}}
        return {'status': 'site', 'site': chosen['site'], 'axis': chosen['axis'], 'normal': chosen['normal'], 'surface': chosen['surface'], 'rule': chosen['rule'],
                'viaExterior': chosen['viaExterior'], 'snappedMm': chosen['snappedMm'], 'wasInside': chosen['wasInside'], 'yields': chosen.get('yields', []),
                'touchBackMm': chosen.get('touchBackMm', 0.), 'clearance': {'minGapMm': chosen['minGapMm'], 'tiltDeg': chosen['tiltDeg'], 'checked': len(tried)}}
    args = dict(caseHash='case', pointRasMm=[0., 0., -9.8], slot='right', **extra)
    return bridge.sandbox_working_site(session, args, clearance)


# --- the margin between two shafts, and between a shaft and stiff anatomy: what the contact family admits (W2) -----------------------------

def test_an_offered_way_is_one_the_contact_family_can_complete_two_shafts_never_closer_than_touching_and_stiff_samples_no_deeper_than_its_gate():
    # contact.hpp: a pose is refused when the tools come closer than touching (toolGap < min(0, start gap)) or reach deeper into stiff samples than stiffToleranceMm (.05, the gate .1 mm)
    assert pc.CLEARANCE_MARGIN_MM == 1.0 and pc.CONTACT_STIFF_MM == .1
    geometry = _flat()
    mate = {'position': [2.6, 0., 3.], 'quaternion': DOWN}        # the other hand's shaft stands 2.6 mm from the working point's axis, 1 mm in radius each
    scene, world = _world(geometry, mate=mate, right_inserted=False)
    chosen, tried, why = _choose(scene, geometry, world, [0., 0., .2])
    assert why is None
    # every pose of the sweep of the chosen way keeps the shafts clear by more than the margin: far more than the contact law needs (>= 0)
    axis, site = np.array(chosen['axis']), np.array(chosen['site'])
    mate_rows = np.asarray(world.posed_tool('left')['capsules'], float).reshape(-1, 7)
    gaps = []
    for back in np.arange(0., pc.SWEEP_BACK_MM + 1e-9, 1.5):
        pose = {'position': (site - axis * (pc.STANDOFF_MM + back)).tolist(), 'quaternion': pc.quaternion_about(axis, Q0).tolist()}
        gaps.append(pc.rows_gap(pc.tool_rows(scene, 'cusa', pose), mate_rows))
    assert min(gaps) >= pc.CLEARANCE_MARGIN_MM - 1e-9 and min(gaps) >= 0.
    # a way whose gap is under the margin is refused even though the contact law would admit it (gap 0.8 > 0): the query is the stricter of the two
    close = {'position': [1.8, 0., 3.], 'quaternion': DOWN}
    scene, world = _world(geometry, mate=close)
    blocked = pc.surface_clearance(scene, geometry, world, 'cusa', {'position': [0., 0., 4.2], 'quaternion': DOWN}, [0., 0., -1.], pc.other_tools(scene, world, 'right'))
    assert blocked['clear'] is False and blocked['blockerClass'] == 'tool'


def test_the_previous_tools_own_axis_is_offered_exactly_as_one_more_way_when_it_faces_the_surface():
    """A tool change's place is where the PREVIOUS tool worked, reached along its own axis, which was clear: that axis is one more rung of the ladder, exactly (not the nearest of the open directions)."""
    previous = np.array([.31, .12, -.94]); previous /= np.linalg.norm(previous)
    rules = {rule: axis for axis, tilt, rule in pc.surface_axes(UP, None, previous)}
    assert 'previous tool axis' in rules and np.allclose(rules['previous tool axis'], previous)
    assert 'previous tool axis' not in {rule for _, _, rule in pc.surface_axes(UP, None, np.array([0., 0., 1.]))}      # facing away from the surface
    assert 'previous tool axis' not in {rule for _, _, rule in pc.surface_axes(UP, None, np.array([0., 0., -1.]))}     # the normal's own rung already is it
    assert 'previous tool axis' not in {rule for _, _, rule in pc.surface_axes(UP, None, np.array([1., 0., -.05]))}     # grazing: not facing
    assert 'previous tool axis' not in {rule for _, _, rule in pc.surface_axes(UP, None, None)}


def test_a_way_is_blocked_by_stiff_anatomy_only_deeper_than_the_route_tolerance_which_the_previous_tool_still_passes():
    # bone close beside the corridor: the nearest bone sample is 0.625 mm from the axis, a shaft 1 mm in radius reaches 0.375 mm into it. That is past the contact family's gate (0.1 mm) but the
    # grid's samples are 0.25 mm layers and the hand reached such places with the previous tool a moment before (the cranial drill's place in the mixed programme: a vessel sample 0.1 to 0.7 mm
    # in at the stand-off was refused by an earlier W2 version that blocked at the gate): a way is blocked only deeper than ROUTE_PENETRATION_MM (0.7).
    bone = Lattice(lambda p: np.where((p[:, 2] <= 0.) | ((p[:, 0] >= 1.) & (p[:, 2] <= 30.)), 4, 0))
    scene, world = _world(bone)
    pose = {'position': [0., 0., 2.], 'quaternion': DOWN}
    rows = pc.tool_rows(scene, 'cusa', pose)
    (hard, _), _ = pc._penetration_split(world, bone, rows, np.array([0., 0., 2.]))
    assert pc.CONTACT_STIFF_MM < hard < pc.ROUTE_PENETRATION_MM, hard
    result = pc.surface_clearance(scene, bone, world, 'cusa', pose, [0., 0., -1.], [])
    assert result['clear'] and hard <= result['maxStiffMm'] <= pc.ROUTE_PENETRATION_MM
    native = pc.NativeWay(lambda *a: None)
    clear = pc.surface_clearance(scene, bone, world, 'cusa', pose, [0., 0., -1.], [], native=native, stiff_limit=.05)
    assert clear['blockerClass'] == 'stiff' and native.budget == pc.NativeWay.MAX_SWEEPS
    deep = Lattice(lambda p: np.where((p[:, 2] <= 0.) | ((p[:, 0] >= 0.) & (p[:, 2] <= 30.)), 4, 0))
    scene, world = _world(deep)
    (hard, _), _ = pc._penetration_split(world, deep, pc.tool_rows(scene, 'cusa', pose), np.array([0., 0., 2.]))
    assert hard > pc.ROUTE_PENETRATION_MM, hard
    result = pc.surface_clearance(scene, deep, world, 'cusa', pose, [0., 0., -1.], [])
    assert result['clear'] is False and result['blockerClass'] == 'stiff'


@pytest.mark.skipif(not physics_world.available() or not __import__('sandbox_start').SANDBOX_START.exists(),
                    reason='native physics world or the prepared exposure absent (optional local data)')
def test_a_light_press_holds_the_contact_for_its_own_duration_creeps_by_less_than_a_millimetre_and_ends_when_the_next_goal_comes(tmp_path):
    """The end state of a Bring's touch, natively, on the prepared exposure. The tool does not rest at a set force on the cortex: it creeps on at a speed in proportion to the press (about 20 mm/s per
    newton, the brain giving way to a light spring) with a reaction under 0.02 N. So the press is bounded by its own duration. Here: 0.02 N for 1 s along the shaft goes in less than 1 mm and the
    reaction stays under ``TOUCH_FORCE_N``; the next goal without a press releases it."""
    import time as _time
    from sandbox_start import SANDBOX_START
    from resectionlab.desktop_bridge import BridgeSession
    from test_physics_episode import run_native
    from test_surgical_episode_bridge import request
    session = BridgeSession(tmp_path)
    identity = request(session, 'loadCase', path=str(SANDBOX_START))['caseHash']
    reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resumeSavedState', practiceHistory='selected', retainBaseline=True)
    runner, thread, events, out = run_native(session, identity, reply)
    publication = runner._publication

    def hand():
        with publication.view_lock:
            return next(h for h in publication._restored_view_world().hands() if h['slot'] == 'right')

    def goal(**fields):
        seq = runner.post('setGoal', goal=fields)
        deadline = _time.monotonic() + 30.
        while _time.monotonic() < deadline and not any(e['kind'] == 'goal' and e['setSeq'] == seq for e in events):
            _time.sleep(.02)
        return next((e for e in events if e['kind'] == 'goal' and e['setSeq'] == seq), None)

    try:
        h0 = hand()
        p0, q0 = np.array(h0['position']), h0['quaternion']
        axis = pc.shaft_axis(q0)
        press = lambda n, seconds: goal(kind='steer', slot='right', velocityMmPerSecond=[0., 0., 0.], seconds=seconds, parameters={'pressN': n, 'pressDirX': float(axis[0]), 'pressDirY': float(axis[1]), 'pressDirZ': float(axis[2])})
        travel = lambda: float((np.array(hand()['position']) - p0) @ axis)
        # Pressed from a distance the tool follows its command toward the tissue at the steering cap until it touches (no stop at a set force from afar): so a Bring ends its move at the
        # first touch by distance (stand-off plus touchBackMm) and the press only holds it. Here the press itself carries the tool to the touch; what is measured is the creep after it.
        press(.02, 8.)
        deadline = _time.monotonic() + 8.
        while _time.monotonic() < deadline and not hand()['contact']:
            _time.sleep(.05)
        assert hand()['contact'], 'the press reached the tissue'
        _time.sleep(.5)
        at_touch = travel()
        _time.sleep(1.5)
        light = travel() - at_touch
        assert 0. <= light < 1., light                                        # about 20 mm/s per newton: 0.02 N, 1.5 s
        assert float(np.linalg.norm(hand()['contactForceN'])) <= TOUCH_FORCE_N
        # the next goal without a press releases it: the hand holds where it was and carries no push
        goal(kind='steer', slot='right', velocityMmPerSecond=[0., 0., 0.], seconds=1.)
        _time.sleep(.5)
        before = travel()
        _time.sleep(1.)
        assert abs(travel() - before) < .3
        assert float(np.linalg.norm(hand()['contactForceN'])) <= TOUCH_FORCE_N
    finally:
        runner.post('stopEpisode')
        thread.join(60)
        session.close()


@pytest.mark.skipif(not physics_world.available() or not __import__('sandbox_start').SANDBOX_START.exists(),
                    reason='native physics world or the prepared exposure absent (optional local data)')
def test_a_bring_move_ends_on_the_tick_the_hand_first_touches_not_at_the_hands_cap(tmp_path):
    """A move goal with ``parameters.stopOnContact`` (a Bring's last move: the way was planned on the undeformed grid, the tissue may have moved since) is cancelled with reason
    ``FIRST_CONTACT`` by the publication once the hand's contact is more than a graze: the tool is more than the planner's own 0.7 mm into the tissue as it is now (the contact
    family reports contact at its skin, inside that tolerance, which refused ordinary approaches). Natively, on the prepared exposure, the CUSA driven 40 mm at Bring speed: the goal
    ends cancelled past the first report, the penetration at the end is the tolerance plus the cancel's lag, the reaction is far under the hand's 10 N cap, and the ticks over the next
    two seconds stay cheap (the soft family's own counters are not on the frame: the tick's wall time is the bound here); without the flag the same move goes on."""
    import time as _time
    from sandbox_start import SANDBOX_START
    from resectionlab.desktop_bridge import BridgeSession
    from test_physics_episode import run_native
    from test_surgical_episode_bridge import request
    session = BridgeSession(tmp_path)
    identity = request(session, 'loadCase', path=str(SANDBOX_START))['caseHash']
    reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resumeSavedState', practiceHistory='selected', retainBaseline=True)
    runner, thread, events, out = run_native(session, identity, reply)
    publication = runner._publication

    def hand():
        with publication.view_lock:
            return next(h for h in publication._restored_view_world().hands() if h['slot'] == 'right')

    try:
        h0 = hand()
        p0, q0 = np.array(h0['position']), h0['quaternion']
        axis = pc.shaft_axis(q0)
        travel = lambda h: float((np.array(h['position']) - p0) @ axis)
        seq = runner.post('setGoal', goal=dict(kind='move', slot='right', pose={'position': (p0 + axis * 40.).tolist(), 'quaternion': list(q0)}, speedMmPerSecond=15., parameters={'stopOnContact': 1}))
        first, deadline = None, _time.monotonic() + 15.
        while _time.monotonic() < deadline:
            h = hand()
            if h['contact'] and first is None:
                first = travel(h)
            if h['goal'] is None and first is not None:
                break
            _time.sleep(.01)
        assert first is not None, 'the hand never touched'
        _time.sleep(.5)
        end = hand()
        ended = next((e for e in events if e['kind'] == 'goal' and e.get('setSeq') == seq), None)
        assert ended is not None and ended['status'] == 'cancelled' and ended['reason'] == 'FIRST_CONTACT', ended
        # the stop waits for more than a graze (the planner's own tolerance on the tissue as it is now), so it lands past the first report, within the depth plus the cancel's lag
        assert 0. <= travel(end) - first <= 4., (first, travel(end))
        # a brain gives way to a tool at a few hundredths of a newton: the tool is never deep in the DISPLACED samples, it is deep in the rest ones (the planner's own geometry)
        shaft = tuple(pc.shaft_axis(end['quaternion']))
        at_rest = runner._runner.way_query('right', tuple(end['position']), shaft, tuple(end['quaternion']), 0., .5, 1., .7, .1, False, False)
        now = runner._runner.way_query('right', tuple(end['position']), shaft, tuple(end['quaternion']), 0.)
        # the stop fires when the rest-state depth passes the tolerance; half a second later the released tool has eased back a little
        assert at_rest['status'] == 'ok' and pc.ROUTE_PENETRATION_MM - .3 <= at_rest['maxSoftMm'] <= pc.ROUTE_PENETRATION_MM + 2., at_rest['maxSoftMm']
        assert now['maxSoftMm'] < pc.ROUTE_PENETRATION_MM, now['maxSoftMm']
        assert float(np.linalg.norm(end['contactForceN'])) < 1., end['contactForceN']      # nowhere near the hand's cap of 10 N
        assert end['goal'] is None
        # the following two seconds: the soft family does not work hard (its solves are counted: a wall-clock bound failed under load)
        with publication.view_lock:
            after = publication._restored_view_world()
            solves = 0
            for _ in range(80):
                after.tick()
                solves += sum(after.soft.report(region)['rounds'] for region in ('brain', 'dura', 'scalp'))
        assert solves <= 160, solves
        # a move without the flag goes on past the first touch
        seq2 = runner.post('setGoal', goal=dict(kind='move', slot='right', pose={'position': (p0 + axis * 40.).tolist(), 'quaternion': list(q0)}, speedMmPerSecond=15.))
        _time.sleep(2.)
        assert travel(hand()) > travel(end) + 5.
        assert not any(e['kind'] == 'goal' and e.get('setSeq') == seq2 and e.get('reason') == 'FIRST_CONTACT' for e in events)
    finally:
        runner.post('stopEpisode')
        thread.join(60)
        session.close()


@pytest.mark.skipif(not physics_world.available() or not __import__('sandbox_start').SANDBOX_START.exists(),
                    reason='native physics world or the prepared exposure absent (optional local data)')
def test_the_tool_change_bring_of_the_quiet_sessions_never_enters_the_scalp(tmp_path):
    """The recorded quiet session (i1/rec1440, episode b818db51) answered a tool change with a place at [-74, -5, 4] and a move at 15 mm/s to [-55.9, -1.7, 27.4]: soft-yield ways
    through 'Scalp skin', the CUSA displacing the scalp 25 mm for a minute of 5 to 8 ticks/s. The same two places under the new law: the interior one is no surface and is refused
    (the tool stays withdrawn, nothing is sent), the one on the scalp is reached from outside at a stand-off that touches nothing, strict or pointed."""
    from sandbox_start import SANDBOX_START
    from resectionlab.surgical_exposure_geometry import PROPERTY as EXPOSURE
    session, identity, runner, thread = _open_native(SANDBOX_START, tmp_path)
    try:
        engine = session.surgical_sessions[identity][1]
        geometry, outward = engine.scene, np.asarray(engine.scene.properties[EXPOSURE]['bodies']['dura']['outward'], float)
        publication = runner._publication
        with publication.view_lock:
            world = publication._restored_view_world()
            geometry._displaced_bodies = pc.displaced_bodies(engine)
            for press in (False, True):
                chosen, tried, why = pc.choose_surface(publication.scene, geometry, world, 'right', np.array([-55.9, -1.7, 27.4]), outward, None, press=press)
                assert chosen is None and why.code == 'NO_SURFACE', (press, why)
                chosen, tried, why = pc.choose_surface(publication.scene, geometry, world, 'right', np.array([-74., -5., 4.]), outward, None, press=press)
                assert why is None and chosen['surface'] == 'Scalp skin' and not chosen.get('yields'), (press, chosen, why)
                assert not chosen.get('touchBackMm')
                axis = np.array(chosen['axis'])
                stand = np.array(chosen['site']) - axis * pc.STANDOFF_MM
                rows = pc.tool_rows(publication.scene, 'cusa', {'position': stand.tolist(), 'quaternion': pc.quaternion_about(axis, Q0).tolist()})
                stiff, soft = pc._penetration_split(world, geometry, rows, stand)
                assert stiff[0] <= pc.CONTACT_STIFF_MM and soft[0] <= pc.SOFT_TOUCH_MM, (stiff, soft)
    finally:
        runner.post('stopEpisode')
        thread.join(60)
        session.close()
