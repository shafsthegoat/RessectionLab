"""A rigid comparison is a question about the prepared model, never patient safety."""
import json

import numpy as np
import pytest

from resectionlab import physics_clearance, reach_geometry
from resectionlab.reach_geometry import _intercepts
from resectionlab.reach_outline import Outline, envelopes, sample_outline, survey_axes
from resectionlab.sandbox_reach import PreparedReach, compare, reach_map
from resectionlab.surface_agreement import FULL, RetainedGrid, unit


class Tool:
    def __init__(self, rows=((0., -1., 0., .25),)):
        self.rows, self.calls = rows, 0

    def tool_shape(self, instrument):
        return {'defaultAperture': 0.}

    def posed_tool(self, instrument, pose, aperture):
        self.calls += 1
        axis = physics_clearance.shaft_axis(pose['quaternion'])
        u = unit(np.cross([0., 1., 0.], axis))
        tip = np.array(pose['position'])
        return dict(capsules=[[* (tip + a*axis + x*u), *(tip + b*axis + x*u), r] for x, a, b, r in self.rows])


@pytest.fixture(autouse=True)
def synthetic_solids(monkeypatch):
    """Exercise geometry without a native build. Leave real catalogue scenes on the native query."""
    native = reach_geometry._contact_solids

    def solids(scene, instrument, pose, aperture):
        if not isinstance(scene, Tool):
            return native(scene, instrument, pose, aperture)
        solid = scene.posed_tool(instrument, pose, aperture)
        rows = [dict(a=r[:3], b=r[3:6], radius=r[6], tube=False) for r in solid['capsules']]
        if tube := solid.get('flatTube'):
            rows.append(dict(a=tube['start'], b=tube['end'], radius=tube['outerRadius'], tube=True))
        return rows

    monkeypatch.setattr(reach_geometry, '_contact_solids', solids)


def block():
    labels = np.zeros((19, 8, 15), np.uint16)
    labels[3, 4, 3] = 1  # bone
    labels[8, 4, 4] = 2  # vessel
    labels[11, 4, 6] = 3  # yielding soft tissue
    labels[:, 4, 10] = 4
    labels[15, 4, 3] = 5
    labels[16, 4, 4] = 6
    regions = {i: dict(id=i, name=name, material=material) for i, (name, material) in enumerate([
        ('Skull', 'bone'), ('Vein', 'vessel'), ('Skin', 'soft_tissue'), ('Tumour rim', 'tumor'),
        ('Roof', 'membrane'), ('Artery', 'vessel')], 1)}
    grid = RetainedGrid(labels, np.eye(4), regions, (labels.ravel() > 0)*FULL, np.empty((0, 3)),
                        np.empty(0, int), np.empty(0, np.uint64))
    layers = {r['name']: 'assumed' if i == 5 else 'estimated' for i, r in regions.items()}
    keys = np.ravel_multi_index(([3, 8, 9, 10, 11, 15], [4]*6, [10]*6), labels.shape)
    return grid, Outline(grid.ras(keys), keys, {}), layers


def test_grow_and_shrink_change_only_the_expected_sites_without_writing_the_grid():
    grid, targets, layers = block()
    labels = grid.labels.copy()
    masks = grid.mask.copy()
    p = PreparedReach(grid, Tool(), targets, layers)
    result = reach_map(p, 'probe', {'a': [0, 0, 1], 'b': [1, 0, 1]})
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    q = result['directions'][0]
    assert len(result['variants']) == 13
    assert [s['name'] for s in result['structures']] == ['Skull', 'Vein', 'Roof', 'Artery']
    assert result['structures'][2]['provenance'] == 'assumed'
    assert result['structures'][1]['cellsByOffset'] == [0, 0, 1, 7, 33]
    assert q['limits'][0] == [1, 2, 0, 0, 0, 3]
    assert q['limits'][1] == [1, 0, 0, 0, 0, 3]
    assert q['limits'][2] == [1, 2, 2, 0, 0, 3]
    assert q['limits'][8] == [1, 2, 2, 2, 0, 3]
    assert q['classification'] == 'BSSSRB'
    assert q['firstFlip'] == [0, 1, 2, 8, 0, 0]
    assert result['variants'][8] == dict(structures=[2], mm=2.)
    assert result['variants'][-1] == dict(structures=[2, 4], mm=2.)
    assert q['shortMm'][0] == pytest.approx(7.375 + np.sqrt(.25**2 - 2*.125**2), abs=.0005)
    assert result['evidence']['tracts'] == result['evidence']['vascularCompleteness'] == 'UNKNOWN'
    assert np.array_equal(grid.labels, labels) and np.array_equal(grid.mask, masks)


def test_pose_is_an_obstacle_even_when_the_flap_was_skin_and_the_old_location_is_empty():
    grid, targets, layers = block()
    key = np.flatnonzero(grid.labels.ravel() == 3)
    grid.keys, grid.moved, grid.moved_mask = key, np.array([[9., 4., 7.]]), grid.mask[key]
    grid.mask[key] = 0
    p = PreparedReach(grid, Tool(), targets, layers)
    hit = p.measure('probe', [0, 0, 1])['limits'][0]
    assert hit[4] == 0 and hit[2] > 0
    flap = p.model.structures[hit[2]-1]
    assert flap['posed'] and flap['name'] == 'Skin' and flap['poseProvenance'] == 'assumed'


def test_sweep_sees_passed_obstacles_and_offset_shaft_but_standing_is_a_separate_question():
    g, t, layers = block()
    s = Tool(((0., -1., 0., .25), (-1., -7., -4., .25)))
    d = PreparedReach(g, s, t, layers).measure('probe', [0, 0, 1])
    assert d['limits'][0][:4] == [1, 2, -2, 0]
    standing = PreparedReach(g, s, t, layers, standing=True).measure('probe', [0, 0, 1])
    assert standing['limits'][0][:4] == [0, 0, -2, 0]
    assert d['shortMm'][1] - d['shortMm'][2] == pytest.approx(4.)


def test_incomplete_labels_do_not_turn_unknown_into_reach():
    g, t, layers = block()
    for name in ['Artery', 'Vein']:
        del layers[name]
    p = PreparedReach(g, Tool(), t, layers)
    result = reach_map(p, 'probe', {'a': [0, 0, 1], 'b': [0, 0, 1]})
    q = result['directions'][0]
    assert q['limits'] == [[1, 2, None, None, None, 3]]
    assert q['classification'] == 'BB???B'
    assert q['counts']['nominalReachable'] == 0
    assert result['comparison']['byVariant'][0]['unknown'] == 3
    assert result['comparison']['byVariant'][0]['both'] == 0
    assert result['structures'][1]['provenance'] == 'UNKNOWN'
    g.mask[np.isin(g.labels.ravel(), [2, 6])] = 0
    assert not envelopes(g, {**layers, 'Vein': 'estimated'}).has_vessels


@pytest.mark.parametrize('empty', [False, True])
def test_a_valid_vein_does_not_fill_a_gap_in_declared_artery_evidence(empty):
    g, t, layers = block()
    if empty:
        g.mask[g.labels.ravel() == 6] = 0
    else:
        del layers['Artery']
    receipt = reach_map(PreparedReach(g, Tool(), t, layers), 'probe', {'a': [0, 0, 1], 'b': [0, 0, -1]})
    assert receipt['evidence']['vesselGeometry'] == 'UNKNOWN'
    a = receipt['directions'][0]
    assert a['limits'][0][:4] == [1, 2, None, None]
    assert a['limits'][1][1] is None and a['classification'][1] == '?'
    assert a['firstFlip'][1] == 0 and a['counts']['sensitive'] == 0
    assert receipt['comparison']['sensitive'] == 0
    assert not receipt['comparison']['ties']
    assert all(r['both'] == r['aOnly'] == r['bOnly'] == 0 for r in receipt['comparison']['byVariant'])


def test_variant_flip_comparison_tracks_the_same_places_and_names_reversals_before_ties():
    left = dict(limits=[[0, 0, 0, 2, 1], [0, -1, -1, 1, 1], [0, 0, -1, 1, 1]])
    right = dict(limits=[[1, 1, 0, 0, 1], [1, 0, 0, 0, 1], [1, 1, 0, 0, 1]])
    r = compare(left, right)
    assert r['reverses'] and r['reversalVariants'] == [1] and r['ties'] == [2]
    assert r['alwaysAOnly'] == [0] and r['alwaysBOnly'] == [3] and r['sensitive'] == 2


def test_physical_offsets_respect_anisotropy_and_domain_edges():
    grid, _, layers = block()
    grid.affine[:3, :3] = [[0, -2., 0], [1., 0., 0.], [0, 0, 3.]]
    grid.labels[8, 4, 4] = 0
    grid.labels[0, 4, 4] = 2
    grid.mask = (grid.labels.ravel() > 0)*FULL
    model = envelopes(grid, layers)
    assert model.structures[1]['cellsByOffset'] == [0, 0, 1, 2, 5]
    assert model.structures[3]['cellsByOffset'] == [0, 0, 1, 3, 7]


def test_direction_cache_tracks_roll_aperture_and_baseline():
    g, t, layers = block()
    s = Tool()
    p = PreparedReach(g, s, t, layers)
    a = p.measure('test', [0, 0, 1])
    assert a == p.measure('test', [0, 0, 2])
    assert s.calls == 1
    p.measure('test', [0, 0, 1], roll=[0, 0, 1, 0])
    p.measure('test', [0, 0, 1], aperture=2.)
    PreparedReach(g, s, t, layers).measure('test', [0, 0, 1])
    assert s.calls == 4
    with pytest.raises(InterruptedError):
        p.measure('test', [1, 0, 1], interrupted=lambda: True)
    with pytest.raises(ValueError):
        p.measure('test', [0, 0, 0])
    with pytest.raises(ValueError):
        p.measure('test', [0, 0, 1.e300])
    with pytest.raises(ValueError):
        PreparedReach(g, s, Outline(t.points, t.cells * 0 - 1, {}), layers)
    with pytest.raises(ValueError):
        p.measure('test', [0, 0, 1], roll=[0, 0, 0, 0])
    with pytest.raises(ValueError):
        envelopes(g, layers, (-1., 2.))


def test_sampling_keeps_a_stable_order_and_excludes_bone_shadow_and_explicit_removal():
    g, t, _ = block()
    sampled = sample_outline(g, axis=[0, 0, 1], spacing_mm=3., removed=[t.cells[1]])
    assert sampled.points[:, 0].tolist() == [0, 4, 7, 10, 13, 16]
    axes = survey_axes([0, 0, 1])
    assert len(axes) == 25
    assert axes['40/0'] @ axes['straight'] == pytest.approx(np.cos(np.radians(40)))
    g.mask[np.flatnonzero(g.labels == 1)] = 0
    assert sample_outline(g, axis=[0, 0, 1]).points[1, 0] == 3


def test_oblique_segment_intercepts_against_dense_independent_sphere_union():
    rng = np.random.default_rng(68)
    points = rng.uniform(-1, 1, (4, 64, 3))
    a, b = np.array([-.7, .1, -1.5]), np.array([.6, -.25, .15])
    back, _ = _intercepts(points, a, b, .46, False, False)
    sampled = np.full_like(back, -np.inf)
    for centre in np.linspace(a, b, 2001):
        gap = .46**2 - np.sum((points[..., :2] - centre[:2])**2, axis=-1)
        d = centre[2] + np.sqrt(np.maximum(gap, 0.)) - points[..., 2]
        sampled = np.maximum(sampled, np.where((gap >= 0.) & (d >= 0.), d, -np.inf))
    assert np.allclose(back, sampled, atol=1e-5)


def test_sidecar_uses_the_paused_pose_and_refuses_stale_or_untrusted_input(tmp_path):
    from queue import Queue
    from threading import Lock
    from types import SimpleNamespace
    from resectionlab.desktop_bridge import BridgeRuntime

    g, t, layers = block()
    q = Queue()
    runtime = BridgeRuntime(tmp_path, q.put)
    hand = dict(slot='left', instrument='probe', inserted=True, active=False, quaternion=[0., 0., 0., 1.])
    out = SimpleNamespace(reach_lock=Lock(), reach_cache=PreparedReach(g, Tool(), t, layers), state_id='start',
                          scene=SimpleNamespace(digest='scene'), paused_at=123., frame=dict(hands=[hand], revision=9))
    episode = SimpleNamespace(_publication=out, _paused=True, _stop=None, engine='native', episode_id='one')
    runtime._episode = episode
    runtime.session.surgical_episode_runners = {'case': episode}

    def ask(**options):
        args = dict(episodeId='one', caseHash='case', savedQuaternion=[0., 1., 0., 0.], instrument='probe', slot='left')
        runtime.submit(dict(id=str(len(runtime._seen)), op='sandboxReachMap', args={**args, **options}))
        return q.get(timeout=3)

    try:
        assert ask(caseHash='other')['result']['code'] == 'STALE_EPISODE'
        assert ask(episodeId='old')['result']['code'] == 'STALE_EPISODE'
        assert ask(slot='right')['result']['code'] == 'HAND_CHANGED'
        assert ask(currentQuaternion=hand['quaternion'])['event'] == 'error'
        assert ask(savedQuaternion=[1., 0., 0., True])['event'] == 'error'
        assert ask(savedQuaternion=[0.]*4)['event'] == 'error'
        with out.reach_lock:
            assert ask()['result']['code'] == 'BUSY'
        answer = ask()['result']
        assert answer['cachedStart'] and answer['status'] == 'map'
        assert answer['map']['start']['pauseRevision'] == 9
        assert answer['map']['directions'][0]['axis'] == [0, 0, 1]
        assert answer['map']['directions'][1]['axis'] == [0, 0, -1]
        measured = out.reach_cache.measure

        def resumed_and_paused(*args, **kwargs):
            result = measured(*args, **kwargs)
            out.paused_at = 124.
            return result

        out.reach_cache.measure = resumed_and_paused
        assert ask()['result']['code'] == 'CLOSED'
        assert ask()['result']['status'] == 'map'
        episode._paused = False
        assert ask()['result']['code'] == 'NOT_PAUSED'
    finally:
        runtime._episode = None
        runtime.session.surgical_episode_runners.clear()
        runtime.close()


def test_continuation_reads_only_the_retained_start_and_refuses_to_substitute_a_later_state(monkeypatch):
    from types import SimpleNamespace
    from resectionlab import physics_world, physics_episode, simulation_profile
    from resectionlab.sandbox_reach import _restore

    grid, _, layers = block()
    scene = SimpleNamespace(labels=grid.labels, regions=list(grid.regions.values()), affine=grid.affine,
                            properties={'hostRehearsalV1': {'layers': [dict(name=k, provenance=v) for k, v in layers.items()]}})
    engine = SimpleNamespace(scene=scene, state={})
    read = []

    class World:
        def __init__(self, *args):
            self.grid = SimpleNamespace(mask=lambda keys: grid.mask[keys])

        def restore(self, baseline):
            read.append(baseline)

    monkeypatch.setattr(physics_world, 'module', lambda: SimpleNamespace(World=World))
    monkeypatch.setattr(physics_world, 'moved_body_cells', lambda e: {})
    monkeypatch.setattr(physics_episode, '_moved_bodies', lambda e: None)
    owner = SimpleNamespace(continued=True, profile=simulation_profile.resolve('research', environ={}))
    out = SimpleNamespace(engine=engine, scene=Tool(), owner=owner, hands={}, rate=40,
                          runner=SimpleNamespace(baseline=lambda: b'later'))
    kept = dict(scene=out.scene, profile=owner.profile, baseline=b'original')
    assert _restore(out, kept).model.has_vessels
    for start in (None, dict(kept, scene=Tool()), dict(kept, profile=simulation_profile.resolve('rehearse', environ={}))):
        with pytest.raises(ValueError, match='Original prepared'):
            _restore(out, start)
    assert read == [b'original']
    owner.continued = False
    _restore(out, None)
    assert read == [b'original', b'later']


def test_cli_does_not_replace_receipts_or_request_a_drive_for_missing_data(tmp_path, capsys):
    from scripts.sandbox_reach_map import main

    for args, reason in [
        (['--output', str(tmp_path)], 'new output folder'),
        (['--output', str(tmp_path/'new'), '--package', str(tmp_path/'absent')], 'Missing local'),
        (['--output', str(tmp_path/'new'), '--start', 'saved'], 'in that scan frame'),
        (['--output', str(tmp_path/'new'), '--survey', '--start', 'v3e2'], 'needs --start dec13'),
    ]:
        with pytest.raises(SystemExit):
            main(args)
        assert reason in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


def test_hidden_check_rejects_missing_directions_before_opening_the_start(tmp_path, capsys):
    from scripts.sandbox_reach_check import main

    for args in (['0', '0', '0'], ['nan', '0', '1'], ['inf', '1', '0']):
        with pytest.raises(SystemExit):
            main(['--output', str(tmp_path/'new'), '--lean', *args])
        assert 'finite nonzero RAS+' in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


def test_hidden_check_sees_the_first_tick_even_if_the_tool_reaches_later(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from scripts import sandbox_reach_check as check

    (tmp_path/'recording.json').write_text('{"revision": 2}')
    (tmp_path/'final.bin').write_bytes(b'state')
    prediction = dict(index=5, ras=[1, 2, 3], obstacle='Vein', part='tip', label=13, shortMm=5.)
    state = dict(changed=False, active=False, final=b'state', initial=.2, later=None)

    def replay(tape, detail, observe):
        bits = np.array([1], np.uint64)
        grid = SimpleNamespace(removed_cells=lambda: np.array([4]), edited=lambda: (np.array([7]), bits),
                               removed_sub_samples=1)
        resting = dict(position=[1., 2., 3.], active=False, contact=False, stopBodies=[0]*4, stiffForceN=0.)
        hit = dict(position=[1., 2., 8.], active=state['active'], contact=True, stiffForceN=state['initial'], stopBodies=[5, 0, 0, 0],
                   stopPoints=[[1., 2., 8., 13, False], None, None, None])
        later = dict(hit, **state['later']) if state['later'] else resting
        for tick, hand in enumerate([resting, hit, later]):
            if tick and state['changed']:
                bits[0] = 2  # moved the missing sample without changing its count
            observe(SimpleNamespace(grid=grid, hands=lambda: [None, hand]), tick, None)
        return [], 'digest', 'digest', state['final']

    monkeypatch.setattr(check, 'replay_once', replay)
    result = check.replay_trial(tmp_path, prediction)
    assert result['passed'] and result['first']['tick'] == 1
    for change in [dict(label=12), dict(part='shaft'), dict(obstacle=None), dict(shortMm=9.)]:
        assert not check.replay_trial(tmp_path, dict(prediction, **change))['passed']
    for change in [dict(changed=True), dict(active=True), dict(final=b'other bytes')]:
        before = state.copy()
        state.update(change)
        assert not check.replay_trial(tmp_path, prediction)['passed']
        state.update(before)
    for force in [0., np.nan]:
        state.update(initial=force, later=None)
        assert not check.replay_trial(tmp_path, prediction)['passed']
        state.update(later=dict(stiffForceN=.2))
        result = check.replay_trial(tmp_path, prediction)
        assert result['passed'] and result['first']['tick'] == 1 and result['firstLoaded']['tick'] == 2
        assert result['first']['stiffForceN'] == (force if np.isfinite(force) else None)
        state['later']['stopPoints'] = [[1., 2., 8., 12, False], None, None, None]
        assert not check.replay_trial(tmp_path, prediction)['passed']


def test_report_explains_contacts_flips_and_provenance():
    from scripts.sandbox_reach_map import table

    g, t, layers = block()
    t.info['spacingMm'] = 3.
    r = reach_map(PreparedReach(g, Tool(), t, layers), 'probe', {'a': [0, 0, 1], 'b': [0, 0, -1]},
                  start={'start': 'example'})
    text = table(dict(r, timingSeconds={'Pair': .1}))
    assert text.startswith('**' + r['headline'])
    assert 'All estimates +2 mm' in text and 'Vein · estimated · label erased at' in text
    assert 'UNKNOWN' in text and 'Roof · assumed' in text


def test_heading_grid_records_every_pair_and_leads_with_the_first_reversal(tmp_path):
    from scripts.sandbox_reach_map import check_pairs

    g, targets, layers = block()
    targets.info.update(spacingMm=1., corridor=[0., 0., 1.])
    p = PreparedReach(g, Tool(), targets, layers)
    summary = check_pairs(p, 'probe', None, dict(start='test'), tmp_path)
    assert json.loads((tmp_path/'pairs.json').read_text()) == summary
    assert summary['pairs'] == 300 and not summary['incomplete']
    totals = summary['reaches']
    expected = []
    for i in range(25):
        for j in range(i+1, 25):
            signs = set(np.sign(a-b) for a, b in zip(totals[i], totals[j]))
            if {-1, 1} <= signs:
                expected.append([i, j])
    assert expected and summary['reversals'] == expected
    example = json.loads((tmp_path/'first-reversal.json').read_text())
    assert example['comparison']['reverses']
    assert [r['name'] for r in example['directions']] == [summary['headings'][k]['name'] for k in expected[0]]
    assert (tmp_path/'first-reversal.md').read_text().startswith('**'+example['headline'])


def test_sweep_matches_the_independent_whole_tool_first_stiff_witness():
    class Flat(Tool):
        def posed_tool(self, instrument, pose, aperture):
            result = super().posed_tool(instrument, pose, aperture)
            axis = physics_clearance.shaft_axis(pose['quaternion'])
            tip = np.array(pose['position'])
            result['flatTube'] = dict(start=tip-2.*axis, end=tip, outerRadius=.6)
            return result

    g, t, layers = block()
    cusa = Flat(((0., -5., -2., .6), (0., -7., -5., 1.8)))
    reader = PreparedReach(g, cusa, t, layers)
    for axis in [unit([0, 0, 1]), unit([.15, .01, 1]), unit([-.5, 0., 1]), unit([0., 0., -1.])]:
        current = reader.measure('cusa', axis)
        for i, point in enumerate(t.points):
            hit = g.rigid(cusa, point, axis, 30.)['hard']
            code = current['limits'][0][i]
            if hit:
                assert current['shortMm'][i] == pytest.approx(hit['shortMm'], abs=.00051)
                assert reader.model.structures[abs(code)-1]['name'] == hit['name']
                assert ('tip' if code > 0 else 'shaft') == hit['part']
            else:
                assert code == 0 and current['shortMm'][i] is None


def test_native_catalogue_includes_the_exact_flat_suction_mouth_instead_of_its_capsule_cover():
    from resectionlab import physics_world, surgical_tool_profiles as profiles

    native = physics_world.module()
    if not native:
        pytest.skip(physics_world.unavailable_reason())
    g, sites, layers = block()
    entries = [dict(id=name, toolShape=physics_world.tool_shape_input(idx)) for name, idx in profiles.PROFILE_INDEX.items()]
    scene = native.Scene(np.zeros((1, 1, 1), np.uint16), np.eye(4), [], entries)
    prepared = PreparedReach(g, scene, sites, layers)
    for name in profiles.PROFILE_INDEX:
        result = prepared.measure(name, [0., 0., 1.])
        assert len(result['shortMm']) == len(sites.points)
    # The most proximal occupied bone sample is at z = 2.625. The
    # application capsule cover would add another 1.49 mm here.
    suction = prepared.measure('frazier_suction', [0., 0., 1.])
    assert suction['limits'][0][0] == 1
    assert suction['shortMm'][0] == 7.375
