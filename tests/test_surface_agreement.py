"""Registered comparisons must not turn a missing pick or a displaced flap into clearance."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

from resectionlab.surface_agreement import (
    FULL, RetainedGrid, camera_rays, compare, drawn, matches, register, score, tissue, unit, worst,
)
from scripts.sandbox_surface_agreement import main, read_sites, registered_sites


def field():
    labels = np.zeros((10, 9, 8), np.uint16)
    labels[4, 4, 4] = 1
    regions = {1: dict(id=1, name='Dura (assumed)', material='membrane'),
               2: dict(id=2, name='Cortical vein 1 (estimated)', material='vessel')}
    return RetainedGrid(labels, np.eye(4), regions, (labels.ravel() > 0) * FULL, np.empty((0, 3)),
                        np.empty(0, int), np.empty(0, np.uint64))


def test_exact_first_retained_subcell_in_ras_parallel_oblique_and_reverse():
    f = field()
    f.affine = np.array([[0, -2, 0, .5], [1, 0, 0, 0], [0, 0, 3, 8], [0, 0, 0, 1.]])
    key = np.flatnonzero(f.mask)[0]
    f.mask[key] = np.uint64(1 << (16*1 + 4*2 + 3))
    # x=-7.75, y=3.875, z=21.125 is the retained subcell's centre.
    mid = np.array([-7.75, 3.875, 21.125])
    directions = np.array([[1., 0, 0], [-1., 0, 0], [0, -1., 0], [0, 0, 1.], unit([1, 1, 1])])
    hits = f.fronts(mid - 10 * directions, directions)
    assert [h['depth'] for h in hits] == pytest.approx([9.75, 9.75, 9.875, 9.625, 10 - .125*np.sqrt(3)])
    assert all(h['front'] == 'dura' and h['cell'] == key and not h['posed'] for h in hits)
    assert f.fronts([mid], [directions[0]])[0]['depth'] == 0
    assert f.fronts([mid + [0, 1, 0]], [directions[0]])[0]['front'] == 'empty'
    with pytest.raises(ValueError):
        f.fronts([mid], [[0, 0, 0]])


def test_returned_cavity_is_empty_and_flap_is_an_obstacle_only_at_its_pose():
    f = field()
    key = int(np.flatnonzero(f.mask)[0])
    origins, axes = [[4, 4, 9], [1, 4, 9]], [[0, 0, -1]]*2
    assert f.fronts(origins, axes)[0]['depth'] == pytest.approx(4.5)
    # Pose the retained sheet, revisit its old location, and cut the half under the new ray.
    def posed(mask):
        grid = SimpleNamespace(mask=lambda ids: np.full(len(ids), mask, np.uint64))
        body = SimpleNamespace(cells=[key], centres=[[1, 4, 5]])
        return RetainedGrid.read(grid, f.labels, f.affine, list(f.regions.values()), {3: [key]}, body)

    moved = posed(FULL)
    assert [h['depth'] for h in moved.fronts(origins, axes)] == [None, 3.5]
    assert moved.fronts(origins[::-1], axes)[0]['posed']
    assert moved.fronts(origins, axes)[0]['front'] == 'empty'
    assert posed(int('3'*16, 16)).fronts(origins, axes)[1]['depth'] == 4.
    assert posed(0).fronts(origins, axes)[1]['front'] == 'empty'
    assert moved.fronts([[1,4,5]], [[1,0,0]])[0]['depth'] == 0.
    assert moved.fronts([[1.5,4,9]], [axes[0]])[0]['front'] == 'empty'


def test_first_surface_misses_and_phantom_dura_remain_failures():
    f = field()
    rays = [dict(origin=[4,4,9], direction=[0,0,-1], hit=h) for h in (
        None, dict(distance=4, material='vessel'), dict(distance=3.4, material='membrane'),
        dict(distance=5.5, material='membrane'))]
    rows = compare(f, rays)
    assert [r['cause'] for r in rows] == ['no drawn pick', 'vessel over dura', 'drawn too far forward', None]
    assert [r['match'] for r in rows] == [False, False, False, True]
    f.mask[:] = 0
    assert compare(f, rays)[-1]['cause'] == 'drawn over empty grid'


def test_two_denominators_g19_thresholds_and_unknowns():
    same = dict(front='vein', drawn='vessel', delta=1.)
    missing = dict(front='vein', drawn='UNKNOWN', delta=None)
    extra = dict(front='empty', drawn='vessel', delta=None)
    assert score([same]*29, 'vessel')['verdict'] == 'UNVERIFIED'
    assert score([same]*29 + [missing]*100, 'vessel')['verdict'] == 'UNVERIFIED'
    assert score([same]*27 + [missing]*3 + [extra]*3, 'vessel')['verdict'] == 'PASS'
    assert score([same]*30 + [missing]*4, 'vessel')['verdict'] == 'FAIL'
    assert score([same]*30 + [extra]*4, 'vessel')['verdict'] == 'FAIL'
    assert score([same]*30, 'vein')['verdict'] == 'UNVERIFIED'
    assert matches('vein', 'vessel') and not matches('other vessel', 'vein')
    assert drawn(dict(object='vein (estimated)', material='vessel')) == 'vein'
    assert tissue(dict(name='Dural roof of sagittal sinus (assumed)', material='membrane')) == 'dura'
    assert not matches('UNKNOWN', 'UNKNOWN')
    assert worst([]) == 'UNVERIFIED' and worst(['PASS','UNVERIFIED']) == 'UNVERIFIED'


def test_sampling_includes_missing_pixels_and_preserves_site_headings():
    grid = [dict(pixel=[i, j], ras=None, hit=None) for i in range(88) for j in range(88)]
    view = dict(n=88, field=dict(w=88,h=88,left=0,top=0),
                camera=dict(position=[0,0,1], forward=[0,0,-1], up=[0,1,0], right=[1,0,0], fov=70), grid=grid)
    rays, err = camera_rays(view)
    assert len(rays) == 7744 and err == 0
    assert rays[44*88+44]['direction'] == [0,0,-1]
    with pytest.raises(ValueError):
        camera_rays(dict(view, grid=grid[:-1]))
    g = SimpleNamespace(rigid=lambda *_: dict(first=None), sweep=lambda *_: dict(first=None, block=None))
    rays, ways = register(g, None, None, registered_sites('dec13'))
    assert len(ways) == 13 and len(rays) == 13*50
    assert {w['travelMm'] for w in ways if w['site'] == 'M'} == {220}
    assert {w['site'] for w in ways if w['angle'] == 'tilt'} == {'P2', 'P3'}
    for row in rays:
        if row['kind']=='face':
            assert np.linalg.norm(row['radialXY']) <= 1


def test_missing_local_inputs_explain_the_failure_and_leave_no_result(tmp_path, capsys):
    with pytest.raises(SystemExit) as error:
        main(['--start', 'dec13', '--package', str(tmp_path/'missing'), '--output', str(tmp_path/'out')])
    assert error.value.code == 2 and 'Missing local dec13 package' in capsys.readouterr().err
    assert not (tmp_path/'out').exists()
    path = tmp_path/'sites.json'
    path.write_text(json.dumps([dict(site='X', ras=[1,2,3], directions=dict(test=[0,0,0]))]))
    with pytest.raises(ValueError):
        read_sites(path)


def test_continuous_sweep_includes_the_wider_shaft_and_uses_the_plate_of_the_flat_end():
    f = field()
    f.labels = np.zeros((16, 16, 32), np.uint16)
    f.labels[8,8,19] = 1
    f.labels[9,8,12] = 2
    f.mask = (f.labels.ravel() > 0) * FULL
    # The rightmost samples of the shaft are well outside the narrower face.
    target = np.array([8.125, 8.125, 20.125])
    direction = np.array([0., 0., 1.])
    scene = SimpleNamespace(tool_shape=lambda *_: dict(defaultAperture=0),
                            posed_tool=lambda *_: dict(capsules=[[8.125,8.125,10.125,8.125,8.125,15.125,.75]],
                                                      flatTube=dict(start=[8.125,8.125,15.125], end=target, outerRadius=.35)))
    answer = f.rigid(scene, target, direction, 16.)
    assert answer['first'] == answer['shaft'] == answer['hard']
    assert answer['shaft']['tissue'] == 'vein' and answer['tip']['tissue'] == 'dura'
    assert answer['shaft']['shortMm'] == pytest.approx(3.5 + np.sqrt(.75**2 - .5**2))
    assert answer['tip']['shortMm'] == pytest.approx(1.5)
    overlap = f.rigid(scene, target, direction, 2.)
    assert overlap['shaft']['initialOverlap']
    assert not overlap['tip']['initialOverlap']


def test_a_nominally_clear_or_refused_sweep_cannot_validate_a_drawn_stop():
    from resectionlab.surface_agreement import summarize
    grid = SimpleNamespace(rigid=lambda *_: dict(first=None),
                           sweep=lambda *_: dict(first=None, block=None, refused='unknown instrument'))
    sites = [dict(site='P', ras=[1,2,3], directions=dict(a=[0,0,1]))]
    rays, ways = register(grid, None, None, sites)
    s = summarize([], [dict(r, match=True) for r in rays], sites, ways)
    assert s['verdict'] == s['toolVerdict'] == 'UNVERIFIED'
    direction, = s['directions']
    assert direction['faceMatches'] == 49
    assert direction['reasons'] == ['solid no contact through the target', 'native unknown instrument']
