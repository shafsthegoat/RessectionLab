"""Where a tool can physically work on the native world (physics_clearance, unit N3).

The geometry is pure (capsule gaps, orientations, the order of approaches). ``choose_site`` is exercised against a small stand-in for the
native scene and world, with one real-world check on the prepared Sandbox start when its local package exists.
"""
import math
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab import physics_clearance as pc, physics_episode
from resectionlab import reference_paths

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


def test_surface_direction_order_and_projected_distances_match_the_scalar_tests(monkeypatch):
    n = np.array([0., 0., 1.])
    rng = np.random.default_rng(87)
    for tilt in [0., .5 - 1.e-12, .5, .5 + 1.e-12, 6., 81.]:
        a = math.radians(tilt)
        previous = np.array([math.sin(a), 0., -math.cos(a)])
        outward = rng.normal(size=3)
        answers = []
        for flags in (frozenset(), frozenset({'bring-repeated-dots', 'bring-scalar-clip'})):
            monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', flags)
            directions = [(axis.tobytes(), angle, source) for axis, angle, source in pc.surface_axes(n, outward, previous)]
            clipped = [pc._segment_fraction(x) for x in np.array([-1.e-15, 0., 1.e-15, .3, 1., 1. + 1.e-15])]
            answers.append((directions, clipped))
        assert answers[0] == answers[1]


def test_standing_grid_skips_only_regions_that_cannot_reach_the_displacement_threshold(monkeypatch):
    geometry = SimpleNamespace(labels=np.arange(60).reshape(3, 4, 5) % 3, affine=np.eye(4))
    for distance in [0., .5 * pc.STANDING_MOVED_MM, .6 * pc.STANDING_MOVED_MM, 1.]:
        step = np.full((1, 3), distance)
        calls = []

        def displace(name, rest):
            calls.append(len(rest))
            return np.broadcast_to(step, rest.shape)

        soft = SimpleNamespace(regions=['sheet'], nodes=lambda name: {'u': step},
                               region_input=lambda name: {'labels': [1, 2]}, displacement_at=displace,
                               deformed=lambda name, points: points + step)
        world = SimpleNamespace(grid=object(), soft=soft)
        monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset())
        result = pc.StandingGrid.about(world, geometry, np.ones(3))
        assert bool(calls) == (distance > .5 * pc.STANDING_MOVED_MM)
        monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({'bring-standing-scan'}))
        expected = pc.StandingGrid.about(world, geometry, np.ones(3))
        if expected is None:
            assert result is None
        else:
            assert np.array_equal(result.moved, expected.moved)
            assert np.array_equal(result.posed, expected.posed)
            assert result.fine.keys() == expected.fine.keys()
            for cell in expected.fine:
                assert np.array_equal(result.fine[cell], expected.fine[cell])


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


@pytest.mark.parametrize('inserted', [False, True])
def test_sweeping_the_cheapest_way_first_gives_the_same_answer_with_fewer_sweeps(monkeypatch, inserted):
    """Random fields: which ways are open, and which lie behind a blocked direct line, drawn by chance. Equal costs are common (sites half a millimetre apart)."""
    rng, scene, mate = np.random.default_rng(12), FakeScene(), {'position': [40., 0., 0.], 'quaternion': pc.quaternion_about([0., 0., -1.]).tolist()}
    world, swept = FakeWorld(scene, mate, right_inserted=inserted), {'bring-site-order': 0, '': 0}
    for _ in range(60):
        sites = [_site(rng.uniform(-4., 4., 3)) for _ in range(rng.integers(1, 11))]
        seed, share = int(rng.integers(1 << 30)), rng.choice([0., .03, .2, .8])
        draw = lambda pose, salt: np.random.default_rng([seed, salt, *(int(v * 1e6) & 0xffffffff for v in pose['position'])]).random()
        monkeypatch.setattr(pc, 'approach_clearance', lambda scene, world, slot, instrument, pose, axis, others: (
            {'clear': True, 'minGapMm': 3. + draw(pose, 2), 'blocker': None, 'at': None} if draw(pose, 0) < share
            else {'clear': False, 'minGapMm': 0., 'blocker': 'wall %d' % (draw(pose, 2) * 3), 'at': 5.}))
        monkeypatch.setattr(pc, 'way_over', lambda scene, world, instrument, hand, pose, others: (
            ({'clear': True, 'minGapMm': 2.}, 0., False) if draw(pose, 1) < .5 else ({'clear': False, 'minGapMm': 0.}, 0., True)))
        found = {}
        for paths in swept:
            monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name == paths)
            chosen, tried, why = pc.choose_site(scene, world, 'right', sites, np.zeros(3), np.array([0., 0., 1.]), Q0)
            found[paths], swept[paths] = (chosen, why), swept[paths] + len(tried)
        assert found[''] == found['bring-site-order']
    assert swept[''] < swept['bring-site-order']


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


class ThinScene(FakeScene):
    def posed_tool(self, name, pose, aperture):
        row = super().posed_tool(name, pose, aperture)['capsules'][0]
        row[6] = .35
        row[1] += aperture / 2
        row[4] += aperture / 2
        return {'capsules': np.array([row])}


def test_thin_return_checks_the_actual_jaw_against_a_fold_between_steps(monkeypatch):
    # In the old test even a sample on the axis was only .35 mm deep against a .7 mm allowance.
    fold = np.array([[.75, 1., -2.]])
    contact = SimpleNamespace(moved_body_revision=2, moved_samples=lambda *_: (fold, [0]),
                              parameters=lambda: {'stiffToleranceMm': .05})
    world = SimpleNamespace(grid=FakeGrid([]), contact=contact)
    start = {'position': [0., 0., 0.], 'quaternion': Q0, 'jawOpeningMm': 2.}
    goal = {'position': [1.5, 0., 0.], 'quaternion': Q0}

    def route(hand):
        return pc.route_clearance(ThinScene(), world, 'thin', hand, goal, [])

    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({'bring-route-grid-allowance'}))
    assert route(start)['clear']
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset())
    assert route(dict(start, jawOpeningMm=0.))['clear']
    assert route(start)['blocker'] == pc.OPENING_ANATOMY


def test_a_thin_shaft_turning_in_place_cannot_cross_a_stiff_sample():
    # Midway through a quarter turn the shaft crosses this cell. Neither endpoint touches it.
    world = SimpleNamespace(grid=FakeGrid([np.array([-5., 0., -5.])]))
    start = {'position': [0., 0., 0.], 'quaternion': Q0}
    goal = dict(start, quaternion=[0., .5**.5, 0., .5**.5])
    assert not pc.route_clearance(ThinScene(), world, 'thin', start, goal, [])['clear']


def test_a_thin_tool_finishes_travel_before_a_long_turn():
    # At 15 mm/s and 30 deg/s the 1.5 mm move ends after 3 degrees. Halfway through the turn
    # the tool is at its final position, not .75 mm short of it.
    world = SimpleNamespace(grid=FakeGrid([np.array([-3.5, 0., -5.])]))
    start = {'position': [0., 0., 0.], 'quaternion': Q0}
    goal = {'position': [1.5, 0., 0.], 'quaternion': [0., .5**.5, 0., .5**.5]}
    result = pc.route_clearance(ThinScene(), world, 'thin', start, goal, [])
    assert not result['clear'] and result['at'] == pytest.approx(1.5)


def test_a_thin_tool_may_back_out_of_initial_stiff_contact():
    world = SimpleNamespace(grid=FakeGrid([np.array([-.2, 0., -1.])]))
    start = {'position': [0., 0., 0.], 'quaternion': Q0}
    goal = dict(start, position=[2., 0., 0.])
    assert pc.route_clearance(ThinScene(), world, 'thin', start, goal, [])['clear']
    assert not pc.route_clearance(ThinScene(), world, 'thin', goal, start, [])['clear']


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


# --- the stroke query of the Space key: the optimised path answers exactly as the reference path (unit Q1) -------------------------------

def _both_paths(monkeypatch, ask):
    """``ask()`` on the optimised path and on ``RESECTIONLAB_REFERENCE_PATHS=stroke-query-reference``."""
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset())
    new = ask()
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({'stroke-query-reference'}))
    old = ask()
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset())
    return new, old


def test_the_reference_path_is_the_original_stroke_query(monkeypatch):
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset({'stroke-query-reference'}))
    seen = []
    monkeypatch.setattr(pc, 'choose_stroke_reference', lambda *a, **k: seen.append(1) or ('reference', None))
    assert _stroke([([0., 0., 65.], 1)]) == ('reference', None) and seen


def test_the_stroke_query_answers_as_the_reference_on_the_situations_of_the_stroke_tests(monkeypatch):
    situations = [dict(samples=[([0., 0., 62.], 1), ([0., 0., 65.], 1)], detached=(0,)), dict(samples=[([.9, 0., 65.], 1)]),
                  dict(samples=[([0., 0., 62.], 2), ([0., 0., 69.], 1)]), dict(samples=[([0., 0., 90.], 1)]),
                  dict(samples=[([0., 0., 67.], 1)], mate=(0., 0., 65.)), dict(samples=[([1.5, 0., 70.], 1)]),
                  dict(samples=[([0., 0., 68.], 2), ([2., 0., 72.], 1)]), dict(samples=[([0., 0., 68.], 2), ([0., 0., 63.], 1)]),
                  dict(samples=[([0., 0., 62.], 1)], aspiration=0.)]
    for situation in situations:
        new, old = _both_paths(monkeypatch, lambda: _stroke(**situation))
        assert new == old and repr(new) == repr(old), situation


def test_the_stroke_query_answers_as_the_reference_on_random_fields_with_the_scene_tables_warm(monkeypatch):
    """One scene and grid for many queries (the tables of the scene fill up and are reused), fields of random retained samples, flaps,
    vessels, mates and settings: every answer, refusals included, is the reference's, number for number."""
    rng = np.random.default_rng(11)
    scene = StrokeScene()
    asked = {'stroke': 0, 'refused': 0}
    for trial in range(40):
        count = int(rng.integers(1, 40))
        centres = [np.array([rng.uniform(-2.5, 2.5), rng.uniform(-2.5, 2.5), rng.uniform(58., 88.)]) for _ in range(count)]
        labels = rng.integers(1, 3, size=count)
        detached = tuple(int(i) for i in rng.integers(0, count, size=int(rng.integers(0, 3))))
        mate = (float(rng.uniform(-30., 30.)), float(rng.uniform(-30., 30.)), float(rng.uniform(40., 120.))) if trial % 3 else (100., 0., 0.)
        world = FakeWorld(scene, dict(position=mate, quaternion=Q0))
        world.grid = StrokeGrid(centres, labels, detached)
        world.soft = world.contact = None
        settings = {'amplitude': float(rng.uniform(.1, 1.)), 'aspiration': float(rng.uniform(.1, 1.))}
        outward = None if trial % 2 else np.array([0., 0., 1.])
        new, old = _both_paths(monkeypatch, lambda: pc.choose_stroke(scene, world, 'right', labels, settings, outward))
        assert new == old and repr(new) == repr(old), trial
        asked['stroke' if new[0] else 'refused'] += 1
    assert asked['stroke'] > 3 and asked['refused'] > 3, asked


def _real_start_pair(tmp_path, monkeypatch):
    """The prepared PTNT_9458 start on a native episode: the optimised and the reference stroke query on the restored view world of each of
    several situations (at the standoff, on and off the axis, in three orientations, with a retractor in the other hand, in a cavity after
    cuts, against the rim)."""
    from resectionlab import physics_episode, physics_world
    from resectionlab.desktop_bridge import BridgeSession
    from sandbox_start import SANDBOX_START
    from test_surgical_episode_bridge import request, start, wait_for
    if not physics_world.available() or not SANDBOX_START.exists():
        pytest.skip('native physics world or the real prepared package absent (optional local data)')
    from resectionlab.surgical_exposure_geometry import PROPERTY as EXPOSURE
    session = BridgeSession(tmp_path)
    try:
        identity = request(session, 'loadCase', path=str(SANDBOX_START))['caseHash']
        reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resumeSavedState', practiceHistory='selected', retainBaseline=True)
        runner = physics_episode.NativeEpisodeRunner('q1-stroke-equality', real_time=True)
        thread, events, out = start(runner, session, identity, reply)
        wait_for(lambda: any(e['kind'] == 'started' for e in events) or 'error' in out, 120)
        assert 'error' not in out, out.get('error')
        outward = np.asarray(session.surgical_sessions[identity][1].scene.properties[EXPOSURE]['bodies']['dura']['outward'], float)

        def hands():
            return {h['slot']: h for h in runner._runner.frame()['hands']}

        def goal(**fields):
            seq = runner.post('setGoal', goal=fields)
            deadline = time.monotonic() + 25.
            while time.monotonic() < deadline and not any(e['kind'] == 'goal' and e['setSeq'] == seq for e in events):
                time.sleep(.01)
            if not any(e['kind'] == 'goal' and e['setSeq'] == seq for e in events):
                runner.post('cancelGoal', slot=fields['slot'])
                time.sleep(.3)

        compared = []

        def paused():
            runner.post('pauseEpisode')
            wait_for(lambda: runner._runner.paused, 30)

        def compare(label):
            """The native world's own answer, the Python one on a restored copy and the original, on the same paused state."""
            publication = runner._publication
            paused()
            try:
                for settings in ({'aspiration': .5, 'amplitude': .5}, {'aspiration': 1., 'amplitude': 1.}, {}, {'amplitude': 0.}):
                    for toward in (outward, None):
                        with publication.view_lock:
                            world = publication._restored_view_world()
                            fast = pc.choose_stroke(publication.scene, world, 'right', publication.engine.scene.labels, settings, toward)
                            old = pc.choose_stroke_reference(publication.scene, world, 'right', publication.engine.scene.labels, settings, toward)
                        live = pc.choose_stroke_native(runner._runner, 'right', settings, toward)
                        assert live is not None, (label, settings)
                        live = live[:2]
                        assert fast == old and repr(fast) == repr(old), (label, settings, fast, old)
                        assert live == old and repr(live) == repr(old), (label, settings, live, old)
                        compared.append((label, bool(old[0]), old[1]))
            finally:
                runner.post('resumeEpisode')
                wait_for(lambda: not runner._runner.paused, 30)

        h0 = hands()['right']
        p0, q0 = np.array(h0['position']), list(h0['quaternion'])
        a0 = pc.shaft_axis(q0)
        e1 = np.cross(a0, [0., 0., 1.])
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(a0, e1)
        cut = {'amplitude': 1., 'aspiration': .5}

        def move_to(position, quaternion=q0):
            goal(kind='move', slot='right', pose={'position': list(map(float, position)), 'quaternion': list(map(float, quaternion))}, speedMmPerSecond=15.)

        compare('standoff')
        move_to(p0 + a0 * 2.)
        compare('on the axis')
        move_to(p0 + e1 * 4. + a0 * 3.)
        compare('off the axis')
        lean = a0 * np.cos(np.radians(18.)) + e2 * np.sin(np.radians(18.))
        move_to(p0 + a0 * 3., pc.quaternion_about(lean / np.linalg.norm(lean), q0).tolist())
        compare('leaning')
        goal(kind='place', slot='right', pose={'position': list(map(float, p0 + e1 * 14. + a0 * 3.)), 'quaternion': list(map(float, q0))})
        compare('against the rim')
        move_to(p0 + a0 * 1.)
        goal(kind='activate', slot='right', parameters=cut)
        for _ in range(2):
            goal(kind='move', slot='right', apply=True, parameters=cut, speedMmPerSecond=1.,
                 pose={'position': list(map(float, np.array(hands()['right']['position']) + a0 * 2.)), 'quaternion': list(map(float, q0))})
        goal(kind='deactivate', slot='right')
        compare('in the cavity after cuts')
        goal(kind='exchange', slot='left', instrument='brain_retractor')
        # All but touching the cutter's shaft, out in the open: a tool change is refused a place inside anatomy or another instrument.
        # It stands within 0.4 mm of the cutter's shaft, the only distance found that still blocks its stroke: a change to either tool's shape shows here.
        beside = np.array(hands()['right']['position']) - a0 * 30. + e1 * 14.25
        goal(kind='place', slot='left', pose={'position': list(map(float, beside)), 'quaternion': list(map(float, pc.quaternion_about(a0, hands()['left']['quaternion'])))})
        compare('retractor in the other hand')
        move_to(p0 - a0 * 30.)
        compare('far above the tissue')
        goal(kind='withdraw', slot='right')
        compare('withdrawn')
        goal(kind='exchange', slot='right', instrument='dissector')
        goal(kind='place', slot='right', pose={'position': list(map(float, p0 + a0 * 1.)), 'quaternion': list(map(float, q0))})
        compare('a tool without an ultrasonic face')
        runner.post('stopEpisode')
        thread.join(60)
        return compared
    finally:
        session.close()


def test_the_stroke_query_answers_as_the_reference_on_the_real_prepared_start(tmp_path, monkeypatch):
    compared = _real_start_pair(tmp_path, monkeypatch)
    assert len(compared) == 10 * 8
    reasons = {why for _, ok, why in compared if not ok}
    assert any(ok for _, ok, _ in compared) and len(reasons) >= 5, reasons


def test_a_press_is_checked_and_powered_in_one_tick_or_refused_with_its_reason(tmp_path, monkeypatch):
    from resectionlab import physics_episode, physics_world
    from resectionlab.desktop_bridge import BridgeSession
    from sandbox_start import SANDBOX_START
    from test_surgical_episode_bridge import request, start, wait_for
    if not physics_world.available() or not SANDBOX_START.exists():
        pytest.skip('native physics world or the real prepared package absent (optional local data)')
    session, thread = BridgeSession(tmp_path), None
    try:
        identity = request(session, 'loadCase', path=str(SANDBOX_START))['caseHash']
        reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resumeSavedState', practiceHistory='selected', retainBaseline=True)
        runner = physics_episode.NativeEpisodeRunner('stroke-press', real_time=True)
        thread, events, out = start(runner, session, identity, reply)
        wait_for(lambda: any(e['kind'] == 'started' for e in events) or 'error' in out, 120)
        assert 'error' not in out, out.get('error')
        hand = lambda: next(h for h in runner._runner.frame()['hands'] if h['slot'] == 'right')  # noqa: E731
        ended = lambda seq: next((e for e in events if e['kind'] == 'goal' and e['setSeq'] == seq), None)  # noqa: E731
        rows = lambda seq: [(e['revision'], row) for e in events if e['kind'] == 'inputEffects' for row in e['effects'] if row['inputSeq'] == seq]  # noqa: E731
        press = {'kind': 'move', 'slot': 'right', 'apply': True, 'parameters': {'amplitude': 1., 'aspiration': .5}, 'speedMmPerSecond': 5.}
        # A clear stroke: the first tick after the press already moves the powered tool, along the line the world itself chose.
        initial = hand()
        axis, asked = pc.shaft_axis(initial['quaternion']), runner._runner.frame()['revision']
        seq = runner.post('setGoal', goal={**press, 'stroke': 'touch'})
        wait_for(lambda: rows(seq), 10)
        answers = lambda seq: [e['answer'] for e in events if e['kind'] == 'stroke' and e['inputSeq'] == seq]  # noqa: E731
        answer, = answers(seq)
        revision, row = rows(seq)[0]
        assert answer['status'] == 'stroke' and answer['clearance']['attempts'] <= 2
        assert row['status'] == 'accepted' and revision - asked <= 3
        assert 0. < answer['firstMm'] <= answer['travelMm']
        assert answer['tiltDeg'] == 0. and np.allclose(answer['start'], initial['position'])
        assert np.allclose(np.subtract(answer['end'], answer['start']), min(answer['travelMm'], answer['firstMm'] + .25) * np.array(answer['axis']))
        (ended_at, _, old), (moved_at, _, move) = runner._runner.command_log()[-2:]
        assert old['command'] == 'cancelGoal' and moved_at == ended_at, 'the check and the press share one tick boundary'
        logged = move['goal']
        assert list(logged['pose']['position']) == list(answer['end']), 'the log holds an ordinary move, which any replay takes'
        # A release sent right after a press is applied after it.
        runner.post('setGoal', goal={**press, 'stroke': 'feed'})
        runner.post('cancelGoal', slot='right')
        time.sleep(.3)
        still = hand()['position']
        time.sleep(.2)
        assert np.linalg.norm(np.subtract(hand()['position'], still)) < 1e-3
        # An answer the world cannot decide itself, and the reference path, take the original two steps: a restored copy, then an ordinary move.
        for name, stub in (('choose_stroke_native', lambda *a, **k: None), ('choose_stroke', pc.choose_stroke)):
            with monkeypatch.context() as patched:
                patched.setattr(pc, name, stub)
                if name == 'choose_stroke':
                    patched.setattr('resectionlab.reference_paths.REFERENCE_PATHS', frozenset({'stroke-query'}))
                seq = runner.post('setGoal', goal={**press, 'stroke': 'touch'})
                wait_for(lambda: rows(seq), 10)
            answer, = answers(seq)
            assert (answer['status'], answer['clearance']['path']) == ('stroke', 'restored') and rows(seq)[0][1]['status'] == 'accepted'
            move = [c for _, _, c in runner._runner.command_log() if c['command'] == 'setGoal'][-1]['goal']
            assert list(move['pose']['position']) == answer['end'] and move['apply'] is True
            runner.post('cancelGoal', slot='right')
        still = hand()['position']
        # Far above the tissue: nothing is powered or moved, and this input's own outcome says why.
        up = {'position': list(map(float, np.array(still) - axis * 30.)), 'quaternion': hand()['quaternion']}
        away = runner.post('setGoal', goal={'kind': 'move', 'slot': 'right', 'pose': up, 'speedMmPerSecond': 15.})
        wait_for(lambda: ended(away), 20)
        before = hand()['position']
        seq = runner.post('setGoal', goal={**press, 'stroke': 'feed'})
        wait_for(lambda: ended(seq), 10)
        assert ended(seq)['status'] == 'refused' and ended(seq)['reason'].startswith('NO_CLEAR_STROKE: ') and len(ended(seq)['reason']) > 30
        assert [row['status'] for _, row in rows(seq)] == ['refused'] and hand()['position'] == before
        with pytest.raises(ValueError, match='EPISODE_GOAL_INVALID: stroke'):
            runner.post('setGoal', goal={'kind': 'apply', 'slot': 'right', 'stroke': 'feed'})
    finally:
        if thread:
            runner.post('stopEpisode')
            thread.join(60)
        session.close()


# --- an independent check of what a posed tool is on (unit A1): the label grid and the tool's declared solid, no engine contact or query code -------
TIP_MM = 3.   # the working end: matter within this of the tip plane, along the shaft, is met by the tip; farther back by the shaft


def tool_overlap(shape, position, quaternion, labels, affine, *, displacement=None, excluded=(), extra=None, reach_mm=.25, sub=8):
    """``{(label, 'tip' | 'shaft'): gap}`` of the matter within ``reach_mm`` of the posed tool (mm, negative when the solid overlaps it).

    ``shape``: the declared tool shape (``parts``: capsules in tool coordinates, +z to the tip at the origin; ``flatTube``: the solid flat-ended
    cylinder of the CUSA). ``labels`` and ``affine``: the scene's grid, each cell a cube sampled ``sub`` times a side and moved by its row of
    ``displacement`` (``{cell: mm}``). ``excluded`` cells hold nothing (removed, or a flap folded away); ``extra`` ``(centres, labels)`` are the
    folded flaps where they lie now."""
    x, y, z, w = np.asarray(quaternion, float) / np.linalg.norm(quaternion)
    turn = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    position, affine = np.asarray(position, float), np.asarray(affine, float)
    parts = [(np.array(p['a0'], float), np.array(p['b0'], float), float(p['radius'])) for p in shape['parts']]
    flat = shape.get('flatTube')

    def gap(local):
        out = np.full(len(local), np.inf)
        for a, b, radius in parts:
            ab = b - a
            t = np.clip((local - a) @ ab / max(float(ab @ ab), 1e-12), 0., 1.)
            out = np.minimum(out, np.linalg.norm(local - a - t[:, None] * ab, axis=1) - radius)
        if flat:
            low, high, radius = flat['start'][2], flat['end'][2], flat['outerRadius']
            along = np.maximum(low - local[:, 2], local[:, 2] - high)
            across = np.hypot(local[:, 0], local[:, 1]) - radius
            out = np.minimum(out, np.where((along <= 0) & (across <= 0), np.maximum(along, across), np.hypot(along.clip(0), across.clip(0))))
        return out

    flat_labels = np.asarray(labels).ravel()
    cells = np.setdiff1d(np.flatnonzero(flat_labels), np.asarray(excluded, np.int64))
    centres = np.stack(np.unravel_index(cells, np.shape(labels)), axis=1) @ affine[:3, :3].T + affine[:3, 3]
    if displacement:
        centres = centres + np.array([displacement.get(int(c), (0., 0., 0.)) for c in cells])
    kinds = flat_labels[cells]
    if extra is not None and len(extra[0]):
        centres, kinds = np.concatenate([centres, np.asarray(extra[0], float)]), np.concatenate([kinds, np.asarray(extra[1])])
    half = float(np.linalg.norm(affine[:3, :3], axis=0).max()) * math.sqrt(3.) / 2.
    near = gap((centres - position) @ turn) <= reach_mm + half
    offsets = (np.stack(np.meshgrid(*[(np.arange(sub) + .5) / sub - .5] * 3, indexing='ij'), axis=-1).reshape(-1, 3)) @ affine[:3, :3].T
    found = {}
    for centre, label in zip(centres[near], kinds[near]):
        local = (centre + offsets - position) @ turn
        distance = gap(local)
        for part, chosen in (('tip', local[:, 2] >= -TIP_MM), ('shaft', local[:, 2] < -TIP_MM)):
            if chosen.any() and (smallest := float(distance[chosen].min())) <= reach_mm:
                found[(int(label), part)] = min(smallest, found.get((int(label), part), math.inf))
    return found


class CubeGrid:
    """The material grid of a small label array on a 1 mm identity grid: every labelled cell's 4 x 4 x 4 samples; label n is class n - 1."""
    material_classes = ('vessel', 'bone', 'soft_tissue')

    def __init__(self, labels):
        self.labels = labels

    def samples_inside(self, solid, names):
        a, ab = np.array(solid['a']), np.array(solid['b']) - np.array(solid['a'])
        cells, masks = np.flatnonzero(self.labels.ravel()), []
        offsets = np.array([[x, y, z] for x in range(4) for y in range(4) for z in range(4)]) / 4. - .375    # sample 16 x + 4 y + z
        for cell in cells:
            points = np.array(np.unravel_index(cell, self.labels.shape)) + offsets
            nearest = a + ab * np.clip((points - a) @ ab / max(float(ab @ ab), 1e-12), 0., 1.)[:, None]
            masks.append(sum(1 << int(i) for i in np.flatnonzero(np.linalg.norm(points - nearest, axis=1) <= solid['radius'])))
        return cells[np.array(masks) > 0], np.array([m for m in masks if m], dtype=np.uint64)

    def material_class(self, cell):
        return int(self.labels.ravel()[cell]) - 1


def test_the_touching_answer_names_the_tip_and_the_shaft_apart_and_counts_the_flat_tube():
    # A CUSA tip down -z at (5, 5, 9.7): the flat tube (12 mm, radius 1) is apart from the capsules. A voxel ahead of the tip, one beside the tube 8 mm up
    # (only the tube reaches it) and one beside the shaft capsule 20 mm up.
    labels = np.zeros((11, 11, 40), np.int16)
    labels[5, 5, 9], labels[6, 5, 18], labels[6, 5, 30] = 1, 2, 3
    geometry = SimpleNamespace(shape=labels.shape, affine=np.eye(4), labels=labels, regions=[{'id': i, 'name': n} for i, n in [(1, 'Vein'), (2, 'Bone'), (3, 'Scalp')]])

    class World(FakeWorld):
        grid = CubeGrid(labels)

        def hands(self):
            return [{'slot': 'right', 'inserted': True, 'instrument': 'cusa', 'position': [5., 5., 9.7], 'quaternion': [1., 0., 0., 0.]}]

        def posed_tool(self, slot):
            return {'capsules': [[5., 5., 50., 5., 5., 22., 1.], [5., 5., 10.7, 5., 5., 10.7, 1.]], 'flatTube': {'start': [5., 5., 21.7], 'end': [5., 5., 9.7], 'outerRadius': 1.}}

        grasp = None

    # A moved flap's posed cell at the tip is not listed: contact does not meet it, so it stops nothing.
    geometry._displaced_bodies = SimpleNamespace(samples_inside=lambda g, solid: (np.array([[5., 5., 10.]]), np.array([np.ravel_multi_index((6, 5, 18), labels.shape)])))
    found = pc.tool_contacts(None, geometry, World(None, None), 'right')
    assert {(c['what'], c['part']) for c in found} == {('Vein', 'tip'), ('Bone', 'shaft'), ('Scalp', 'shaft')}


def test_the_independent_overlap_check_reads_the_flat_tip_the_shaft_and_a_displaced_cell():
    # 1 mm grid, cell (i, j, k) centred at (i, j, k). The tool points down -z (tip toward smaller k) with its tip at (5, 5, 10).
    labels = np.zeros((11, 11, 30), np.int16)
    labels[5, 5, 9] = 1        # just ahead of the flat tip: its near face is 0.5 mm below the face
    labels[6, 5, 20] = 2       # beside the shaft, 10 mm behind the tip: the cell's near face is 0.5 mm from the axis, inside the 1 mm radius
    shape = {'parts': [{'a0': [0, 0, -40], 'b0': [0, 0, -12], 'radius': 1.}], 'flatTube': {'start': [0, 0, -12], 'end': [0, 0, 0], 'outerRadius': 1.}}
    down = [1., 0., 0., 0.]    # half a turn about x: tool +z is world -z
    at = lambda z, **kw: tool_overlap(shape, [5., 5., z], down, labels, np.eye(4), sub=16, **kw)
    found = at(10.)
    assert (1, 'tip') not in found and found[(2, 'shaft')] == pytest.approx(-.5, abs=.05)
    assert at(9.7)[(1, 'tip')] == pytest.approx(.2, abs=.05)   # 0.2 mm above the voxel's face at 9.5: within reach, not in
    assert at(9.4)[(1, 'tip')] < 0
    assert at(10., displacement={int(np.ravel_multi_index((5, 5, 9), labels.shape)): (0., 0., .4)})[(1, 'tip')] == pytest.approx(.1, abs=.05)
    assert (2, 'shaft') not in at(10., excluded=[int(np.ravel_multi_index((6, 5, 20), labels.shape))])
    assert at(10., extra=([[5., 5., 9.4]], [3]))[(3, 'tip')] == pytest.approx(.1, abs=.05)


def test_the_touching_query_and_the_independent_overlap_check_agree_on_clear_and_blocked_poses():
    # The same matter and the same CUSA solid, read by the engine's touching query (samples of the grid, the flat tube as a rounded capsule inside it)
    # and by ``tool_overlap`` (the labelled cubes against the declared solid). They may differ only in the query's contact skin, ``TOUCH_SKIN_MM``, by the
    # quarter millimetre between samples; the rounded rim of the flat face (0.4 mm at its corner) is met by no cell here.
    labels = np.zeros((11, 11, 40), np.int16)
    labels[5, 5, 9], labels[6, 5, 18], labels[6, 5, 30] = 1, 2, 3
    names = {1: 'Vein', 2: 'Bone', 3: 'Scalp'}
    geometry = SimpleNamespace(shape=labels.shape, affine=np.eye(4), labels=labels, regions=[{'id': i, 'name': n} for i, n in names.items()])
    shape = {'parts': [{'a0': [0, 0, -40], 'b0': [0, 0, -12], 'radius': 1.}], 'flatTube': {'start': [0, 0, -12], 'end': [0, 0, 0], 'outerRadius': 1.}}
    slack = .25

    class World(FakeWorld):
        grid, grasp = CubeGrid(labels), None

        def __init__(self, tip):
            self.tip = np.array(tip)

        def hands(self):
            return [{'slot': 'right', 'inserted': True, 'instrument': 'cusa', 'position': self.tip.tolist(), 'quaternion': [1., 0., 0., 0.]}]

        def posed_tool(self, slot):
            at = lambda up: (self.tip + [0., 0., up]).tolist()
            return {'capsules': [[*at(40.), *at(12.), 1.]], 'flatTube': {'start': at(12.), 'end': at(0.), 'outerRadius': 1.}}

    poses = {'clear': [2., 5., 12.], 'tip in': [5., 5., 9.2], 'shaft only': [5., 5., 12.5], 'shaft by the skin': [4.2, 5., 12.5]}
    met = {}
    for pose, tip in poses.items():
        query = {(c['what'], c['part']): c['depthMm'] for c in pc.tool_contacts(None, geometry, World(tip), 'right')}
        check = {(names[label], part): gap for (label, part), gap in
                 tool_overlap(shape, tip, [1., 0., 0., 0.], labels, np.eye(4), reach_mm=pc.TOUCH_SKIN_MM + slack, sub=16).items()}
        assert {key for key, gap in check.items() if gap <= pc.TOUCH_SKIN_MM - slack} <= set(query) <= set(check), pose
        for key, depth in query.items():
            assert depth == pytest.approx(-check[key], abs=slack), (pose, key)
        met[pose] = {key for key, depth in query.items() if depth > 0}
    assert met == {'clear': set(), 'tip in': {('Vein', 'tip'), ('Bone', 'shaft'), ('Scalp', 'shaft')},
                   'shaft only': {('Bone', 'shaft'), ('Scalp', 'shaft')}, 'shaft by the skin': set()}


class HoledPlate:
    """A 1 mm bone plate across z = 40..41 mm with a circular opening about the z axis, and a 1 mm sheet of soft tissue standing under it at
    x = 8..9 mm (y -20..20, z 15..35), as the grid's 4 x 4 x 4 samples."""
    material_classes = ('bone', 'soft_tissue')

    def __init__(self, radius, outer=45.):
        half = int(outer)
        self.shape = (2 * half, 2 * half, 41)
        affine = np.eye(4)
        affine[:3, 3] = [-half + .5, -half + .5, .5]
        labels = np.zeros(self.shape, int)
        centre = np.arange(2 * half) - half + .5
        rho = np.hypot(centre[:, None], centre[None, :])
        labels[..., 40][(rho > radius - 1.) & (rho < outer)] = 1
        labels[half + 8, half - 20:half + 20, 15:35] = 2
        self.geometry = SimpleNamespace(affine=affine, shape=self.shape, labels=labels,
                                        regions=[{'id': 1, 'name': 'bone plate'}, {'id': 2, 'name': 'brain sheet'}])
        offset = (np.arange(4) + .5) / 4 - .5
        cell = np.flatnonzero(labels)
        ijk = np.stack(np.unravel_index(cell, self.shape), axis=1)
        sub = np.stack(np.meshgrid(offset, offset, offset, indexing='ij'), axis=-1).reshape(64, 3)
        points = (ijk[:, None, :] + sub[None, :, :] + affine[:3, 3]).reshape(-1, 3)
        soft = np.repeat(labels.ravel()[cell], 64) == 2
        rho = np.hypot(points[:, 0], points[:, 1])
        keep = soft | ((rho >= radius) & (rho <= outer - 1.))
        self.points, self.cells, self.bits = points[keep], np.repeat(cell, 64)[keep], np.tile(np.arange(64), len(cell))[keep]
        self.classes = np.where(soft[keep], 'soft_tissue', 'bone')
        self.whole = {}
        for held, bit in zip(self.cells.tolist(), self.bits.tolist()):
            self.whole[held] = self.whole.get(held, 0) | 1 << bit

    def mask(self, cells):
        return np.array([self.whole.get(int(c), 0) for c in cells], np.uint64)

    def material_class(self, cell):
        return int(self.geometry.labels.ravel()[cell]) - 1

    def samples_inside(self, solid, names):
        a, b = np.asarray(solid['a']), np.asarray(solid['b'])
        ab = b - a
        t = np.clip((self.points - a) @ ab / float(ab @ ab), 0., 1.) if float(ab @ ab) > 1e-12 else np.zeros(len(self.points))
        inside = (np.linalg.norm(self.points - (a + ab * t[:, None]), axis=1) <= solid['radius']) & np.isin(self.classes, names)
        cells, first = np.unique(self.cells[inside], return_index=True)
        masks = np.bitwise_or.reduceat(np.uint64(1) << self.bits[inside].astype(np.uint64), first) if len(cells) else np.zeros(0, np.uint64)
        return cells, masks


class SheetRetracted:
    """A soft solver whose one region holds the sheet and has every node of it moved ``by`` mm along +x."""
    regions = ('sheet',)

    def __init__(self, by):
        self.by = np.array([by, 0., 0.])

    def active(self, region):
        return np.arange(90 * 90 * 41)

    def region_input(self, region):
        return {'labels': [2], 'cellsPerElement': 1}

    def nodes(self, region):
        return {'u': self.by[None]}

    def deformed(self, region, points):
        return points + self.by


def test_the_volume_of_surgical_freedom_through_a_circular_opening_is_the_known_cone():
    scene, plate = FakeScene(), HoledPlate(20.)
    far = {'position': [200., 0., 0.], 'quaternion': pc.quaternion_about([0., 0., -1.]).tolist()}
    world = FakeWorld(scene, far)
    world.grid = plate
    found = pc.surgical_freedom(scene, plate.geometry, world, 'right', 'cusa', [0., 0., 0.], [0., 0., -1.], tolerance_deg=.02)
    # The shaft (radius 1, tolerance ``ROUTE_PENETRATION_MM``) meets the upper inner edge of the rim: 20 cos(lean) - 40.875 sin(lean) = 1 - 0.7.
    edge = math.hypot(20., 40.875)
    lean = math.degrees(math.acos((1. - pc.ROUTE_PENETRATION_MM) / edge) - math.atan2(40.875, 20.))
    base = 10. * math.tan(math.radians(lean))                       # the base's circumradius at height 10
    volume = 8 / 2 * base ** 2 * math.sin(2 * math.pi / 8) * 10. / 3.   # the eight extrema make an octagon
    assert found['defined'] and found['volumeMm3'] == pytest.approx(volume, rel=.02)
    assert found['angleOfAttackDeg'] == {'reference': 'anterior', 'alongReference': pytest.approx(2 * lean, rel=.02),
                                         'acrossReference': pytest.approx(2 * lean, rel=.02)}
    assert [d['limit'] for d in found['directions']] == [[{'what': 'bone plate', 'part': 'shaft'}]] * 8

    # touch-free: the soft sheet on the +x side limits too, the hard reading does not feel it, and moving it aside gives the room back
    def touch_free():
        return pc.surgical_freedom(scene, plate.geometry, world, 'right', 'cusa', [0., 0., 0.], [0., 0., -1.], touch_free=True)

    clear = touch_free()
    assert clear['volumeMm3'] < .9 * found['volumeMm3']
    toward = {d['azimuthDeg']: d['limit'] for d in clear['directions']}            # azimuth 270 leans the handle toward +x, 90 away from it
    assert toward[270.] == [{'what': 'brain sheet', 'part': 'shaft'}] and toward[90.] == [{'what': 'bone plate', 'part': 'shaft'}]
    world.soft = SheetRetracted(12.)
    assert touch_free()['volumeMm3'] == pytest.approx(found['volumeMm3'], rel=.01)
    del world.soft

    # another instrument standing on the +x side takes that side's room and is named; the other side keeps the rim
    world.mate_pose = {'position': [6., 0., 25.], 'quaternion': pc.quaternion_about([0., 0., -1.]).tolist()}
    beside = pc.surgical_freedom(scene, plate.geometry, world, 'right', 'cusa', [0., 0., 0.], [0., 0., -1.])
    named = [d['azimuthDeg'] for d in beside['directions'] if any(m['what'].startswith('left instrument') for m in d['limit'])]
    assert named and beside['volumeMm3'] < found['volumeMm3']
    assert min(beside['directions'], key=lambda d: d['leanDeg'])['azimuthDeg'] in named

    # where the tool cannot stand on the target along the approach there is no cone, and what stands in the way is named
    under = pc.surgical_freedom(scene, plate.geometry, world, 'right', 'cusa', [25., 0., 0.], [0., 0., -1.])
    assert under == {'defined': False, 'blockedBy': [{'what': 'bone plate', 'part': 'shaft'}]}
    # the plate 1 to 2 mm behind the tip is met by the working end, whatever the length of the capsule that reaches it
    at_the_end = pc.surgical_freedom(scene, plate.geometry, world, 'right', 'cusa', [21., 0., 39.], [0., 0., -1.])
    assert at_the_end == {'defined': False, 'blockedBy': [{'what': 'bone plate', 'part': 'tip'}]}

    # a shaft thinner than the tolerance is still stopped by the rim, along its axis
    class Thin(FakeScene):
        def posed_tool(self, name, pose, aperture):
            rows = super().posed_tool(name, pose, aperture)['capsules']
            rows[:, 6] = .5
            return {'capsules': rows}

    world.mate_pose = far
    thin = pc.surgical_freedom(Thin(), plate.geometry, world, 'right', 'cusa', [0., 0., 0.], [0., 0., -1.], tolerance_deg=.02)
    through = math.degrees(math.acos(pc.FREEDOM_PROBE_MM / edge) - math.atan2(40.875, 20.))
    assert thin['angleOfAttackDeg']['alongReference'] == pytest.approx(2 * through, rel=.02)
    assert [d['limit'] for d in thin['directions']] == [[{'what': 'bone plate', 'part': 'shaft'}]] * 8


@pytest.mark.parametrize('by', [0., 12.])
def test_the_tissue_a_second_capsule_reaches_in_a_cell_the_first_already_asked_about_limits_the_room(by):
    scene, plate, target = FakeScene(), HoledPlate(20.), np.zeros(3)
    world = FakeWorld(scene, {'position': [200., 0., 0.], 'quaternion': pc.quaternion_about([0., 0., -1.]).tolist()})
    world.grid, world.soft = plate, SheetRetracted(by)
    sheet = plate.points[plate.classes == 'soft_tissue'] + [by, 0., 0.]

    def inside(points, a, b, radius):
        t = np.clip((points - a) @ (b - a) / float((b - a) @ (b - a)), 0., 1.)
        return points[np.linalg.norm(points - a - t[:, None] * (b - a), axis=1) <= radius]

    # the far face of the 1 mm sheet, then the near face of the same cells: the second capsule meets samples the first did not
    soft = pc._SoftNow(plate.geometry, world, target)
    for x in (8.9 + by, 8.1 + by):
        a, b = np.array([x, 0., 22.]), np.array([x, 0., 28.])
        points, cells = soft.samples_near(a, b, .4)
        met, there = np.unique(inside(points, a, b, .4), axis=0), np.unique(inside(sheet, a, b, .4), axis=0)
        assert len(points) == len(cells) and len(there) and met.shape == there.shape and np.allclose(met, there), x

    # so no lean is reported free where the shaft stands in the sheet deeper than the contact skin
    if not by:
        found = pc.surgical_freedom(scene, plate.geometry, world, 'right', 'cusa', target, [0., 0., -1.], touch_free=True)
        lean = math.radians(next(d['leanDeg'] for d in found['directions'] if d['azimuthDeg'] == 270.))
        axis = [-math.sin(lean), 0., -math.cos(lean)]                       # azimuth 270 leans the handle toward the sheet
        [row] = scene.posed_tool('cusa', {'position': target, 'quaternion': pc.quaternion_about(axis).tolist()}, 0.)['capsules']
        assert not len(inside(sheet, row[:3], row[3:6], row[6] - pc.TOUCH_SKIN_MM))


@pytest.mark.parametrize('by', [0., 2.5])
def test_the_working_space_reads_only_near_cells_and_answers_as_the_query_of_whole_capsules(monkeypatch, by):
    scene, plate = FakeScene(), HoledPlate(20.)
    world = FakeWorld(scene, {'position': [6., 0., 25.], 'quaternion': pc.quaternion_about([0., 0., -1.]).tolist()})
    world.grid, world.soft, read = plate, SheetRetracted(by), []
    places = [([0., 0., 0.], [0., 0., -1.]), ([4., -3., 10.], [.2, .1, -.97]), ([21., 0., 39.], [0., 0., -1.])]

    def answers(*names):
        monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset(names))
        return [pc.surgical_freedom(scene, plate.geometry, world, 'right', 'cusa', target, axis, touch_free=touch, azimuths=4, tolerance_deg=1.) for target, axis in places for touch in (False, True)]
    whole = answers('working-space-whole-capsules')
    mask = plate.mask
    monkeypatch.setattr(plate, 'samples_inside', lambda *a: pytest.fail('the grid was asked about a whole capsule'))
    monkeypatch.setattr(plate, 'mask', lambda cells: read.extend(cells) or mask(cells))
    assert answers() == whole and [a['defined'] for a in whole] == [True, True, True, True, False, False]
    assert 0 < len(set(read)) < .6 * len(plate.whole)


def test_a_working_space_measure_that_runs_long_or_fails_says_it_was_not_measured_and_changes_nothing_else(monkeypatch):
    scene, plate = FakeScene(), HoledPlate(20.)
    world = FakeWorld(scene, {'position': [200., 0., 0.], 'quaternion': pc.quaternion_about([0., 0., -1.]).tolist()})
    world.grid, world.restore = plate, lambda data: None
    publication = SimpleNamespace(view_lock=threading.Lock(), space_lock=threading.Lock(), space_world=world, scene=scene,
                                  engine=SimpleNamespace(scene=plate.geometry), runner=SimpleNamespace(snapshot=lambda: b''),
                                  _restored_view_world=lambda: world)
    publication._working_space = physics_episode._Publication._working_space.__get__(publication)
    monkeypatch.setattr(pc, 'tool_contacts', lambda *a: ['touched'])

    def ask(interrupted=lambda: False):
        return physics_episode._Publication.working_touching(publication, 'right', [0., 0., 0.], {'freedomAxis': [0., 0., -1.]}, interrupted)

    def not_measured(answer, why):
        assert answer['status'] == 'touching' and answer['contacts'] == ['touched']
        assert answer['freedom'] == answer['freedomTouchFree'] == {'defined': False, 'notMeasured': why}
        assert not publication.space_lock.locked() and not publication.view_lock.locked()

    limits, calls = pc._freedom_limits, []

    def slow(*arguments):
        calls.append(time.sleep(.05))
        return limits(*arguments)

    monkeypatch.setattr(pc, '_freedom_limits', slow)
    monkeypatch.setattr(physics_episode, 'WORKING_SPACE_BUDGET_S', .12)
    not_measured(ask(), 'budget')
    # given up at the pose check after the budget, in both readings, not after the few hundred a full measure takes
    assert len(calls) <= 8
    calls.clear()
    not_measured(ask(lambda: True), 'input')
    assert not calls

    with publication.space_lock:                       # a measure already under way
        answer = ask()
        assert answer['freedom'] == {'defined': False, 'notMeasured': 'busy'} and answer['contacts'] == ['touched']

    monkeypatch.setattr(pc, '_freedom_limits', lambda *a: 1 / 0)
    not_measured(ask(), 'failed')

    monkeypatch.setattr(pc, '_freedom_limits', limits)
    monkeypatch.setattr(physics_episode, 'WORKING_SPACE_BUDGET_S', 60.)
    assert ask()['freedom']['defined']                  # nothing was left behind by the ones given up


# --- a Bring's sweeps test the solid contact stops: the flat tube, and the stiff anatomy on the way to a registered site (W3) -------------------

def _ledge_world(ledge, start, heights=(10,)):
    """A bone floor (top at z = 3 mm) and bone ledges 1 mm thick over the cells ``ledge`` of x, from each of ``heights`` up, with a CUSA-shaped tool: the working
    sphere at the tip, a shaft that begins 12 mm behind it, the closed flat tube between them, which no capsule covers, and a handle 6 mm in radius from 75 mm behind.
    Returns ``(contact test module, scene, world)``."""
    import test_physics_contact as contact

    def labels(lab, m):
        lab[lab == 1] = 0
        lab[m:m + 30, m:m + 20, m:m + 3] = 2
        for z in heights:
            lab[m + ledge[0]:m + ledge[1], m:m + 20, m + z:m + z + 1] = 2
    part = lambda a, b, role, form, radius=1.: dict(a0=[0, 0, a], a1=[0, 0, 0], b0=[0, 0, b], b1=[0, 0, 0], radius=radius, role=role, form=form)   # noqa: E731
    shape = dict(profileId='flat', parts=[part(-60, -12, 'shaft', 'shaft'), part(-1, -1, 'working', 'flat-annular-tip'),
                                          part(-110, -75, 'shaft', 'ultrasonic-handpiece', 6.)], distalCount=2, minAperture=0.,
                 maxAperture=0., defaultAperture=0., flatTube=dict(start=[0, 0, -12], end=[0, 0, 0], innerRadius=.785, outerRadius=1., openBore=False))
    scene = contact.scene_of((30, 20, heights[-1] + 4), tools=[dict(id='flat', toolShape=shape, couplingForceCapN=10.)], shape_labels=labels)
    return contact, scene, contact.native.World(scene, contact.hands(right=('flat', start)))


def _go(contact, world, position, quaternion, place_at=None):
    """The ``move`` a Bring ends with, under contact (drawn out and placed at ``place_at`` first when given): how far short of ``position`` it stops, mm."""
    if place_at is not None:
        world.set_goal({'kind': 'withdraw', 'slot': 'right'})
        for _ in range(400):
            world.tick()
            if not world.hands()[1]['inserted']:
                break
        contact.place(world, 'right', place_at, quaternion)
        world.tick()
    contact.move(world, 'right', position, q=quaternion)
    for _ in range(200):
        world.tick()
    return float(np.linalg.norm(np.subtract(world.contact.hand('right')['position'], position)))


def _sweeps(monkeypatch, *names):
    """Select reference paths for the Python and the native sweeps alike."""
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', frozenset(names))
    monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', ','.join(names))


DOWNWARD = pc.quaternion_about([0., 0., -1.]).tolist()
UPWARD = np.array([0., 0., 1.])


@pytest.mark.parametrize('ledge, height, x', [(10, 10, 10.3), (14, 87, 12.)], ids=['tip', 'handle'])
def test_a_way_to_a_registered_site_under_a_ledge_leans_past_it_and_contact_completes_it(monkeypatch, ledge, height, x):
    contact, scene, world = _ledge_world((ledge, 30), (4., 10., 20.), (height,))
    site, start = _site([x, 10., 3.]), world.snapshot()

    def ask():
        world.restore(start)
        chosen, tried, why = pc.choose_site(scene, world, 'right', [site], np.array(site['site']), UPWARD, DOWNWARD)
        assert why is None
        axis = np.array(chosen['axis'])
        stand, q = np.array(chosen['site']) - axis * pc.STANDOFF_MM, pc.quaternion_about(axis, DOWNWARD).tolist()
        return chosen, tried, _go(contact, world, stand, q, stand - axis * 15.)
    _sweeps(monkeypatch, 'bring-capsules-only')
    chosen, _, short = ask()
    assert chosen['tiltDeg'] == 0. and short > 2.          # offered, and stopped on the ledge
    _sweeps(monkeypatch)
    chosen, tried, short = ask()
    assert chosen['tiltDeg'] == 10. and short < 1.
    assert tried[0]['tiltDeg'] == 0. and tried[0]['blocker'] == pc.OPENING_ANATOMY
    # Python's own steps, the reference and the fallback, take the same way
    _sweeps(monkeypatch, 'bring-clearance-python')
    world.restore(start)
    again, steps, _ = pc.choose_site(scene, world, 'right', [site], np.array(site['site']), UPWARD, DOWNWARD)
    assert again['axis'] == chosen['axis'] and [s['clear'] for s in steps] == [s['clear'] for s in tried]


def test_a_way_to_any_surface_whose_handle_alone_meets_bone_is_blocked_and_names_it(monkeypatch):
    _, scene, world = _ledge_world((14, 30), (4., 10., 20.), (87,))
    shape = tuple(scene.shape)
    geometry = SimpleNamespace(shape=shape, affine=np.asarray(scene.affine, float), labels=np.full(shape, 2), regions=[{'id': 2, 'name': 'bone'}])
    pose = {'position': [12., 10., 7.], 'quaternion': DOWNWARD}
    for soft in ('block', 'yield'):
        _sweeps(monkeypatch, 'bring-capsules-only')
        assert pc.surface_clearance(scene, geometry, world, 'flat', pose, [0., 0., -1.], [], soft=soft)['clear'] is True
        _sweeps(monkeypatch)
        found = pc.surface_clearance(scene, geometry, world, 'flat', pose, [0., 0., -1.], [], soft=soft)
        assert (found['clear'], found['blocker'], found['blockerClass']) == (False, 'bone', 'stiff')


def test_a_registered_site_no_way_reaches_stays_refused_and_says_what_is_in_the_way(monkeypatch):
    _, scene, world = _ledge_world((0, 30), (4., 10., 20.))
    _sweeps(monkeypatch)
    chosen, tried, why = pc.choose_site(scene, world, 'right', [_site([15., 10., 3.])], np.array([15., 10., 3.]), UPWARD, DOWNWARD)
    assert chosen is None and len(tried) == 25 and why == 'the way to every site near that point is blocked by the bone, vessel or dura of the opening'


def test_a_straight_way_that_only_the_flat_tube_meets_is_blocked_and_the_hand_comes_in_from_outside(monkeypatch):
    # the hand stands beside the ledge with its tip 3 mm below it: between the tip's sphere and the shaft only the tube meets the ledge on the way across
    contact, scene, world = _ledge_world((12, 14), (8., 10., 7.))
    site, start = _site([18., 10., 3.]), world.snapshot()
    stand = np.array([18., 10., 7.])

    def ask():
        world.restore(start)
        chosen, tried, why = pc.choose_site(scene, world, 'right', [site], np.array(site['site']), UPWARD, DOWNWARD)
        assert why is None and chosen['tiltDeg'] == 0.
        return chosen, tried[0]['direct'], _go(contact, world, stand, DOWNWARD, stand + [0., 0., 15.] if chosen['viaExterior'] else None)
    _sweeps(monkeypatch, 'bring-capsules-only')
    chosen, _, short = ask()
    assert chosen['viaExterior'] is False and short > 5.
    _sweeps(monkeypatch)
    chosen, direct, short = ask()
    assert chosen['viaExterior'] is True and direct['blocker'] == pc.OPENING_ANATOMY and short < .2


def test_the_flat_face_its_rim_and_the_join_of_the_tube_and_the_shaft_meet_another_tool():
    contact, scene, world = _ledge_world((0, 1), (10., 10., 20.))
    tool, nothing = scene.posed_tool('flat', {'position': [0., 0., 0.], 'quaternion': DOWNWARD}, 0.), SimpleNamespace(grid=None)
    rod = lambda x, z, radius: np.array([[x, -5., z, x, 5., z, radius]])   # noqa: E731  (across the tool, whose flat face is z = 0, beside its corner at x = 1)
    # .424 mm from the corner, 1.838 from the sphere behind the face; and 11.5 mm up, .04 mm from the wall, where the round ends of the tube and the shaft met
    for (x, z, radius), gap in (((1.3, -.3, .6), math.hypot(.3, .3) - .6), ((1.04, 11.5, .1), -.06)):
        assert pc.rows_gap(pc._tool_solid(tool), rod(x, z, radius)) == pytest.approx(gap, abs=.01)
        met = pc._freedom_limits(scene, None, nothing, 'flat', [0., 0., 0.], np.array([0., 0., -1.]), None, [('rod', rod(x, z, radius))])
        assert met == [{'what': 'rod', 'part': 'tip' if z < 3. else 'shaft'}]
        assert pc.rows_gap(pc._tool_solid(tool), rod(x + radius + 1., z, radius)) > 0.
    # a round end .1 mm into the face between its axis and its rim, .04 mm clear of the tube's round end and .03 of the rim
    blade = np.array([[.65, 0., -5., .65, 0., -.4, .5]])
    assert pc.rows_gap(pc._tool_solid(tool), blade) == pytest.approx(-.1, abs=.02)
    assert pc._freedom_limits(scene, None, nothing, 'flat', [0., 0., 0.], np.array([0., 0., -1.]), None, [('blade', blade)]) == [{'what': 'blade', 'part': 'tip'}]
    assert pc.rows_gap(pc._tool_solid(tool), blade - [0., 0., .12, 0., 0., .12, 0.]) > 0.
    # the other hand's flat tube, which none of its capsules covers, limits the working space where the tip stands .3 mm in it
    world = contact.native.World(scene, contact.hands(right=('flat', (10., 10., 60.)), left=('flat', (10., 10., 8.))))
    geometry = SimpleNamespace(shape=tuple(scene.shape), affine=np.asarray(scene.affine, float), labels=np.full(tuple(scene.shape), 2), regions=[{'id': 2, 'name': 'bone'}])
    found = pc.surgical_freedom(scene, geometry, world, 'right', 'flat', [9.3, 10., 14.], [1., 0., 0.])
    assert found == {'defined': False, 'blockedBy': [{'what': 'left instrument (flat)', 'part': 'tip'}]}


def test_the_python_and_the_native_sweep_read_the_same_depth_and_gap_with_the_tube_and_the_handle_and_without(monkeypatch):
    contact, scene, _ = _ledge_world((10, 30), (4., 10., 20.), (10, 86))
    rng, solid_only = np.random.default_rng(5), {'tube': 0, 'handle': 0}
    for trial in range(60):
        part, steep = ('tube', .6) if trial % 2 else ('handle', .08)      # an upright tool brings its handle to the upper ledge
        axis = np.array([rng.uniform(-steep, steep), rng.uniform(-steep, steep), -1.])
        q = pc.quaternion_about(axis / np.linalg.norm(axis))
        at = np.array([rng.uniform(6., 14.), rng.uniform(6., 14.), rng.uniform(3.2, 10.)])
        lean = np.array([rng.uniform(-.6, .6), rng.uniform(-.6, .6), -1.])
        world = contact.native.World(scene, contact.hands(right=('flat', at, q), left=('flat', at + rng.uniform(-4., 4., 3), pc.quaternion_about(lean / np.linalg.norm(lean)))))
        read = {}
        for names in ((), ('bring-capsules-only',)):
            _sweeps(monkeypatch, *names)
            rows = pc.tool_rows(scene, 'flat', {'position': at.tolist(), 'quaternion': q.tolist()})
            depth, gap = pc.anatomy_penetration(world, rows, at, distal_mm=pc.DISTAL_MM if names else math.inf), pc.rows_gap(rows, pc.other_tools(scene, world, 'right', pc._bring_solid)[0][1])
            native = world.way_query('right', tuple(at), tuple(pc.shaft_axis(q)), tuple(q), 0., .5, -1000., 20., .1, True, False)
            assert native['maxStiffMm'] == pytest.approx(depth, abs=1e-9) and native['minGapMm'] == pytest.approx(gap, abs=1e-9)
            read[names] = depth, gap
        assert read[()][0] >= read['bring-capsules-only',][0] and read[()][1] <= read['bring-capsules-only',][1]
        solid_only[part] += read[()][0] > pc.ROUTE_PENETRATION_MM >= read['bring-capsules-only',][0]
    assert min(solid_only.values()) > 3, solid_only        # places only the tube or only the handle reaches


# Two places of the 500 ways measured on the prepared start (RAS mm): the straight way stops 4 mm short on the folded dura at the first and on the vein at the second.
PREPARED_PLACES = ([17.4, 17.4, 89.3], [-.5, 14.3, 93.7])


def test_on_the_prepared_start_a_registered_site_is_offered_by_a_way_contact_completes(monkeypatch):
    import test_physics_contact as contact
    from resectionlab import desktop_bridge, physics_world
    engine, scene = contact._start('prepared')
    engine = engine.fork()
    hands = physics_world.hands_from_engine(engine)
    data, _ = physics_episode._edited_start(contact.native, scene, hands, 40., physics_world.moved_body_cells(engine), physics_episode._moved_bodies(engine))
    world = contact.native.World(scene, hands, 40.)
    world.restore(data)
    roll = world.hands()[1]['quaternion']
    session = SimpleNamespace(surgical_sessions={'case': (None, engine)})

    def bring(place):
        """How far short contact stops on the way Bring offers to the registered site at ``place``; the question leaves the world as it was."""
        world.restore(data)
        before = world.digest()

        def clearance(found, point, outward, slot, turn, *, surface=False, **_):
            assert not surface, 'no registered site is offered'
            chosen, tried, why = pc.choose_site(scene, world, slot, pc.sites_on_the_pointed_surface(point, found, outward), np.asarray(point, float), outward, turn)
            return {'status': 'refused', 'code': 'NO_CLEAR_APPROACH', 'reason': why} if chosen is None else {
                'status': 'site', 'site': chosen['site'], 'axis': chosen['axis'], 'normal': chosen['normal'], 'veins': chosen['veins'], 'clearance': {}}
        answer = desktop_bridge.sandbox_working_site(session, dict(caseHash='case', pointRasMm=place, slot='right', rollQuaternion=list(roll)), clearance)
        assert answer['status'] == 'site' and world.digest() == before
        stand, back = np.array(answer['standoffRasMm']), np.array(answer['approachRasUnit'])
        return _go(contact, world, stand, pc.quaternion_about(-back, roll).tolist(), stand + back * 30.)
    _sweeps(monkeypatch, 'bring-capsules-only')
    assert min(bring(place) for place in PREPARED_PLACES) > 3.
    _sweeps(monkeypatch)
    assert max(bring(place) for place in PREPARED_PLACES) < 1.5       # the distance the card calls arrived
