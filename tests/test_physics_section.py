"""A membrane's physical section is independent of the number of source cells."""
import math

import numpy as np
import pytest

from test_physics_cutting import coupon_scene, hands, native, occupancy, physics_world
from test_physics_soft import face_box


@pytest.fixture(autouse=True)
def every_reader_stays_on_the_material(monkeypatch):
    """The standing check. Whatever asks for the field of a cell with a section in a tick of this file (contact, grasp, stays, cutting,
    liquid, supports, loads), in what a tick publishes or in the penetration measure asks for it on the sheet's own material, never at a
    node or at the cell's centre."""
    class Watched(native.World):
        def tick(self):
            soft = self.soft
            if soft is None or not self.watched:
                return super().tick()
            soft.watch_reads(True)
            result = super().tick()
            self.publish(native.Publication(), self.ticks, True)
            self.soft_penetration_mm()
            reads = soft.reads
            soft.watch_reads(False)
            tally[0] += reads['count']
            assert reads['outsideMaterial'] == 0, reads
            return result
        watched = True
    tally = [0]
    monkeypatch.setattr(native, 'World', Watched)
    yield tally
    print('watched lookups in cells with a section', tally[0])


def section(t):
    return dict(revision=1, midSurface='local-label-midplane-v1', thicknessMm=t,
                evidence='ASSUMED', source='synthetic section coupon')


def layer(t, *, size=(7, 9, 1), slit=False, tools=(), start=None, pitch=1., declared=True,
          soft=True, properties=None, tied=(), tear=None):
    props = dict(section=section(t)) if declared else {}
    props.update(properties or {})
    inputs = {'regions': [dict(name='dura', labels=[1], youngPa=[70.e6], poissonRatio=.45,
                               cellsPerElement=1, tiedLabels=list(tied),
                               **(dict(tensileTearStrain=tear) if tear else {}))]} if soft else None
    sc = coupon_scene(props, size=size, plate=0, margin=4, tools=tools, spacing=pitch, soft=inputs)
    w = native.World(sc, start) if start else native.World(sc)
    if soft:
        w.contact.set_parameters({'autoRegion': False})
        mid = np.asarray(size) / 2.
        w.soft.declare('dura', mid, mid + 1.)
        w.soft.set_parameters({'workers': 2})
    if slit:
        # Through-slot cut with the same rest endpoints at every refinement.
        w.grid.clear_solid(dict(kind='box', centre=[3.5, 4.5, size[2]/2], axes=np.eye(3).tolist(),
                                half=[.5, 1.5, 2.]))
    return sc, w


@pytest.mark.parametrize('t', [.5, .68, .75, 1.])
@pytest.mark.parametrize('cells', [1, 2])
def test_section_volume_and_cut(t, cells):
    sc, w = layer(t, size=(7, 9, cells))
    old, _ = layer(t, size=(7, 9, cells), declared=False)
    assert sc.digest != old.digest
    assert w.grid.section_volumes()[1]['restMm3'] == pytest.approx(63*t, abs=1e-11)
    # A 1 x 3 mm box crosses both physical faces. Check the swept area independently of the bit count.
    removed = w.grid.clear_solid(dict(kind='box', centre=[3.5, 4.5, cells/2], axes=np.eye(3).tolist(),
                                      half=[.5, 1.5, 2.]))
    assert w.grid.removed_by_label()[1] > 0
    volumes = w.grid.section_volumes()[1]
    assert volumes['removedMm3'] == pytest.approx(3*t, abs=1.e-12)
    assert volumes['retainedMm3'] == pytest.approx(60*t, abs=1.e-11)
    if t == .68:
        assert w.grid.removed_by_label()[1] / 64 != pytest.approx(3*t)
    w.tick()
    copy = native.World(sc)
    copy.restore(w.snapshot())
    assert copy.digest() == w.digest()
    assert copy.grid.section_volumes() == w.grid.section_volumes()


def lift(t, slit, *, pitch=1., declared=True, cells=1, load=2.):
    size = (7., 9., cells) if slit else (3., 3., cells)
    _, w = layer(t, size=size, slit=slit, pitch=pitch, declared=declared)
    s = w.soft
    for key, (axis, side) in enumerate([(0, 0), (0, 1), (1, 0), (1, 1)] if slit else [(0, 0)], 1):
        centre, half = face_box(np.asarray(size)/pitch, axis, side, pitch)
        if axis == 1:
            half[0] -= .25*pitch
        s.set_dirichlet('dura', key, centre, half, (0., 0., 0.))
    x, y0 = (4., 3.) if slit else (3., 0.)
    # Equal area on the material face, including the actual section height.
    ny, nz = round(3./pitch), max(1, round(t/pitch))
    points = np.array([[x, y0+(j+.5)*3/ny, cells/2+((k+.5)/nz-.5)*t] for j in range(ny) for k in range(nz)])
    for i, p in enumerate(points, 10):
        s.set_load('dura', i, p, [0., 0., load/len(points)])
    w.tick()
    report = s.report('dura')
    assert report['converged'] and report['residual'] < 1.e-8
    return np.mean(s.displacement_at('dura', points)[:, 2])


UNDER = 'a supported 3 mm slit lifts 23 to 27 % less than the fine grid: 1.068 against 1.460 mm at .5 mm, .179 against .233 mm at 1 mm'


@pytest.mark.parametrize('slit, t', [(False, .5), (False, 1.),
                                     pytest.param(True, .5, marks=pytest.mark.xfail(strict=True, raises=AssertionError, reason=UNDER)),
                                     pytest.param(True, 1., marks=pytest.mark.xfail(strict=True, raises=AssertionError, reason=UNDER))])
def test_working_grid_lift(t, slit):
    fine = lift(t, slit, pitch=.25, declared=False, cells=t)
    result = lift(t, slit)
    print('section', t, 'slit', slit, 'lift', result, 'reference', fine)
    assert result == pytest.approx(fine, rel=.10)


HORIZONTAL = [math.sqrt(.5), 0., math.sqrt(.5), 0.]  # local tips +X, opening +Z


def tool(name, aperture, **numbers):
    from resectionlab import surgical_tool_profiles as profiles
    return dict(id=name, toolShape=physics_world.tool_shape_input(profiles.PROFILE_INDEX[name],
                                                                default_aperture=aperture), **numbers)


@pytest.mark.parametrize('t', [.50, .68])
@pytest.mark.parametrize('offset, cap, part', [(0., 2., True), (2., 2., False), (0., .01, False)])
def test_closure_has_to_cross_and_pay_for_a_section(t, offset, cap, part):
    from scipy.ndimage import label
    scissors = tool('dural_scissors', 3., closingEdgeRevision=3, gripForceCapN=cap)
    start = hands(right=('dural_scissors', (1., 3., .5+offset), HORIZONTAL), parameters={'jawOpeningMm': 3.})
    _, w = layer(t, size=(4, 6, 1), tools=[scissors], start=start, soft=False,
                 properties=dict(cuttingToughnessNPerMm=.23, wedgeResistanceMPa=0.))
    w.tick()
    assert not w.grid.removed_sub_samples
    w.set_goal({'kind': 'apply', 'slot': 'right', 'parameters': {'jawOpeningMm': 0.}})
    w.tick()
    a = occupancy(w, (12, 14, 9), [4]*3, [8, 10, 5])
    print(t, offset, cap, w.cutting.hand('right')['jawAperture'], w.grid.removed_by_label(), a.sum(axis=(1,2)))
    if part:
        # Find every section at which the opposed sharp edges closed across the sheet.
        assert w.cutting.hand('right')['jawAperture'] == 0.
        assert w.grid.removed_sub_samples
        for row in a[:3]:
            assert label(row)[1] == 2
    else:
        assert not w.grid.removed_sub_samples and label(a)[1] == 1


@pytest.mark.parametrize('t', [None, .35, .68])
def test_a_cut_without_a_width_parts_a_sheet_of_any_thickness(t):
    """Dura, one cell thick, with a declared physical thickness or none: the mechanism of the cut is the same, the section only says
    how thick the two lips are. Nothing leaves, and after it one lip carries nothing to the other."""
    scissors = tool('dural_scissors', 6., closingEdgeRevision=3, gripForceCapN=2., edgeSplitRevision=2.)
    start = hands(right=('dural_scissors', (4., 3.1, .5), HORIZONTAL), parameters={'jawOpeningMm': 6.})
    _, w = layer(t or 1., size=(3, 6, 1), tools=[scissors], start=start, declared=bool(t),
                 properties=dict(cuttingToughnessNPerMm=.23, wedgeResistanceMPa=0.))
    s = w.soft
    for key, y in enumerate((0., 6.), 1):
        s.set_dirichlet('dura', key, (1.5, y, .5), (3., .01, 1.), (0., 0., 0.))

    def answer():
        """What a load on one side moves on that side and on the other."""
        out = []
        for newton in (0., .02):
            s.set_load('dura', 9, (1.5, 2.4, .5), (0., 0., newton))
            w.tick()
            out.append(s.displacement_at('dura', [[1.5, 2.4, .5], [1.5, 3.9, .5]])[:, 2])
        return out[1] - out[0]

    whole = answer()
    assert whole[1] > .1 * whole[0] > 0. and not w.grid.cuts()
    for opening in (0., 6.):
        w.set_goal({'kind': 'apply', 'slot': 'right', 'parameters': {'jawOpeningMm': opening}})
        w.tick()
    lips, cut = answer(), w.cutting.hand('right')
    print('sheet', t, 'whole', whole, 'parted', lips, 'links', len(w.grid.cuts()), 'area', cut['areaTotalMm2'], 'work', cut['workTotalNmm'])
    assert w.grid.cuts() and not w.grid.removed_sub_samples
    if t:
        volume = w.grid.section_volumes()[1]
        assert volume['removedMm3'] == 0. and volume['retainedMm3'] == pytest.approx(18 * t)
    assert lips[0] > whole[0] and abs(lips[1]) < .01 * lips[0]


@pytest.mark.parametrize('cap', [1., .001])
def test_forceps_hold_at_the_edge(cap):
    jaws = tool('membrane_forceps', 2., gripForceCapN=cap)
    start = hands(right=('membrane_forceps', (1., 2., .5), HORIZONTAL), parameters={'jawOpeningMm': 2.})
    _, w = layer(.5, size=(8, 4, 1), tools=[jaws], start=start, properties=dict(gripFriction=.5), tear=.11)
    w.grasp.set_grip_revision(3)   # a World built directly starts at 1
    w.soft.set_dirichlet('dura', 1, [8., 2., .5], [.001, 3., 1.], (0., 0., 0.))
    w.tick()
    w.set_goal({'kind': 'grasp', 'slot': 'right', 'parameters': {'jawOpeningMm': 0.}})
    for _ in range(8):
        w.tick()
    assert w.grasp.hand('right')['holding'], w.grasp.hand('right')
    w.set_goal({'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [0., 0., .5]})
    reasons = []
    for _ in range(12):
        w.tick()
        grip = w.grasp.hand('right')
        reasons.append(grip['reason'])
        assert grip['holding'] or cap < .01, grip
    lip = w.soft.displacement_at('dura', [[.5, 2., .5]])[0, 2]
    if cap < .01:   # too weak a grip loses the sheet, and the sheet lies where it was
        assert not grip['holding'] and 'CLAMP_FORCE_LIMIT' in reasons and abs(lip) < 1e-4
    else:
        assert lip > .05


@pytest.mark.parametrize('pull', [1., .001])
def test_hook_remains_on_a_nicked_lip(pull):
    from test_physics_grasp import line_tool
    line = line_tool(stayPullN=pull, stayBiteRevision=2., stayStrengthN=40.)
    start = hands(right=('line', (4.4, 4.5, 1.1)))
    _, w = layer(.5, slit=True, tools=[line], start=start, properties=dict(stayPurchaseN=5.))
    for i, (axis, side) in enumerate([(0,0), (0,1), (1,0), (1,1)], 1):
        w.soft.set_dirichlet('dura', i, *face_box((7,9,1), axis, side), (0., 0., 0.))
    w.tick()
    w.set_goal({'kind': 'apply', 'slot': 'right'})
    w.tick()
    w.set_goal({'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [0., 0., .5]})
    for _ in range(12):
        result = w.tick()
        assert w.stays(), result['holdEnds']
    height = w.soft.displacement_at('dura', [[4.125, 4.5, .5]])[0,2]
    assert (height > .05) == (pull > .01)


def resting(t, cells, load, ticks=20, tilt=0):
    """A sheet tied to a bone frame over a rigid bed whose top is z = 0, under its own weight, pressed at the middle. ``tilt``: the
    layer and its bed climb one cell in every ``tilt``. Returns (sink of the middle, report, ticks solved after the load went)."""
    n, m = 11, 3
    labels = np.zeros((n+2*m, n+2*m, cells+10), np.uint16)
    for i in range(n+2*m):
        z = m + (i//tilt if tilt else 0)
        frame = not m <= i < n+m
        top = z+2+cells + int(bool(tilt) and (i+1) % tilt == 0)   # neighbouring terraces share faces, as in a segmented layer
        labels[i, m-1:n+m+1, z+2:top] = 3
        labels[i, m-1:n+m+1, z-2:z+2] = 2
        if not frame:
            labels[i, m:n+m, z+2:top] = 1
    affine = np.eye(4)
    affine[:3, 3] = [.5-m, .5-m, .5-m-2]
    regions = [dict(id=1, material='soft_tissue', **({'section': section(t)} if t else {})),
               dict(id=2, material='bone'), dict(id=3, material='bone')]
    empty = np.zeros(0, np.int64)
    material = dict(subSamplesPerAxis=4, bandMm=2., pialDistanceQuantumMm=0., law='none', declarationJson='{}', piaCells=empty,
                    piaValues=np.zeros((0, 64), np.int8), startEmptied=empty, startCells=empty, startMasks=np.zeros(0, np.uint64),
                    startRemovedByLabel={})
    soft = dict(regions=[dict(name='dura', labels=[1], youngPa=[70.e6], poissonRatio=.45, cellsPerElement=1, tiedLabels=[3])])
    sc = native.Scene(labels, affine, regions, [], material, soft, (0., 0., -9.81))
    w = native.World(sc)
    w.contact.set_parameters({'autoRegion': False})
    s = w.soft
    s.set_parameters({'workers': 2, 'failureRevision': 9})
    middle = np.array([n/2, n/2, cells/2 + ((n//2+m)//tilt if tilt else 0)])
    s.declare('dura', middle, [20.]*3)
    s.set_density('dura', [1040.])
    for _ in range(3):
        w.tick()
    # A 3 x 3 mm pad on the sheet's own middle surface.
    if t:
        cells_, planes = sc.section_surface(1)
        ijk = np.array(np.unravel_index(cells_, labels.shape)).T
        centres = ijk @ affine[:3, :3].T + affine[:3, 3]
        lift = np.sum((planes[:, :3]-centres)*planes[:, 3:], axis=1)/planes[:, 5]
        inside = (lift > -.501) & (lift < .499) & (np.abs(centres[:, :2]-middle[:2]).max(axis=1) < 1.1)
        pad = centres[inside] + np.outer(lift[inside], [0., 0., 1.])
    else:
        pad = np.array([middle + [x, y, 0.] for x in (-1, 0, 1) for y in (-1, 0, 1)])
    for tick in range(ticks):
        for i, q in enumerate(pad if load else [], 1):   # pressed on over ten ticks
            s.set_load('dura', i, q, [0., 0., -load/len(pad)*min(1., (tick+1)/10)])
        w.tick()
    report = s.report('dura')
    assert report['converged']
    sink = -np.mean(s.displacement_at('dura', pad)[:, 2])
    report = dict(report, pad=len(pad), spread=np.ptp(s.displacement_at('dura', pad)[:, 2]),
                  deepest=-s.displacement_at('dura', pad)[:, 2].min())
    copy = native.World(sc)
    copy.restore(w.snapshot())
    assert copy.digest() == w.digest()
    w.tick(); copy.tick()
    assert copy.digest() == w.digest()
    return sink, report


@pytest.mark.parametrize('t', [.3, .5, .68, 1.])
@pytest.mark.parametrize('cells', [1, 2])
def test_section_bears_on_what_lies_under_it(t, cells):
    # The underside stands (cells - t) / 2 above the bed. It stops there and carries what the bed carries, whichever samples hold it.
    gap = (cells-t)/2
    sink, report = resting(t, cells, 20.)
    print(t, cells, 'gap', gap, 'sink', sink, report['anatomyActive'], report['anatomyForceN'], report['pad'], report['spread'])
    assert report['deepest'] >= gap - .002 and sink <= gap + .03   # not before the gap is closed, and no farther
    assert report['anatomyForceN'] > 15.


def test_section_bears_on_a_stepped_bed():
    sink, report = resting(.5, 1, 20., tilt=4)
    free, _ = resting(.5, 1, 0., tilt=4)
    print('stepped', sink, free, report['anatomyForceN'], report['pad'], report['spread'])
    assert sink < .5 and report['anatomyForceN'] > 15.
    assert abs(free) < .01


def shell(t, seed, slope, n=13, roof=0, tools=(), held=None, pia=None, cut=False):
    """An oblique layer over a bed, tied to a bone frame, two cells thick in places as a scanned label is. ``roof``: that many rows of
    cells across its middle belong to another label of the same region, which declares no section."""
    m, N = 3, n+6
    i, j = np.meshgrid(np.arange(N), np.arange(N), indexing='ij')
    k = np.floor(4.3 + slope[0]*i + slope[1]*j).astype(int)
    thick = np.random.default_rng(seed).random((N, N)) < .25
    # Cells of neighbouring terraces share a face, as those of a segmented layer do.
    step = np.maximum.reduce([np.roll(k, 1, 0), np.roll(k, -1, 0), np.roll(k, 1, 1), np.roll(k, -1, 1)]) > k
    thick |= step
    labels = np.zeros((N, N, k.max()+6), np.uint16)
    for a in range(m-1, N-m+1):
        for b in range(m-1, N-m+1):
            inner = m <= a < N-m and m <= b < N-m
            sheet = 4 if 0 <= a-N//2+roof//2 < roof else 1
            labels[a, b, k[a, b]:k[a, b]+1+int(inner and thick[a, b])] = sheet if inner else 3
            labels[a, b, k[a, b]-2:k[a, b]] = 2
            if roof and inner and sheet == 1 and not thick[a, b] and (a+b) % 2 == 0:   # a cell of the other label on the sheet
                labels[a, b, k[a, b]+1] = 4
    affine = np.eye(4)
    affine[:3, 3] = .5-m
    regions = [dict(id=1, material='soft_tissue', **({'section': section(t)} if t else {})), dict(id=2, material='bone'),
               dict(id=3, material='bone'), dict(id=4, material='soft_tissue')]
    empty = np.zeros(0, np.int64)
    material = dict(subSamplesPerAxis=4, bandMm=2., pialDistanceQuantumMm=0., law='none', declarationJson='{}', piaCells=empty,
                    piaValues=np.zeros((0, 64), np.int8), startEmptied=empty, startCells=empty, startMasks=np.zeros(0, np.uint64),
                    startRemovedByLabel={})
    soft = dict(regions=[dict(name='dura', labels=[1, 4], youngPa=[70.e6]*2, poissonRatio=.45, cellsPerElement=1, tiedLabels=[3])])
    if cut:
        regions[0].update(cuttingToughnessNPerMm=.23, wedgeResistanceMPa=0.)
    if pia is not None:   # vertices of the brain's surface, spread through the sheet's cells
        i, j = np.nonzero((labels == 1).any(axis=2))
        points = np.stack([i, j, k[i, j]], axis=1)[:, None]+pia
        points = points.reshape(-1, 3).astype(np.float32)
        soft.update(pialVertices=np.arange(len(points), dtype=np.uint32), pialIjk=points)
    sc = native.Scene(labels, affine, regions, list(tools), material, soft, (0., 0., -9.81))
    middle = np.array([n//2+.5, n//2+.5, k[N//2, N//2]-m+.5])
    w = native.World(sc, hands(right=(held, middle+[0., 0., 5.]))) if held else native.World(sc)
    w.contact.set_parameters({'autoRegion': False})
    w.soft.set_parameters({'workers': 2, 'failureRevision': 9})
    w.soft.declare('dura', middle, [30.]*3)
    w.soft.set_density('dura', [1040.]*2)
    return sc, w, labels, middle


SHELLS = [(7, (.37, .37)), (8, (.5, .1)), (8, (.37, .37)), (9, (.23, .41)), (10, (.45, .3))]


@pytest.mark.parametrize('seed, slope', SHELLS)
@pytest.mark.parametrize('roof', [0, 3])
def test_a_sheet_let_go_comes_to_rest(seed, slope, roof):
    after = {}
    for t in (None, .5):
        sc, w, labels, at = shell(t, seed, slope, roof=roof)
        s = w.soft
        if t and not roof:
            cells, planes = sc.section_surface(1)
            at = planes[np.argmin(np.linalg.norm(planes[:, :3]-at, axis=1)), :3]
        solved, moved, last = [], [], None
        for tick in range(240):
            if 20 <= tick < 40:
                s.set_load('dura', 1, at, [0., 0., -2.])
            if tick == 40:
                s.remove('dura', 1)
            w.tick()
            report, u = s.report('dura'), s.nodes('dura')['u']
            assert report['converged']
            solved.append(report['rounds'] > 0)
            moved.append(0. if last is None else np.abs(u-last).max())
            last = u.copy()
        assert not any(solved[10:20]) and not any(moved[10:20])   # nothing has touched it yet
        after[t] = max([i-39 for i in range(40, 240) if solved[i]], default=0)
        assert not any(solved[60:]) and not any(moved[60:])
        print('largest step under the load, after it', t, max(moved[20:40]), max(moved[40:]))
        assert max(moved) < 1.   # no node flies, whatever little its cells hold
    print('ticks to rest after release', after)
    assert after[.5] <= after[None] + 5


@pytest.mark.parametrize('seed, slope', SHELLS)
@pytest.mark.parametrize('roof', [0, 3])
@pytest.mark.parametrize('t', [.35, .5, .68])
def test_a_section_parts_nothing_the_label_joins(seed, slope, roof, t):
    from scipy.ndimage import label
    sc, w, labels, _ = shell(t, seed, slope, roof=roof)
    cells = np.argwhere(np.isin(labels, [1, 4]))
    occupied = np.zeros(np.array(labels.shape)*4, bool)
    masks = w.grid.rest_mask(np.ravel_multi_index(cells.T, labels.shape))
    for q in range(64):
        on = (masks >> np.uint64(q)) & np.uint64(1) > 0
        occupied[tuple((cells[on]*4 + [q//16, q//4 % 4, q % 4]).T)] = True
    fit = sc.section_fits[1]
    print('fit', fit)
    assert label(np.isin(labels, [1, 4]))[1] == 1
    assert label(occupied)[1] == 1 and fit['piecesLeft'] == 0 and (fit['partedPieces'] > 0) == (fit['movedPlanes'] > 0)
    assert fit['largestShiftMm'] <= 1. and abs(fit['volumeChangeMm3']) < .01*fit['volumeMm3']
    assert abs(w.grid.section_volumes()[1]['restMm3'] - fit['volumeMm3'] - fit['volumeChangeMm3']) < 1e-9


def pressed(t, tilt, joined, load=2., n=11, m=3):
    """Sink of a clamped 11 x 11 mm sheet with no bed, flat or climbing one cell in every ``tilt``. ``joined``: its terraces share faces,
    as those of a segmented layer do; otherwise they touch along edges only and the sheet has slots."""
    rise = [m+(i//tilt if tilt else 0) for i in range(n+2*m)]
    labels = np.zeros((n+2*m, n+2*m, rise[-1]+6), np.uint16)
    for i, z in enumerate(rise):
        inner, top = m <= i < n+m, z+3+int(joined and i+1 < n+2*m and rise[i+1] > z)
        labels[i, m-1:n+m+1, z+2:top] = 3
        if inner:
            labels[i, m:n+m, z+2:top] = 1
    affine = np.eye(4)
    affine[:3, 3] = [.5-m, .5-m, .5-m-2]
    empty = np.zeros(0, np.int64)
    material = dict(subSamplesPerAxis=4, bandMm=2., pialDistanceQuantumMm=0., law='none', declarationJson='{}', piaCells=empty,
                    piaValues=np.zeros((0, 64), np.int8), startEmptied=empty, startCells=empty, startMasks=np.zeros(0, np.uint64),
                    startRemovedByLabel={})
    soft = dict(regions=[dict(name='dura', labels=[1], youngPa=[70.e6], poissonRatio=.45, cellsPerElement=1, tiedLabels=[3])])
    sc = native.Scene(labels, affine, [dict(id=1, material='soft_tissue', section=section(t)), dict(id=3, material='bone')], [], material,
                      soft, (0., 0., 0.))
    w = native.World(sc)
    w.contact.set_parameters({'autoRegion': False})
    s = w.soft
    s.set_parameters({'workers': 2, 'failureRevision': 9})
    middle = np.array([n/2, n/2, .5+((n//2+m)//tilt if tilt else 0)])
    s.declare('dura', middle, [20.]*3)
    s.set_density('dura', [1040.])
    cells, planes = sc.section_surface(1)
    enough = np.array([int(q).bit_count() > 8 for q in w.grid.rest_mask(cells)])
    pad = planes[enough & (np.abs(planes[:, :2]-middle[:2]).max(axis=1) < 1.6), :3]
    for tick in range(60):
        for i, q in enumerate(pad, 1):
            s.set_load('dura', i, q, [0., 0., -load/len(pad)*min(1., (tick+1)/20)])
        w.tick()
    return -np.mean(s.displacement_at('dura', pad)[:, 2])


def test_an_oblique_sheet_answers_as_a_flat_one_and_a_slotted_one_does_not():
    flat = pressed(.5, 0, True)
    oblique, steeper, slotted = pressed(.5, 4, True), pressed(.5, 3, True), pressed(.5, 4, False)
    print('flat', flat, 'one in four', oblique, 'one in three', steeper, 'slotted', slotted)
    assert abs(oblique/flat-1) < .1 and abs(steeper/flat-1) < .1
    assert slotted > 1.5*flat   # terraces that touch along edges only are not a sheet


@pytest.mark.parametrize('t', [None, .3, .5, .68, 1.])
@pytest.mark.parametrize('tilt', [0, 3])
def test_a_sheet_holds_the_water_on_it_until_it_is_cut(t, tilt):
    shape = (16, 16, 24)
    labels = np.ones(shape, np.uint16)
    labels[3:13, 3:13, 3:22] = 0
    rise = [10+((i-3)//tilt if tilt else 0) for i in range(16)]
    for i in range(3, 13):
        labels[i, 3:13, rise[i]:rise[i]+1+int(i < 12 and rise[i+1] > rise[i])] = 2
    affine = np.eye(4)
    empty = np.zeros(0, np.int64)
    material = dict(subSamplesPerAxis=4, bandMm=2., pialDistanceQuantumMm=0., law='none', declarationJson='{}', piaCells=empty,
                    piaValues=np.zeros((0, 64), np.int8), startEmptied=empty, startCells=empty, startMasks=np.zeros(0, np.uint64),
                    startRemovedByLabel={})
    regions = [dict(id=1, material='bone'), dict(id=2, material='soft_tissue', **({'section': section(t)} if t else {}))]
    w = native.World(native.Scene(labels, affine, regions, [], material, None, (0., 0., -9.81)))
    w.fluid.declare([0, 15, 0, 15, 0, 23])
    w.fluid.fill_below(w, [3, 12, 3, 12, 16, 18], 99., 'irrigant')

    def below():
        for _ in range(1500):
            w.tick()
            if w.fluid.at_rest:
                break
        cells, mm3 = w.fluid.liquid()
        i, k = cells//(shape[1]*shape[2]), cells % shape[2]
        return mm3.sum(), mm3.sum(axis=1)[k < np.array(rise)[i]].sum()

    placed, leaked = below()
    assert abs(placed-300.) < .01 and leaked == 0.
    hole = np.ravel_multi_index(([8, 8], [8, 8], [rise[8], rise[8]+1]), shape)
    hole = hole[np.isin(labels.ravel()[hole], [2])]
    w.grid.clear_cells(hole, np.full(len(hole), 2**64-1, np.uint64))
    placed, leaked = below()
    print(t, tilt, 'through the hole', leaked)
    assert abs(placed-300.) < .01 and leaked > 250.


@pytest.mark.parametrize('t', [None, .3, .5, .68, 1.])
@pytest.mark.parametrize('tilt', [0, 3])
def test_water_drains_at_the_cut_and_nowhere_else(t, tilt):
    """Four closed chambers under one sheet that water stands on. A slit over one of them fills that one alone."""
    shape = (17, 17, 26)
    labels = np.ones(shape, np.uint16)
    labels[3:14, 3:14, 3:24] = 0
    rise = np.array([12+((i-3)//tilt if tilt else 0) for i in range(17)])
    labels[8, 3:14, 3:rise[8]] = 1
    for i in range(3, 14):
        labels[i, 8, 3:rise[i]] = 1
        labels[i, 3:14, rise[i]:rise[i]+1+int(i < 13 and rise[i+1] > rise[i])] = 2
    empty = np.zeros(0, np.int64)
    material = dict(subSamplesPerAxis=4, bandMm=2., pialDistanceQuantumMm=0., law='none', declarationJson='{}', piaCells=empty,
                    piaValues=np.zeros((0, 64), np.int8), startEmptied=empty, startCells=empty, startMasks=np.zeros(0, np.uint64),
                    startRemovedByLabel={})
    regions = [dict(id=1, material='bone'), dict(id=2, material='soft_tissue', **({'section': section(t)} if t else {}))]
    w = native.World(native.Scene(labels, np.eye(4), regions, [], material, None, (0., 0., -9.81)))
    w.fluid.declare([0, 16, 0, 16, 0, 25])
    w.fluid.fill_below(w, [3, 13, 3, 13, 18, 20], 99., 'irrigant')

    def held():   # in the ledger's own unit
        ledger = w.fluid.ledger()
        assert ledger['residualQuanta'] == ledger['spilledQuanta'] == 0 and w.fluid.min_quanta() >= 0
        return sum(sum(q) for q in w.fluid.quanta().values())

    total = held()

    def chambers():
        cells, mm3 = w.fluid.liquid()
        i, j, k = np.unravel_index(cells, shape)
        out = np.zeros((2, 2))
        under = k < rise[i]
        np.add.at(out, (i[under] // 9, j[under] // 9), mm3.sum(axis=1)[under])
        return out

    for _ in range(200):
        w.tick()
    assert not chambers().any() and held() == total
    # A slit three cells long and one sample wide, through the sheet's whole depth.
    slit = np.ravel_multi_index(np.array([(i, 11, k) for i in (10, 11, 12) for k in range(rise[i], rise[i]+2) if labels[i, 11, k] == 2]).T, shape)
    row = sum(1 << 16*i+4+k for i in range(4) for k in range(4))
    w.grid.clear_cells(slit, np.full(len(slit), row, np.uint64))
    for _ in range(1500):
        w.tick()
        filled = chambers()
        assert not filled[0].any() and not filled[1, 0]
        assert held() == total
        if w.fluid.at_rest:
            break
    print(t, tilt, 'through the slit', filled[1, 1], 'mm3 of', total*w.fluid.quantum_mm3)
    assert filled[1, 1] > 100.


@pytest.mark.parametrize('revision', [2, 3])
def test_the_joint_brain_and_dura_step_takes_no_section(revision):
    _, w, _, _ = shell(None, 7, (.37, .37))
    w.soft.set_parameters({'couplingRevision': revision})
    _, w, _, _ = shell(.5, 7, (.37, .37))
    with pytest.raises(ValueError, match='takes no declared section'):
        w.soft.set_parameters({'couplingRevision': revision})


@pytest.mark.parametrize('seed, slope', SHELLS)
def test_the_published_motion_is_that_of_the_sheets_own_material(seed, slope):
    sc, w, labels, at = shell(.5, seed, slope)
    cells, planes = sc.section_surface(1)
    at = planes[np.argmin(np.linalg.norm(planes[:, :3]-at, axis=1)), :3]
    for _ in range(12):
        w.soft.set_load('dura', 1, at, [0., 0., -2.])
        w.tick()
    publication = native.Publication()
    w.publish(publication, 0, True)
    field = next(d for d in publication.take() if d['name'] == 'deformation')
    keys, rows = np.asarray(field['keys'], np.int64), np.asarray(field['rows'], float).reshape(-1, 3)
    assert len(keys) > 100 and np.isin(keys, cells).all()
    # The middle of each clipped section from the published planes, in columns along its dominant axis (1 mm cells).
    quarter, middle = (np.arange(4)-1.5)/4, np.zeros((len(keys), 3))
    for n, cell in enumerate(keys):
        point, normal = np.split(planes[np.searchsorted(cells, cell)], 2)
        centre = np.array(np.unravel_index(cell, labels.shape))+[-2.5]*3
        a = np.argmax(np.abs(normal))
        b, c = [x for x in range(3) if x != a]
        weights, points = [], []
        for u in quarter:
            for v in quarter:
                height = ((point-centre)@normal-u*normal[b]-v*normal[c])/normal[a]
                low, high = max(-.5, height-.25/abs(normal[a])), min(.5, height+.25/abs(normal[a]))
                if high > low:
                    q = np.zeros(3)
                    q[a], q[b], q[c] = (low+high)/2, u, v
                    weights.append(high-low)
                    points.append(centre+q)
        middle[n] = np.average(points, axis=0, weights=weights)
    assert np.abs(rows-w.soft.displacement_at('dura', middle)).max() < 1e-9


def test_strain_is_the_mean_over_the_sheets_own_material():
    """A field that bends within every cell, given to every node. The tearing law reads this strain."""
    sc, w, labels, _ = shell(.5, 8, (.37, .37))
    w.tick()
    nodes = w.soft.nodes('dura')
    gradient = lambda x: 1e-5*np.array([[0., x[2], x[1]], [x[2], 0., x[0]], [x[1]*x[2], x[0]*x[2], x[0]*x[1]]])
    field = lambda x: 1e-5*np.array([x[1]*x[2], x[0]*x[2], x[0]*x[1]*x[2]])
    for i, x in enumerate(nodes['rest'], 1):
        w.soft.set_dirichlet('dura', i, x, [.01]*3, field(x))
    w.tick()
    strains = w.soft.strains('dura')
    cells, planes = sc.section_surface(1)
    fine, worst, centre = (np.arange(16)+.5)/16-.5, 0., 0.
    grid = np.stack(np.meshgrid(fine, fine, fine, indexing='ij'), -1).reshape(-1, 3)
    for cell, strain in zip(strains['gid'], strains['strain']):
        k = np.searchsorted(cells, cell)
        if k == len(cells) or cells[k] != cell:
            continue
        at = np.array(np.unravel_index(cell, labels.shape))-2.5
        points = at+grid
        inside = points[np.abs((points-planes[k, :3])@planes[k, 3:]) < .25]
        if len(inside) < 400:   # too few points for this quadrature
            continue
        mean = np.mean([gradient(x) for x in inside], axis=0)
        worst = max(worst, np.abs(strain-(mean+mean.T)/2).max())
        there = gradient(at)
        centre = max(centre, np.abs(strain-(there+there.T)/2).max())
    print('from the mean over the material', worst, 'from the value at the cell centre', centre)
    assert worst < .1*centre


def test_liquid_on_a_moving_sheet_reads_its_material(every_reader_stays_on_the_material):
    sc, w, labels, at = shell(.5, 8, (.37, .37))
    shape = labels.shape
    w.fluid.declare([0, shape[0]-1, 0, shape[1]-1, 0, shape[2]-1])
    i, j, k = np.unravel_index(np.flatnonzero(np.isin(labels, [1])), shape)
    above = np.unique(np.ravel_multi_index((i, j, k+1), shape))
    above = above[labels.ravel()[above] == 0]
    w.fluid.add(w, above, np.full(len(above), .5), 'irrigant')
    cells, planes = sc.section_surface(1)
    at = planes[np.argmin(np.linalg.norm(planes[:, :3]-at, axis=1)), :3]
    before = every_reader_stays_on_the_material[0]
    for _ in range(20):
        w.soft.set_load('dura', 1, at, [0., 0., -2.])
        w.tick()
    ledger = w.fluid.ledger()
    print('lookups', every_reader_stays_on_the_material[0]-before, 'liquid cells', len(w.fluid.liquid()[0]))
    assert ledger['residualQuanta'] == 0 and len(w.fluid.liquid()[0]) and every_reader_stays_on_the_material[0] > before


def test_a_tool_on_an_oblique_sheet_and_the_pia_beside_it_read_the_material(every_reader_stays_on_the_material):
    from test_physics_cutting import probe
    tool = dict(probe(1.), couplingForceCapN=2.)
    spread = np.array([[x, y, z] for x in (-.3, .3) for y in (-.3, .3) for z in (-.45, 0., .45)])
    sc, w, labels, at = shell(.5, 8, (.37, .37), tools=[tool], held=tool['id'], pia=spread)
    w.set_goal({'kind': 'move', 'slot': 'right', 'pose': dict(position=(at-[0., 0., 1.]).tolist(), quaternion=[1., 0., 0., 0.]),
                'speedMmPerSecond': 5.})
    peak = 0.
    for _ in range(140):
        w.tick()
        peak = max(peak, np.linalg.norm(w.contact.hand('right')['forceN']))
    print('peak force', peak, 'lookups', every_reader_stays_on_the_material[0])
    assert peak > .5


def test_pressure_at_one_remaining_sample_has_no_tilting_moment():
    # Take a corner and pull. After one of two samples slips out, the whole limit acts on a point.
    jaws = tool('membrane_forceps', 2., gripForceCapN=.2)
    start = hands(right=('membrane_forceps', (.05, -.1, .65), HORIZONTAL), parameters={'jawOpeningMm': 2.})
    _, w = layer(.5, size=(4, 4, 1), tools=[jaws], start=start, properties=dict(gripFriction=.5))
    w.grasp.set_grip_revision(3)
    w.soft.set_dirichlet('dura', 1, [4., 2., .5], [.001, 3., 1.], (0., 0., 0.))
    w.tick()
    w.set_goal({'kind': 'grasp', 'slot': 'right', 'parameters': {'jawOpeningMm': 0.}})
    for i in range(12):
        if i == 6:
            w.set_goal({'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [0., 0., 5.]})
        w.tick()
        report = w.soft.report('dura')
        assert report['converged'] and not report['fallback']
        if i == 10:
            assert w.grasp.hand('right')['samples'] == 1
    force, = report['holds'].values()
    assert force[2] == pytest.approx(.2)
    assert np.linalg.norm(force[:2]) == pytest.approx(.1)
    assert w.grasp.hand('right')['reason'] == 'GRIP_SLIP'


@pytest.mark.parametrize('seed', [7, 8])
def test_cut_front_reads_only_the_clipped_sheet(seed, monkeypatch):
    from test_physics_cutting import blade
    edge = dict(blade(edge=2., cap=10., stiffness=10.), bladeRevision=3)
    digests = []
    for path in ('', 'cutting-serial-front'):
        monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', path)
        _, w, _, _ = shell(.5, seed, (.37, .37), tools=[edge], held='blade', cut=True)
        w.set_goal({'kind': 'steer', 'slot': 'right', 'velocityMmPerSecond': [0., 0., -5.], 'apply': True})
        for _ in range(42):
            w.tick()
        assert w.grid.removed_by_label().get(1, 0) > 0
        digests.append(w.digest())
    assert digests[0] == digests[1]


def test_a_cut_remnant_keeps_its_compliance():
    """Concentrate the load on the remaining quarter-mm square. A tie to the other corners
    reduced the pull by 5.05%, further from the fitted mesh. Guard the material displacement,
    not the empty corner. Compare the same loaded volume when refining the grid.
    """
    def pull(pitch):
        coarse = pitch == 1.
        height = 1. if coarse else .5
        _, w = layer(.5, size=(4., 4., height), pitch=pitch, declared=coarse)
        s = w.soft
        mid = height/2.
        for x, y, a, b in [(.5, .5, .25, .5), (.875, .375, .125, .375)]:
            w.grid.clear_solid(dict(kind='box', centre=[x, y, mid], axes=np.eye(3).tolist(), half=[a, b, .51]))
        s.set_dirichlet('dura', 1, [4., 2., mid], [.001, 3., 1.], (0., 0., 0.))
        w.tick()
        m = max(1, round(.25/pitch))
        points = [.875, .875, mid-.125] + .25*((np.indices((m, m, m)).reshape(3, -1).T+.5)/m-.5)
        for i, point in enumerate(points, 2):
            s.set_load('dura', i, point, [0., 1./len(points), 0.])
        w.tick()
        report = s.report('dura')
        assert report['converged'] and not report['fallback']
        np.testing.assert_allclose(report['dirichlet'][1], [0., -1., 0.], atol=1.e-7)
        return np.linalg.norm(s.displacement_at('dura', points).mean(axis=0))

    measured = pull(1.)
    assert measured == pytest.approx(.15352662, rel=.01)
    assert pull(.25) == pytest.approx(pull(.125), rel=.05)
