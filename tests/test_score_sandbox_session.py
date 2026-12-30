"""The session scorer (``scripts/score_sandbox_session.py``) against answers known beforehand: rays through a plate, a hole
cut by hand, distances checked by the independent measure of ``test_physics_clearance``, the six classes of a target's
samples, and one tiny recorded cut traced in two parts. No patient data."""
from __future__ import annotations

import itertools
import json
import math
import pickle
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'scripts')]
import score_sandbox_session as S  # noqa: E402

FULL = np.uint64(0xFFFFFFFFFFFFFFFF)
CUSA = {'id': 'cusa', 'toolShape': {
    'parts': [{'a0': [0, 0, -40], 'a1': [0, 0, 0], 'b0': [0, 0, -12], 'b1': [0, 0, 0], 'radius': 1., 'role': 'shaft'},
              {'a0': [0, 0, -1], 'a1': [0, 0, 0], 'b0': [0, 0, -1], 'b1': [0, 0, 0], 'radius': 1., 'role': 'working'}],
    'flatTube': {'start': [0, 0, -12], 'end': [0, 0, 0], 'innerRadius': .785, 'outerRadius': 1.}}}
DOWN = [1., 0., 0., 0.]
NAMES = {1: 'Skin', 4: 'Bone', 6: 'Dura', 7: 'Cerebral cortex', 12: 'Tumour rim', 13: 'Vein'}


class Grid:
    def __init__(self, labels):
        self.rest = np.where(labels.ravel() > 0, FULL, np.uint64(0))
        self.now, self.owners = self.rest.copy(), {}

    def mask(self, cells):
        return self.now[cells]

    def rest_mask(self, cells):
        return self.rest[cells]

    def owner(self, cell):
        return self.owners.get(int(cell), 0)


class World:
    """The parts of a restored world that a State reads: a grid, hands, rigid poses; nothing deforms."""
    soft = contact = grasp = None

    def __init__(self, labels):
        self.grid, self.held, self.material, self.tools, self.poses = Grid(labels), 0, '', [], {}
        self.rigid = SimpleNamespace(state=lambda b: self.poses[b])

    def hands(self):
        return [dict(slot=slot, inserted=True, instrument=name, position=p, quaternion=q, jawOpeningMm=0., heldBody=self.held, heldMaterial=self.material) for slot, name, p, q in self.tools]


def build(labels, targets):
    """Anatomy, world of a small 1 mm identity grid; a target is ``{name: (point, cells)}`` of whole cells."""
    regions = [{'id': k, 'name': v, 'densityKgPerM3': 1000.} for k, v in NAMES.items()]
    case = {'targets': {n: {'rasMm': p, 'cells': {str(np.ravel_multi_index(c, labels.shape)): hex(int(FULL)) for c in cells}} for n, (p, cells) in targets.items()}}
    return S.Anatomy((labels, np.eye(4), regions, [CUSA, {'id': S.BLADE, 'toolShape': {'parts': [{'a0': [0, 0, -20], 'a1': [0, 0, 0], 'b0': [0, 0, 0], 'b1': [0, 0, 0], 'radius': 1.}]}}], {}, {'regions': [{'name': 'brain', 'labels': [7, 12]}]}), case), World(labels)


def head():
    """20 x 20 cells: bone at k 14..15, cortex at 11..12, a tumour cell under it at (10, 10, 10), tissue below."""
    labels = np.zeros((20, 20, 22), np.uint16)
    labels[:, :, 14:16], labels[:, :, 11:13], labels[:, :, 2:11] = 4, 7, 7
    labels[10, 10, 10] = 12
    return labels


def cell(labels, *ijk):
    return int(np.ravel_multi_index(ijk, labels.shape))


def view(target):
    return lambda half, step: S.View(target.point, [0, 0, -1], [0, 1, 0], half, step)


def test_a_target_is_seen_only_through_a_hole_and_each_lattice_counts_its_face():
    labels = head()
    a, w = build(labels, {'M': ([10., 10., 10.], [(10, 10, 10)])})
    m = a.targets['M']
    covered = S.visibility(S.State(w, a, {}), m, view(m), 3., S.Ledger())
    assert covered['visibleSamples'] == 0 and covered['firstInDisk'] == {'Bone': 1.}
    for k in (15, 14, 12, 11):
        w.grid.now[cell(labels, 10, 10, k)] = 0
    seen = S.visibility(S.State(w, a, {}), m, view(m), 3., S.Ledger())
    assert seen['visibleSamples'] == 16 and seen['range']['visibleSamples'] == [16, 16] and seen['visibleFraction'] == 16 / 64
    assert seen['exposedMm2'] == pytest.approx(1., abs=.14)      # one 1 mm face; the lattices disagree by their own pitch
    for sub in range(64):       # half of the cell over it back: half of the face
        if S.SUB[sub, 0] < 2:
            w.grid.now[cell(labels, 10, 10, 11)] |= S.BITS[sub]
    assert S.visibility(S.State(w, a, {}), m, view(m), 3., S.Ledger())['visibleSamples'] == 8
    w.tools = [('right', 'cusa', [10., 10., 13.], DOWN)]
    hidden = S.visibility(S.State(w, a, {}), m, view(m), 3., S.Ledger())
    assert hidden['visibleSamples'] == 0 and hidden['firstInDisk']['cusa'] == pytest.approx(1 / 9, abs=.01)


def test_a_quad_ends_at_its_edges_and_a_ray_at_one_depth_with_two_says_so():
    diamond = np.array([[[1., 0, 0], [0, 1, 0], [-1, 0, 0], [0, -1, 0]]])

    def meets(x, y):        # the ray half a step right of and above the middle
        look = S.View([x - .5, y - .5, 0.], [0, 0, -1], [0, 1, 0], .5, .5)
        return S.raster(look, diamond)[1].reshape(look.side, look.side)[2, 2] == 0
    assert meets(.5, .5) and meets(.99, 0.) and meets(0., -1.) and not meets(.51, .5) and not meets(.6, .45)       # 2 % of slack had let the fourth in
    look = S.View([0., 0., 0.], [0, 0, -1], [0, 1, 0], 1., .1)
    square = np.array([[-.5, -.5, 0], [.5, -.5, 0], [.5, .5, 0], [-.5, .5, 0]])
    two = np.stack([square + [.5, 0, 0], square - [.5, 0, 0]])
    middle = look.n * look.side + look.n
    for order in (slice(None), slice(None, None, -1)):        # the lower key owns the ray, in whatever order the faces come
        keys = np.array([7, 9])[order]
        _, face, ties = S.raster(look, two[order], keys)
        assert keys[face[middle]] == 7 and sorted(keys[ties[1][ties[0] == middle]].tolist()) == [7, 9]
    assert not (ties[0] == middle + 1).any()


def folded(w, shifts):
    """Cells of a flap (body 5) lie ``shifts`` from their place, as the start declares them."""
    def moved_samples(grid, a, b, reach):
        points, cells = [], []
        for c, shift in sorted(shifts.items()):
            for sub in range(64):
                p = np.array(np.unravel_index(c, w.shape)) + S.OFFSET[sub] + shift
                t = np.clip((p - a) @ np.subtract(b, a) / max(float(np.subtract(b, a) @ np.subtract(b, a)), 1e-12), 0, 1)
                if int(grid.now[c]) >> sub & 1 and np.linalg.norm(p - a - t * np.subtract(b, a)) <= reach:
                    points.append(p); cells.append(c)
        return np.array(points).reshape(-1, 3), np.array(cells, np.int64)
    w.contact = SimpleNamespace(moved_samples=moved_samples)
    w.grid.owners.update(dict.fromkeys(shifts, 5))


def test_a_folded_sample_hides_what_lies_behind_its_own_face_and_no_more():
    labels = np.zeros((20, 20, 22), np.uint16)
    labels[10, 10, 10] = labels[4, 4, 4] = 12
    labels[2, 2, 14] = 1
    a, w = build(labels, {'M': ([10., 10., 10.], [(10, 10, 10)])})
    w.shape, m, c = labels.shape, a.targets['M'], cell(labels, 2, 2, 14)
    w.grid.now[c] = S.BITS[0]                      # one sample of skin, folded over the middle of the target's face
    folded(w, {c: np.array([10., 10., 14.]) - a.rest(np.array([c]), [0])[0]})
    state = S.State(w, a, {})
    hits = S.Hits(state, S.Canvas(S.View(m.point, [0, 0, -1], [0, 1, 0], .25, .01), .5, 25.))
    middle = hits.view.n * hits.view.side + hits.view.n
    assert hits.what[middle] == hits.what[middle + 12] == 'folded Skin' and hits.label[middle] == -2
    assert hits.what[middle + 14] == 'Tumour rim'                       # 0.14 mm aside: past the face's edge at 0.125
    assert S.visibility(state, m, view(m), 3., S.Ledger())['firstInDisk']['folded Skin'] > 0
    tool = S.Tool(CUSA['toolShape'], [11.2, 10., 12.], DOWN)
    assert S.solid_contacts(state, tool)['folded Skin', 'shaft'][0] == pytest.approx(.075, abs=1e-6)      # to the cube's face, not a ball
    folded(w, {c: [30., 0., 0.]})            # laid down again elsewhere: read again
    assert S.State(w, a, {}).centre[a.slot[c]][0] == 32.
    w.contact = None                         # nobody says where the flap is
    lost = S.State(w, a, {})
    unknown = S.visibility(lost, m, view(m), 3., S.Ledger())
    assert lost.unplaced == 1 and not unknown['known'] and unknown['inSight'] is None and unknown['unknown']


def test_a_target_carried_aside_is_followed_and_one_out_of_the_head_is_not_in_sight():
    labels = np.zeros((75, 20, 22), np.uint16)
    labels[:20] = head()
    labels[:, :, 21] = 1          # skin over it all, cut away below
    a, w = build(labels, {'M': ([10., 10., 10.], [(10, 10, 10)])})
    m, c = a.targets['M'], cell(labels, 10, 10, 10)
    w.grid.owners[c] = 3
    w.grid.now[np.flatnonzero(labels.ravel() == 1)] = 0
    bodies = {3: {'restCentre': [10., 10., 10.]}}
    w.poses[3] = dict(position=[30., 10., 10.], quaternion=[0., 0., 0., 1.])
    far = S.visibility(S.State(w, a, bodies), m, view(m), 3., S.Ledger(), False)
    assert far['visibleSamples'] == 16 and far['known'] and far['inSight'] is True and far['halfWidthMm'] >= 20.6
    w.poses[3]['position'] = [60., 10., 10.]
    gone = S.visibility(S.State(w, a, bodies), m, view(m), 3., S.Ledger(), False)
    assert not gone['known'] and gone['inSight'] is None and 'aside' in gone['unknown'][0]
    w.poses[3]['position'] = [10., 10., 30.]       # over the crown, in the grip: seen, but no longer in the head
    w.tools, w.held = [('right', 'cusa', [10., 16., 60.], DOWN)], 3
    lifted = S.visibility(S.State(w, a, bodies), m, view(m), 3., S.Ledger(), False)
    assert lifted['visibleSamples'] == 0 and lifted['inSight'] is False and lifted['firstInDisk']['loose Tumour rim'] > 0


def test_shares_are_of_the_rays_of_their_own_lattice_and_a_doubtful_edge_leaves_sight_open():
    labels = head()
    a, w = build(labels, {'M': ([10., 10., 10.], [(10, 10, 10)])})
    m = a.targets['M']
    for k in (15, 14, 12, 11):
        w.grid.now[cell(labels, 10, 10, k)] = 0
    for sub in range(64):
        if S.SUB[sub, 0] < 2:
            w.grid.now[cell(labels, 10, 10, 11)] |= S.BITS[sub]
    seen = S.visibility(S.State(w, a, {}), m, view(m), 3., S.Ledger())
    assert len(seen['variants']) == 8
    for row in (seen, *seen['variants'].values()):
        assert row['firstInDisk']['Cerebral cortex'] == pytest.approx(row['cortexFirst'])        # 0.01715 against 0.01664 before
        assert row['range']['cortexFirst'][0] <= row['cortexFirst'] <= row['range']['cortexFirst'][1]
    assert seen['inSight'] is True and seen['range']['exposedMm2'][0] < seen['exposedMm2'] <= seen['range']['exposedMm2'][1]
    w.grid.now[cell(labels, 10, 10, 11)] = FULL
    slit = [s for s in range(64) if S.SUB[s, 0] == 1 and S.SUB[s, 1] == 1]       # a quarter-mm channel: some lattices miss its middle, none its face
    for s in slit:
        w.grid.now[cell(labels, 10, 10, 11)] &= ~S.BITS[s]
    channel = S.visibility(S.State(w, a, {}), m, view(m), 3., S.Ledger())
    assert channel['visibleSamples'] == 1 and channel['inSight'] is (True if channel['range']['visibleSamples'][0] else None)


class Soft:
    """The published tables of a soft region of 2 mm elements, one piece each, and the field they declare."""
    regions = ['brain']

    def __init__(self):
        self.u = {}

    def nodes(self, _):
        corner = np.stack(np.meshgrid(*[[0, 1]] * 3, indexing='ij'), -1).reshape(-1, 3)
        return dict(rest=np.concatenate([2. * (np.array(e) + corner) - .5 for e in self.u] or [np.zeros((0, 3))]), u=np.concatenate([*self.u.values(), np.zeros((0, 3))]))

    def pieces(self, _):
        return dict(nodes=np.arange(8 * len(self.u)).reshape(-1, 8), anchor=np.zeros(len(self.u)), samples=np.full(len(self.u), 512))

    def displacement_at(self, _, points):
        out = np.zeros_like(points)
        q = (points + .5) / 2.
        for e, u in self.u.items():
            here = (np.floor(q) == e).all(1)
            t = q[here] - e
            for k, c in enumerate(itertools.product((0, 1), repeat=3)):
                out[here] += np.prod(np.where(c, t, 1 - t), 1)[:, None] * u[k]
        return out


def test_a_view_carried_from_state_to_state_is_the_one_drawn_afresh():
    """Cuts, elements that move and come to rest, a piece that breaks off and drifts, a flap: the same digits either way."""
    rng, labels = np.random.default_rng(7), head()
    labels[9:12, 9:12, 9:11] = 12
    labels[2, 2, 14] = 1
    a, w = build(labels, {'M': ([10., 10., 10.], [(10, 10, 10), (10, 11, 10)])})
    w.soft, w.shape, m, ledger, bodies, last, kept = Soft(), labels.shape, a.targets['M'], S.Ledger(), {3: {'restCentre': [9., 9., 10.]}}, None, {}
    folded(w, {cell(labels, 2, 2, 14): [8., 7., 2.]})
    follow = S.Canvas.follow
    looks = {'down': view(m), 'aslant': lambda half, step: S.View(m.point, [.3, .1, -1], [0, 1, 0], half, step, name='aslant')}
    for step in range(12):
        for _ in range(rng.integers(0, 4)):
            c = cell(labels, *rng.integers((8, 8, 9), (13, 13, 16)))
            w.grid.now[c] &= np.uint64(rng.integers(0, 2 ** 63, dtype=np.uint64))
        for _ in range(rng.integers(0, 3)):
            w.soft.u[tuple(rng.integers((3, 3, 4), (7, 7, 7)).tolist())] = rng.normal(0, .3, (8, 3))
        if step % 4 == 3 and w.soft.u:
            w.soft.u.popitem()
        if step >= 5:
            w.grid.owners.update({cell(labels, 9, 9, k): 3 for k in (9, 10)})
            w.poses[3] = dict(position=[9. + .2 * (step // 2), 9., 10.5], quaternion=[0., 0., math.sin(step // 2 / 9), math.cos(step // 2 / 9)])
        w.tools = [('right', 'cusa', [10.5, 10., 12. + .3 * step], DOWN)]
        state, fresh = S.State(w, a, bodies, step, last=last), S.State(w, a, bodies, step)
        assert np.array_equal(state.centre, fresh.centre, equal_nan=True)
        for look in looks.values():
            assert S.visibility(state, m, look, 3., ledger, False, kept) == S.visibility(fresh, m, look, 3., ledger, False)
        if last is not None:
            touched = S.State(w, a, bodies, step, last=last).differs(last)
            assert len(touched) < 150
        last = state
    assert len(kept) == 2
    seen = []
    S.Canvas.follow = lambda self, some: seen.append(1) or follow(self, some)
    try:
        S.visibility(S.State(w, a, bodies, 12, last=last), m, looks['down'], 3., ledger, False, kept)
    finally:
        S.Canvas.follow = follow
    assert not seen            # nothing changed: no ray is followed again


def test_superior_is_up_unless_the_view_runs_along_it():
    m = SimpleNamespace(point=np.array([0., 0., 0.]))
    steep = S.route_view(m, [.02, 0., 1.], 1., 1.)       # 1.1 degrees off superior: superior still tells up
    assert np.allclose(steep.u, S.unit([-.02, 0., .0004]), atol=1e-6)
    assert np.allclose(S.route_view(m, [0., 0., 1.], 1., 1.).u, [0., 1., 0.])


def test_the_opening_is_measured_from_its_own_rim():
    labels = head()
    a, w = build(labels, {'M': ([10., 10., 10.], [(10, 10, 10)])})
    start = S.State(w, a, {}, rest=True)
    assert S.opening(S.State(w, a, {}), start, [10, 10, 15], [0, 0, -1], (4, 5), half=8.)['open'] is False
    for i in range(20):
        for j in range(20):
            for k in (14, 15):
                bits = np.uint64(0)
                for s in range(64):
                    x, y = i + S.OFFSET[s, 0], j + S.OFFSET[s, 1]
                    if math.hypot(x - 9., y - 10.) > 5.:
                        bits |= S.BITS[s]
                w.grid.now[cell(labels, i, j, k)] = bits
    hole = S.opening(S.State(w, a, {}), start, [10, 10, 15], [.1, 0, -1], (4, 5), half=8.)
    assert hole['areaMm2'] == pytest.approx(25 * math.pi, rel=.03) and hole['maxChordMm'] == pytest.approx(10., abs=.5)
    assert np.allclose(hole['inwardNormal'], [0, 0, -1], atol=1e-3) and np.allclose(hole['centreRasMm'], [9., 10., 15.5], atol=.15)
    assert not hole['clipped'] and hole['recessMm2'] == 0. and hole['clearMm2'] == pytest.approx(hole['areaMm2'])


def test_thinned_bone_is_no_opening_and_a_recess_beside_a_hole_is_told_apart():
    labels = head()
    a, w = build(labels, {'M': ([10., 10., 10.], [(10, 10, 10)])})
    start = S.State(w, a, {}, rest=True)
    for i, j in itertools.product(range(4, 9), repeat=2):         # 1 mm of 2 drilled away
        w.grid.now[cell(labels, i, j, 15)] = 0
    thin = S.opening(S.State(w, a, {}), start, [10, 10, 15], [0, 0, -1], (4, 5), half=8.)
    assert thin['open'] is False and thin['areaMm2'] == 0. and thin['recessMm2'] == pytest.approx(25., rel=.1)       # it had counted as 25 mm2 of opening
    for i, j in itertools.product(range(12, 15), repeat=2):         # and a small true hole beside the wider recess
        w.grid.now[cell(labels, i, j, 15)] = w.grid.now[cell(labels, i, j, 14)] = 0
    both_ = S.opening(S.State(w, a, {}), start, [10, 10, 15], [0, 0, -1], (4, 5), half=8.)
    assert both_['open'] and both_['clearMm2'] == pytest.approx(9., rel=.15) and np.allclose(both_['centreRasMm'][:2], [13., 13.], atol=.2)
    for j in (12, 13, 14):          # a ledge thinned at its edge is part of the rim, not of the way through
        w.grid.now[cell(labels, 11, j, 15)] = 0
    ledge = S.opening(S.State(w, a, {}), start, [10, 10, 15], [0, 0, -1], (4, 5), half=8.)
    assert ledge['clearMm2'] == pytest.approx(9., rel=.15) and ledge['recessMm2'] == pytest.approx(3., rel=.35)


def test_a_freed_plate_and_a_folded_flap_are_reported_where_they_lie():
    labels = np.zeros((20, 20, 22), np.uint16)
    labels[2:18, 2:18, 14] = 6
    labels[:, :, 2:11] = labels[10, 10, 16] = 12
    a, w = build(labels, {'M': ([10., 10., 10.], [(10, 10, 10)])})
    w.shape = labels.shape
    w.grid.now[[cell(labels, i, j, 14) for i, j in itertools.product(range(5, 15), (4, 14))] + [cell(labels, 14, j, 14) for j in range(4, 15)]] = 0
    folded(w, {cell(labels, i, j, 14): [4. - 2 * i, 0., 1.] for i, j in itertools.product(range(5, 14), range(5, 14))})       # turned over its low-i edge
    w.grid.owners[cell(labels, 10, 10, 16)] = 3
    w.poses[3] = dict(position=[10., 13., 20.], quaternion=[0., 0., 1., 0.])
    rows = S.laid(S.State(w, a, {3: {'restCentre': [10., 10., 16.]}}))
    flap = rows['flaps'][5]
    assert flap['tissue'] == ['Dura'] and flap['mm3'] == 81. and flap['hinge']['cells'] == 9 and np.allclose(flap['hinge']['centreRasMm'], [-1., 9., 15.])
    assert flap['seam']['cells'] == 9 + 2 * 9 - 2 and flap['highRasMm'][0] == -1.
    assert rows['pieces'][3]['movedMm'] == 5. and rows['pieces'][3]['turnedDeg'] == pytest.approx(180.) and rows['pieces'][3]['mm3'] == 1.


def test_contacts_agree_with_the_other_independent_distance_and_name_part_and_place():
    from test_physics_clearance import tool_overlap
    labels = np.zeros((11, 11, 40), np.uint16)
    labels[5, 5, 9], labels[6, 5, 18], labels[6, 5, 30], labels[5, 4, 9] = 12, 13, 4, 7
    a, w = build(labels, {'M': ([5., 5., 9.], [(5, 5, 9)])})
    w.tools = [('right', 'cusa', [5., 5., 9.45], DOWN)]
    state = S.State(w, a, {})
    mine = S.solid_contacts(state, state.instruments[0])
    other = tool_overlap(CUSA['toolShape'], [5., 5., 9.45], DOWN, labels, np.eye(4), reach_mm=1.5)
    other = {(NAMES[k], part): g for (k, part), g in other.items()}
    assert {k for k, v in mine.items() if v[0] < 1.4} == {k for k, v in other.items() if v < 1.4}
    for k, g in other.items():
        assert mine[k][0] == pytest.approx(g, abs=.09), k      # one samples to the cube's corner, the other to 1/16 mm short of it
        assert mine[k][0] <= mine[k][2] <= mine[k][0] + .125 * math.sqrt(3) + 1e-9
    report = S.checked(mine)
    assert report['limiting'] == 'mixed: shaft on Bone, shaft on Vein'       # what yields is named only when nothing stiff is touched
    w.grid.now[cell(labels, 6, 5, 18)] = w.grid.now[cell(labels, 6, 5, 30)] = 0
    assert S.checked(S.solid_contacts(S.State(w, a, {}), state.instruments[0]))['limiting'] == 'mixed: tip on Cerebral cortex, tip on Tumour rim'


def test_the_estimated_band_can_be_moved_or_left_out_at_a_recorded_pose():
    labels = np.zeros((11, 11, 40), np.uint16)
    labels[5, 5, 9], labels[7, 5, 18] = 12, 13
    a, w = build(labels, {'M': ([5., 5., 9.], [(5, 5, 9)])})
    w.tools = [('right', 'cusa', [5., 5., 9.45], DOWN)]
    state = S.State(w, a, {})
    tool = state.instruments[0]
    vein, band = ('Vein', 'shaft'), ('Vein (estimated band)', 'shaft')
    recorded = S.solid_contacts(state, tool)
    got = S.shifted_band(state, tool, 13, {'still': [0., 0., 0.], 'nearer': [-.5, 0., 0.], 'away': [9., 0., 0.], 'absent': None})
    assert got['still'][band] == pytest.approx(recorded[vein], abs=1e-9) and vein not in got['still']       # not moved: the same contact
    assert got['nearer'][band][0] == pytest.approx(recorded[vein][0] - .5, abs=.02)
    assert not {vein, band} & set(got['absent']) and got['away'] == got['absent'] and len(got['away']) == len(recorded) - 1
    assert S.checked(got['still'])['independent']


def test_a_line_is_measured_inside_the_estimated_vein_wherever_it_is_moved():
    labels = np.zeros((11, 11, 40), np.uint16)
    labels[5, 5, 9], labels[4:7, 5, 18:20] = 12, 13
    a, _ = build(labels, {'M': ([5., 5., 9.], [(5, 5, 9)])})
    line = lambda shift, top=(5., 5., 30.): S.through(a, 13, top, [5., 5., 9.], np.array(shift))  # noqa: E731
    assert line([0., 0., 0.]) == pytest.approx(2.) and line([1., 0., .3]) == pytest.approx(2.) and line([2., 0., 0.]) == 0.
    assert line([0., 0., 0.], (15.5, 5., 30.)) == 0. and line([4.5, 0., 0.], (15.5, 5., 30.)) == pytest.approx(2. * math.hypot(1., .5))       # aslant, half a mm a mm


def test_the_first_stop_of_a_feed_is_named_with_all_that_stopped_it_then():
    vein, bone, far = ('Vein', 'shaft'), ('Skull cortical bone', 'shaft'), (.8, [0, 0, 0], .9, [0, 0, 0])
    on = (.0, [0, 0, 0], .05, [0, 0, 0])
    soft = {('Cerebral cortex', 'tip'): on}
    rows = [(10, {vein: far, **soft}), (11, {vein: on, bone: on, **soft}), (12, {vein: on, ('Dura (assumed)', 'handle'): on})]
    assert S.onsets(rows, 10) == dict(firstStiffTick=11, firstStiff=['shaft on Skull cortical bone', 'shaft on Vein'], laterStiff=[[12, 'handle on Dura (assumed)']], touchedFromTheStart=False)
    assert S.onsets(rows[1:], 11)['touchedFromTheStart'] and S.onsets(rows[:1], 10)['firstStiffTick'] is None


@pytest.mark.parametrize('text', ['0', '-1', 'nan', 'inf'])
def test_a_stiffness_factor_is_finite_and_above_zero(text, capsys):
    with pytest.raises(SystemExit):
        S.main(['trace', 'r', 't', '--case', 'c', '--stiffness', text])
    assert 'above zero' in capsys.readouterr().err


def test_a_ray_meets_a_tool_at_the_same_place_whatever_its_length():
    tool = S.Tool({'parts': [{'a0': [0, 0, -40], 'a1': [0, 0, 0], 'b0': [0, 0, -5], 'b1': [0, 0, 0], 'radius': .5}]}, [0., 0., 0.], [0., 0., 0., 1.])
    eye, seen = np.array([100., 0., -5.]), []
    for z in (-41., -20., -4.8, -4., -2.):       # past one end, on the shaft, on the round end, past it by 0.5 and 2.5 mm
        d = np.array([[0., 0., z]]) - eye
        one = tool.rays(eye[None], d / np.linalg.norm(d))[0]
        assert tool.rays(eye[None], d / 100.)[0] * np.linalg.norm(d) / 100. == pytest.approx(one)      # as the camera's rays are
        seen.append(np.isfinite(one))
    assert seen == [False, True, True, False, False]


def both(a, w, bodies, ledger=None, tick=9):
    """The classes of target M and of the whole of label 12, which are the same samples in these small heads."""
    state = S.State(w, a, bodies, tick=tick)
    session = SimpleNamespace(a=a, ledger=ledger or S.Ledger())
    near, whole = S.material(session, state, a.targets['M']), S.whole_lesion(session, state)
    assert near['samples'] == whole['samples'] and near['balance'] == whole['balance'] == (sum(near['samples'].values()) == near['original'] and not any(near['recount'].values()))
    rim = S.by_tissue(session, state)['tissues']['Tumour rim']        # the cortex cut away round it here is in no ledger, and its row says so
    assert rim['samples'] == near['samples'] and rim['balance'] == near['balance']
    return {k: v for k, v in near['samples'].items() if v}, near


def test_every_original_sample_is_in_one_class_and_both_scales_add_up():
    labels = np.zeros((40, 40, 40), np.uint16)
    labels[4:36, 4:36, 4:20] = 7
    targets = [(20, 20, k) for k in (10, 12, 14, 16, 18)]
    for c in targets:
        labels[c] = 12
    a, w = build(labels, {'M': ([20., 20., 14.], targets)})
    g = w.grid
    assert both(a, w, {})[0] == {'attachedInside': 320}
    ring = [(i, j, 14) for i in (19, 20, 21) for j in (19, 20, 21) if (i, j) != (20, 20)] + [(20, 20, 13), (20, 20, 15)]
    for c in ring:      # cell 14 floats free of everything, though the engine has not freed it yet
        g.now[cell(labels, *c)] = 0
    for b, k, z in ((101, 12, 12.), (102, 16, 60.), (103, 18, 60.)):
        g.owners[cell(labels, 20, 20, k)] = b
        w.poses[b] = dict(position=[20., 20., z], quaternion=[0, 0, 0, 1.])
    w.held, w.tools = 103, [('right', 'cusa', [20., 20., 60.], DOWN)]
    g.now[cell(labels, 20, 20, 10)] = 0
    gone = [(5, cell(labels, 20, 20, 10) * 64 + s, 'aspiratedOut' if s < 60 else 'unresolved', 'x' if s < 60 else 'y') for s in range(64)]
    bodies = {b: {'restCentre': [20., 20., k]} for b, k in ((101, 12), (102, 16), (103, 18))}
    got, m = both(a, w, bodies, S.Ledger(gone, {102: [(7, True)]}))
    assert got == dict(looseInside=128, deliveredOutside=64, aspiratedOut=60, inTransit=64, unresolved=4)
    assert m['balance'] and m['unresolvedCauses'] == {'y': 4} and m['residual']['inside']['samples'] == 128 and m['residual']['inTransit']['samples'] == 64
    assert not both(a, w, bodies, S.Ledger(gone[1:], {102: [(7, True)]}))[1]['balance']                        # one was never booked
    twice = both(a, w, bodies, S.Ledger([gone[1], *gone[1:]], {102: [(7, True)]}))[1]
    assert twice['recount'] == dict(bookedTwice=1, goneButNotBooked=1, bookedButStillThere=0) and not twice['balance']      # the totals alone agree
    assert not both(a, w, bodies, S.Ledger([*gone, (6, cell(labels, 20, 20, 12) * 64, 'aspiratedOut', 'x')], {102: [(7, True)]}))[1]['balance']


def island():
    """The auditor's block: one tumour cell in the top of the tissue, cut free on every side."""
    labels = np.zeros((14, 14, 14), np.uint16)
    labels[2:12, 2:12, 1:8] = 7
    labels[7, 7, 7] = 12
    a, w = build(labels, {'M': ([7., 7., 7.], [(7, 7, 7)])})
    for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, -1)):
        w.grid.now[cell(labels, *np.add([7, 7, 7], d))] = 0
    return labels, a, w


def test_a_soft_piece_no_body_owns_is_loose_at_both_scales_and_in_transit_when_gripped():
    labels, a, w = island()
    assert both(a, w, {})[0] == {'looseInside': 64}
    only = np.flatnonzero(labels.ravel() == 7)
    w.grid.now[only] = 0        # the largest piece left is still not the mass it was part of
    assert both(a, w, {})[0] == {'looseInside': 64}
    w.tools = [('right', 'cusa', [7., 7., 7.6], DOWN)]
    assert both(a, w, {})[0] == {'looseInside': 64}
    w.material = 'Tumour rim'
    assert both(a, w, {})[0] == {'inTransit': 64}
    labels[1, 1, 12] = 12       # a fleck that was imaged apart is not a piece that came apart
    a, w = build(labels, {'M': ([7., 7., 7.], [(7, 7, 7), (1, 1, 12)])})
    assert both(a, w, {})[0] == {'attachedInside': 128}


@pytest.mark.parametrize('z, held, let_go, want', [
    (7.5, 9, None, 'inTransit'), (10., 9, None, 'inTransit'), (7., 9, None, 'inTransit'),
    (10., 0, (5, True), 'deliveredOutside'),
    (10., 0, None, 'unresolved'),               # outside, but no one saw it let go there
    (10., 0, (5, False), 'unresolved'),         # let go inside, drifted out
    (10., 0, (12, True), 'unresolved'),         # let go later than this state
    (7., 0, (5, True), 'looseInside'),          # fell back in
    (7.6, 0, (5, True), 'inTransit')])          # part in, part out: across the rim
def test_a_piece_is_delivered_only_whole_carried_out_let_go_outside_and_still_there(z, held, let_go, want):
    labels, a, w = island()
    w.grid.owners[cell(labels, 7, 7, 7)] = 9
    w.poses[9] = dict(position=[7., 7., z], quaternion=[0, 0, 0, 1.])
    w.held, w.tools = held, [('right', 'cusa', [7., 7., 7.], DOWN)]
    assert both(a, w, {9: {'restCentre': [7., 7., 7.]}}, S.Ledger(released={9: [let_go]} if let_go else {}))[0] == {want: 64}


def test_a_piece_without_a_pose_or_past_the_side_of_the_image_is_unresolved():
    labels, a, w = island()
    w.grid.owners[cell(labels, 7, 7, 7)] = 9
    assert both(a, w, {})[0] == {'unresolved': 64}
    w.poses[9] = dict(position=[30., 7., 7.], quaternion=[0, 0, 0, 1.])
    assert both(a, w, {9: {'restCentre': [7., 7., 7.]}}, S.Ledger(released={9: [(5, True)]}))[0] == {'unresolved': 64}


def keys(*subs):
    return np.array(subs, np.int64)


FRAG, EXTRACT, EDGE, NONE = (S.LAWS.index(n) for n in ('fragmentation', 'extract', 'sharpEdge', 'other'))


@pytest.mark.parametrize('events, taken, suction, held, want', [
    # the record's upright tick 6496: the aspirator took one sample and the engine cleared three
    ([(1, FRAG, 12, 1), (-1, NONE, 12, 3)], [2], 1, [0, 0], ['unresolved', 'unresolved', 'aspiratedOut', 'unresolved']),
    ([(1, FRAG, 12, 1), (-1, NONE, 12, 3)], None, 1, [0, 0], ['unresolved'] * 4),        # nothing says which one it was
    ([(1, FRAG, 12, 1), (-1, NONE, 12, 3)], [1, 2], 1, [0, 0], ['unresolved'] * 4),      # the second run took two: not this tick
    ([(1, FRAG, 12, 1), (-1, NONE, 12, 3)], [9], 1, [0, 0], ['unresolved'] * 4),         # it took one that did not leave
    ([(1, EXTRACT, 12, 1), (-1, NONE, 12, 3)], [3], 0, [0, 9], ['unresolved'] * 3 + ['deliveredOutside']),
    ([(1, EXTRACT, 12, 4)], None, 0, [0, 8], ['unresolved'] * 4),                         # not the piece that was held
    ([(1, FRAG, 12, 4)], None, 4, [0, 0], ['aspiratedOut'] * 4),
    ([(1, FRAG, 12, 4)], None, 3, [0, 0], ['unresolved'] * 4),                            # one of them did not pass the suction
    ([(0, EDGE, 12, 2), (1, FRAG, 12, 2)], None, 2, [0, 0], ['unresolved'] * 4),
    ([(1, EDGE, 12, 4)], None, 0, [0, 0], ['unresolved'] * 4),
    ([(-1, NONE, 12, 4)], None, 0, [0, 0], ['unresolved'] * 4)])
def test_a_sample_is_credited_out_once_by_its_own_identity(events, taken, suction, held, want):
    got = S.attribute(keys(0, 1, 2, 3), np.full(4, 12), np.full(4, 9), events, None if taken is None else keys(*taken), suction, held)
    assert [f for f, _ in got] == want
    assert sum(f in ('aspiratedOut', 'deliveredOutside') for f, _ in got) <= sum(n for h, _, _, n in events if h >= 0)


def test_outside_is_above_the_crown_and_not_a_hollow_in_the_head():
    labels = head()
    a, _ = build(labels, {'M': ([10., 10., 10.], [(10, 10, 10)])})
    assert a.outside(np.array([[10, 10, 13.], [10, 10, 17.], [40, 10, 5.], [10, 10, -3.]])).tolist() == [0, 1, -1, -1]


@pytest.mark.parametrize('pairs, half, want', [
    ([(10, 14), (10, 14)], 0., 'B LARGER'),
    ([(14, 10), (15, 10)], 0., 'A LARGER'),
    ([(10, 11), (10, 11)], 0., 'INCONCLUSIVE'),          # one sample is the floor, and must be passed
    ([(10, 14), (10, 9)], 0., 'INCONCLUSIVE'),           # the sign flips
    ([(10, 14), (10, 19)], 0., 'INCONCLUSIVE'),          # the repeats of B differ by more than A and B
    ([(0, 5), (3, 4)], 0., 'INCONCLUSIVE'),              # the reversed order differs by one sample
    ([(10, 14), (10, 14)], 1., 'INCONCLUSIVE'),          # both ranges added: 4 is not more than 4
    ([(10, 14)], 0., 'RAW OBSERVATION ONLY'),
    ([(10, 14), (10, None)], 0., 'INCONCLUSIVE'),
    ([(10, 14), (10, 14)], None, 'RAW OBSERVATION ONLY'),
    ([(None, 14), (10, 14)], 0., 'NOT MEASURED')])
def test_the_verdict_follows_the_protocol(pairs, half, want):
    ranges = [tuple(None if half is None or v is None else (v - half, v + half) for v in p) for p in pairs]
    assert S.verdict(1., pairs, ranges)['verdict'] == want


def test_the_ranges_of_repeats_the_short_repeats_and_events_count_too():
    tight = [((10, 10), (15, 15))] * 2
    assert S.verdict(1., [(10, 15)] * 2, tight)['verdict'] == 'B LARGER'
    assert S.verdict(1., [(10, 15)] * 2, [tight[0], ((10, 10), (0, 20))])['verdict'] == 'INCONCLUSIVE'       # a repeat known only to 20 samples
    assert S.verdict(1., [(10, 15)] * 2, [tight[0], (None, (15, 15))])['verdict'] == 'RAW OBSERVATION ONLY'
    assert S.verdict(1., [(10, 15)] * 2, tight, ([4], [15]))['verdict'] == 'INCONCLUSIVE'
    event = lambda *pairs, shorts=((), ()): S.verdict(0., list(pairs), [], shorts, event=True)['verdict']  # noqa: E731
    assert event((False, True), (False, True)) == 'ONLY IN B' and event((True, False), (True, False)) == 'ONLY IN A'
    assert event((False, True), (True, True)) == event((False, True), (None, True)) == event((False, True), (False, True), shorts=([True], [True])) == 'INCONCLUSIVE'
    assert event((True, True), (True, True)) == 'SAME IN EVERY RUN' and event((False, True)) == 'RAW OBSERVATION ONLY'


ORDER = itertools.count()


def scored(route, value, **changes):
    """The score file of one closed-loop run, as ``score`` writes it: M's net exit and a decisive-minute count."""
    n = next(ORDER)
    whole = dict(deliveredOutside=0, aspiratedOut=0, unresolved=0, inTransit=0)
    row = dict(unit='samples', floor=1., range=[value, value], event=False, primary=True, target='M')
    out = dict(route=route, notComparable=[], source=dict(scorerSha256='s', caseSha256='c', nativeSha256='n', recordingSha256=f'r{n}'),
               provenance=dict(recordingSha256=f'r{n}', episodeId=f'e{n}', logSha256=f'l{n}', finalDigest=f'd{n}', sceneDigest='scene', traceSchema=S.TRACE, controller={'seed': 1}, startSha256='intact',
                               startedAt=f'2027{n:04d}', brainYoungPa=[1000.], sceneButStiffnessSha256='x'),
               moments={'t0': dict(stateSha256=f't0 {route}', targets={'M': {'material': {'samples': whole}}}), '120 s': dict(stateSha256=f'120 {route}')},
               opening=dict(bone=dict(maxChordMm=30.)), scores=[dict(row, score='net', value=value, part='full'), dict(row, score='minute', value=value, part='decisive')])
    for path, v in changes.items():
        into = out
        *keys_, last = path.split('__')
        for k in keys_:
            into = into[k]
        into[last] = v
    return out


def study(tmp_path, change=None, bring=None):
    """Compares a complete valid study in which B takes 5 more, after ``change`` was made to its parts."""
    p = dict(a=scored('A', 10), b=scored('B', 15))
    p.update(rb=scored('B', 15, provenance__startSha256='t0 B'), ra=scored('A', 10, provenance__startSha256='t0 A'),
             sb=scored('B', 15, provenance__startSha256='120 B'), sa=scored('A', 10, provenance__startSha256='120 A'), chord=scored('B_chord', 15),
             **{f'm{r}{k}': scored(r, v, provenance__brainYoungPa=[1000. * k]) for r, v in (('A', 10), ('B', 15)) for k in (.5, 2.)})
    p['band'] = dict(trace=p['a']['source']['recordingSha256'], firstFeed=True)
    if change:
        change(p)
    at = {}
    for k, v in p.items():
        if v is not None:
            at[k] = str(tmp_path / f'{k}.json')
            S.write(at[k], v)
    at.update(bring(at) if bring else {})
    some = lambda flag, *names: [flag, *(at[n] for n in names if n in at)] if any(n in at for n in names) else []  # noqa: E731
    S.main(['compare', at['a'], at['b'], '--out', str(tmp_path / 'out.json'), *some('--repeat-a', 'ra'), *some('--repeat-b', 'rb', 'rb2'), *some('--short-a', 'sa'), *some('--short-b', 'sb'),
            *some('--chord', 'chord'), *some('--mechanics', *(k for k in p if k[0] == 'm')), *some('--band', 'band')])
    got = json.loads((tmp_path / 'out.json').read_text())
    return {r['score']: r['verdict'] for r in got['rows']}, got


def test_a_complete_valid_study_can_name_a_difference(tmp_path):
    rows, got = study(tmp_path)
    assert rows == {'net': 'B LARGER', 'minute': 'B LARGER'} and not got['reasons'] and not got['controlsMissing']


@pytest.mark.parametrize('bring', [lambda at: dict(ra=at['a'], rb=at['b']), lambda at: dict(ra=at['b'], rb=at['a']), lambda at: dict(rb=at['b'])])
def test_the_same_file_twice_is_never_a_repeat(tmp_path, bring):
    rows, got = study(tmp_path, bring=bring)
    assert set(rows.values()) == {'INCONCLUSIVE'} and got['overall'] == 'INCONCLUSIVE' and any('not a repeat' in w for w in got['reasons'])


def put(path, value):
    def change(p):
        *keys_, last = path.split('/')
        into = p
        for k in keys_:
            into = into[int(k)] if isinstance(into, list) else into[k]
        into[last] = value(p) if callable(value) else value
    return change


@pytest.mark.parametrize('change, says', [
    (put('ra/provenance/episodeId', lambda p: p['a']['provenance']['episodeId']), 'same session'),          # a copy under another name
    (put('ra/provenance/logSha256', lambda p: p['a']['provenance']['logSha256']), 'same command log'),
    (put('rb/provenance/recordingSha256', None), 'does not say'),
    (put('ra/notComparable', ['the session was reset']), 'was reset'),
    (put('rb/notComparable', ['the session has no state at 300 active seconds after t0']), 'no state at 300'),
    (put('b/source/nativeSha256', 'other'), 'engine build'), (put('ra/source/caseSha256', 'other'), 'the case'),
    (put('b/provenance/controller', {'seed': 2}), 'controller'), (put('b/provenance/controller', None), 'controller'),
    (put('ra/provenance/startSha256', 'elsewhere'), 'did not start from the state'),
    (put('b/provenance/startSha256', 'elsewhere'), 'did not start from the same state'),
    (put('ra/provenance/startedAt', '20270000'), 'B before A'), (put('b/route', 'A'), 'not two named routes'), (put('ra/route', 'B'), 'is of route B'),
    (put('rb2', lambda p: scored('B', 15, provenance__startSha256='t0 B')), 'not pairs'),
    (put('b/moments/t0/targets/M/material/samples/aspiratedOut', 9), 'not equally whole'),
    (put('b/moments/t0/targets/M/material/samples/unresolved', 1), 'not equally whole'),
    (put('chord', None), 'as wide as A'), (put('chord/opening/bone/maxChordMm', 31.5), 'not within 1 mm'), (put('mA2.0', None), '2 times as stiff'),
    (put('mB0.5/provenance/sceneButStiffnessSha256', 'other'), '0.5 times as stiff'), (put('mB0.5/scores/0/value', 5), 'with the control: brain 0.5'),
    (put('chord/scores/0/value', 9), 'with the control: chord'), (put('band', None), 'estimated vein')])
def test_a_missing_or_mismatched_part_of_the_study_names_no_winner(tmp_path, change, says):
    rows, got = study(tmp_path, change)
    row = next(r for r in got['rows'] if r['score'] == 'net')
    assert row['verdict'] == 'INCONCLUSIVE' and says in row['reason']


def test_the_decisive_minute_needs_its_own_repeats_and_no_repeats_leave_raw_numbers(tmp_path):
    rows, _ = study(tmp_path, put('sa', None))
    assert rows == {'net': 'B LARGER', 'minute': 'INCONCLUSIVE'}
    rows, got = study(tmp_path, lambda p: p.update({k: None for k in p if k not in 'ab'}))
    assert set(rows.values()) == {'RAW OBSERVATION ONLY'} and got['overall'].startswith('INCONCLUSIVE')


def test_what_is_written_keeps_every_digit(tmp_path):
    S.write(tmp_path / 'x', [.0625004, .0625, float('nan')])
    assert json.loads((tmp_path / 'x').read_text()) == [.0625004, .0625, None]


def ticks_of(n, tools, **columns):
    """A session of ``n`` ticks at rest: what the per-tick scores read, with some columns replaced."""
    c = dict(tick=np.arange(1, n + 1), position=np.zeros((n, 2, 3)), quaternion=np.tile(DOWN, (n, 2, 1)), inserted=np.ones((n, 2), bool), active=np.zeros((n, 2), bool),
             instrument=np.tile([tools.index(S.BLADE), tools.index('cusa')], (n, 1)), holding=np.zeros((n, 2), int), softN=np.zeros((n, 2, 3)), stopN=np.zeros((n, 2)),
             stiffN=np.full((n, 2), np.nan), stopBodies=np.zeros((n, 2, 4), int), contactN=np.zeros((n, 2, 3)), gap=np.full((n, 2, 1), np.nan),
             gapSample=np.zeros((n, 2, 1), int), centreGap=np.full((n, 2, 1), .1), touchN=np.zeros((n, 2, 1)), commandTurn=np.tile(DOWN, (n, 2, 1)))
    c.update(columns)
    c.setdefault('command', c['position'])
    trace = S.Trace('.')
    trace.columns, trace.tools = c, tools
    target = SimpleNamespace(name='M', point=np.array([0., 0., 0.]), key=np.arange(4))
    clock = S.Clock(SimpleNamespace(command=dict(rateHz=40., revision=n, log=[]), live_path=None))
    return SimpleNamespace(trace=trace, ledger=S.Ledger(), clock=clock, a=SimpleNamespace(targets={'M': target})), target


def order(tick, velocity=None, **goal):
    goal = {'slot': 'right', 'kind': 'steer', **({'velocityMmPerSecond': velocity} if velocity is not None else {}), **goal}
    return [tick, 0, {'command': 'setGoal', 'goal': goal}]


def fed(monkeypatch, position, log, push=None, **columns):
    """The feeds toward (0, 0, 0) down -z of an aspirator that went ``position`` under the orders ``log``; ``push`` N upward on it."""
    n = len(position)
    p, force = np.zeros((n, 2, 3)), np.zeros((n, 2, 3))
    p[:, 1] = position
    force[:, 1, 2] = 0. if push is None else push
    session, m = ticks_of(n, ['', S.BLADE, 'cusa'], position=p, contactN=force, **columns)
    session.command = {'log': log}
    session.attached = lambda tick, keys: np.ones(len(keys), bool)
    monkeypatch.setattr(S, 'stop_row', lambda _s, hand, a, b, force: dict(ticks=[a + 1, b + 1], opposingN=force))
    return session, m, S.feeds(session, m, 0, n, [0, 0, -1])


def test_a_feed_is_its_own_line_gap_and_stop(monkeypatch):
    n = 200
    z = np.interp(np.arange(n), [0, 20, 100, 199], [12., 12., 2., 2.])      # advances 10 mm in 2 s, then stands with a load
    gap = np.full((n, 2, 1), np.nan)
    gap[:, 1, 0] = z - 1.5
    down = [order(18, [0, 0, -5.])]
    line = np.stack([0 * z, 0 * z, z], 1)
    session, m, got = fed(monkeypatch, line, down, np.where(np.arange(n) >= 100, .5, 0.), gap=gap)
    assert len(got) == 1 and got[0]['straight'] and got[0]['advancedMm'] == pytest.approx(10.) and got[0]['reached'] is False
    assert got[0]['ticks'] == [19, n] and got[0]['minGapMm'] == .5 and got[0]['shortOfPlaceMm'] == 2.
    assert got[0]['stop'] == dict(ticks=[101, 120], opposingN=.5, afterSeconds=pytest.approx(2.55))
    tilted = S.feeds(session, m, 0, n, S.unit([.1, 0, -1]))[0]
    assert not tilted['straight'] and tilted['reached'] is None and 'failed alignment' in tilted['reason']        # 5.7 degrees off the wanted line
    c = session.trace.columns
    c['gap'][:, 1, 0] -= .3
    assert S.feeds(session, m, 0, n, [0, 0, -1])[0]['reached'] is None        # near, but the engine shows no force on it there
    c['touchN'][:, 1, 0] = .01
    assert S.feeds(session, m, 0, n, [0, 0, -1])[0]['reached'] is True
    c['centreGap'][:, 1, 0] = -.3
    assert S.feeds(session, m, 0, n, [0, 0, -1])[0]['reached'] is None        # run through it, not on it
    c['centreGap'][:, 1, 0] = .1
    session.attached = lambda tick, keys: np.zeros(len(keys), bool)
    assert S.feeds(session, m, 0, n, [0, 0, -1])[0]['reached'] is False       # a piece that had come loose


def test_a_feed_begins_with_its_order_and_a_blocked_or_a_free_one_is_told_apart(monkeypatch):
    still, down = np.zeros((40, 3)) + [0, 0, 5.], [order(0, [0, 0, -5.])]
    blocked = fed(monkeypatch, still, down, 1.)[2]
    assert len(blocked) == 1 and blocked[0]['advancedMm'] == 0. and blocked[0]['stop']['ticks'] == [1, 20]       # never moved: still an attempt
    assert fed(monkeypatch, still, down, 0.)[2][0]['stop'] is None                 # it lags its order, and nothing holds it
    assert fed(monkeypatch, still, down, -1.)[2][0]['stop'] is None                # pulled on, not pressed back
    assert fed(monkeypatch, still[:20], down, 1.)[2][0]['stop']                    # the last half second counts
    assert fed(monkeypatch, still[:19], down, 1.)[2][0]['stop'] is None
    let_go = [*down, [10, 0, {'command': 'cancelGoal', 'slot': 'right'}]]
    assert fed(monkeypatch, still, let_go, 1.)[2][0]['stop'] is None               # not sent forward any more
    for more, why in ((order(12, [0, 0, 5.]), 'withdrawal'), (order(12, [5., 0, 0]), 'redirection'), (order(12, [0, 0, -5.], apply=True), 'power'), (order(12, kind='exchange'), 'exchange')):
        got = fed(monkeypatch, still, [*down, more], 1.)[2]
        assert [f['ticks'] for f in got] == [[1, 12]] and got[0]['endedBy'] == why
    assert not fed(monkeypatch, still, [order(0, [0, 0, 5.])], 1.)[2]
    aside = still.copy()
    aside[6:, 0] = 4.
    near = dict(gap=np.full((40, 2, 1), .1), touchN=np.full((40, 2, 1), .01))
    got = fed(monkeypatch, aside, down, 0., **near)[2][0]
    assert not got['straight'] and got['reached'] is False and got['reachedOffTheLine'] is True        # touched it 4 mm off the line


def test_the_gap_of_the_working_face_is_that_of_a_ring_and_a_posed_cube():
    tool = S.Tool(CUSA['toolShape'], [0., 0., 0.], [0., 0., 0., 1.])
    face, axes = S.Face(tool), np.eye(3)
    same = lambda some: np.repeat(axes[None], len(some), 0)  # noqa: E731
    turn = math.pi / 24         # between two of the coarse points
    beside = np.array([[1.24 * math.cos(turn) + .125, 1.24 * math.sin(turn) + .125, 0.]])
    assert face.gap(np.zeros(3), axes, beside, axes, same)[0] == pytest.approx(.24, abs=.005)
    assert face.gap(np.zeros(3), axes, np.array([[0., 0., 0.]]), axes, same)[0] == pytest.approx(.785 - .125 * math.sqrt(2), abs=.005)      # the open mouth is not the face
    assert face.gap(np.zeros(3), axes, np.array([[.9, 0., .425], [.9, 0., 40.]]), axes, same) == (pytest.approx(.3, abs=.005), 0)
    longer = lambda some: np.repeat(np.diag([1., 1., 2.])[None], len(some), 0)  # noqa: E731
    assert face.gap(np.zeros(3), axes, np.array([[.9, 0., .425]]), axes, longer)[0] == pytest.approx(.175, abs=.005)         # stretched toward it
    assert face.gap(np.zeros(3), axes, np.array([[0., 0., 40.]]), axes, same)[0] == pytest.approx(39.88, abs=.05)            # far off is a number too


def test_contacts_are_measured_from_the_declared_parts_to_the_cubes():
    tool = S.Tool(CUSA['toolShape'], [0., 0., 0.], [0., 0., 0., 1.])
    at = lambda *p, frames=np.eye(3): [v[0] for v in S.cube_gaps(tool, np.array([p]), frames)]  # noqa: E731
    assert at(1.224, 0., -6.) == [pytest.approx(.099, abs=1e-3), 'shaft'] and at(1.224, 0., -.5)[1] == 'tip'
    diagonal = S.matrix([0., 0., math.sin(math.pi / 8), math.cos(math.pi / 8)])
    assert at(1.3, 0., -6., frames=diagonal)[0] == pytest.approx(.3 - .125 * math.sqrt(2), abs=1e-3)        # a loose piece turned 45 degrees
    blade = S.Tool({'parts': [{'a0': [0, 0, -5], 'a1': [0, 0, 0], 'b0': [0, 0, 0], 'b1': [0, 0, 0], 'radius': .5, 'role': 'working', 'form': 'paddle-strip'},
                              {'a0': [0, 0, -40], 'a1': [0, 0, 0], 'b0': [0, 0, -82], 'b1': [0, 0, 0], 'radius': .5, 'role': 'shaft', 'form': 'proximal-shank'},
                              {'a0': [0, 0, -82], 'a1': [0, 0, 0], 'b0': [0, 0, -180], 'b1': [0, 0, 0], 'radius': 4., 'role': 'shaft', 'form': 'flat-handle'}]}, [0., 0., 0.], [0., 0., 0., 1.])
    assert blade.part(np.array([[0., 1., -4.5], [0., 1., -60.], [0., 5., -120.]])).tolist() == ['tip', 'shaft', 'handle']


def paired(n=90, tilt=(30, 60), **columns):
    """A left blade left in place under 0.01 N and a right aspirator running on the target; both are moved by their own orders,
    and the aspirator leans 10 degrees over for 30 ticks."""
    q = np.tile(DOWN, (n, 2, 1)).astype(float)
    q[tilt[0]:tilt[1], 1] = [math.cos(math.radians(5)), 0., math.sin(math.radians(5)), 0.]
    p = np.zeros((n, 2, 3))
    p[:, 0, 0], p[:, 1, 1] = np.linspace(0, 1, n), np.linspace(0, .8, n)
    soft = np.zeros((n, 2, 3))
    soft[:, 0, 0] = .01
    session, m = ticks_of(n, ['', S.BLADE, 'cusa', 'placed', 'drill'], **{**dict(quaternion=q, position=p, softN=soft, gap=np.full((n, 2, 1), .1), touchN=np.full((n, 2, 1), .02),
                          holding=np.tile([3, 0], (n, 1)), active=np.tile([False, True], (n, 1))), **columns})
    session.command = {'log': [order(0, [0, 1., 0]), order(0, [1., 0, 0], slot='left')]}
    session.attached, session.ledger = lambda tick, keys: np.ones(len(keys), bool), S.Ledger([(50, 0, 'aspiratedOut', 'x')])
    look = S.View([0, 0, 0], [0, 0, -1], [0, 1, 0], 1., 1.)
    return session, S.room(session, m, look, [(0, n)], True), S.paired_work(session, m, look, 0, n), (m, look)


def test_room_counts_stays_beside_a_real_hold_with_no_stop_on_either_tool():
    session, held, _, (m, look) = paired()
    assert held['directions'] == 2 and held['qualifyingSeconds'] == pytest.approx(90 / 40)
    assert S.room(session, m, look, [(0, 9)], True)['qualifyingSeconds'] == 0.       # 9 ticks are not a quarter of a second
    alone = S.room(session, m, look, [(0, 90)], False)
    assert alone['directions'] is None and not alone['attempted']                    # never tried without the blade: not measured
    none, stop, code = np.zeros((90, 2), int), np.full((90, 2), np.nan), np.zeros((90, 2, 4), int)
    stop[:, 0], code[:, 0, 1] = 1., 5
    for change in (dict(stiffN=stop), dict(stopBodies=code)):       # the blade's own shaft is stopped, its force named or not
        got = paired(**change)[1]
        assert got['directions'] == 0 and got['attempted'] and got['secondsOnTargetAgainstAStop'] == pytest.approx(90 / 40)
    assert paired(holding=none)[1]['directions'] is None                             # it lies on tissue and holds nothing
    assert S.bins_between(dict(held, binsYawPitchDeg={'0,0': 1., '5,0': 1.}), held)['lost'] == ['5,0']


def test_live_paired_work_needs_the_aspirator_a_hold_a_stay_on_the_target_an_exit_in_it_and_both_hands():
    session, _, got, (m, look) = paired()
    assert got['live'] and got['bouts'][0]['work'][0]['ticks'] == [31, 60] and got['bouts'][0]['work'][0]['samplesOut'] == 1
    session.trace.columns['gapSample'][:] = 1
    again = lambda: S.paired_work(session, m, look, 0, 90)  # noqa: E731
    session.ledger = S.Ledger([(50, 0, 'unresolved', 'cleared by the engine')])
    session.attached = lambda tick, keys: np.array([k > 0 or tick < 50 for k in keys], bool)
    assert not again()['live']                                                       # a scrap the engine cleared is no work of the tool
    session.ledger = S.Ledger()
    assert again()['live'] and again()['bouts'][0]['work'][0]['samplesComeApart'] == 1       # cut loose, still in the grid
    n = 90
    drill, stop, still = np.tile([1, 4], (n, 1)), np.zeros((n, 2)), np.zeros((n, 2, 3))
    stop[:, 1] = 2.
    for change in (dict(instrument=drill), dict(stopN=stop), dict(holding=np.zeros((n, 2), int)), dict(gap=np.full((n, 2, 1), .4)), dict(active=np.zeros((n, 2), bool)),
                   dict(command=still), dict(position=still, command=paired()[0].trace.columns['command'])):
        assert not paired(**change)[2]['live']
    session = paired()[0]
    session.command = {'log': [order(0, [0, 1., 0]), order(20, [1., 0, 0], slot='left'), [20, 0, {'command': 'cancelGoal', 'slot': 'right'}]]}
    assert not S.paired_work(session, m, look, 0, 90)['live']                        # one hand after the other
    turn = np.tile(DOWN, (n, 2, 1)).astype(float)
    turn[:, 0] = [[math.cos(a / 2), 0., math.sin(a / 2), 0.] for a in np.radians(np.linspace(0, 8, n))]
    p = np.zeros((n, 2, 3))
    p[:, 1, 1] = np.linspace(0, .8, n)
    session = paired(tilt=(0, 0), position=p, command=p, quaternion=turn, commandTurn=turn)[0]
    session.command = {'log': [order(0, [0, 1., 0]), order(0, kind='move', slot='left', pose=dict(position=[0., 0, 0], quaternion=turn[-1, 0].tolist()))]}
    assert S.paired_work(session, m, look, 0, 90)['live']                            # the blade was only turned, 8 degrees


def test_newly_exposed_must_last_two_whole_seconds_and_leaves_none_out():
    def rows(counts, **change):
        return [{'second': k, 'M': {'route': dict(visibleSamples=v, known=True, range=dict(visibleSamples=[max(v - 2, 0), v + 1])) | (change.get(f's{k}') or {})}} for k, v in counts.items()]
    counts = {**dict.fromkeys(range(59, 182), 0), 59: 90, 60: 1, 61: 40, 62: 3, 63: 4, 181: 90}
    assert S.newly_exposed(rows(counts), 'M') == dict(samples=3, range=[1, 4])
    short = {k: v for k, v in counts.items() if k != 100}
    for broken in (rows(short), rows(counts, s100=dict(known=False))):       # before: the count, as if nothing were missing
        lost = S.newly_exposed(broken, 'M')
        assert lost['samples'] is None and lost['range'] is None and lost['seenAtLeast'] == 3
    assert S.newly_exposed(rows({59: 90}), 'M')['seenAtLeast'] is None


def clock_of(folder, times, paused=0., pauses=(), kind='native'):
    """The clock of a session whose tick k + 1 was done at ``times[k]`` seconds."""
    page = {'latency': {'episodes': [{'episodeId': 'e', 'native': [{'ticks': [{'revision': k + 1, 'endWall': t} for k, t in enumerate(times)]}]}]}} if kind == 'native' else (
        {'poses': [[1000. * t, 0, k + 1, 0, 0] for k, t in enumerate(times)]})
    (folder / 'session-trace.json').write_text(json.dumps(page))
    log = [[r, 0, {'command': c}] for r in pauses for c in ('pause', 'resume')]
    return S.Clock(SimpleNamespace(command=dict(rateHz=40., revision=len(times), episodeId='e', log=log, stats={'pausedWallSeconds': paused}), live_path=folder / 'live.json'))


def test_active_time_leaves_out_a_logged_pause_and_keeps_a_stall(tmp_path):
    times = [.025 * k + .5 * (k >= 6) + 2. * (k >= 10) for k in range(1, 16)]        # paused 0.5 s after tick 5, stalled 2 s after tick 9
    clock = clock_of(tmp_path, times, .5, [5])
    assert clock.seconds(15) - clock.seconds(1) == pytest.approx(2.35) and clock.pauses == [[5, .5]] and not clock.why
    assert clock.tick(300.) is None and clock.seconds(16) is None                    # nothing is known after the last tick
    assert clock.tick(.13) == 5 and clock.tick(1.9) == 9 and clock.slack(9) == 1      # the last completed state at a boundary
    assert clock_of(tmp_path, times, .5, []).why == ['0.5 s of pause that no command places']
    twice = [t + .3 * (k >= 13) for k, t in enumerate(times, 1)]
    assert [round(p[1], 6) for p in clock_of(tmp_path, twice, .8, [5, 12]).pauses] == [.5, .3]
    assert clock_of(tmp_path, times, 1.4, [5, 12]).why                               # the gaps there do not add up to that
    assert clock_of(tmp_path, times, .5, [5], 'page').why and S.Clock(SimpleNamespace(command=dict(rateHz=40., revision=80, log=[]), live_path=None)).why


def opened(monkeypatch, open_ticks, intact=True, lost=(), reviewed=True):
    """A session of 200 ticks whose dura is cut at tick 15, with anatomy in sight through it at ``open_ticks``."""
    session, _ = ticks_of(200, ['', S.BLADE, 'cusa'])
    labels = np.array([0, 6, 7])
    session.trace.journal, session.command = dict(tick=np.array([15]), cell=np.array([1])), {'episodeId': 'e'}
    session.a.labels, session.ledger = labels, S.Ledger([(t, 2 * 64, 'aspiratedOut', 'x') for t in lost])
    session.provenance, session.walk = lambda: {'intactStart': intact}, lambda ticks, see: [see(SimpleNamespace(tick=t, world=None)) for t in ticks]
    monkeypatch.setattr(S, 'State', lambda *_a, **_k: 'whole')
    monkeypatch.setattr(S, 'in_sight', lambda *_: lambda state: float(state.tick in open_ticks))
    return S.check_t0(session, 60, [0, 0, -1], [0, 0, 0], dict(episodeId='e', t0Tick=60, frameSha256='f', reviewer='r') if reviewed else None)


def test_t0_is_the_first_state_of_a_second_of_open_dura_before_any_work_on_the_brain(monkeypatch):
    held = set(range(60, 150))
    assert opened(monkeypatch, held) == dict(verified=True, reasons=[], openMm2={t: float(t in held) for t in (15, 35, 55, 59, *range(60, 101, 5))})
    for more, says in ((dict(intact=False), 'intact'), (dict(lost=[30]), '1 samples of brain'), (dict(reviewed=False), 'no reviewed frame')):
        got = opened(monkeypatch, held, **more)
        assert not got['verified'] and any(says in r for r in got['reasons'])
    assert 'already one tick before' in opened(monkeypatch, set(range(150)))['reasons'][0]
    assert 'for the second after' in opened(monkeypatch, held - {75})['reasons'][0]
    assert not opened(monkeypatch, held | {35})['reasons']        # a glimpse shorter than a second is not t0
    assert 'from tick' in ' '.join(opened(monkeypatch, held | set(range(15, 60)))['reasons'])


def test_windows_that_meet_share_no_tick():
    session, _ = ticks_of(40, ['', S.BLADE, 'cusa'], active=np.ones((40, 2), bool))
    parts = [S.hand_time(session, a, b)['poweredSeconds'] for a, b in ((0, 20), (20, 40), (0, 40))]
    assert parts == pytest.approx([.5, .5, 1.])


def record(folder, scrap=False):
    """A real, tiny native recording: the aspirator pressed 2.5 s into a block whose top holds the target. ``scrap``: a
    short spur on a thin neck beside the bore, which the cut frees and the engine clears."""
    from resectionlab import physics_world
    from test_physics_cutting import hands, tube_tool
    native = physics_world.module()
    labels = np.zeros((18, 18, 20), np.uint16)
    labels[3:15, 3:15, 3:13] = 7
    labels[8:10, 8:10, 11:13] = 12
    inputs = (labels, np.eye(4), [{'id': k, 'material': 'soft_tissue', 'name': NAMES[k], 'densityKgPerM3': 1040., 'fragmentationRelativeRate': .5,
                                   'fragmentationKind': float(k)} for k in (7, 12)], [{**tube_tool(), 'id': 'cusa'}],
              {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none', 'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64),
               'piaValues': np.zeros((0, 64), np.int8), 'startEmptied': np.zeros(0, np.int64), 'startCells': np.zeros(0, np.int64),
               'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}, None)
    left = {tuple(c): int(FULL) for c in np.argwhere(labels == 12)}
    if scrap:       # beside the target the block ends 2 mm lower, and two samples hang on the target's top edge just outside the bore
        cells = [int(np.ravel_multi_index((i, j, k), labels.shape)) for i in range(10, 15) for j in range(3, 15) for k in (11, 12)]
        left[9, 8, 12] = sum(1 << s for s, (i, j, k) in enumerate(S.SUB) if i < 3 or (k == 3 and j in (1, 2)))
        inputs[4].update(startEmptied=np.array(cells, np.int64), startCells=np.array([np.ravel_multi_index((9, 8, 12), labels.shape)], np.int64),
                         startMasks=np.array([left[9, 8, 12]], np.uint64), startRemovedByLabel={7: 64 * len(cells), 12: 14})
    scene = native.Scene(*inputs)
    given = hands(right=('cusa', (8.5, 8.5, 14.5)), parameters={'amplitude': .5})
    world = native.World(scene, given, 40.)
    (folder / 'baseline.bin').write_bytes(world.snapshot())
    log = []
    for tick in range(140):
        if tick in (0, 40):
            goal = {'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [0., 0., -5.], 'apply': tick == 40}
            log.append([tick, tick, {'command': 'setGoal', 'goal': goal}])
            world.set_goal(goal, tick)
        world.tick()
    (folder / 'final.bin').write_bytes(world.snapshot())
    with open(folder / 'scene.pkl', 'wb') as stream:
        pickle.dump(inputs, stream)
    (folder / 'recording.json').write_text(json.dumps(dict(hands=given, rateHz=40., sceneDigest=scene.digest, revision=140, finalDigest=world.digest(), log=log)))
    cells = {str(int(np.ravel_multi_index(c, labels.shape))): hex(m) for c, m in left.items()}
    case = folder / 'case.json'
    case.write_text(json.dumps(dict(targets={'M': dict(rasMm=[8.5, 8.5, 11.5], cells=cells, samples=sum(m.bit_count() for m in left.values()))}, routes={}, diskRadiusMm=1., momentsActiveSeconds={'equalEffort': 2.})))
    return (folder, case) if scrap else (folder, case, world)


@pytest.fixture(scope='module')
def recorded(tmp_path_factory):
    from resectionlab import physics_world
    if not physics_world.available():
        pytest.skip(f'native physics world unavailable: {physics_world.unavailable_reason()}')
    return record(tmp_path_factory.mktemp('recording'))


def refusals(folder, trace, case, args, tmp_path):
    """What the scorer must not open: another recording, moved samples, a gap in the ticks or states, a forged stress mark."""
    def tried(match, change, recording=folder, case=case, more=()):
        copy = tmp_path / f'copy{len(list(tmp_path.glob("copy*")))}'
        shutil.copytree(trace, copy)
        change(copy)
        with pytest.raises(SystemExit, match=match):
            S.main(['score', str(recording), str(copy), '--case', str(case), '--out', str(tmp_path / 'no.json'), *more])

    def meta(copy, **values):
        m = json.loads((copy / 'trace.json').read_text())
        (copy / 'trace.json').write_text(json.dumps({**m, **values}))
    nothing = lambda copy: None  # noqa: E731
    other = tmp_path / 'other'
    shutil.copytree(folder, other)
    record = json.loads((other / 'recording.json').read_text())
    (other / 'recording.json').write_text(json.dumps({**record, 'episodeId': 'another'}))
    tried('another recording', nothing, recording=other)
    moved = json.loads(case.read_text())
    moved['targets']['M']['rasMm'][0] += 10
    (tmp_path / 'moved.json').write_text(json.dumps(moved))
    tried('another targets', nothing, case=tmp_path / 'moved.json')
    replay = json.loads((trace / 'trace.json').read_text())['replay']
    tried('did not end on', lambda c: meta(c, replay={**replay, 'equal': False}))
    tried('did not end on', lambda c: meta(c, replay={**replay, 'equal': False}, stress={'stiffness': 1.}))
    tried('session-trace.v1', lambda c: meta(c, schema='resectionlab.session-trace.v1'))
    tried('no saved state at tick 50', lambda c: (c / 'states' / '000050.z').unlink())
    tried('not the one the replay ended on', lambda c: shutil.copy(c / 'states' / '000100.z', c / 'states' / '000140.z'))
    tried('missing or doubled ticks', lambda c: drop_row(next(c.glob('ticks-*.npz'))))
    tried('set by the schedule', nothing, more=['--moment', 'inspection=3'])
    (tmp_path / 'foreign.json').write_text(json.dumps({'sandboxSession': {'ends': [{'episodeId': 'x'}]}}))
    tried('record is of episode x', nothing, more=['--session', str(tmp_path / 'foreign.json')])


def drop_row(path):
    rows = dict(np.load(path))
    np.savez(path, **{k: np.delete(v, 7, 0) for k, v in rows.items()})


def test_a_recorded_cut_is_traced_in_parts_and_scored(recorded, tmp_path, capsys):
    folder, case, world = recorded
    trace, args = tmp_path / 'trace', ['--case', str(case)]
    parts = 0
    while not (json.loads((trace / 'trace.json').read_text())['done'] if (trace / 'trace.json').exists() else False):
        assert S.main(['trace', str(folder), str(trace), *args, '--every', '50', '--max-seconds', '0']) == 0
        parts += 1
    assert parts == 3 and json.loads((trace / 'trace.json').read_text())['replay']['equal']
    whole = tmp_path / 'whole'
    assert S.main(['trace', str(folder), str(whole), *args, '--every', '50']) == 0
    one, two = (S.Session(folder, t, json.loads(case.read_text())).ledger for t in (trace, whole))
    assert len(one.key) == len(set(one.key.tolist())) and np.array_equal(one.key, two.key) and np.array_equal(one.fate, two.fate)
    out = tmp_path / 'score.json'
    assert S.main(['score', str(folder), str(trace), *args, '--out', str(out), '--moment', 'middle=48', '--t0-tick', '20']) == 0
    got = json.loads(out.read_text())
    end = got['moments']['inspection']
    taken = world.cutting.ledger()
    m = end['targets']['M']['material']
    assert m['balance'] and m['samples']['aspiratedOut'] == taken['removedByLabel'][12] > 100 and m['samples']['unresolved'] == 0
    assert end['wholeLesion']['balance'] and end['wholeLesion']['samples'] == m['samples']
    assert sum(end['lossBefore']['samples'].values()) == sum(taken['removedByLabel'].values()) and set(end['lossBefore']['byLaw']) == {'fragmentation'}
    assert 0 < got['moments']['middle']['targets']['M']['material']['samples']['aspiratedOut'] < m['samples']['aspiratedOut']
    assert all(r['value'] is None and any('t0 is not verified' in w for w in r['withheld']) for r in got['scores']) and got['scores']
    session = S.Session(folder, trace, json.loads(case.read_text()))
    assert session.trace.columns['active'][:, 1].tolist() == [t > 40 for t in session.trace.columns['tick']]      # powered by its apply steps alone
    session.clock = S.Clock(session)
    assert S.hand_time(session, 0, 140)['poweredSeconds'] == pytest.approx(2.5)
    assert got['reach']['M']['minGapMm'] == 0. and end['bed']['engineMm2'] is None
    assert end['targets']['M']['views']['common']['firstInDisk']['cusa'] > .9
    refusals(folder, whole, case, args, tmp_path)
    order = tmp_path / 'order.json'
    assert S.main(['stress-order', '--first', f'{trace}:50:100', '--second', f'{whole}:0:50', '--out', str(order)]) == 0
    assert all(r['equalsRecordedState'] for r in json.loads(order.read_text())['results'])
    with pytest.raises(SystemExit, match='no saved state at tick 90'):          # nothing to reproduce: it had passed
        S.main(['stress-order', '--first', f'{trace}:50:90', '--second', f'{whole}:0:50', '--out', str(order)])
    rows = session.replay.replay_once(folder, detail=False, start=(50, session.trace.snapshot(50)[1]), observe=lambda _w, tick, _r: tick >= 60)[0]
    assert [r['tick'] for r in rows] == list(range(51, 61)) and {r['phase'] for r in rows} == {'cut'}
    routed = tmp_path / 'routed.json'
    routed.write_text(json.dumps({**json.loads(case.read_text()), 'routes': {'A': dict(boneCentreRasMm=[8.5, 8.5, 16.], inwardNormal=[0., 0., -1.])}, 'bandLabel': 7, 'bandShiftsRasMm': {'up': [0., 0., 1.]}}))
    assert S.main(['score', str(folder), str(trace), '--case', str(routed), '--route', 'A', '--out', str(out), '--t0-tick', '20', '--series', '2']) == 0
    seconds = json.loads(out.read_text())['series']
    assert [r['tick'] for r in seconds] == [20, 60, 100] and len(seconds[0]['M']['common']['byLattice']) == 8 and seconds[0]['tools'] == {'right': 'cusa'}
    at = session.state(100)
    alone = S.visibility(at, session.a.targets['M'], S.views_of(session, session.a.targets['M'], json.loads(routed.read_text())['routes']['A'])['route'], 1., session.ledger)
    assert all(seconds[2]['M']['route'][k] == alone[k] for k in ('visibleSamples', 'exposedMm2', 'cortexFirst', 'range', 'inSight', 'firstInDisk'))
    band = tmp_path / 'band.json'
    assert S.main(['stress-band', str(folder), str(trace), '--case', str(routed), '--ticks', '60', '75', '--out', str(band)]) == 0
    swept = json.loads(band.read_text())
    assert swept['poses'] == 16 and not swept['firstFeed'] and swept['trace'] == got['source']['recordingSha256'] and set(swept['variants']) == {'as recorded', 'absent', 'up'}
    table = tmp_path / 'table.json'
    assert S.main(['compare', str(out), str(out), '--out', str(table)]) == 0
    assert {r['verdict'] for r in json.loads(table.read_text())['rows']} == {'NOT MEASURED'}


def test_what_a_tool_holds_is_the_piece_nearest_its_jaws_or_not_known():
    """Two free crumbs no body owns: the engine says only that the hand holds tissue."""
    labels = np.zeros((20, 20, 20), np.uint16)
    labels[5:15, 5:15, 2:6] = labels[8, 8, 6:11] = labels[8, 11, 6:11] = 12       # two stalks, cut through below their tips
    a, w = build(labels, {'M': ([8., 8., 10.], [(8, 8, 10)])})
    w.grid.now[[cell(labels, 8, j, k) for j in (8, 11) for k in range(6, 10)]] = 0
    ledger, tips = S.Ledger(), keys(cell(labels, 8, 8, 10) * 64, cell(labels, 8, 11, 10) * 64)

    def classes(p, material='soft_tissue'):
        w.tools, w.material = [('right', 'forceps', p, DOWN)], material
        return [S.CLASSES[k] for k in S.State(w, a, {}, tick=9).partition(ledger).of(tips)[0]]
    a.tools['forceps'] = dict(toolShape={'parts': [{'a0': [0, 0, -20], 'a1': [0, 0, 0], 'b0': [0, 0, 0], 'b1': [0, 0, 0], 'radius': .3, 'role': 'working'}]})
    assert classes([8., 8., 10.4]) == ['inTransit', 'looseInside'] and classes([8., 8., 10.4], '') == ['looseInside'] * 2
    assert classes([8., 9.5, 10.]) == ['looseInside'] * 2               # out of reach of either
    a.tools['forceps']['toolShape']['parts'][0]['radius'] = .8
    assert classes([8., 9.5, 10.]) == ['unresolved'] * 2                # as near to one as to the other


def carry(folder, finish):
    """A native recording of forceps that grip a loose chip, lift it past the rim of the block and extract it, or let it go there."""
    from resectionlab import physics_world
    from test_physics_contact import hands, pose
    from test_physics_grasp import CENTRE, coupon, jaws
    native, inputs = physics_world.module(), {}
    keep, native_scene = {}, native.Scene

    class Spy:
        Scene = staticmethod(lambda *x: keep.update(inputs=x) or native_scene(*x))
    import test_physics_grasp as grasp
    grasp.native, was = Spy, grasp.native
    try:
        scene = coupon(jaws(), loose='rigid')
    finally:
        grasp.native = was
    inputs = list(keep['inputs'])
    given = hands(right=('pair', [12.5, 12.5, 18.5], [1., 0., 0., 0.]))
    world = native.World(scene, given, 40.)
    world.contact.set_parameters(dict(autoRegion=False))
    world.soft.declare('block', CENTRE, (6., 6., 8.))
    chip = int(np.ravel_multi_index((14, 14, 20), (28, 28, 24)))
    world.rigid.make_body_from_cells(4, [chip], {2: 1100.})
    folder.mkdir()
    (folder / 'baseline.bin').write_bytes(world.snapshot())
    goals = {0: dict(kind='grasp', slot='right'), 4: dict(kind='move', slot='right', pose=pose([12.5, 12.5, 21.5]), speedMmPerSecond=15.), 20: dict(kind=finish, slot='right')}
    log = []
    for tick in range(30):
        if tick in goals:
            log.append([tick, tick, {'command': 'setGoal', 'goal': goals[tick]}])
            world.set_goal(goals[tick], tick)
        world.tick()
    (folder / 'final.bin').write_bytes(world.snapshot())
    with open(folder / 'scene.pkl', 'wb') as stream:
        pickle.dump([x if i != 2 else [{'name': {1: 'Cerebral cortex', 2: 'Tumour rim'}[r['id']], **r} for r in x] for i, x in enumerate(inputs)], stream)
    (folder / 'recording.json').write_text(json.dumps(dict(hands=given, rateHz=40., sceneDigest=scene.digest, revision=30, finalDigest=world.digest(), log=log)))
    case = folder / 'case.json'
    case.write_text(json.dumps(dict(targets={})))
    return folder, case


@pytest.mark.parametrize('finish', ['extract', 'release'])
def test_a_fragment_carried_out_by_forceps_is_in_one_class_at_every_step(finish, tmp_path, capsys):
    from resectionlab import physics_world
    if not physics_world.available():
        pytest.skip(f'native physics world unavailable: {physics_world.unavailable_reason()}')
    folder, case = carry(tmp_path / 'recording', finish)
    trace, out = tmp_path / 'trace', tmp_path / 'table.json'
    assert S.main(['trace', str(folder), str(trace), '--case', str(case), '--every', '10']) == 0
    assert S.main(['material', str(folder), str(trace), '--case', str(case), '--out', str(out), '--at', '0', '3', '7', '19', '29']) == 0
    got = json.loads(out.read_text())
    chip = [m['tissues']['Tumour rim']['samples'] for m in got['moments']]
    assert [next(k for k, v in c.items() if v and k != 'attachedInside') for c in chip] == ['looseInside', 'inTransit', 'inTransit', 'inTransit', 'deliveredOutside']
    assert all(sum(c.values()) == 128 and m['balance'] for c, m in zip(chip, got['moments']))           # 64 more of the tissue never moved
    assert got['moments'][0]['tissues']['Cerebral cortex']['samples']['attachedInside'] == got['moments'][-1]['tissues']['Cerebral cortex']['samplesAtTheStart']
    held = got['carried'][0]
    assert held['hand'] == 'right' and held['body'] == 4 and held['mm3ByTissue'] == {'Tumour rim': 1.}
    if finish == 'extract':
        assert got['carried'][1]['extractedAtTick'] == 21 and got['carried'][1]['mm3ByTissue'] == {'Tumour rim': 1.}
    else:
        assert held['wholeOutsideWhenLetGo'] is True and got['moments'][-1]['pieces'][0]['why'].startswith('let go outside')
    assert '| Tumour rim | 1 | 0 | 0 | 1 | 0 | 0 | 2 |' in capsys.readouterr().out


def test_a_piece_let_go_twice_is_judged_by_the_last_time_before_the_state():
    labels, a, w = island()
    w.grid.owners[cell(labels, 7, 7, 7)] = 9
    w.poses[9] = dict(position=[7., 7., 10.], quaternion=[0, 0, 0, 1.])
    body = {9: {'restCentre': [7., 7., 7.]}}
    for releases, want in (([(5, True), (30, False)], 'deliveredOutside'), ([(5, True), (8, False)], 'unresolved'), ([(5, False), (8, True)], 'deliveredOutside')):
        assert both(a, w, body, S.Ledger(released={9: releases}))[0] == {want: 64}


def test_a_tick_with_aspiration_and_clearing_names_each_sample(tmp_path):
    """A native tick in which the aspirator frees a scrap: what the second run says it took, against the engine's counts."""
    from resectionlab import physics_world
    if not physics_world.available():
        pytest.skip(f'native physics world unavailable: {physics_world.unavailable_reason()}')
    folder, case = record(tmp_path, scrap=True)
    trace = tmp_path / 'trace'
    assert S.main(['trace', str(folder), str(trace), '--case', str(case), '--every', '50']) == 0
    session = S.Session(folder, trace, json.loads(case.read_text()))
    loss = session.losses
    mixed = sorted(set(loss[loss[:, 1] < 0, 0]) & set(loss[loss[:, 1] >= 0, 0]))
    assert mixed and not session.ledger.undecided
    for t in mixed:
        here = session.ledger.tick == t
        out = int((session.ledger.fate[here] == S.CLASSES.index('aspiratedOut')).sum())
        assert 0 < out == loss[(loss[:, 0] == t) & (loss[:, 1] >= 0), 4].sum() < here.sum()
    ends = np.unique(session.ledger.key)
    assert len(ends) == len(session.ledger.key) == loss[:, 4].sum()
