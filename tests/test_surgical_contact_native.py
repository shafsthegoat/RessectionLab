"""Bit-exactness of the optional native flat-tip contact kernels against the Python reference.

The kernels live in ``resectionlab._contact_cpp`` (built by
``python -m resectionlab.build_contact_native``). Without the build only the
selection tests run; the reference path is then the only path.
"""
import math

import numpy as np
import pytest

from resectionlab import reference_paths
from resectionlab import surgical_contact_native as native
from resectionlab import surgical_cusa_flat_tip as ft

built = native.module() is not None
needs_build = pytest.mark.skipif(not built, reason='resectionlab._contact_cpp is not built')


def bits(values):
    values = np.ascontiguousarray(np.asarray(values, dtype=np.float64))
    return values.view(np.uint64)


def cases(seed, count=40):
    rng = np.random.default_rng(seed)
    for index in range(count):
        n = int(rng.integers(1, 600))
        centre = rng.normal(size=3) * 30.
        # Points around a 1 mm, 12 mm cylinder: inside, on the face, along the rim and far away.
        points = centre + rng.normal(size=(n, 3)) * (0.3 if index % 3 == 0 else 3.)
        axis = rng.normal(size=3)
        axis /= np.linalg.norm(axis)
        face = centre + rng.normal(size=3) * 0.5
        if index % 5 == 0:
            points[: n // 2] = face + rng.uniform(-1., 1., size=(n // 2, 1)) * axis  # on the axis
        yield points, face, axis


def reference(monkeypatch):
    monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name == native.REFERENCE)


@needs_build
def test_cylinder_gap_is_bit_identical(monkeypatch):
    for points, face, axis in cases(1):
        fast = ft.cylinder_gap(points, face, axis, 1., 12.)
        slow = ft._cylinder_gap_reference(points, face, axis, 1., 12.)
        assert np.array_equal(bits(fast), bits(slow))
    assert native.counters()['native'] > 0


@needs_build
def test_swept_gap_is_bit_identical(monkeypatch):
    rng = np.random.default_rng(2)
    for points, face, axis in cases(2):
        end = face + rng.normal(size=3) * (0.05 if rng.random() < .5 else 1.)
        fast = ft.swept_gap(points, face, end, axis, 1., 12.)
        reference(monkeypatch)
        slow = ft.swept_gap(points, face, end, axis, 1., 12.)
        monkeypatch.undo()
        assert np.array_equal(bits(fast), bits(slow))


@needs_build
def test_contact_march_is_bit_identical(monkeypatch):
    rng = np.random.default_rng(3)
    blocked = 0
    for points, face, axis in cases(3):
        rho = rng.uniform(0., .125, size=len(points))
        start = face - 2. * axis
        requested = face + rng.uniform(0., 3.) * axis + rng.normal(size=3) * .2
        initial = ft.cylinder_gap(points, start, axis, 1., 12.) - rho
        allowed = np.minimum(initial, 0.) - 1e-9
        steps = max(1, math.ceil(float(np.linalg.norm(requested - start)) / .125))
        fast = native.contact_march(points, rho, allowed, start, requested, axis, 1., 12., steps,
                                    ft._BISECTION_STEPS)
        slow = ft._contact_march_reference(points, rho, allowed, start, requested, axis, 1., 12., steps)
        assert fast is not None and fast[0] == slow[0]
        assert np.array_equal(bits(fast[1]), bits(slow[1]))
        blocked += fast[0]
    assert blocked > 5


def test_reference_selection_and_domain(monkeypatch):
    reference(monkeypatch)
    assert native.module() is None
    assert native.cylinder_gap(np.zeros((2, 3)), np.zeros(3), np.array([0., 0., 1.]), 1., 12.) is None
    assert native.strict_live_identity()['mode'] == 'reference'
    monkeypatch.undo()
    if built:
        # Outside the qualified domain (non-finite or non-float64) the reference answers.
        assert native.cylinder_gap(np.full((2, 3), np.nan), np.zeros(3), np.array([0., 0., 1.]), 1., 12.) is None
        assert native.cylinder_gap(np.zeros((2, 3), np.float32), np.zeros(3), np.array([0., 0., 1.]), 1., 12.) is None
        assert native.cylinder_gap(np.zeros((2, 3)), np.zeros(3), np.array([0., 0., 1.]), 1, 12.) is None
        assert native.strict_live_identity()['mode'] == 'native'


@needs_build
def test_verification_binds_each_loaded_contact_entry_point(monkeypatch):
    from resectionlab import surgical_verified_cache as verified

    kernel = native.module()
    baseline = verified.implementation_fingerprint()
    assert baseline is not None
    for name in ('cylinder_gap', 'swept_gap', 'contact_march'):
        with monkeypatch.context() as changed:
            changed.setattr(kernel, name, lambda *args: None)
            assert native._kernel(name) is not getattr(kernel, name)
            assert verified.implementation_fingerprint() is None
            assert 'entry point changed since load' in verified._last_unavailable
    assert verified.implementation_fingerprint() == baseline


def test_numpy_order_assumptions():
    """The kernels assume this NumPy's ``(n,3) @ (3,)`` and 3-term row sums are left-to-right, unfused."""
    rng = np.random.default_rng(4)
    for n in (1, 3, 17, 1000, 20000):
        d = rng.normal(size=(n, 3)) * 50.
        a = rng.normal(size=3)
        a /= np.linalg.norm(a)
        assert np.array_equal(d @ a, (d[:, 0] * a[0] + d[:, 1] * a[1]) + d[:, 2] * a[2])
        r = d - (d @ a)[:, None] * a
        assert np.array_equal(np.sum(r * r, axis=1), (r[:, 0] * r[:, 0] + r[:, 1] * r[:, 1]) + r[:, 2] * r[:, 2])


def test_cut_owner_patch_memo_matches_recomputation(monkeypatch):
    """The edited cut-owner patch is reused only for the same transport object and the same edits."""
    from resectionlab import surgical_cusa_v4 as cusa
    from resectionlab import surgical_removal_field as removal
    from resectionlab import surgical_tissue_mechanics_v3 as mechanics
    from resectionlab.surgical_engine import SurgicalEngine
    from resectionlab.surgical_scene import SurgicalScene

    labels = np.zeros((12, 12, 12), dtype=np.uint16)
    labels[3:9, 3:9, 3:9] = 1
    scene = SurgicalScene(labels, np.eye(4), [{'id': 1, 'name': 'Tumour', 'material': 'tumor', 'target': True}],
                          {}, {cusa.PROPERTY: {'schema': cusa.SCHEMA}, removal.PROPERTY: removal.default_declaration()})
    engine = SurgicalEngine(scene)
    field = removal.state(engine)
    field['cells'][str(5 * 144 + 5 * 12 + 5)] = [0, 1 << 31]
    engine.state[mechanics.FIELD] = {'declaration': {'cutBoundaryRevision': 1}}

    class Transport:
        owner_ids = np.asarray(sorted(np.flatnonzero(labels.ravel()).tolist()), dtype=np.int64)
        motion_bound_mm = .5

    transport = Transport()
    monkeypatch.setattr(mechanics, 'cut_transport', lambda e: transport)

    def fresh():
        monkeypatch.setattr(reference_paths, 'use_reference', lambda name: name == removal.PATCH_MEMO)
        try:
            return removal._cut_owner_patch(engine, field, True)[1].copy()
        finally:
            monkeypatch.undo()
            monkeypatch.setattr(mechanics, 'cut_transport', lambda e: transport)

    first = removal._cut_owner_patch(engine, field, True)[1]
    assert removal._cut_owner_patch(engine, field, True)[1] is first  # reused
    assert np.array_equal(first, fresh()) and len(first) == 27
    field['emptied'].append(3 * 144 + 3 * 12 + 3)  # a new edit changes the key
    second = removal._cut_owner_patch(engine, field, True)[1]
    assert second is not first and np.array_equal(second, fresh()) and len(second) == 34
    other = Transport()  # a replaced transport object is never answered from the memo
    monkeypatch.setattr(mechanics, 'cut_transport', lambda e: other)
    assert removal._cut_owner_patch(engine, field, True)[1] is not second
