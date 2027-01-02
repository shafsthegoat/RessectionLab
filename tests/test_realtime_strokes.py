"""Native material changes in physical RAS coordinates, independent of case files."""
from collections import Counter

import numpy as np
import pytest

from scripts.realtime_strokes import expirations, opening, parting


def edits(*runs):
    cells = {}
    for start, stop, side in runs:
        for i in range(start, stop):
            cell, bit = divmod(i, 4)
            cells[cell] = cells.get(cell, 2**64-1) & ~(1 << (16*bit+4*side))
    return cells, Counter(scalp=sum(64-x.bit_count() for x in cells.values()))


def measure(before, after):
    # Voxel centres are half a millimetre from the left end. The grid is
    # rotated, so column zero advances on the second patient axis.
    affine = np.array([[0., -1., 0., 17.], [1., 0., 0., 12.5], [0., 0., 1., 5.], [0., 0., 0., 1.]])
    return opening(before, after, (10, 1, 1), affine, [17., 12., 5.], [0., 1., 0.])


def test_single_dominant_cut_along_ras_axis_separate_speck_and_old_cut():
    before = edits((0, 40, 3))
    after = edits((0, 40, 3), (0, 40, 0), (20, 21, 2))
    result = measure(before, after)
    assert result['connected'] and result['bins'] == [2]*20
    assert result['components'] == 2 and result['main'] == 40
    assert result['byLabel'] == {'scalp': 41} and result['removed'] == 41
    assert not measure(after, after)['connected']


def test_neighbouring_holes_cannot_combine_their_coverage():
    # Touching diagonally does not provide a shared face, even if the
    # projection of the union would cover every requested interval.
    result = measure(edits(), edits((0, 20, 0), (20, 40, 1)))
    assert result['components'] == 2 and result['main'] == 20
    assert result['bins'].count(0) == 10 and not result['connected']


def test_parallel_cut_on_the_next_line_cannot_fill_the_measured_path():
    def line(y, across):
        return opening(edits(), edits((0, 40, 0)), (10, 1, 1), np.eye(4),
                       [-.5, y, 10.], [1., 0., 0.], across=across)
    assert line(0., [0., 1., 0.])['stripBins'] == [2]*20
    neighbour = line(2., [0., 1., 0.])
    assert neighbour['connected'] and not neighbour['onPath']
    with pytest.raises(ValueError, match='perpendicular'):
        line(0., [1., 0., 0.])


def test_reject_inconsistent_or_restored_material():
    before = edits((0, 2, 0))
    with pytest.raises(ValueError, match='reset'):
        measure(before, edits())
    with pytest.raises(ValueError, match='Replaced'):
        measure(before, edits((0, 1, 0)))
    with pytest.raises(ValueError, match='ledger'):
        measure(edits(), (before[0], {'scalp': 99}))


def test_expiration_at_the_input_boundary_and_after_motion_are_distinct():
    move = dict(command='setGoal', goal=dict(kind='move'))
    expired = dict(command='cancelGoal', reason='POSE_SAMPLE_EXPIRED')
    log = [(4, 1, move), (4, -2, expired), (7, 9, move), (9, -10, expired), (11, 10, move)]
    assert expirations(log) == dict(moves=3, beforeFirstTick=1, afterStarting=1)
    with pytest.raises(ValueError, match='recorded move'):
        expirations(log[1:])


def test_a_cut_that_removes_nothing_is_scored_by_the_tissue_left_joined():
    """A 10 mm sheet of parted links is one cut; one link left between its lips, or a stretch never parted, is not."""
    class Grid:
        def mask(self, cells):
            return np.full(len(cells), 2**64-1, dtype=np.uint64)

    shape = (12, 16, 12)
    labels = np.ones(shape, dtype=np.uint8)
    # the plane between samples 1 and 2 of cell row 8, 2 mm deep from the top of the block
    sheet = [(int(np.ravel_multi_index((x, 8, z), shape)), 16*i+4*1+k, 1)
             for x in range(12) for z in range(9, 12) for i in range(4) for k in range(4)]

    def score(links):
        return parting([], links, Grid(), labels, shape, np.eye(4), [1., 7.875, 11.], [1., 0., 0.], [0., 1., 0.])

    whole = score(sheet)
    assert whole['links'] == len(sheet) and whole['covered'] and whole['joinedMm'] == []
    bridge = [row for row in sheet if row[:2] != (int(np.ravel_multi_index((5, 8, 10), shape)), 16*1+4*1+2)]
    assert score(bridge)['joinedMm'] == [3.5]
    short = score([row for row in sheet if np.unravel_index(row[0], shape)[0] < 9])
    assert not short['covered']
    assert score([])['links'] == 0
