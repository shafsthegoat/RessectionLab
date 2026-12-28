"""Strict native annulus parity for tapered, joined and clipped source sections."""

import numpy as np
import pytest

from resectionlab import native_backend
from resectionlab import surgical_vessel_lumen as lumen


pytestmark = pytest.mark.skipif(not native_backend.lumen_annulus_available(),
                                reason='compiled lumen annulus kernel unavailable or reference selected')


def test_native_annulus_matches_ordered_rounded_and_clipped_sections():
    rng = np.random.default_rng(8417)
    points = rng.uniform(-2., 5., (100, 3))
    taper = rng.uniform(-1., 3., (7, 3))
    radii = rng.uniform(.05, .9, 7)
    clipped = ((np.array([.3, 0., 0.]), np.array([1., 0., 0.])),
               (np.array([-.2, 0., 0.]), np.array([-1., 0., 0.])))
    nested = np.array([[0., 0., 0.], [.1, 0., 0.]])
    coincident = np.zeros((2, 3))
    pieces = ((taper, radii, clipped),
              (nested, np.array([.2, .8]), None),
              (coincident, np.array([.2, .4]), None))
    junction = ((np.array([[1., 0., 0.], [2., 1., 0.]]), np.array([.5, .2]), None),)
    opening = (np.array([0., 0., 0.]), np.array([0., 1., 0.]), .1)
    native_backend.reset_counters()
    expected = lumen._fields_reference(points, pieces, .15, junction, opening)
    actual = lumen._fields(points, pieces, .15, junction, opening)
    for actual_field, expected_field in zip(actual, expected, strict=True):
        np.testing.assert_array_equal(np.ascontiguousarray(actual_field).view(np.uint64),
                                      expected_field.view(np.uint64))
    stats = native_backend.backend_identity()['counters']
    assert stats['lumenAnnulusCalls'] == 1
    assert stats['lumenAnnulusPoints'] == len(points)
    assert stats['lumenAnnulusRefinements'] == 0


def test_near_annular_rims_return_the_original_predicate_bytes():
    path = np.array([[0., 0., 0.], [1., 0., 0.]])
    pieces = ((path, np.array([.4, .4]), None),)
    points = np.array([[.5, .4, 0.], [.5, np.nextafter(.4, 0.), 0.],
                       [.5, np.nextafter(.4, 1.), 0.], [-.4, 0., 0.], [1.55, 0., 0.]])
    native_backend.reset_counters()
    actual = lumen._fields(points, pieces, .15)
    expected = lumen._fields_reference(points, pieces, .15)
    for actual_field, expected_field in zip(actual, expected, strict=True):
        np.testing.assert_array_equal(actual_field.view(np.uint64), expected_field.view(np.uint64))
    stats = native_backend.backend_identity()['counters']
    assert stats['lumenAnnulusCalls'] == 1
    assert stats['lumenAnnulusRefinements'] == len(points)
