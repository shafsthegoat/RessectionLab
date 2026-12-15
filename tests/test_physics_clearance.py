"""Where a tool can physically work on the native world (physics_clearance, unit N3).

The geometry is pure (capsule gaps, orientations, the order of approaches). ``choose_site`` is exercised against a small stand-in for the
native scene and world, with one real-world check on the prepared Sandbox start when its local package exists.
"""
import math
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab import physics_clearance as pc

Q0 = [0., 0., 0., 1.]


def test_gap_between_capsules_is_surface_to_surface_and_negative_when_they_overlap():
    a = np.array([[0., 0., 0., 0., 0., 10., 1.]])
    assert pc.rows_gap(a, np.array([[5., 0., 0., 5., 0., 10., 1.5]])) == pytest.approx(5. - 2.5)
    assert pc.rows_gap(a, np.array([[1., 0., 0., 1., 0., 10., 1.]])) == pytest.approx(-1.)
    # skew segments: the closest points are interior, 3 mm apart in y
    assert pc.rows_gap(np.array([[-5., 0., 0., 5., 0., 0., 0.]]), np.array([[0., 3., -5., 0., 3., 5., 0.]])) == pytest.approx(3.)
    assert pc.rows_gap(a, np.zeros((0, 7))) == math.inf


def test_orientation_points_the_shaft_along_the_axis_and_keeps_the_roll():
    for axis in ([0., 0., -1.], [.2, -.23, -.95], [1., 0., 0.], [0., 0., 1.]):
        q = pc.quaternion_about(axis, None)
        assert np.allclose(pc.shaft_axis(q), np.array(axis) / np.linalg.norm(axis), atol=1e-9)
    # the prepared start's own pose is reproduced from its own axis (no roll change)
    q0 = [0.9240750264153041, 0.3486479306039313, 0.05528770962150446, 0.14653748737425398]
    assert np.allclose(pc.quaternion_about(pc.shaft_axis(q0), q0), q0, atol=1e-9)


def test_approaches_start_with_the_corridor_axis_then_cones_leaning_away_first():
    outward = np.array([0., 0., 1.])
    ordered = pc.approaches(outward, away_from=np.array([1., 0., 0.]))
    assert np.allclose(ordered[0][0], [0., 0., -1.]) and ordered[0][1] == 0.
    tilts = [t for _, t in ordered[1:]]
    assert tilts == sorted(tilts) and set(tilts) == set(pc.TILTS_DEG)
    # within the first cone the axis whose shaft leans away from the other tool comes first: ``away_from`` points from the other tool to the site (+x),
    # the shaft runs back out of the head along -axis, so the axis itself tilts toward -x
    assert ordered[1][0][0] < 0.


class FakeScene:
    """A tool is one capsule along its shaft: a tip sphere at the pose and a 100 mm shaft back out of the head."""

    def tool_shape(self, name):
        return {'defaultAperture': 0.}

    def posed_tool(self, name, pose, aperture):
        q = pose['quaternion']
        axis = pc.shaft_axis(q)
        tip = np.asarray(pose['position'], float)
        return {'capsules': np.array([[*tip, *(tip - axis * 100.), 1.]])}


class FakeWorld:
    def __init__(self, scene, mate_pose, mate_slot='left', placed=(), right_inserted=True):
        self.scene, self.mate_slot, self.mate_pose, self.right_inserted = scene, mate_slot, mate_pose, right_inserted
        self.grasp = SimpleNamespace(placed=lambda: list(placed))

    def hands(self):
        return [{'slot': 'right', 'instrument': 'cusa', 'inserted': self.right_inserted, 'position': [0., 0., 60.], 'quaternion': Q0},
                {'slot': self.mate_slot, 'instrument': 'brain_retractor', 'inserted': True}]

    def posed_tool(self, slot):
        return self.scene.posed_tool('brain_retractor', self.mate_pose, 0.)


def _site(xyz):
    return {'site': list(xyz), 'normal': [0., 0., 1.], 'veins': 0}


def test_the_nearest_site_with_a_clear_approach_is_chosen_and_the_corridor_axis_comes_first():
    scene = FakeScene()
    # the other tool stands far from the sites: the nearest site, on the corridor's own axis
    mate = {'position': [40., 0., 0.], 'quaternion': pc.quaternion_about([0., 0., -1.]).tolist()}
    chosen, tried, why = pc.choose_site(scene, FakeWorld(scene, mate), 'right', [_site([0., 0., 0.]), _site([3., 0., 0.])],
                                        np.array([0.2, 0., 0.]), np.array([0., 0., 1.]), Q0)
    assert why is None and chosen['tiltDeg'] == 0. and chosen['site'] == [0., 0., 0.] and len(tried) == 1
    assert chosen['minGapMm'] > pc.CLEARANCE_MARGIN_MM


def test_a_blocked_corridor_leans_away_and_a_blocked_site_gives_way_to_the_next():
    scene = FakeScene()
    # the other tool's shaft stands 1.2 mm from the nearest site's axis (gap 1.2 - 2 < margin) and 8 mm from the second site's
    mate = {'position': [1.2, 0., 0.], 'quaternion': pc.quaternion_about([0., 0., -1.]).tolist()}
    world = FakeWorld(scene, mate)
    chosen, tried, why = pc.choose_site(scene, world, 'right', [_site([0., 0., 0.]), _site([-8., 0., 0.])],
                                        np.array([0., 0., 0.]), np.array([0., 0., 1.]), Q0)
    assert why is None
    assert chosen['site'] != [0., 0., 0.] or chosen['tiltDeg'] > 0.
    assert tried[0]['clear'] is False and tried[0]['blocker'].startswith('left instrument')
    assert chosen['minGapMm'] >= pc.CLEARANCE_MARGIN_MM


def test_no_clear_site_says_what_is_in_the_way():
    scene = FakeScene()
    # a retractor lying across the whole field: 100 mm wide capsule along x just above every site
    class Wall(FakeWorld):
        def posed_tool(self, slot):
            return {'capsules': np.array([[-50., 0., -2., 50., 0., -2., 40.]])}
    chosen, tried, why = pc.choose_site(scene, Wall(scene, None), 'right', [_site([0., 0., 0.])], np.zeros(3), np.array([0., 0., 1.]), Q0)
    assert chosen is None and why.startswith('the way to every site near that point is blocked by the left instrument')
    assert pc.choose_site(scene, Wall(scene, None), 'right', [], np.zeros(3), np.array([0., 0., 1.]), Q0)[2] == 'no registered site within reach'


def test_a_retractor_left_in_the_field_blocks_like_a_held_one():
    scene = FakeScene()
    placed = [{'owner': 'left', 'attached': False, 'instrument': 'brain_retractor', 'position': [1.2, 0., 0.],
               'quaternion': pc.quaternion_about([0., 0., -1.]).tolist(), 'jawOpeningMm': 0.}]

    class NoHand(FakeWorld):
        def hands(self):
            return [{'slot': 'right', 'instrument': 'cusa', 'inserted': True, 'position': [0., 0., 60.], 'quaternion': Q0},
                    {'slot': 'left', 'instrument': 'frazier_suction', 'inserted': False}]
    world = NoHand(scene, None, placed=placed)
    names = [name for name, _ in pc.other_tools(scene, world, 'right')]
    assert names == ['left brain retractor left in the field']


def test_the_nearest_site_is_chosen_whatever_its_vessel_estimate_and_the_estimate_goes_back():
    scene = FakeScene()
    mate = {'position': [40., 0., 0.], 'quaternion': pc.quaternion_about([0., 0., -1.]).tolist()}
    near, far = dict(_site([0.5, 0., 0.]), veins=66), dict(_site([4., 0., 0.]), veins=0)
    chosen, _, why = pc.choose_site(scene, FakeWorld(scene, mate), 'right', [far, near], np.zeros(3), np.array([0., 0., 1.]), Q0)
    assert why is None and chosen['site'] == [0.5, 0., 0.] and chosen['veins'] == 66


def test_sites_are_ordered_across_the_corridor_before_in_space():
    """A point picked on a cavity floor lies deeper along the axis than the pial site above it: that site is nearest across the corridor."""
    scene = FakeScene()
    mate = {'position': [40., 0., 0.], 'quaternion': pc.quaternion_about([0., 0., -1.]).tolist()}
    above, beside = _site([0.2, 0., 6.]), _site([2., 0., 0.5])
    chosen, _, why = pc.choose_site(scene, FakeWorld(scene, mate), 'right', [beside, above], np.zeros(3), np.array([0., 0., 1.]), Q0)
    assert why is None and chosen['site'] == [0.2, 0., 6.]


def test_a_hand_in_the_field_goes_straight_when_that_line_is_clear_and_comes_in_from_outside_when_it_is_not():
    scene = FakeScene()
    down = pc.quaternion_about([0., 0., -1.]).tolist()
    site = _site([0., 0., 0.])
    # the other tool stands beside the site (clear of the corridor above it, 4 mm off the stand-off) at the height where a sideways move would cross it
    mate = {'position': [6., 0., 8.], 'quaternion': down}
    world = FakeWorld(scene, mate)
    world.hands = lambda: [{'slot': 'right', 'instrument': 'cusa', 'inserted': True, 'position': [12., 0., 6.], 'quaternion': down},
                           {'slot': 'left', 'instrument': 'brain_retractor', 'inserted': True}]
    chosen, tried, why = pc.choose_site(scene, world, 'right', [site], np.zeros(3), np.array([0., 0., 1.]), down)
    assert why is None and chosen['viaExterior'] is True and tried[0]['clear'] is True and tried[0]['direct']['clear'] is False
    assert tried[0]['direct']['blocker'].startswith('left instrument')
    # the same hand on the other side of nothing goes straight
    world.hands = lambda: [{'slot': 'right', 'instrument': 'cusa', 'inserted': True, 'position': [-12., 0., 6.], 'quaternion': down},
                           {'slot': 'left', 'instrument': 'brain_retractor', 'inserted': True}]
    chosen, tried, why = pc.choose_site(scene, world, 'right', [site], np.zeros(3), np.array([0., 0., 1.]), down)
    assert why is None and chosen['viaExterior'] is False
    # a hand outside the field has no straight line to take
    outside = FakeWorld(scene, mate, right_inserted=False)
    assert 'direct' not in pc.choose_site(scene, outside, 'right', [site], np.zeros(3), np.array([0., 0., 1.]), down)[1][0]


class FakeGrid:
    material_classes = ['bone', 'membrane', 'soft_tissue', 'tumor', 'vessel']

    def __init__(self, centres):
        self.centres = centres

    def samples_inside(self, solid, names):
        a, b = np.asarray(solid['a']), np.asarray(solid['b'])
        hit = [i for i, c in enumerate(self.centres) if np.linalg.norm(np.cross(c - a, b - a)) / np.linalg.norm(b - a) <= solid['radius']]
        return np.array(hit, dtype=np.int64), np.array([1] * len(hit), dtype=np.uint64)

    def sample_centre(self, cell, sub):
        return tuple(self.centres[cell])


def test_a_tool_driven_into_stiff_anatomy_penetrates_by_the_radius_less_the_distance_of_the_sample():
    rows = np.array([[0., 0., 0., 0., 0., 10., 1.], [100., 0., 0., 100., 0., 10., 1.]])
    world = SimpleNamespace(grid=FakeGrid([np.array([0.3, 0., 5.]), np.array([100.2, 0., 5.])]))
    # the second capsule is farther than DISTAL_MM from the tip: it is the handle, outside the head
    assert pc.anatomy_penetration(world, rows, np.zeros(3)) == pytest.approx(0.7)
    assert pc.anatomy_penetration(SimpleNamespace(grid=None), rows, np.zeros(3)) == 0.
    assert pc.anatomy_penetration(SimpleNamespace(grid=FakeGrid([])), rows, np.zeros(3)) == 0.


def test_a_straight_way_through_the_rim_is_blocked_and_one_beside_it_is_not():
    scene = FakeScene()
    down = pc.quaternion_about([0., 0., -1.]).tolist()
    rim = FakeGrid([np.array([4., 0., 2.])])
    world = SimpleNamespace(grid=rim)
    through = pc.route_clearance(scene, world, 'cusa', {'position': [8., 0., 2.], 'quaternion': down}, {'position': [0., 0., 2.], 'quaternion': down}, [])
    assert through['clear'] is False and through['blocker'].startswith('bone, vessel or dura')
    beside = pc.route_clearance(scene, world, 'cusa', {'position': [8., 6., 2.], 'quaternion': down}, {'position': [0., 6., 2.], 'quaternion': down}, [])
    assert beside['clear'] is True


class StrokeScene(FakeScene):
    spacing = [1., 1., 1.]
    instruments = [dict(id='cusa', numbers=dict(defaultAmplitude=.5, defaultAspiration=.5,
                                               ultrasonicStrokeMm=.355, suctionDrawMm=.5))]
    label_table = [dict(label=1, properties=dict(fragmentationRelativeRate=.4)), dict(label=2, properties={})]

    def tool_shape(self, name):
        return dict(defaultAperture=0., flatTube=dict(outerRadius=1., innerRadius=.785))

    def swept_tool(self, name, start, end, prior, aperture):
        return self.posed_tool(name, end, aperture)


class StrokeGrid(FakeGrid):
    def __init__(self, centres, labels, detached):
        super().__init__(centres)
        self.labels, self.detached = labels, detached

    def owner(self, cell):
        return int(cell in self.detached)

    def material_class(self, cell):
        return self.material_classes.index('vessel' if self.labels[cell] == 2 else 'soft_tissue')

    def samples_inside(self, solid, names=None):
        cells = np.array([i for i in range(len(self.centres)) if not names or
                          self.material_classes[self.material_class(i)] in names], np.int64)
        return cells, np.ones(len(cells), dtype=np.uint64)


def _stroke(samples, mate=(100., 0., 0.), detached=(), **settings):
    scene = StrokeScene()
    world = FakeWorld(scene, dict(position=mate, quaternion=Q0))
    labels = np.array([label for _, label in samples])
    world.grid = StrokeGrid([np.asarray(p, float) for p, _ in samples], labels, detached)
    world.soft = world.contact = None
    return pc.choose_stroke(scene, world, 'right', labels, settings)


def test_native_stroke_uses_the_mouth_and_rim_and_excludes_a_displaced_body():
    result, why = _stroke([([0., 0., 62.], 1), ([0., 0., 65.], 1)], detached=(0,))
    assert why is None and result['tiltDeg'] == 0.
    assert result['firstMm'] == pytest.approx(5. - .5525)
    edge, _ = _stroke([([.9, 0., 65.], 1)])
    assert edge['firstMm'] == pytest.approx(5. - .3025)
    assert 'aspiration' in _stroke([([0., 0., 62.], 1)], aspiration=0.)[1]


def test_native_stroke_rejects_zero_rate_tissue_and_checks_the_whole_feed():
    assert 'vessel' in _stroke([([0., 0., 62.], 2), ([0., 0., 69.], 1)])[1]
    assert 'within reach' in _stroke([([0., 0., 90.], 1)])[1]
    assert 'retractor' in _stroke([([0., 0., 67.], 1)], mate=(0., 0., 65.))[1]
    tilted, why = _stroke([([1.5, 0., 70.], 1)])
    assert why is None and tilted['tiltDeg'] == 5.


def test_a_neighbour_must_clear_the_vessel_and_a_straight_stroke_stops_before_it():
    beside, _ = _stroke([([0., 0., 68.], 2), ([2., 0., 72.], 1)])
    assert beside['tiltDeg'] == 10.
    before, _ = _stroke([([0., 0., 68.], 2), ([0., 0., 63.], 1)])
    # The outer cap intersects the vessel on the last of 16 sweep intervals,
    # before the tip centre reaches its 8 - .05 mm limit.
    assert before['tiltDeg'] == 0. and before['travelMm'] == pytest.approx((8. - .05) * 15 / 16)
    assert 'vessel' in before['limit'] and before['firstMm'] < before['travelMm'] < 8. - .05
