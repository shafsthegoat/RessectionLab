"""Speed paths of the Hex8 coupling seam, membranes and embedded vessels reproduce the reference exactly.

Generated engineering geometry only: a cortical coupon in the generated glioma case with a fine
pial top sheet (0.5 mm), a generated vessel through the coupon, Hex8 revision 4, the embedded vessel
and the arachnoid membrane, and a Frazier hold that pulls (Newton iterations every tick). Every check
compares the optimised path with ``RESECTIONLAB_REFERENCE_PATHS`` (membrane-block, vessel-block,
coupling-assemble) bit for bit: state ids per action, matrices, reports.
"""
from copy import deepcopy

import numpy as np
import pytest
from scipy import sparse

from resectionlab import reference_paths
from resectionlab import surgical_cusa_v4 as cusa, surgical_host_rehearsal as host
from resectionlab import surgical_embedded_vessels as ev
from resectionlab import surgical_injury as injury, surgical_pial_boundary as pial
from resectionlab import surgical_mechanics_coupling as seam
from resectionlab import surgical_membranes as mem
from resectionlab import surgical_suction_traction as suction
from resectionlab import surgical_vascular_graph as graph, surgical_vessel_lumen as lumen
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_scene import SurgicalScene

REFERENCE = frozenset({'membrane-block', 'vessel-block', 'coupling-assemble'})

LO, HI = np.array([-15, 53, 76]), np.array([-1, 67, 84])
PIA = 84.


def coupled_scene(*, vessel=True, spacing=.5):
    from scripts.generated_glioma_walkthrough_case import build_glioma_case
    from scripts.prepare_host_vessel_lumens import RESEARCH_GRADIENT, assumed_hydraulics
    _, generated, _ = build_glioma_case()
    labels = generated.labels.copy()
    origin = np.asarray(generated.affine[:3, 3], dtype=int)
    core = {'id': max(r['id'] for r in generated.regions) + 1, 'name': 'Cortical coupon', 'material': 'soft_tissue'}
    wall = {'id': core['id'] + 1, 'name': 'Coupon vessel (generated)', 'material': 'vessel'}
    regions = [*generated.regions, core, *([wall] if vessel else [])]
    slices = tuple(slice(a - o, b - o + 1) for a, b, o in zip(LO, HI, origin, strict=True))
    labels[slices] = core['id']
    shape = labels.shape
    y0, z0 = 60, 82
    xs = list(range(LO[0] + 1, HI[0]))
    if vessel:
        for x in xs:
            labels[x - origin[0], y0 - origin[1], z0 - origin[2]] = wall['id']
    properties = {'operativeExposureV1': deepcopy(generated.properties['operativeExposureV1']),
                  'tissuePhysicsV2': deepcopy(generated.properties['tissuePhysicsV2']),
                  cusa.PROPERTY: cusa.default_profile(), injury.PROPERTY: injury.default_profile(),
                  suction.PROPERTY: {'schema': suction.SCHEMA}}
    properties['operativeExposureV1']['instrumentGeometryRevision'] = 3
    source = dict(generated.source, caseHash='sha256:' + 'a' * 64, sourcePialBoundaryBaseCaseHash='sha256:' + 'a' * 64)
    host_hash = 'sha256:' + 'b' * 64
    properties[host.PROPERTY] = {
        'schema': host.SCHEMA, 'sourceClass': 'generated', 'role': None, 'scope': 'cortical coupon',
        'hostCaseId': 'generated-cortical-coupon', 'hostCaseHash': host_hash, 'hostRevision': 1,
        'workingGrid': {'shape': list(shape), 'affine': generated.affine.tolist()}, 'entry': {},
        'layers': [{'name': r['name'], 'role': 'cortex' if r['id'] == core['id'] else 'fixture'} for r in regions],
        'assumedLayers': [core['name']], 'freeSpaceMemberships': {}, 'overlayMemberships': {}, 'unknown': ['calibration']}

    def cell(x, y=y0, z=z0):
        return int(np.ravel_multi_index((x - origin[0], y - origin[1], z - origin[2]), shape))

    row = None
    if vessel:
        row = {'id': 'path-0', 'sourcePathIndex': 0,
               'pointsRasMm': [[float(x), float(y0), float(z0)] for x in (xs[0], -11, -8, -5, xs[-1])],
               'lumenRadiiMm': [.4] * 5, 'wallThicknessMm': .1, 'kind': 'unknown',
               'wallOwnerCells': [cell(x) for x in xs], 'sourceCells': [cell(x) for x in (xs[0], -11, -8, -5, xs[-1])],
               'flowEdgeId': None, 'hydraulicArcMm': None}
    legacy = SurgicalScene(labels, generated.affine, regions, source, properties)
    if vessel:
        properties[graph.PROPERTY] = assumed_hydraulics(legacy, row, [cell(-8), cell(-7)], [3., 9.], RESEARCH_GRADIENT)
        properties[lumen.PROPERTY] = {'schema': lumen.SCHEMA,
            'source': {'assetSha256': '1' * 64, 'centrelineSha256': '2' * 64, 'calibreBasis': 'Generated round conduit',
                       'wallBasis': 'Generated wall test thickness'},
            'coverage': {'sourcePaths': 1, 'boundPaths': 1, 'excludedPaths': 0}, 'segments': [row]}
        legacy = SurgicalScene(labels, generated.affine, regions, source, properties)
    # Fine top sheet of the pia at z = PIA (0.5 mm grid), as an open surface.
    gx = np.arange(LO[0] - .5, HI[0] + .5 + 1e-9, spacing)
    gy = np.arange(LO[1] - .5, HI[1] + .5 + 1e-9, spacing)
    nx, ny = len(gx), len(gy)
    X, Y = np.meshgrid(gx, gy, indexing='ij')
    points = np.column_stack([X.ravel(), Y.ravel(), np.full(X.size, PIA)]).astype('<f4')
    idx = np.arange(nx * ny).reshape(nx, ny)
    a, b, c, d = idx[:-1, :-1].ravel(), idx[1:, :-1].ravel(), idx[1:, 1:].ravel(), idx[:-1, 1:].ravel()
    faces = np.concatenate([np.column_stack([a, b, c]), np.column_stack([a, c, d])]).astype('<u4')
    cx = np.clip(np.rint(points[:, 0]), LO[0], HI[0]).astype(int)
    cy = np.clip(np.rint(points[:, 1]), LO[1], HI[1]).astype(int)
    owners = np.array([cell(x, y, HI[2]) for x, y in zip(cx, cy)], dtype='<i4')
    arrays = {'positions': points, 'triangles': faces, 'ownerCells': owners}
    header = {'operativeCaseHash': source['caseHash'], 'hostCaseHash': host_hash,
              'workingGrid': {'shape': list(shape), 'affine': generated.affine.tolist()},
              'surfaces': [{'name': 'pial', 'workingGridRegistration': {}, 'vertices': len(points), 'triangles': len(faces),
                            'arrays': {name: name for name in arrays},
                            'provenance': {'origin': 'estimated', 'sha256': 'c' * 64}}]}
    properties[pial.PROPERTY] = pial.declaration({'header': header, 'arrays': arrays}, legacy)
    return SurgicalScene(labels, generated.affine, regions, source, properties)


CENTRE = [-8., 60., 82.]
DOWN = [1., 0., 0., 0.]


def declarations(*, vessel=True, membranes=True, half_width=4., radius=4.):
    from resectionlab import surgical_embedded_vessels as ev
    from resectionlab import surgical_membranes as mem
    from resectionlab import surgical_tissue_mechanics_v4 as hex4
    actions = [{'slot': 'right', 'operation': 'configure', 'duration': .1, 'clockRevision': 1, 'steppingRevision': 2,
                'worldClockHz': 40,
                'tissueMechanics': hex4.default_declaration(CENTRE, half_width_mm=half_width, cells_per_element=2)}]
    if vessel:
        actions.append({'slot': 'right', 'operation': 'configure', 'embeddedVessels': ev.default_declaration(['path-0'])})
    if membranes:
        actions.append({'slot': 'right', 'operation': 'configure',
                        'membranes': mem.default_declaration([-8., 60., PIA], radius)})
    return actions


def grip_actions(xy=(-8., 61.), hold_ticks=12, pull_mm=.6):
    """Seat a Frazier on the coupon top (tool +Z down), grip, pull up and keep the retained hold."""
    from resectionlab.surgical_tool_profiles import frazier_suction_mouth
    end = frazier_suction_mouth().end[2]

    def at(z):
        return {'position': [xy[0], xy[1], z + end], 'quaternion': DOWN}
    seated = PIA + .5
    return [{'slot': 'right', 'operation': 'exchange', 'instrument': suction.INSTRUMENT, 'duration': .1},
            {'slot': 'right', 'operation': 'place', 'duration': .1, 'pose': at(seated + 3.)},
            {'slot': 'right', 'operation': 'activate', 'duration': .1, 'parameters': {'aspiration': .2, 'forceN': .1}},
            {'slot': 'right', 'operation': 'move', 'duration': .5, 'pose': at(seated)},
            {'slot': 'right', 'operation': 'move', 'duration': .5, 'pose': at(seated + pull_mm)}]


# --------------------------------------------------------------------------- engine: per-action state ids

def _workload(scene, monkeypatch, selected):
    """State id after every action: rest ticks, a pulled retained hold, a further pull (tangent refresh),
    an arachnoid opening and removed host around the vessel (released ties)."""
    from resectionlab.surgical_tool_profiles import frazier_suction_mouth
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', selected)
    engine = SurgicalEngine(scene)
    ids = []

    def step(action):
        result = engine.step(action)
        assert result['status'] == 'accepted', result.get('reason')
        ids.append(engine.state_id)

    for action in declarations():
        step(action)
    for _ in range(3):
        step({'slot': 'left', 'operation': 'inspect', 'duration': .05})
    rest = engine.state[seam.FIELD]['lastTick']
    assert rest['coupledStructures'] == 2 and rest['coupledTies'] > 100 and rest['iterations'] == 0
    for action in grip_actions(pull_mm=.2):
        step(action)
    assert engine.state['holds']
    end = frazier_suction_mouth().end[2]
    for z in (.35, .6, .9):
        step({'slot': 'right', 'operation': 'move', 'duration': .1,
              'pose': {'position': [-8., 61., PIA + .5 + z + end], 'quaternion': DOWN}})
        assert engine.state[seam.FIELD]['lastTick']['iterations'] > 0
    mem.cut(engine, [-10., 58.5, PIA], [-6., 58.5, PIA])
    step({'slot': 'left', 'operation': 'inspect', 'duration': .05})
    shape = engine.scene.shape
    origin = np.asarray(engine.scene.affine[:3, 3], int)
    cells = [int(np.ravel_multi_index((x - origin[0], y - origin[1], z - origin[2]), shape))
             for x in range(-10, -6) for y in range(59, 62) for z in range(81, 84)]
    engine.state['removed'] = sorted(set(engine.state['removed']) | set(cells))
    step({'slot': 'left', 'operation': 'inspect', 'duration': .05})
    return ids, engine


@pytest.fixture(scope='module')
def scene():
    return coupled_scene()


def test_speed_paths_reproduce_every_state_id_at_rest_loaded_cut_and_removed(scene, monkeypatch):
    fast, engine = _workload(scene, monkeypatch, frozenset())
    reference, reference_engine = _workload(scene, monkeypatch, REFERENCE)
    assert fast == reference
    assert engine.snapshot() == reference_engine.snapshot()
    membrane = engine.state[mem.FIELD]['arachnoid']
    assert membrane['openedTriangles'] and membrane['lastTick']['tiedNodes'] > 0
    vessel = engine.state[ev.FIELD]['lastTick']['path-0']
    assert vessel['tiedNodes'] > 0 and vessel['unsupportedNodes'] > 0
    for name in REFERENCE:  # each replaced path alone
        alone, _ = _workload(scene, monkeypatch, frozenset({name}))
        assert alone == fast, name


# --------------------------------------------------------------------------- units

def test_gradient_only_paths_equal_the_internal_force_bit_for_bit():
    rng = np.random.default_rng(3)
    x, y = np.meshgrid(np.linspace(0, 4, 9), np.linspace(0, 3, 7), indexing='ij')
    points = np.column_stack([x.ravel(), y.ravel(), np.zeros(x.size)])
    idx = np.arange(x.size).reshape(x.shape)
    a, b, c, d = idx[:-1, :-1].ravel(), idx[1:, :-1].ravel(), idx[1:, 1:].ravel(), idx[:-1, 1:].ravel()
    tris = np.concatenate([np.column_stack([a, b, c]), np.column_stack([a, c, d])])
    for hinge in (0., 1e-3):
        membrane = mem.Membrane(points, tris, young=1., nu=.45, thickness=.05, prestretch=1.01, hinge=hinge)
        membrane.alive[rng.choice(len(tris), 5, replace=False)] = False
        position = points + 1e-2 * rng.standard_normal(points.shape)
        assert membrane.gradient(position).tobytes() == membrane.internal(position)[1].tobytes()
    for count in (2, 3, 17):
        rest = np.column_stack([np.linspace(0, 8, count), np.sin(np.linspace(0, 2, count)), np.zeros(count)])
        rod = ev.Rod(rest, .3, 1e-3, 1.12)
        position = rest + 1e-2 * rng.standard_normal(rest.shape)
        assert rod.gradient(position).tobytes() == rod.internal(position)[1].tobytes()


class _Host:
    """A minimal host for assemble/commit: element rows, fractions and nodes."""

    def __init__(self, rng, elements=40, nodes=120):
        self.element_ids = np.sort(rng.choice(10_000, elements, replace=False))
        self.element_nodes = rng.integers(0, nodes, (elements, 8))
        self.element_fraction = rng.random(elements)
        self.element_fraction[:5] = 0.
        self.n = nodes

    def element_rows(self, ids):
        ids = np.asarray(ids, np.int64)
        at = np.searchsorted(self.element_ids, ids).clip(0, len(self.element_ids) - 1)
        return np.where(self.element_ids[at] == ids, at, -1)


def _blocks(rng, host, *, as_sets):
    blocks = []
    for name, count, scale in (('a', 30, True), ('b', 12, False)):
        stiffness = sparse.random(3 * count, 3 * count, .05, random_state=int(rng.integers(1 << 30)), format='csr')
        stiffness = (stiffness + stiffness.T + sparse.identity(3 * count)).tocsr()
        nodes = rng.choice(count, count // 2, replace=False)
        element_ids = np.where(rng.random(len(nodes)) < .9, rng.choice(host.element_ids, len(nodes)), 99_999)
        weights = rng.random((len(nodes), 8)); weights /= weights.sum(axis=1, keepdims=True)
        k = rng.random(len(nodes)) + .1
        ties = (seam.TieSet(nodes, element_ids, weights, k, scale, tag_fn=lambda i, n=name: f'{n}:{i}') if as_sets
                else [seam.Tie(int(nd), int(e), tuple(float(v) for v in w), float(s), scale, f'{name}:{i}')
                      for i, (nd, e, w, s) in enumerate(zip(nodes, element_ids, weights, k))])
        block = seam.Block(rng.random((count, 3)), np.zeros((count, 3)), stiffness, rng.random(3 * count), ties,
                           rng.random(count) < .1)
        block.check()
        blocks.append((name, None, block))
    return blocks


class _Provider:
    def __init__(self, arrays):
        self.MECHANICS_REPORT_ARRAYS = arrays
        self.reports = []

    def mechanics_commit(self, engine, host, block, displacement, report):
        self.reports.append((displacement, report))


def test_vectorised_assemble_and_commit_equal_the_per_tie_reference(monkeypatch):
    rng = np.random.default_rng(7)
    host = _Host(rng)
    seed = int(rng.integers(1 << 30))
    reference = _blocks(np.random.default_rng(seed), host, as_sets=False)
    fast = _blocks(np.random.default_rng(seed), host, as_sets=True)
    offset = 3 * host.n
    expected = seam._assemble_reference(host, reference, offset)
    for attempt in range(2):  # the second call is answered from the resident matrix
        got = seam.assemble(host, fast, offset)
        for a, b in zip(expected[:4], got[:4]):
            if sparse.issparse(a):
                for part in ('indptr', 'indices', 'data'):
                    assert getattr(a, part).dtype == getattr(b, part).dtype
                    assert getattr(a, part).tobytes() == getattr(b, part).tobytes()
            else:
                assert a.dtype == b.dtype and a.tobytes() == b.tobytes()
        assert [(n, t, r, k, why, s) for n, t, r, k, why, s in expected[4]] == list(got[4])
    solution = rng.standard_normal(got[0].shape[0])
    stopped = rng.random(got[0].shape[0]) < .2
    for arrays in (False, True):
        providers = [_Provider(False), _Provider(arrays)]
        seam._commit_reference(None, host, [(n, p, b) for (n, _, b), p in zip(reference, providers)],
                               expected[4], solution, offset, stopped)
        mine = [_Provider(False), _Provider(arrays)]
        seam.commit(None, host, [(n, p, b) for (n, _, b), p in zip(fast, mine)], got[4], solution, offset, stopped)
        for p, q in zip(providers, mine):
            (d0, r0), = p.reports
            (d1, r1), = q.reports
            assert d0.tobytes() == d1.tobytes() and r0['stoppedNodes'] == r1['stoppedNodes']
            if 'tieArrays' in r1:
                tied = [e for e in r0['ties'] if e['status'] == 'tied']
                assert np.array(r1['tieArrays']['forceN'])[r1['tieArrays']['tied']].tolist() == [e['forceN'] for e in tied]
            else:
                assert r0['ties'] == r1['ties']
    # A changed fraction or tie value invalidates the resident matrix exactly.
    host.element_fraction = host.element_fraction * .5
    assert seam.assemble(host, fast, offset)[0].data.tobytes() == \
        seam._assemble_reference(host, reference, offset)[0].data.tobytes()


def test_tie_set_validation_matches_the_per_tie_check():
    good = seam.TieSet([0, 1], [5, 6], np.full((2, 8), .125), [1., 2.], True)
    good.check(2)
    for bad in (seam.TieSet([0, 2], [5, 6], np.full((2, 8), .125), [1., 2.], True),
                seam.TieSet([0, 1], [5, 6], np.full((2, 8), .126), [1., 2.], True),
                seam.TieSet([0, 1], [5, 6], np.full((2, 8), .125), [1., 0.], True),
                seam.TieSet([0, 1], [5, 6], np.full((2, 8), .125), [1., np.nan], True)):
        with pytest.raises(ValueError, match='TIE_INVALID'):
            bad.check(2)
    assert [t.tag for t in seam.TieSet([3], [5], np.full((1, 8), .125), [1.], False, tags=['x:3'])] == ['x:3']
