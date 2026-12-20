"""The read-only query of bleed-capable vessels near a point (``physics_vessel_targets``, F6d)."""
import numpy as np

from resectionlab import physics_vessel_targets as targets

NUMBERS = {'arterialPressureMmHg': 90., 'venousPressureMmHg': 10., 'bloodDensityKgPerM3': 1060.,
           'heartToSiteXMm': 0., 'heartToSiteYMm': 0., 'heartToSiteZMm': 260.}


def scene():
    """Tissue (label 1) up to z = 9 under open space; an artery (label 2) at z = 6 under 3 mm of tissue and a vein (label 3)
    at z = 9, the surface. 1 mm cells, RAS = voxel index."""
    labels = np.zeros((12, 12, 16), np.uint16)
    labels[:, :, :10] = 1
    labels[:, :, 12:14] = 1
    labels[2:10, 6, 6] = 2
    labels[2:10, 4, 9] = 3
    labels[2:10, 8, 3] = 2          # a second artery under an open cleft (z 4-11) that a vein crosses at z = 12
    labels[2:10, 8, 4:12] = 0
    labels[2:10, 8, 12] = 3
    cells = lambda m: np.flatnonzero((labels == m).ravel())
    segments = [{'id': 'a', 'kind': 1, 'cells': cells(2)}, {'id': 'v', 'kind': 2, 'cells': cells(3)}]
    regions = [{'id': 1, 'name': 'Cortex', 'material': 'soft_tissue'}, {'id': 2, 'name': 'Artery', 'material': 'vessel'},
               {'id': 3, 'name': 'Vein', 'material': 'vessel'}]
    return labels, np.eye(4), regions, segments


DOWN = (0., 0., -1.)


def test_the_class_pressure_falls_with_the_sites_height_and_a_vein_above_the_heart_does_not_bleed():
    assert abs(targets.class_pressure_mmhg(1, NUMBERS, DOWN) - (90. - 1060. * 9.80665 * .26 / 133.322387415)) < 1e-9
    assert targets.class_pressure_mmhg(2, NUMBERS, DOWN) < 0.


def test_the_height_is_signed_along_gravity_as_in_the_world():
    """fluid.cpp vessel_pressure: h = -down . heartToSite. A site 260 mm BELOW the heart (or the same vector under a
    reversed gravity) raises the vein to 10 + 20.27 mmHg; the magnitude of the vector would have given -10.27."""
    below = dict(NUMBERS, heartToSiteZMm=-260.)
    assert abs(targets.class_pressure_mmhg(2, below, DOWN) - (10. + 1060. * 9.80665 * .26 / 133.322387415)) < 1e-9
    assert abs(targets.class_pressure_mmhg(2, NUMBERS, (0., 0., 1.)) - targets.class_pressure_mmhg(2, below, DOWN)) < 1e-9
    assert targets.class_pressure_mmhg(2, NUMBERS, (0., 0., 0.)) == 10.


def test_candidates_are_bleed_capable_cells_with_what_covers_them():
    labels, affine, regions, segments = scene()
    found = targets.candidates(labels, affine, regions, segments, NUMBERS, (6., 6., 9.), (0., 0., 1.), DOWN)
    assert found and all(r['segment'] == 'a' for r in found), 'the vein above the heart does not bleed'
    first = found[0]
    assert [n for n, _ in first['cover']] == ['Cortex'] and first['coverMm'] == 3.0 and first['reachesOpen']
    assert first['pressureMmHg'] == 69.73 and first['distanceMm'] == 3.0


def test_a_vessel_under_an_open_cleft_crossed_by_a_vein_is_ranked_after_an_unblocked_one():
    labels, affine, regions, segments = scene()
    found = targets.candidates(labels, affine, regions, segments, NUMBERS, (6., 7., 6.), (0., 0., 1.), DOWN, limit=40)
    blocked = [r for r in found if r['rasMm'][1] == 8.]
    assert blocked and all(r['blockedAbove'] == ['Vein', 8.5] and r['coverMm'] == 0. for r in blocked)
    assert found[0]['rasMm'][1] == 6. and found[0]['blockedAbove'] is None
