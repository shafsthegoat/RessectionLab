"""Engine-speed batch 2: the optimised field tick is bit-exact with its reference paths.

Each optimised function keeps its original implementation reachable through
``reference_paths.use_reference`` (``RESECTIONLAB_REFERENCE_PATHS=fields,
occupancy-lookup,fluid-relax,ooze-scan,dressing-geometry,exposed-patch``).

Two oracles:

* dual-run: every call of the field tick (and of the exposed-patch and shifted
  occupancy builders) first runs the reference implementation on a deep copy,
  then the optimised one on the live engine, and the two states must be the
  same graph: same types, same dict insertion order, same float bits. Existing
  generated scenarios (fluid overflow, posture relaxation, vessel wounds,
  tumour ooze, legacy and field dressings, brain shift) run under it.
* checkpoint: two engines restored from a saved real-head checkpoint replay the
  same recorded actions, one on the reference paths and one optimised, and the
  state id must agree after every substep. These checkpoints are git-ignored
  local outputs; the tests skip when they are absent.
"""
import contextlib
import copy
import os
from pathlib import Path
import struct
import sys

import numpy as np
import pytest

from resectionlab import reference_paths
from resectionlab import surgical_brain_shift
from resectionlab import surgical_effects
from resectionlab import surgical_position

import test_surgical_brain_shift as brain_shift_tests
import test_surgical_field_dressing as dressing_tests
import test_surgical_position as position_tests
import test_surgical_position_integration as posture_tests
import test_surgical_vessel_bleeding as bleeding_tests
from test_surgical_brain_shift import case, realism  # noqa: F401  (fixtures)
from test_surgical_field_dressing import coupon  # noqa: F401  (fixture)

BATCH2 = frozenset({'fields', 'occupancy-lookup', 'fluid-relax', 'ooze-scan', 'dressing-geometry', 'exposed-patch'})


@contextlib.contextmanager
def reference(names=BATCH2):
    saved = reference_paths.use_reference
    reference_paths.use_reference = lambda name: name in names or saved(name)
    try:
        yield
    finally:
        reference_paths.use_reference = saved


def _bits(value):
    return struct.pack('<d', float(value))


def identical(a, b, path='state'):
    """Same graph: exact types, dict insertion order, list order and float bit patterns."""
    assert type(a) is type(b), f'{path}: {type(a).__name__} != {type(b).__name__}'
    if type(a) is dict:
        assert list(a) == list(b), f'{path}: key order or keys differ'
        for key in a:
            identical(a[key], b[key], f'{path}.{key}')
    elif type(a) in (list, tuple):
        assert len(a) == len(b), f'{path}: length {len(a)} != {len(b)}'
        for index, (x, y) in enumerate(zip(a, b)):
            identical(x, y, f'{path}[{index}]')
    elif isinstance(a, (float, np.floating)):
        assert _bits(a) == _bits(b), f'{path}: {a!r} != {b!r}'
    elif isinstance(a, np.ndarray):
        assert a.dtype == b.dtype and a.shape == b.shape and a.tobytes() == b.tobytes(), path
    else:
        assert a == b, f'{path}: {a!r} != {b!r}'


class Dual:
    """Install reference-then-optimised dual runs on the batch-2 entry points."""

    def __init__(self, monkeypatch):
        self.calls = {'tick_fields': 0, 'activate_exposed_patch': 0, 'occupancy': 0}
        self.wet_ticks = 0
        tick = surgical_effects.tick_fields
        patch = surgical_position.activate_exposed_patch
        relax = surgical_position.relax_fluid
        build = surgical_brain_shift.occupancy

        def shadow_of(engine):
            shadow = copy.copy(engine)
            shadow.state = copy.deepcopy(engine.state)
            trace = getattr(engine, '_flow_display_trace', None)
            if trace is not None:
                shadow._flow_display_trace = copy.deepcopy(trace)
            return shadow

        def compare(shadow, engine):
            identical(shadow.state, engine.state)
            trace = getattr(engine, '_flow_display_trace', None)
            if trace is not None:
                identical(copy.deepcopy(shadow._flow_display_trace.__dict__), copy.deepcopy(trace.__dict__), 'flow')

        def dual_tick(engine, dt):
            self.calls['tick_fields'] += 1
            self.wet_ticks += bool(engine.state.get('fluid'))
            shadow = shadow_of(engine)
            error = None
            with reference():
                try:
                    tick(shadow, dt)
                except Exception as caught:  # The optimised path must fail the same way.
                    error = caught
            if error is not None:
                with pytest.raises(type(error)) as raised:
                    tick(engine, dt)
                assert str(raised.value) == str(error)
                raise raised.value
            tick(engine, dt)
            compare(shadow, engine)

        def dual_patch(engine, **kwargs):
            self.calls['activate_exposed_patch'] += 1
            shadow = shadow_of(engine)
            with reference():
                expected = patch(shadow, **kwargs)
            result = patch(engine, **kwargs)
            identical(expected, result, 'patch')
            compare(shadow, engine)
            assert (getattr(shadow, '_patient_position_patch_signature', None)
                    == getattr(engine, '_patient_position_patch_signature', None))
            return result

        def dual_relax(engine, dt, **kwargs):
            shadow = shadow_of(engine)
            with reference():
                expected = relax(shadow, dt, **kwargs)
            result = relax(engine, dt, **kwargs)
            identical(expected, result, 'transfers')
            compare(shadow, engine)
            return result

        def dual_occupancy(engine, *, soft_pairs=None):
            self.calls['occupancy'] += 1
            # Recompute the reference raster independently of the engine's cached pairs.
            with reference():
                expected = build(engine)
            result = build(engine, soft_pairs=soft_pairs)
            for name in ('cleared', 'moved', 'memberships'):
                identical(copy.deepcopy(getattr(expected, name)), copy.deepcopy(getattr(result, name)), name)
            assert np.array_equal(np.asarray(expected), np.asarray(result))
            ids = np.arange(len(result.labels), dtype=np.int64)
            assert np.array_equal(result.values_many(ids), np.asarray(expected))
            return result

        monkeypatch.setattr(surgical_effects, 'tick_fields', dual_tick)
        monkeypatch.setattr(surgical_position, 'activate_exposed_patch', dual_patch)
        monkeypatch.setattr(surgical_position, 'relax_fluid', dual_relax)
        monkeypatch.setattr(surgical_brain_shift, 'occupancy', dual_occupancy)


@pytest.fixture
def dual(monkeypatch):
    return Dual(monkeypatch)


# Existing generated scenarios, re-run under the dual oracle; their own assertions still hold.
SCENARIOS = [
    bleeding_tests.test_mass_is_conserved_through_pooling_suction_and_overflow,
    bleeding_tests.test_vein_wells_steadily_and_follows_position_head,
    bleeding_tests.test_tumour_removal_oozes_and_decays,
    bleeding_tests.test_ooze_stops_under_bipolar_and_a_placed_dressing,
    bleeding_tests.test_replay_and_snapshot_restore_are_deterministic,
    posture_tests.test_same_recorded_exposure_prefix_has_position_dependent_gravity_and_conservative_flow,
]


@pytest.mark.parametrize('scenario', SCENARIOS, ids=[s.__name__ for s in SCENARIOS])
def test_generated_scenarios_tick_identically(dual, scenario):
    scenario()
    assert dual.calls['tick_fields'] and dual.wet_ticks


def test_field_dressing_coverage_ticks_identically(dual, coupon):  # noqa: F811
    dressing_tests.test_contacted_dressing_covers_only_local_ooze_and_never_needs_a_wound_identifier(coupon)
    dressing_tests.test_field_coverage_and_visible_ooze_geometry_follow_same_retained_raster(coupon)
    assert dual.calls['tick_fields'] and dual.wet_ticks


def test_shifted_occupancy_bleeding_and_dressing_tick_identically(dual, realism):  # noqa: F811
    brain_shift_tests.test_bleeding_and_dressing_use_the_wound_position_after_brain_shift(realism)
    assert dual.calls['tick_fields'] and dual.calls['occupancy'] and dual.wet_ticks


def _pool(shape=(9, 9, 9), *, preset='left_lateral', seed=7):
    """A posture fixture with pooled overflow, solid obstacles, debris and boundary cells."""
    from resectionlab.surgical_position import apply_position
    e = position_tests.engine(shape)
    rng = np.random.default_rng(seed)
    e.scene.labels[:] = 0
    e.scene.labels.ravel()[rng.choice(e.scene.labels.size, e.scene.labels.size // 5, replace=False)] = 1
    e.scene.voxel_mm3 = 1.
    apply_position(e.state, {'preset': preset})
    free = np.flatnonzero(e.scene.labels.ravel() == 0)
    for cell in rng.choice(free, len(free) // 2, replace=False).tolist():
        e.state['fluid'][str(cell)] = float(rng.uniform(0., 2.5))
        if rng.random() < .4:
            e.state['debris'][str(cell)] = float(rng.uniform(0., .3))
    e.state['fluid'][str(int(free[0]))] = 0.
    e.state.update(sources=[], fluidAddedMm3=0., fluidEscapedMm3=0.)
    e.scene.properties = {}
    return e


@pytest.mark.parametrize('preset', ['supine', 'left_lateral', 'park_bench', 'semisitting'])
def test_overflow_and_relaxation_on_dense_random_pool_are_identical(dual, preset):
    e = _pool(preset=preset)
    for _ in range(6):
        surgical_effects.tick_fields(e, .05)
    assert dual.wet_ticks == 6 and e.state['fluidEscapedMm3'] > 0


def test_flow_display_records_are_identical(dual):
    from resectionlab.surgical_flow_display import FlowDisplayTrace
    e = _pool(seed=5)
    e._flow_display_trace = FlowDisplayTrace('scene', 0, 0., e.scene.shape)
    for _ in range(3):
        surgical_effects.tick_fields(e, .05)
    assert e._flow_display_trace.pending


def test_fluid_on_an_occupied_cell_and_out_of_range_neighbours_match(dual):
    e = _pool(shape=(4, 5, 6), seed=3)
    solid = int(np.flatnonzero(e.scene.labels.ravel())[0])
    e.state['fluid'][str(solid)] = 3.
    surgical_effects.tick_fields(e, .05)
    assert str(solid) not in e.state['fluid']


def test_relaxation_budget_and_ties_match_reference():
    e = _pool(shape=(7, 7, 7), seed=11)
    base = copy.deepcopy(e.state)
    for max_cells in (1, 17, 2000):
        for mobility in (0., .5, 4., 100.):
            expected_engine = copy.deepcopy(e); expected_engine.state = copy.deepcopy(base)
            with reference():
                expected = surgical_position.relax_fluid(expected_engine, .2, mobility_per_second=mobility,
                                                         max_cells=max_cells)
            e.state = copy.deepcopy(base)
            result = surgical_position.relax_fluid(e, .2, mobility_per_second=mobility, max_cells=max_cells)
            identical(expected, result, 'transfers')
            identical(expected_engine.state, e.state)


def test_exposed_patch_neighbour_table_matches_reference(dual):
    e = position_tests.engine((8, 9, 10), affine=np.diag([.8, 1.1, 1.3, 1.]))
    from resectionlab.surgical_position import apply_position
    apply_position(e.state, {'preset': 'supine'})
    e.state['removed'] = sorted({int(np.ravel_multi_index((4, 4, z), (8, 9, 10))) for z in range(2, 8)})
    e.state['cutEdges'] = [[e.state['removed'][0], e.state['removed'][0] + 1]]
    e.scene.labels.ravel()[5] = 2
    import resectionlab.surgical_deformation_v2 as v2
    original = v2.rigid_cells
    v2.rigid_cells = lambda engine: set()
    try:
        assert surgical_position.activate_exposed_patch(e, radius_mm=3.)
        assert surgical_position.activate_exposed_patch(e, radius_mm=3.)  # cached signature
        e.state['removed'].append(int(np.ravel_multi_index((3, 4, 4), (8, 9, 10))))
        surgical_position.activate_exposed_patch(e, radius_mm=5., max_nodes=40)
    finally:
        v2.rigid_cells = original
    assert dual.calls['activate_exposed_patch'] == 3


def test_stride_neighbours_equal_the_generators_in_order_spacing_and_type():
    affine = np.diag([.8, 1.1, 1.3, 1.])
    e = position_tests.engine((3, 4, 5), affine=affine)
    with reference():
        reference_neighbors = surgical_position._neighbor_function(e)
    neighbors = surgical_position._neighbor_function(e)
    for cell in range(3 * 4 * 5):
        expected = list(reference_neighbors(cell))
        result = list(neighbors(cell))
        assert expected == list(surgical_position._neighbors(e, cell))
        identical(expected, result, f'cell {cell}')
    identical(list(neighbors(np.int64(7))), list(surgical_position._neighbors(e, 7)))
    for bad in (-1, 60):
        with pytest.raises(ValueError):
            list(neighbors(bad))


# ---------------------------------------------------------------------------
# Real-head checkpoints (git-ignored local outputs; skipped when absent).

ROOT = Path(__file__).resolve().parents[1]
OPERATION = ROOT / 'testcases/outputs/surgical-realism-20261129/operation'
PACKAGE = OPERATION / 'run9/last-accepted.ressectionlab'
# Checkpoint and the number of recorded actions replayed from it (through the first fluid-heavy move).
CHECKPOINTS = {
    'B-debulk': (OPERATION / 'run8/first-cusa-contact.ressectionlab', 1),
    'C-field': (OPERATION / 'run8/stage-4-wet.ressectionlab', 1),
    'D-late-park': (OPERATION / 'run8/stage-5-controlled.ressectionlab', 3),
    'E-haemostasis': (OPERATION / 'run9/haemostasis.ressectionlab', 3),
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
    assert reference_ids, 'no field tick ran'
    print(f'{name}: {count} actions, {len(reference_ids)} substeps compared')
    first = next((i for i, (a, b) in enumerate(zip(reference_ids, optimised_ids)) if a != b), None)
    assert first is None and len(reference_ids) == len(optimised_ids), f'first differing substep {first}'
    for field in ('fluid', 'debris', 'vesselBleedingV1', 'deformationModel', 'fluidEscapedMm3', 'debrisMm3'):
        if field in reference_engine.state:
            identical(reference_engine.state[field], optimised_engine.state[field], field)


def test_shifted_occupancy_dense_values_equal_sparse_queries(realism):  # noqa: F811
    engine = brain_shift_tests.settled_engine(realism)
    owner = engine.occupancy()
    assert isinstance(owner, surgical_brain_shift.ShiftedOccupancy)
    size = len(owner.labels)
    rng = np.random.default_rng(1)
    queries = [rng.integers(0, size, 1000), np.arange(size), rng.integers(0, size, (7, 9)),
               np.array([size - 1, 0, 0]), np.array([-1, 3]), np.zeros(0, np.int64)]
    for ids in queries:  # The second query builds the dense array; the fourth reads it; -1 stays sparse.
        result = owner.values_many(ids)
        expected = owner._values(np.asarray(ids, dtype=np.int64))
        assert result.dtype == expected.dtype == np.int64 and result.shape == expected.shape
        assert np.array_equal(result, expected)
    assert owner._dense is not None
    for cell in rng.integers(0, size, 200).tolist():
        assert owner.values_many([cell])[0] == owner[cell]
