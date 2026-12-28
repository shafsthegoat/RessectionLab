"""Regressions for same-opening alternate portal geometry."""
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

from host_portal_comparison import _full_tool_clear, _in_closed_sector, _nominal_inset, _portal_is_distinct


def test_shifted_portal_cannot_move_closed_sector_with_it():
    pivot = np.array([0., 0., 0.])
    alternate = np.array([10., 0., 0.])
    points = [[6., 0., -4.], [-6., 0., -4.], [0., .1, -4.]]
    assert _in_closed_sector(points, pivot, [0.]).tolist() == [True, False, False]
    assert not _in_closed_sector(points[:1], alternate, [0.]).any()


def test_alternate_lip_cannot_reuse_an_off_axis_swept_line():
    scene = SimpleNamespace(affine=np.eye(4), inverse=np.eye(4), spacing=np.ones(3), shape=(20, 20, 20))
    plan = SimpleNamespace(scene=scene, surface=np.array([5., 5., 10.]))
    swept = np.zeros(scene.shape, dtype=bool)
    site = np.array([11., 5., 10.])
    assert _portal_is_distinct(plan, swept, site)
    swept[11, 5, 9] = True
    assert not _portal_is_distinct(plan, swept, site)


def test_fixed_axis_clearance_covers_the_intermediate_handpiece_sweep():
    class Clearance:
        def clear(self, tip, direction, *, start, radii):
            assert start == 0.
            assert tip.tolist() == [0., 0., -40.]
            assert direction.tolist() == [0., 0., -1.]
            # The handpiece covers 80–184 mm at the endpoint and continues
            # to 284 mm as the tip withdraws along the full 100 mm approach.
            assert (80., 284., 10.) in radii
            return False

    aspirator = SimpleNamespace(clearance=Clearance())
    assert not _full_tool_clear(aspirator, np.array([0., 0., -20.]), np.array([0., 0., -40.]),
                                np.array([0., 0., -1.]))


def test_depth_diagnostic_detects_inset_only_beyond_the_opening_ceiling():
    inset = np.zeros((5, 5, 20), dtype=float)
    inset[2, 2, 2:5] = 3.
    plan = SimpleNamespace(scene=SimpleNamespace(shape=inset.shape), inset=inset,
                           _index=lambda points: np.rint(points).astype(int))
    depth_ceiling = 5.
    first_inset = _nominal_inset(plan, np.array([2., 2., 12.]), np.array([0., 0., -1.]), depth_ceiling)
    assert first_inset == 7.5 and first_inset > depth_ceiling
