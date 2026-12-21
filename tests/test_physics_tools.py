"""Native T1 assemblies, posed geometry and swept cover against the operative profiles in local and patient mm."""
import numpy as np
import pytest

from resectionlab import physics_world, surgical_motion as motion, surgical_tool_profiles as profiles

if not physics_world.available():
    pytest.skip(f'native physics world unavailable: {physics_world.unavailable_reason()}', allow_module_level=True)

from sandbox_start import SANDBOX_START  # noqa: E402

native = physics_world.module()
ORIGIN = dict(position=[0., 0., 0.], quaternion=[0., 0., 0., 1.])


def _scene(*entries):
    return native.Scene(np.zeros((1, 1, 1), np.uint16), np.eye(4), [], list(entries))


def _entry(name):
    return dict(id=name, toolShape=physics_world.tool_shape_input(profiles.PROFILE_INDEX[name]))


def _check(rows, expected, tol):
    actual, codes = rows['capsules'], rows['partCodes']
    assert actual.dtype == np.float64 and actual.shape == (len(expected), 7)
    assert codes.dtype == np.uint8 and codes.shape == (len(expected), 2)
    np.testing.assert_allclose(actual, [[*p[0], *p[1], p[2]] for p in expected], rtol=0, atol=tol)
    assert [native.TOOL_ROLES[i] for i in codes[:, 0]] == [p[3] for p in expected]
    if len(expected[0]) == 5:
        assert [native.TOOL_FORMS[i] for i in codes[:, 1]] == [p[4] for p in expected]


@pytest.mark.parametrize('name', profiles.PROFILE_IDS)
def test_assembly(name):
    scene = _scene(_entry(name))
    index = profiles.PROFILE_INDEX[name]
    for jaw in (0., 3.5, 12.):
        _check(scene.posed_tool(name, ORIGIN, jaw), profiles.assembly_segments(index, jaw, 2), 1e-12)


@pytest.mark.parametrize('assembly', [1, 2])
def test_sweep_rotation_ties_and_moving_jaws(assembly):
    index = profiles.PROFILE_INDEX['dural_scissors']
    scene = _scene(dict(id='test', toolShape=physics_world.tool_shape_input(index, assembly)))
    params = dict(operativeToolProfileV1=index, operativeToolAssemblyRevision=assembly,
                  operativeJawSweepFromMm=12., jawOpeningMm=0.)
    for q in ([-1., 0., 0., 0.], [0., 0., 0., -1.], [0., 1e-10, 0., 1.]):
        end = dict(position=[1., -2., 3.], quaternion=q)
        _check(scene.swept_tool('test', ORIGIN, end, 12., 0.),
               motion.swept_envelopes({}, params, ORIGIN, end), 1e-9)


def test_forms_flags_and_digest():
    entries = [_entry(name) for name in profiles.PROFILE_IDS]
    scene = _scene(*entries)
    flags = {}
    for entry in entries:
        for p in scene.tool_shape(entry['id'])['parts']:
            assert flags.setdefault(p['form'], p['flag']) == p['flag']
    assert sorted(flags) == sorted(native.TOOL_FORMS)
    for flag, forms in dict(sharpEdge='blade-heel blade-point scissor-edge', rotaryCutter='fluted-burr side-cutter',
                            electrode='electrode', jaw='serrated-jaw gripping-cup fine-jaw clip-seat dressing-jaw needle-jaw',
                            suction='aspiration-lumen flat-annular-tip suction-lumen', irrigation='irrigation-nozzle').items():
        for form in forms.split():
            assert flags.pop(form) == flag
    assert set(flags.values()) == {'blunt'}
    part = entries[0]['toolShape']['parts'][0]
    part['radius'] += .1
    assert scene.digest != _scene(*entries).digest
    part['form'] = 'unknown'
    with pytest.raises(ValueError, match='tool form unknown'):
        _scene(*entries)


def test_unshaped_world_preserves_pre_t1_archive():
    """The T1 archive (December 14) of a world without material, and of one with an unshaped tool, restores to its
    literal digest and archives byte-identically, before and after a tick. Since d84585fb (December 20, Rigid archive 8)
    a NEW world names its rigid revision before its first detachment or release, so its archive differs from T1 by
    exactly that ``family:rigid`` section; the T1 archive is that baseline with the section left out (421 bytes)."""
    from test_physics_bone import _families, _without
    for scene, digest in [(_scene(), '64de7f878a1cbe52167c8af950bb1398f811354f70bf52f75785568e2cf40b2b'),
                          (_scene({'id': 'unshaped'}), '1d90005864c93fe2058829569282d8334efa67a9d62c162a481053dd407bc697')]:
        new = native.World(scene).snapshot()
        families = _families(new)[0]
        assert [(name, version) for name, version, *_ in families] == [('rigid', 8)]
        t1 = _without(new, 'rigid')
        assert len(t1) == 421 and not _families(t1)[0]
        world = native.World(scene)
        world.restore(t1)
        assert world.digest() == 'sha256:' + digest and world.snapshot() == t1
        world.tick()
        world.restore(t1)
        assert world.digest() == 'sha256:' + digest and world.snapshot() == t1
        assert world.posed_tool('left')['capsules'].shape == (0, 7)
        assert np.isinf(world.tool_distance())


def test_jaw_frames_restore_and_exchange():
    name = 'tumor_forceps'
    index = profiles.PROFILE_INDEX[name]
    scene = _scene(_entry(name), _entry('scalpel'))
    hands = {'left': {'instrument': name}, 'right': {'instrument': 'scalpel', 'parameters': {'jawOpeningMm': 9.}}}
    runner = native.Runner(scene, hands, real_time=False)
    first, fixed = runner.frame()['hands']
    _check(first, profiles.profile_segments(index, 2.), 1e-12)
    assert first['jawOpeningMm'] == 2. and fixed['jawOpeningMm'] == 0.
    runner.post(dict(command='setGoal', goal=dict(kind='place', slot='left', pose=ORIGIN, parameters={'jawOpeningMm': 8.})))
    runner.step(1)
    hand = runner.frame()['hands'][0]
    assert hand['jawOpeningMm'] == 8.
    _check(hand, profiles.profile_segments(index, 8.), 1e-12)
    world = native.World(scene, hands)
    world.restore(runner.snapshot())
    assert world.tool_shape('left') == scene.tool_shape(name)
    _check(world.posed_tool('left'), profiles.assembly_segments(index, 8., 2), 1e-12)
    world.set_goal(dict(kind='exchange', slot='left', instrument='scalpel'))
    world.tick()
    assert world.tool_shape('left')['instrument'] == 'scalpel'
    runner.post(dict(command='pause'))
    runner.post(dict(command='reset'))
    assert runner.step(1) == 0
    reset = runner.frame()
    assert reset['control'] and reset['worldTicks'] == 0
    _check(reset['hands'][0], profiles.profile_segments(index, 2.), 1e-12)
    with native.Runner(scene, hands, real_time=True) as paced:
        _check(paced.wait_frame(0, 2.)['hands'][0], profiles.profile_segments(index, 2.), 1e-12)
        assert paced.stats()['pythonEntries'] == 0
    receipt = physics_world.receipt()
    assert 'tools.o' in receipt['physicsObjects'] and receipt['physicsObjectsPythonSymbols'] == 0


def test_segment_clearance():
    def segment(name, a, b):
        entry = _entry('cranial_drill')
        entry['id'] = name
        shape = entry['toolShape']
        shape['parts'] = [dict(shape['parts'][0], a0=a, b0=b, radius=.5)]
        shape['distalCount'] = 1
        return entry

    left = segment('a', (-1, 0, 0), (1, 0, 0))
    for a, b, gap in [((0, -2, 0), (0, 2, 0), -1.), ((0, -2, 3), (0, 2, 3), 2.),
                      ((0, 1, 0), (2, 1, 0), 0.), ((4, 4, 0), (4, 4, 0), 4.)]:
        scene = _scene(left, segment('b', a, b))
        world = native.World(scene, {'left': {'instrument': 'a'}, 'right': {'instrument': 'b'}})
        assert world.tool_distance() == pytest.approx(gap)


@pytest.fixture(scope='module')
def prepared():
    # Reuse U1's module cache when the grid and tools run together, including its optional-package skip.
    from test_physics_grid import _start
    return _start(SANDBOX_START)[:2]


def test_prepared_catalogue_pose_and_sweep(prepared):
    engine, scene = prepared
    rng = np.random.default_rng(1426)

    def pose():
        return dict(position=rng.normal(size=3).tolist(), quaternion=rng.normal(size=4).tolist())

    for name, tool in engine.tools.items():
        params = engine.parameters({'instrument': name, 'parameters': {}})
        assert scene.tool_shape(name)['profileId'] == profiles.PROFILE_IDS[params['operativeToolProfileV1'] - 1]
        for i in range(8):
            start, end = pose(), pose()
            if i == 0:
                end['quaternion'] = start['quaternion']
            x0, x1 = rng.uniform(0, 12, size=2)
            params.update(jawOpeningMm=x1, operativeJawSweepFromMm=x0)
            _check(scene.posed_tool(name, end, x1), motion.envelopes(tool, params, **end), 1e-9)
            _check(scene.swept_tool(name, start, end, x0, x1), motion.swept_envelopes(tool, params, start, end), 1e-9)


def test_declared_exact_solids(prepared):
    from resectionlab import surgical_cusa_flat_tip as flat
    engine, scene = prepared
    world = native.World(scene, {slot: dict(instrument=name, position=[4., 5., 6.], quaternion=[0., 1., 0., 1.])
                                 for slot, name in [('left', 'cusa'), ('right', 'frazier_suction')]})
    tube = world.posed_tool('left')['flatTube']
    assert tube['innerRadius'] == flat.inner_radius(engine) == .785
    assert tube['outerRadius'] == flat.outer_radius(engine) == 1.
    assert tube['openBore'] == flat.open_bore(engine)
    assert tube['length'] == pytest.approx(12.)
    np.testing.assert_allclose(tube['start'], [-8., 5., 6.], atol=1e-12)
    mouth = world.posed_tool('right')['suctionMouth']
    stock = profiles.frazier_suction_mouth()
    assert (mouth['innerRadius'], mouth['outerRadius']) == (stock.inner_radius_mm, stock.outer_radius_mm)
    np.testing.assert_allclose(mouth['start'], [0., 5., 6.], atol=1e-12)
    assert mouth['end'] == tube['end'] == (4., 5., 6.)
