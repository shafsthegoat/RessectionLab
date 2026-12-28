"""removal_field.remove_sub_samples: a given set of sub-samples leaves the field exactly (fragment aspiration).

Generated registered-cortex coupon only. Under pia-clipped-v1 and -v3 the ledgers stay conserved, and under
the front law (v3) the retained bits stay ``phi_uncut > 0`` (``check_front``).
"""

from copy import deepcopy

import numpy as np
import pytest

from resectionlab import surgical_material_boundary as boundary
from resectionlab import surgical_removal_field as rf

from test_surgical_material_v3 import engine_v3, plunge


@pytest.fixture(params=['pia-clipped-v1', 'pia-clipped-v3'])
def carved(request):
    engine = engine_v3(materialBoundary=request.param)
    plunge(engine, [-8., 60., 84.8], 12)
    assert rf.state(engine)['cells']
    return engine


def checked(engine):
    rf.check_conservation(engine)
    boundary.check_front(engine)


def retained(engine, cell):
    field = rf.state(engine)
    frame = rf._frame(engine, field['declaration']['subSamplesPerAxis'])
    if str(cell) in field['cells']:
        return rf._unpack(field['cells'][str(cell)], frame.count)
    return boundary.initial_masks(engine, [cell])[0].copy()


def test_partial_whole_and_untouched_cells_leave_exactly(carved):
    engine = carved
    field = rf.state(engine)
    labels = engine.scene.labels.ravel()
    checked(engine)
    partial = [int(c) for c in sorted(field['cells'], key=int) if retained(engine, int(c)).sum() >= 2]
    assert len(partial) >= 2
    first, second = partial[:2]
    # An untouched labelled cell with initial material, away from the cut.
    removed = set(engine.state['removed'])
    untouched = next(c for c in np.flatnonzero(labels).tolist()
                     if str(c) not in field['cells'] and c not in removed and c not in field['emptied']
                     and boundary.initial_masks(engine, [c])[0].sum() >= 2)
    half = retained(engine, first)
    half[np.flatnonzero(half)[::2]] = False
    take_first = retained(engine, first) & ~half
    take_untouched = retained(engine, untouched)
    take_untouched[np.flatnonzero(take_untouched)[1:]] = False
    request = {first: take_first, str(second): rf._pack(retained(engine, second), len(field['cells'][str(second)])),
               untouched: take_untouched}
    before = field['removedSubSamples']
    by_label = dict(field['removedByLabel'])
    count = int(take_first.sum() + retained(engine, second).sum() + take_untouched.sum())
    emptied, summary = rf.remove_sub_samples(engine, request)
    assert emptied == [second] and summary == {'removedSubSamples': count, 'cells': 3}
    assert field['removedSubSamples'] == before + count
    assert sum(field['removedByLabel'].values()) == sum(by_label.values()) + count
    assert np.array_equal(retained(engine, first), half)
    assert retained(engine, untouched).sum() == boundary.initial_masks(engine, [untouched])[0].sum() - 1
    assert second in field['emptied'] and str(second) not in field['cells']
    engine.state['removed'] = sorted(set(engine.state['removed']) | set(emptied))   # the caller's part
    checked(engine)
    if boundary.front_law(engine):
        for cell, taken in ((first, take_first), (untouched, take_untouched)):
            values = boundary.uncut_values(field, [cell], take_first.size)[0]
            assert (values[taken] <= 0).all() and (values[retained(engine, cell)] > 0).all()


def test_a_sub_sample_that_is_not_retained_changes_nothing(carved):
    engine = carved
    field = rf.state(engine)
    cell = next(int(c) for c in sorted(field['cells'], key=int) if not retained(engine, int(c)).all())
    gone = ~retained(engine, cell) & boundary.initial_masks(engine, [cell])[0]
    if not gone.any():
        gone = ~retained(engine, cell)
    request = np.zeros_like(gone)
    request[np.flatnonzero(gone)[0]] = True
    other = next(int(c) for c in sorted(field['cells'], key=int) if int(c) != cell)
    emptied, _ = rf.remove_sub_samples(engine, {other: retained(engine, other)})
    assert emptied == [other]
    engine.state['removed'] = sorted(set(engine.state['removed']) | {other})
    snapshot = deepcopy(rf.state_for_export(engine.state)['cusaV4'][rf.PROPERTY])
    with pytest.raises(ValueError, match='REMOVAL_FIELD_SUBSAMPLE_NOT_RETAINED'):
        rf.remove_sub_samples(engine, {cell: request})
    with pytest.raises(ValueError, match='REMOVAL_FIELD_SUBSAMPLE_CELL_REMOVED'):
        rf.remove_sub_samples(engine, {cell: np.zeros_like(request), other: request})
    assert rf.state_for_export(engine.state)['cusaV4'][rf.PROPERTY] == snapshot
    checked(engine)
