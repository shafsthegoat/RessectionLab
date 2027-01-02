"""The whole-field layer under the brain's cover (field revision 1, soft_field.hpp).

A slab of tissue on bone, under gravity, with a cover over its middle. The reference is the same engine with the whole slab
in one fine cover and no layer. Checked: the slab stays as the scan shows it until something acts; what the cover leaves
behind moves with it; the force at the tool is that of the whole slab; an undercut flap that was held open comes to rest
where the same flap hangs when it was never held, not on the scan; and the answer does not depend on workers, on the
thread that solves the layer, or on saving and reopening.
"""
import numpy as np
import pytest

from resectionlab import physics_world

native = physics_world.module()
pytestmark = pytest.mark.skipif(native is None, reason='native physics extension is not built')
AXES = np.eye(3).tolist()
MATERIAL = {'subSamplesPerAxis': 4, 'bandMm': 2., 'pialDistanceQuantumMm': 0., 'law': 'none',
            'declarationJson': '{}', 'piaCells': np.zeros(0, np.int64), 'piaValues': np.zeros((0, 64), np.int8),
            'startEmptied': np.zeros(0, np.int64), 'startCells': np.zeros(0, np.int64),
            'startMasks': np.zeros(0, np.uint64), 'startRemovedByLabel': {}}
SPOT = ((0., 0., 0.), (3.1, 3.1, .1))     # the nodes a pad of 6 x 6 mm holds, on the top at z = 0
COVER = ((0., 0., -6.), (8., 8., 8.))
WHOLE = ((0., 0., -12.), (30., 30., 30.))
LINE = np.array([[x, 0., -.5] for x in range(-18, 19, 3)])


def scene(gravity=1., prony=(), width=40, deep=20, bone=4):
    """``width`` mm square, tissue ``deep`` mm on bone (1 mm cells, elements of 2): top at z = 0, centred on x = y = 0."""
    m = 4
    labels = np.zeros((width + 2 * m, width + 2 * m, deep + bone + 2 * m), np.uint16)
    labels[m:-m, m:-m, m:m + bone] = 2
    labels[m:-m, m:-m, m + bone:-m] = 1
    affine = np.eye(4)
    affine[:3, 3] = .5 - m - width / 2, .5 - m - width / 2, .5 - m - bone - deep
    table = [{'id': 1, 'material': 'soft_tissue', 'densityKgPerM3': 1040.}, {'id': 2, 'material': 'bone'}]
    soft = {'regions': [{'name': 'brain', 'labels': [1], 'youngPa': [1000.], 'poissonRatio': .45, 'tiedLabels': [2],
                         'prony': [list(p) for p in prony], 'cellsPerElement': 2}]}
    return native.Scene(labels, affine, table, [], MATERIAL, soft, [0., 0., -float(gravity)])


def open_world(given, field, cover=COVER, **parameters):
    world = native.World(given)
    world.soft.set_parameters({'fieldRevision': field, 'maxElements': 20000, **parameters})
    world.soft.declare('brain', *cover)
    return world


def undercut(world):
    """A flap 12 mm wide and 4 mm thick that hangs on by one side."""
    for centre, half in (((1., 0., -5.), (7., 6., 1.)), ((-7., 0., -3.), (1., 6., 3.)),
                         ((0., -6., -3.), (8., .6, 3.)), ((0., 6., -3.), (8., .6, 3.))):
        world.grid.clear_solid({'kind': 'box', 'centre': centre, 'half': half, 'axes': AXES}, None)


def moved(world, points=LINE):
    return np.array(world.soft.displacement_at('brain', points))


def test_the_slab_stays_on_the_scan_until_something_acts():
    world = open_world(scene(9.81), 1)
    for _ in range(10):
        world.tick()
    layer, today = np.abs(world.soft.nodes('brain')['u']).max(), open_world(scene(9.81), 0)
    today.tick()
    sag = np.abs(today.soft.nodes('brain')['u']).max()
    print(f'largest motion at rest {layer:.2e} mm; a cover without the layer sags {sag:.2e} mm')
    assert layer < 1e-5 and np.abs(world.soft.field()['u']).max() < 1e-5
    assert sag > .1                                          # the weight is not small here, it is carried already


@pytest.mark.parametrize('pad', [(0., 0., -1.), (1., 0., 0.)], ids=['press', 'drag'])
def test_the_force_and_the_far_field_are_those_of_the_whole_slab(pad):
    given, found = scene(0.), {}
    for name, field, cover in (('whole', 0, WHOLE), ('cover', 0, COVER), ('layer', 1, COVER)):
        world = open_world(given, field, cover)
        world.soft.set_dirichlet('brain', 1, *SPOT, pad)
        for _ in range(60):
            world.tick()
        found[name] = np.linalg.norm(world.soft.report('brain')['dirichlet'][1]), moved(world)
    force, u = found['whole']
    assert force > 1e-6
    far = np.abs(LINE[:, 0]) > 9
    for name in ('cover', 'layer'):
        f, v = found[name]
        print(f'{name}: force {100 * (f / force - 1):+.1f} %, displacement beyond 9 mm off by '
              f'{100 * np.linalg.norm(v[far] - u[far]) / np.linalg.norm(u[far]):.0f} %')
    assert abs(found['layer'][0] / force - 1) < .03
    assert abs(found['layer'][0] / force - 1) < abs(found['cover'][0] / force - 1)
    assert np.linalg.norm(found['layer'][1][far] - u[far]) < .12 * np.linalg.norm(u[far])


def test_a_flap_held_open_comes_to_rest_where_it_hangs_and_not_on_the_scan():
    given, rest = scene(1., prony=[(.5, .5)]), {}
    for held in (True, False):
        world = open_world(given, 1)
        for t in range(600):
            if t == 5:
                undercut(world)
            if held and 5 <= t < 205:
                world.soft.set_dirichlet('brain', 1, (-3., 0., 0.), (3.1, 3.1, .1), (0., 0., min(1., (t - 4) / 40) * 3.))
            if held and t == 205:
                world.soft.remove('brain', 1)
            world.tick()
        rest[held] = moved(world)
    apart, hangs = np.linalg.norm(rest[True] - rest[False], axis=1).max(), np.linalg.norm(rest[False], axis=1).max()
    print(f'held and let go: {apart:.4f} mm from where it hangs, which is {hangs:.3f} mm from the scan')
    assert hangs > .3 and apart < .01 * hangs


def test_the_layer_is_archived_and_independent_of_workers_and_threads(monkeypatch):
    given = scene(1., prony=[(.5, .5)])
    world, other = open_world(given, 1, workers=4), open_world(given, 1, workers=1)
    monkeypatch.setenv('RESECTIONLAB_REFERENCE_PATHS', 'soft-inline-field')
    inline = open_world(given, 1, workers=3)
    monkeypatch.delenv('RESECTIONLAB_REFERENCE_PATHS')

    def act(w, t):
        if t == 3:
            undercut(w)
        w.soft.declare('brain', (.25 * t, 0., -6.), COVER[1])           # the cover moves, and the box grows
        if t < 30:
            w.soft.set_dirichlet('brain', 1, *SPOT, (0., 0., -.05 * t))
        elif t == 30:
            w.soft.remove('brain', 1)
        if t == 37:                                                    # while the larger box is being made
            w.grid.clear_solid({'kind': 'box', 'centre': (16., 0., -3.), 'half': (1., 6., 4.), 'axes': AXES}, None)
        w.tick()
    snaps = {}
    for t in range(48):
        if t in (20, 40):
            snaps[t] = world.snapshot()
        for w in (world, other, inline):
            act(w, t)
        assert other.digest() == inline.digest() == world.digest(), t
    for start, snap in snaps.items():
        again = native.World(given)
        again.restore(snap)                                     # the archive carries the declaration
        assert again.soft.parameters['fieldRevision'] == 1 and again.snapshot() == snap
        for t in range(start, 48):
            act(again, t)
        assert again.digest() == world.digest(), start


def test_the_layer_is_declared_and_refuses_other_solvers(monkeypatch):
    given = scene()
    world = open_world(given, 0)
    assert len(world.soft.field()['u']) == 0
    with pytest.raises(ValueError, match='field 1'):
        world.soft.set_parameters({'fieldRevision': 1, 'solverRevision': 2})
    with pytest.raises(ValueError, match='field revision'):
        world.soft.set_parameters({'fieldRevision': 2})
    monkeypatch.setenv('RESECTIONLAB_NATIVE_FIELD', '1')
    assert native.World(scene()).soft.parameters['fieldRevision'] == 1
    monkeypatch.setenv('RESECTIONLAB_NATIVE_FIELD', '2')
    with pytest.raises(ValueError, match='field revision'):
        native.World(scene())


def slit(world, x=5.1, deep=20., wide=30.):
    """A cut 0.25 mm wide across the slab at ``x``, ``deep`` mm down. It runs through the middle of the layer's elements."""
    world.grid.clear_solid({'kind': 'box', 'centre': (x, 0., -deep / 2), 'half': (.126, wide, deep / 2 + .01), 'axes': AXES}, None)


@pytest.mark.parametrize('cover', [COVER, ((-6., 0., -6.), (8., 8., 8.))], ids=['cut in the cover', 'cut beyond it'])
def test_no_bridge_across_a_cut(cover):
    """One side is pulled away from the other. What is beyond the cut must not feel it."""
    found = {}
    for cut in (False, True):
        world = open_world(scene(0.), 1, cover)
        world.tick()
        if cut:
            slit(world)
        world.soft.set_dirichlet('brain', 1, (-3., 0., 0.), SPOT[1], (-1., 0., 0.))
        for _ in range(40):
            world.tick()
        beyond = np.array([[x, y, z] for x in (5.6, 7., 9., 12.) for y in (-4., 0., 4.) for z in (-.5, -6., -12.)])
        field = world.soft.field()
        right = field['rest'][:, 0] > 9.
        found[cut] = np.abs(moved(world, beyond)).max(), np.abs(field['u'][right]).max()
    print('largest motion beyond the line (mm): whole', found[False], 'cut', found[True])
    assert found[False][0] > .05 and found[False][1] > .02
    assert max(found[True]) < 1e-6


def drawn(publication):
    return {int(k): row for d in publication.take() if d['name'] == 'deformation' for k, row in zip(d['keys'], d['rows'])}


def test_the_tissue_around_the_cover_is_drawn_where_it_moved():
    """The display rows beyond the cover are the layer's displacement, to a micrometre; at rest there are none."""
    world = open_world(scene(0.), 1)
    world.tick()
    out = native.Publication()
    world.publish(out, 0, True)
    assert not drawn(out)
    world.soft.set_dirichlet('brain', 1, *SPOT, (1., 0., 0.))
    for _ in range(40):
        world.tick()
    out = native.Publication()
    world.publish(out, 1, True)
    rows = drawn(out)
    shape, far = (48, 48, 32), 0
    for cell, row in rows.items():
        k = cell % shape[2], cell // shape[2] % shape[1], cell // (shape[2] * shape[1])
        rest = np.array([k[2] + .5 - 24, k[1] + .5 - 24, k[0] + .5 - 28])
        if np.abs(rest[:2]).max() < 11.:
            continue
        far += 1
        assert np.abs(moved(world, rest[None])[0] - row).max() < 2e-3
    print(len(rows), 'cells drawn moved,', far, 'of them beyond the cover')
    assert far > 2000


def test_the_display_holds_the_same_rows_however_it_got_them():
    """Deltas while the tool presses, moves on and cuts add up to what a full publication of the same state says."""
    world = open_world(scene(0.), 1)
    held = {}
    for t in range(60):
        if t == 5:
            world.soft.set_dirichlet('brain', 1, *SPOT, (1., 0., 0.))
        if t == 30:
            world.soft.declare('brain', (6., 4., -5.), (8., 8., 8.))
        if t == 40:
            slit(world)
        if t == 50:
            world.grid.clear_solid({'kind': 'box', 'centre': (-12., 0., -2.), 'half': (3., 3., 3.), 'axes': AXES}, None)
        world.tick()
        out = native.Publication()
        world.publish(out, t, not t)
        for d in out.take():
            rows = held.setdefault(d['name'], {})
            if d.get('full'):
                rows.clear()
            for k in d['deleted']:
                assert rows.pop(int(k), None) is not None, (t, d['name'], 'a row that was not there goes')
            rows.update({int(k): np.array(r) for k, r in zip(d['keys'], d['rows'])})
    out = native.Publication()
    world.publish(out, 60, True)
    compared = 0
    for d in out.take():
        rows = held.get(d['name'], {})
        assert sorted(rows) == [int(k) for k in d['keys']], d['name']
        if d['name'] in ('deformation', 'sourcePialBoundaryV1'):
            compared += len(rows)
            assert all((np.array(r) == rows[int(k)]).all() for k, r in zip(d['keys'], d['rows']))
    print(compared, 'rows agree')
    assert compared > 10000
