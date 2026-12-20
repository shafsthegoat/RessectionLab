"""Sandbox Bring must offer exactly the same ordered candidates to live clearance."""
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from resectionlab import desktop_bridge as bridge, physics_world, reference_paths
from resectionlab import surgical_patch_centre as centre, surgical_pial_boundary as pial
from resectionlab.surgical_scene import SurgicalScene
from tests.test_surgical_pial_boundary import scene_and_asset

native = pytest.mark.skipif(not physics_world.available(), reason='requires _physics_cpp')
PATH = 'sandbox-working-sites'


def _scene():
    legacy, asset = scene_and_asset(top=5.)
    cells = [int(np.ravel_multi_index((x, y, 7), legacy.shape)) for x in range(2, 7) for y in range(2, 7)]
    properties = {**legacy.properties, pial.PROPERTY: pial.declaration(asset, legacy),
                  'operativeExposureV1': {'bodies': {'dura': {'cells': cells, 'outward': [0., 0., 1.]}}}}
    return SurgicalScene(legacy.labels, legacy.affine, legacy.regions, legacy.source, properties)


def _request(scene, point, clearance):
    engine = SimpleNamespace(scene=scene, state={})
    session = SimpleNamespace(surgical_sessions={'case': (None, engine)})
    args = dict(caseHash='case', pointRasMm=list(point), slot='left')
    return bridge.sandbox_working_site(session, args, clearance)


def _candidates(scene, point):
    result = []

    def capture(candidates, *_, surface=False, **__):
        if surface:
            return None   # the pointed place is asked after a registered refusal; these tests are about the registered candidates
        result.extend((c['site'].tobytes(), c['normal'].tobytes(), c['veins']) for c in candidates)
        return {'status': 'refused', 'code': 'TEST'}

    answer = _request(scene, point, capture)
    assert answer['code'] == ('TEST' if result else 'NO_SITE_NEAR')
    return result


def test_missing_extension_and_reference_switch_keep_the_scalar_path(monkeypatch):
    scene = _scene()
    point = [6., 26., -17.]
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', {PATH})
    expected = _candidates(scene, point)
    assert expected and not hasattr(pial._surface(scene), '_working_site_index')
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', set())
    monkeypatch.setattr(physics_world, 'module', lambda: None)
    assert _candidates(scene, point) == expected
    assert _request(scene, point, None)['status'] == 'site'


@native
def test_the_index_never_reuses_clearance_and_observes_binding_checks(monkeypatch):
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', set())
    scene = _scene()
    point = np.array([6., 26., -17.])
    scene._sandbox_vessel_xyz = point + [[0., 0., 0.], [4.5, 0., 0.], [0., 0., -1.], [0., 0., 40.]]
    calls = []

    def live(candidates, *_, surface=False, **__):
        if surface:
            return None
        calls.append(candidates[0]['veins'])
        return {'status': 'refused', 'code': str(len(calls))}

    assert _request(scene, point, live)['code'] == '1'
    surface = pial._surface(scene)
    index = surface._working_site_index
    assert _request(scene, point, live)['code'] == '2'
    assert calls == [1, 1] and surface._working_site_index is index
    # Clearing the registered geometry must not allow a stale index to answer.
    scene._source_pial_surface = object()
    with pytest.raises(ValueError, match='pial contact geometry changed'):
        _request(scene, point, live)


@native
def test_oversized_index_falls_back_without_losing_candidates(monkeypatch):
    scene = _scene()
    point = [6., 26., -17.]
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', {PATH})
    expected = _candidates(scene, point)
    monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', set())

    def too_large(*args):
        raise OverflowError('Site grid too large')

    monkeypatch.setattr(physics_world, 'module', lambda: SimpleNamespace(SiteIndex=too_large))
    assert _candidates(scene, point) == expected
    assert not hasattr(pial._surface(scene), '_working_site_index')


def _layers(angle, reflect=False):
    affine = np.eye(4)
    affine[:3, :3] = Rotation.from_rotvec([angle, 0.02 * angle, 0.15 * angle]).as_matrix() @ np.diag(
        [0.8, 1.0, 1.1]
    )
    if reflect:
        affine[:3, 0] *= -1
    affine[:3, 3] = [-1.0, -2.0, -3.0]
    inverse = np.linalg.inv(affine)
    shape = (9, 9, 30)
    opening = [int(np.ravel_multi_index((x, y, 5), shape)) for x in range(2, 7) for y in range(2, 7)]
    ijk = np.array([[x, y, z] for z in (7.0, 10.0) for x in range(9) for y in range(9)], dtype="f")
    rest = ijk @ affine[:3, :3].T + affine[:3, 3]
    faces = np.array(
        [
            f
            for start in [0, 81]
            for i in range(8)
            for j in range(8)
            for k in [start + 9 * i + j]
            for f in [(k, k + 9, k + 10), (k, k + 10, k + 1)]
        ]
    )
    if reflect:
        faces = faces[:, ::-1].copy()
    means = rest[faces].mean(axis=1)
    extent = float(np.linalg.norm(rest[faces] - means[:, None, :], axis=2).max())
    trusted = np.arange(len(faces)) % 7 != 0
    surface = SimpleNamespace(
        ijk=ijk, rest=rest, faces=faces, tree=cKDTree(means), extent=extent, trusted=trusted
    )
    return SimpleNamespace(
        require_cache_source=lambda: None,
        inverse=inverse,
        affine=affine,
        properties={"operativeExposureV1": dict(bodies=dict(dura=dict(cells=opening, outward=(affine[:3, 2] / 1.1).tolist()))), pial.PROPERTY: {}},
        shape=shape,
        surface=surface,
        _sandbox_vessel_xyz=np.random.default_rng(72).uniform([-8, -8, -8], [18, 18, 30], (1000, 3)),
    )


@native
@pytest.mark.parametrize('angle, reflect', [(0., False), (.68, False), (.3, True)])
def test_ordered_sites_on_two_layers_with_untrusted_faces(monkeypatch, angle, reflect):
    scene = _layers(angle, reflect)
    monkeypatch.setattr(pial, '_surface', lambda s: s.surface)
    for xyz in ([4., 4., 8.], [7.1, 2.8, 5.], [90., -95., 72.]):
        target = scene.affine[:3, :3] @ xyz + scene.affine[:3, 3]
        monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', {PATH})
        expected = _candidates(scene, target)
        assert bool(expected) == (xyz[0] < 90)
        monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', set())
        assert _candidates(scene, target) == expected

    # Include flap half-cell ties, the depth limit, outer hits past the end of the
    # segment that occlude the lower layer, and retries after an unsupported face.
    index = scene.surface._working_site_index
    for x in (1.5, 4., 4.5, 6.5):
        for z in (10., 10. - 8 / 1.1, 10. + 8 / 1.1, 2., 19.):
            point = scene.affine[:3, :3] @ [x, x, z] + scene.affine[:3, 3]
            expected = next(centre.registered_sites(scene, {'corticalContactRasMm': point}), None)
            found = index.hits(scene, scene.surface, point[None, :])
            if expected is None:
                assert found is None
            else:
                np.testing.assert_array_equal((found[0][0], found[1][0]), expected)


@native
def test_native_index_checks_input_sizes_and_bounds():
    cls = physics_world.module().SiteIndex
    ijk = np.eye(3)
    with pytest.raises(ValueError, match='Invalid pial vertex'):
        cls(ijk, [[0, 1, 3]], [[0, 0]], 1, 1)
    with pytest.raises(OverflowError, match='grid too large'):
        cls(ijk, [[0, 1, 2]], [[0, 0]], 5000, 5000)
    index = cls(ijk, [[0, 1, 2]], [[0, 0]], 1, 1)
    with pytest.raises(ValueError, match='Invalid site rays'):
        index.pairs([[0., 0.]], [[0, 0]], 10., True)


@native
def test_prepared_site_candidate_parity_and_timing(monkeypatch, tmp_path):
    """Report search time before live clearance, without a machine-dependent timing threshold."""
    import json
    from statistics import median
    from time import perf_counter

    from sandbox_start import SANDBOX_START
    from test_surgical_episode_bridge import request

    path = SANDBOX_START.with_name('registered-site.json')
    if not SANDBOX_START.exists() or not path.exists():
        pytest.skip('requires a local Sandbox start and registered-site.json')
    point = json.loads(path.read_text())['posedPiaRasMm']
    session = bridge.BridgeSession(tmp_path)
    try:
        case = request(session, 'loadCase', path=str(SANDBOX_START.resolve()))['caseHash']
        request(session, 'surgicalRehearsal', caseHash=case, command='resumeSavedState', practiceHistory='selected')
        engine = session.surgical_sessions[case][1]
        before = engine.state_id
        scene = engine.scene

        def timed():
            start = perf_counter()
            candidates = _candidates(scene, point)
            return (perf_counter() - start) * 1000, candidates

        monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', {PATH})
        expected = _candidates(scene, point)  # Populate the shared pial surface and vessel coordinates.
        assert expected
        reference = [timed() for _ in range(3)]
        monkeypatch.setattr(reference_paths, 'REFERENCE_PATHS', set())
        cold = timed()
        assert hasattr(pial._surface(scene), '_working_site_index')
        warm = [timed() for _ in range(7)]
        assert all(rows == expected for _, rows in [*reference, cold, *warm])
        assert engine.state_id == before
        print(f'{len(expected)} candidates, median scalar {median(t for t, _ in reference):.2f} ms, '
              f'first indexed {cold[0]:.2f} ms, median warm {median(t for t, _ in warm):.2f} ms')
    finally:
        session.close()
