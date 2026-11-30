"""Engine-speed batch 3a: the optimised per-substep paths are bit-exact with their references.

Each optimised path keeps its original implementation reachable through
``reference_paths.use_reference`` (``RESECTIONLAB_REFERENCE_PATHS=lattice-tick,
scene-metadata,cusa-contacts,material-ids`` in a fresh process).

Two oracles, as in batch 2:

* dual-run: every call of an optimised entry point first runs the reference
  on a deep copy, then the optimised path on the live engine; results and
  states must be the same graph (types, dict insertion order, float bits).
  Existing generated scenarios run under it.
* checkpoint: two engines restored from a saved real-head checkpoint replay
  the same recorded actions, one on the reference paths and one optimised,
  and the state id must agree after every substep. These checkpoints are
  git-ignored local outputs; the tests skip when they are absent.
"""
import contextlib
import copy
import os
from pathlib import Path
import sys

import numpy as np
import pytest

from resectionlab import reference_paths
from resectionlab import surgical_cusa_v4
from resectionlab import surgical_deformation_v2
from resectionlab import surgical_effects

import test_surgical_brain_shift as brain_shift_tests
import test_surgical_cusa_v4 as cusa_tests
import test_surgical_deformation_v2 as deformation_tests
import test_surgical_vessel_lumen as lumen_tests
import test_surgical_position_integration as posture_tests
import test_surgical_vessel_rods as rod_tests
from test_surgical_brain_shift import case, realism  # noqa: F401  (fixtures)
from test_surgical_field_tick_speed import identical

BATCH3A = frozenset({'lattice-tick', 'scene-metadata', 'cusa-contacts', 'material-ids'})


@contextlib.contextmanager
def reference(names=BATCH3A):
    saved = reference_paths.use_reference
    reference_paths.use_reference = lambda name: name in names or saved(name)
    try:
        yield
    finally:
        reference_paths.use_reference = saved


def shadow_of(engine):
    shadow = copy.copy(engine)
    shadow.state = copy.deepcopy(engine.state)
    return shadow


def dual_call(function, engine, *args, compare_result=True, **kwargs):
    """Reference on a deep copy, then optimised on the engine; same errors, results and state."""
    shadow = shadow_of(engine)
    error = None
    with reference():
        try:
            expected = function(shadow, *args, **kwargs)
        except Exception as caught:
            error = caught
    if error is not None:
        with pytest.raises(type(error)) as raised:
            function(engine, *args, **kwargs)
        assert str(raised.value) == str(error)
        identical(shadow.state, engine.state)
        raise raised.value
    result = function(engine, *args, **kwargs)
    if compare_result:
        identical(expected, result, 'result')
    identical(shadow.state, engine.state)
    return result


class Dual:
    def __init__(self, monkeypatch):
        self.calls = {'lattice': 0, 'limiter': 0, 'free': 0}
        tick = surgical_deformation_v2.tick
        limiter = surgical_cusa_v4.contact_limited_pose
        free = surgical_cusa_v4._free_cell

        def dual_limiter(engine, *args, **kwargs):
            self.calls['limiter'] += 1
            return dual_call(limiter, engine, *args, **kwargs)

        def dual_free(engine, *args, **kwargs):
            self.calls['free'] += 1
            return dual_call(free, engine, *args, **kwargs)

        monkeypatch.setattr(surgical_cusa_v4, 'contact_limited_pose', dual_limiter)
        monkeypatch.setattr(surgical_cusa_v4, '_free_cell', dual_free)

        def dual_tick(engine, dt, **kwargs):
            self.calls['lattice'] += 1
            return dual_call(tick, engine, dt, **kwargs)

        monkeypatch.setattr(surgical_deformation_v2, 'tick', dual_tick)
        monkeypatch.setattr(deformation_tests, 'tick', dual_tick)


@pytest.fixture
def dual(monkeypatch):
    return Dual(monkeypatch)


# ---------------------------------------------------------------------------
# Lattice tick.

LATTICE_SCENARIOS = [
    deformation_tests.test_neighbors_deform_smoothly_and_recover_over_time,
    deformation_tests.test_nonuniform_partition_and_replay_are_identical,
    deformation_tests.test_strain_screen_matches_full_scalar_projection_during_contact_and_recovery,
    deformation_tests.test_two_holds_and_removal_never_regenerate,
    deformation_tests.test_cut_bonds_do_not_transmit_to_isolated_node,
    deformation_tests.test_stiffness_caps_and_fixed_material,
    deformation_tests.test_obstacle_stop_preserves_neighbor_strain_bound,
    posture_tests.test_same_recorded_exposure_prefix_has_position_dependent_gravity_and_conservative_flow,
]


@pytest.mark.parametrize('scenario', LATTICE_SCENARIOS, ids=[s.__name__ for s in LATTICE_SCENARIOS])
def test_generated_lattice_scenarios_tick_identically(dual, scenario, monkeypatch):
    import inspect
    scenario(*([monkeypatch] if 'monkeypatch' in inspect.signature(scenario).parameters else []))
    assert dual.calls['lattice']


def test_lattice_views_follow_ledger_edits_and_odd_shapes():
    """Cut and removed ledgers edited in place, appended, or of other shapes still match the reference."""
    from resectionlab import surgical_deformation_v2 as brain
    e, c = deformation_tests.held()
    shape = e.scene.shape
    row, plane = shape[2], shape[1] * shape[2]
    edits = [
        lambda: None,
        lambda: e.state['cutEdges'].append([c, c + 1]),
        lambda: e.state['cutEdges'][0].__setitem__(1, c - 1),           # in-place element edit
        lambda: e.state['cutEdges'].append((c, c + row)),               # tuple element
        lambda: e.state['cutEdges'].append(np.array([c, c - row])),     # array element (ignored)
        lambda: e.state['cutEdges'].pop(),
        lambda: e.state['removed'].append(c + 3 * row),
        lambda: e.state['removed'].__setitem__(-1, float(c + 2 * plane)),
        lambda: e.state.__setitem__('removed', list(e.state['removed'])),
        lambda: e.state['removed'].append(True),
        lambda: e.state['transectedEdges'].append([c - plane, c]),
        lambda: e.state.pop('transectedEdges'),
    ]
    for edit in edits:
        edit()
        dual_call(brain.tick, e, .05)
        dual_call(brain.tick, e, 1 / 240)
        dual_call(brain.tick, e, 1 / 240)


def test_coupled_vessel_rod_lattice_ticks_identically():
    """Glioma materials with soft vessel contact, attachment springs and a severed copy."""
    from resectionlab import surgical_vessel_rods as rods
    from resectionlab.surgical_engine import SurgicalEngine
    from resectionlab.surgical_scene import SurgicalScene, propagate_original_target_memberships
    legacy = rod_tests._fixture(guarded=True, vertex_transport=True, section_mechanics=True, conditioned=True,
                                soft_contact=True, bounded_tissue=True, shared_support=True)
    source = legacy.scene
    active = SurgicalScene(source.labels, source.affine, source.regions, source.source, {
        **source.properties, rods.ATTACHMENT_COUPLING_PROPERTY: rods.ATTACHMENT_COUPLING_POLICY})
    coupled = SurgicalEngine(propagate_original_target_memberships(source, active))
    definition = rods.definitions(coupled)
    receiver = max((cell for _, cell in definition.supports),
                   key=lambda cell: sum(target == cell for _, target in definition.supports))
    bindings = [(site, cell) for site, cell in definition.supports if cell == receiver]
    severed = coupled.clone()
    severed.state['cutEdges'] = sorted(sorted((definition.cells[site], cell)) for site, cell in bindings)
    for engine in (legacy, coupled, severed):
        for site, _ in bindings:
            engine.state['deformation'][str(definition.cells[site])] = [0., 0., -.045]
    for engine in (legacy, severed, coupled):
        for dt in (4 * rods.STEP_SECONDS, .1, .05):
            dual_call(surgical_deformation_v2.tick, engine, dt)
    assert coupled.state['deformationModel']['active']


def test_materials_view_equals_scalar_lookup():
    from resectionlab import surgical_deformation_v2 as brain
    e = deformation_tests.engine()
    e.scene.labels.ravel()[::7] = 2
    e.scene.labels.ravel()[::11] = 3
    e.scene.labels.ravel()[5] = 9
    ids = list(range(0, e.scene.labels.size, 3)) + [-1, 4]
    expected = tuple(brain._material(e, c) for c in ids)
    identical(expected, brain._materials(e, ids))
    with reference():
        identical(expected, brain._materials(e, ids))


# ---------------------------------------------------------------------------
# CUSA contact search and outlet.

CUSA_SCENARIOS = [getattr(cusa_tests, name) for name in sorted(dir(cusa_tests))
                  if name.startswith('test_') and not __import__('inspect').signature(getattr(cusa_tests, name)).parameters]


@pytest.mark.parametrize('scenario', CUSA_SCENARIOS, ids=[s.__name__ for s in CUSA_SCENARIOS])
def test_cusa_scenarios_search_identically(dual, scenario):
    scenario()


def test_cusa_scenarios_reach_both_optimised_paths(dual):
    for scenario in CUSA_SCENARIOS:
        scenario()
    assert dual.calls['limiter'] and dual.calls['free']


def test_unchanged_state_scope_is_bound_to_its_engine():
    from resectionlab import surgical_vessel_lumen as lumen
    engine = object()
    with lumen.unchanged_state(engine):
        scope = lumen._unchanged_sections.get()
        assert scope[0] is engine and scope[1] == {}
        with reference():
            with lumen.unchanged_state(engine):
                assert lumen._unchanged_sections.get() is scope
    assert lumen._unchanged_sections.get() is None


def _lumen_engines():
    engine, _, cell = lumen_tests.fixture(local_support=True, local_ends=True)
    removed = copy.copy(engine)
    removed.state = copy.deepcopy(engine.state)
    removed.state['removed'] = sorted([cell(6), cell(9)])
    yield engine
    yield removed
    yield lumen_tests.fixture()[0]
    yield lumen_tests.return_bend_fixture(True)
    yield lumen_tests.return_bend_fixture(False)


@pytest.mark.parametrize('index', range(5))
def test_refined_contacts_in_an_unchanged_state_scope_equal_unscoped(index):
    """Repeated capsule queries share section geometry inside the scope; every answer is unchanged."""
    from resectionlab import surgical_vessel_lumen as lumen
    engine = list(_lumen_engines())[index]
    rng = np.random.default_rng(index)
    low, high = np.zeros(3), np.asarray(engine.scene.shape, float) - 1
    queries = [(rng.uniform(low, high), rng.uniform(low, high), float(rng.uniform(.05, 1.2))) for _ in range(40)]
    queries += [(a, a, r) for a, _, r in queries[:10]] + queries[:5]
    expected = []
    with reference():
        for a, b, r in queries:
            expected.append(engine.touched(a, b, r))
    state = copy.deepcopy(engine.state)
    with lumen.unchanged_state(engine):
        result = [engine.touched(a, b, r) for a, b, r in queries]
        assert lumen._unchanged_sections.get()[1]
    identical(expected, result, 'contacts')
    identical(state, engine.state)


def test_shifted_material_ids_equal_the_sparse_lookup(realism):  # noqa: F811
    from resectionlab import surgical_brain_shift
    engine = brain_shift_tests.settled_engine(realism)
    owner = engine.occupancy()
    assert isinstance(owner, surgical_brain_shift.ShiftedOccupancy)
    size = len(owner.labels)
    rng = np.random.default_rng(5)
    covers = [rng.integers(0, size, n) for n in (1, 7, 300, 5000)] * 3 + [np.arange(size), np.zeros(0, np.int64)]
    shared = owner._shift.member_locations[:50]
    covers.append(np.concatenate([shared, list(owner.moved)[:50], list(owner._overrides)[:50]]).astype(np.int64))
    for index, cover in enumerate(covers):  # the whole-grid cover makes the owner keep its value array
        with reference():
            expected = owner.material_ids(cover)
        identical(expected, owner.material_ids(cover), f'cover {index}')
    assert owner._dense is not None


# ---------------------------------------------------------------------------
# Scene metadata proof.

@pytest.mark.parametrize('edit', ['none', 'int-to-float', 'float-to-int', 'bool', 'nested', 'reorder', 'tuple',
                                  'add', 'region', 'negative-zero', 'restore', 'properties'])
def test_scene_metadata_edits_are_refused_exactly_as_by_the_digest(edit):
    from resectionlab.surgical_physics_v2 import default_profile
    from resectionlab.surgical_scene import SurgicalScene
    labels = np.zeros((4, 4, 4), np.uint16)
    labels[1, 1, 1] = 1
    scene = SurgicalScene(labels, np.eye(4), [{'id': 1, 'name': 'cortex', 'material': 'soft_tissue'}],
                          {'caseId': 'metadata-proof', 'count': 1, 'scale': 2.5, 'zero': 0., 'flag': 1,
                           'nest': {'k': [1, 2.]}}, {'tissuePhysicsV2': default_profile()})
    scene.require_cache_source()
    scene.require_cache_source()  # the encoding is now remembered
    source = scene.source
    if edit == 'int-to-float':
        source['count'] = 1.
    elif edit == 'float-to-int':
        source['nest']['k'][1] = 2
    elif edit == 'bool':
        source['flag'] = True
    elif edit == 'nested':
        source['nest']['k'][1] = 2. + 1e-15
    elif edit == 'reorder':
        scene.source = dict(reversed(list(source.items())))
    elif edit == 'tuple':
        source['nest']['k'] = (1, 2.)
    elif edit == 'add':
        source['new'] = None
    elif edit == 'region':
        scene.regions[0]['name'] = 'changed'
    elif edit == 'negative-zero':
        source['zero'] = -0.
    elif edit == 'restore':
        source['scale'] = 3.5
        with pytest.raises(ValueError):
            scene.require_cache_source()
        source['scale'] = 2.5
    elif edit == 'properties':
        scene.properties['tissuePhysicsV2'] = copy.deepcopy(scene.properties['tissuePhysicsV2'])
        scene.properties['extra'] = 1
    with reference():
        try:
            scene.require_cache_source()
            expected = None
        except ValueError as error:
            expected = str(error)
    try:
        scene.require_cache_source()
        result = None
    except ValueError as error:
        result = str(error)
    assert result == expected
    assert (expected is None) == (edit in ('none', 'reorder', 'restore', 'tuple'))


# ---------------------------------------------------------------------------
# Real-head checkpoints (git-ignored local outputs; skipped when absent).

ROOT = Path(__file__).resolve().parents[1]
OPERATION = ROOT / 'testcases/outputs/surgical-realism-20261129/operation'
PACKAGE = OPERATION / 'run9/last-accepted.ressectionlab'
CHECKPOINTS = {
    'B-debulk': (OPERATION / 'run8/first-cusa-contact.ressectionlab', 2),
    'C-field': (OPERATION / 'run8/stage-4-wet.ressectionlab', 1),
    'D-late-park': (OPERATION / 'run8/stage-5-controlled.ressectionlab', 3),
    'E-haemostasis': (OPERATION / 'run9/haemostasis.ressectionlab', 2),
}
ACTIONS = os.environ.get('RESECTIONLAB_DIFFERENTIAL_ACTIONS')


@pytest.fixture(scope='module')
def recorded():
    if not PACKAGE.exists():
        pytest.skip('real-head operation package is not present (git-ignored local output)')
    sys.path.insert(0, str(ROOT / 'scripts'))
    import engine_segment_bench as bench
    scene, record, _ = bench.load_package(PACKAGE)
    return bench, scene, record, bench.expected_ids(PACKAGE, record)


def _replay(bench, scene, record, expected, checkpoint, count, *, use_reference):
    engine, start = bench.start_from_checkpoint(scene, record, checkpoint, expected)
    ids = []
    tick = surgical_effects.tick_fields

    def recording(working, dt):  # Substeps run on the step's transition clone.
        tick(working, dt)
        ids.append(working.state_id)

    surgical_effects.tick_fields = recording
    try:
        with (reference() if use_reference else contextlib.nullcontext()):
            bench.run_segment(engine, record, start, count, expected)
    finally:
        surgical_effects.tick_fields = tick
    return engine, ids


@pytest.mark.parametrize('name', sorted(CHECKPOINTS))
def test_real_checkpoint_substeps_have_identical_state_ids(recorded, name):
    bench, scene, record, expected = recorded
    checkpoint, count = CHECKPOINTS[name]
    if not checkpoint.exists():
        pytest.skip(f'{checkpoint.name} is not present')
    count = int(ACTIONS or count)
    reference_engine, reference_ids = _replay(bench, scene, record, expected, checkpoint, count, use_reference=True)
    optimised_engine, optimised_ids = _replay(bench, scene, record, expected, checkpoint, count, use_reference=False)
    assert reference_ids, 'no substep ran'
    print(f'{name}: {count} actions, {len(reference_ids)} substeps compared')
    first = next((i for i, (a, b) in enumerate(zip(reference_ids, optimised_ids)) if a != b), None)
    assert first is None and len(reference_ids) == len(optimised_ids), f'first differing substep {first}'
    identical(reference_engine.state, optimised_engine.state)
