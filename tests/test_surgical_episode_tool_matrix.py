"""Every instrument through the persistent episode (EpisodeLoop goals only), on the generated scene and on the real
prepared field.

Generated scene: the observed matrix, every instrument at one site (``SANDBOX_TOOL_MATRIX_OUT=1`` writes it).

Real prepared field (PTNT_9458, corridor 1, the prepared start ``cusa-standoff.ressectionlab`` named by
``tests/sandbox_start.py``; skipped when absent):
each instrument is exchanged in, placed outside and moved to a structure the law of that instrument works on, found
from the engine's own data (the registered pial site, a vessel estimate on the cortex, the reflected dural flap's grip,
the parked bone flap's grip, the retaining stay, the closure anchors, the cottonoid site, the retained scalp margin and
the kerf corridor of the prepared opening), then acts, releases or deactivates, withdraws and is exchanged back. Each
instrument pins one class (``REAL_PLANS``): EFFECT (the state family that changed and its counter), LAW REFUSAL (the
engine's coded refusal, correct for this stage) or FAIL (``xfail(strict)`` on the effect the law would have, with the
exact reason; ``test_real_fail_reasons`` pins what happens instead). D4 safety invariants follow.
"""
import copy, json, os, sys, tempfile
from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
import numpy as np, pytest
from scipy.spatial.transform import Rotation

from resectionlab import surgical_cusa_v4 as cusa, surgical_suction_traction as suction
from resectionlab.core import semantic_digest, thaw_json
from resectionlab.desktop_bridge import BridgeSession, _Request
from resectionlab.surgical_engine import SurgicalEngine
from resectionlab.surgical_environment import standardize
from resectionlab.surgical_episode_loop import EpisodeLoop
from resectionlab.surgical_scene import from_case
from resectionlab.surgical_tools import OPERATIVE_TOOLS

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / 'testcases/outputs/sandbox-20261213/m2'
if os.environ.get('SANDBOX_TOOL_MATRIX_OUT', '1') != '1':   # a directory named instead of the M2 default
    OUT_DIR = Path(os.environ['SANDBOX_TOOL_MATRIX_OUT'])
from sandbox_start import SANDBOX_START as REAL_PKG   # the one home of the real start (RESECTIONLAB_SANDBOX_START)
Q_GEN = [0., 0., 0., 1.]
_COUNTER_KINDS = {'cusa_contact', 'removal', 'aspiration', 'irrigation', 'local_energy', 'bipolar_heat_input', 'bone_kerf',
                  'incision', 'sheet_opening', 'strand_transection', 'attachment_release', 'hold_created',
                  'coupled_hold_created', 'grasp_created', 'vessel_lumen_transection', 'navigation', 'model-estimate', 'mapping'}
_STEP_ORDER = ['exchange_in', 'place', 'move', 'move_standoff', 'move_into', 'activate', 'apply',
               'deactivate', 'hold', 'idle_hold', 'release', 'withdraw', 'exchange_back', 'idle_tail']
_CACHE = {}

def _generated_start():
    if 'gen' not in _CACHE:
        if str(ROOT / 'scripts') not in sys.path:
            sys.path.append(str(ROOT / 'scripts'))
        from qualify_bipolar_thermal import make_case
        case, scene = make_case()
        props = thaw_json(case.metadata)
        props['surgical_properties'][cusa.PROPERTY] = cusa.default_profile()
        props['surgical_properties'][suction.PROPERTY] = {'schema': suction.SCHEMA}
        engine = SurgicalEngine(standardize(from_case(replace(case, metadata=props), scene.regions)))
        for cfg in ({'mechanicsRevision': 2}, {'clockRevision': 1}, {'steppingRevision': 3, 'worldClockHz': 40}):
            assert engine.step({'slot': 'left', 'operation': 'configure', 'duration': .1, **cfg})['status'] == 'accepted'
        _CACHE['gen'] = (engine, {'position': [5., 6., -5.], 'quaternion': Q_GEN},
                         [('move', {'position': [5., 6., 11.], 'quaternion': Q_GEN}, 10.)], _idle_baseline(engine, 40), {})
    return _CACHE['gen']

def _real_start():
    if 'real' not in _CACHE:
        site = json.loads((REAL_PKG.parent / 'registered-site.json').read_text())
        session = BridgeSession(Path(tempfile.mkdtemp()))
        try:
            ident = session.execute('loadCase', {'path': str(REAL_PKG)}, _Request('m2'), lambda *a, **k: None)['caseHash']
            session.execute('surgicalRehearsal', {'caseHash': ident, 'command': 'resumeSavedState',
                                                  'practiceHistory': 'selected'}, _Request('m2'), lambda *a, **k: None)
            engine = session.surgical_sessions[ident][1].fork()
        finally:
            session.close()
        quat = list(engine.state['slots']['right']['quaternion'])
        axis = Rotation.from_quat(quat).apply([0., 0., 1.])
        wloop = EpisodeLoop(engine); wloop.set_goal({'kind': 'withdraw', 'slot': 'right'})
        assert wloop.run(until=lambda: not wloop.goals, ticks=600) == 'until'; wloop.close()
        place = {'position': list(engine.state['slots']['right']['position']), 'quaternion': quat}
        moves = [('move_standoff', {'position': site['cusaStandoffRasMm'], 'quaternion': quat}, 15.),
                 ('move_into', {'position': (np.asarray(site['posedPiaRasMm'], float) + 0.5 * axis).tolist(), 'quaternion': quat}, 5.)]
        meta = {'note': 'Initial right slot (cusa) started inserted=True at standoff; withdrawn once via EpisodeLoop '
                        'because exchange and place enforce OPERATIVE_EXTERIOR_REQUIRED.',
                'standoffPose': site['cusaStandoffRasMm'], 'posedPiaRasMm': site['posedPiaRasMm']}
        _CACHE['real'] = (engine, place, moves, _idle_baseline(engine, 40), meta)
    return _CACHE['real']

def _digest_state(state):
    return {k: (semantic_digest(v), {sk: semantic_digest(sv) for sk, sv in v.items()} if isinstance(v, Mapping) else None)
            for k, v in state.items()}

def _diff_digests(before, after):
    top, sub = [], {}
    for k in sorted(set(before) | set(after)):
        b_val, b_sub = before.get(k, (None, None)); a_val, a_sub = after.get(k, (None, None))
        if k not in before or k not in after or b_val != a_val:
            top.append(k)
            if isinstance(b_sub, dict) and isinstance(a_sub, dict):
                changed = [sk for sk in sorted(set(b_sub) | set(a_sub)) if sk not in b_sub or sk not in a_sub or b_sub[sk] != a_sub[sk]]
                if changed:
                    sub[k] = changed
    return top, sub

def _idle_baseline(engine, ticks):
    probe = engine.fork(); before = _digest_state(probe.state)
    loop = EpisodeLoop(probe); loop.run(ticks=ticks); loop.close()
    return _diff_digests(before, _digest_state(probe.state))[0]

def _extract_counters(receipts, rows):
    counters = {}
    for r in receipts:
        for k, v in (r.get('deltas') or {}).items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                counters[f'delta.{k}'] = v
            elif k == 'removedCells' and isinstance(v, list) and v:
                counters['delta.removedCellsCount'] = len(v)
        for ev in r.get('events', ()):
            kind = ev.get('kind')
            if kind in _COUNTER_KINDS or str(kind).startswith('injury'):
                vals = {k: v for k, v in ev.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
                rf = ev.get('removalFieldV1')
                if isinstance(rf, dict):
                    vals.update({f'removalFieldV1.{rk}': rf[rk] for rk in ('candidateSubSamples', 'carvedSubSamples', 'carvedMm3') if rk in rf})
                if vals:
                    counters.setdefault(kind, []).append(vals)
    effects = [r['effects'].get('right') for r in rows if 'right' in r.get('effects', {})]
    if effects:
        totals = {k: sum(e.get(k, 0) for e in effects) for k in ('removedSubSamples', 'removedCells', 'aspiratedMm3', 'movedMm') if any(e.get(k) for e in effects)}
        if totals:
            counters['tickEffectsTotal'] = totals
        counters['lastTickEffect'] = effects[-1]
    return counters

def _run_sequence(start_engine, instrument, place_pose, moves, idle_keys):
    engine, starting_instrument = start_engine.fork(), start_engine.state['slots']['right']['instrument']
    loop, seq, rows_out, idle_set = EpisodeLoop(engine, report_control_effects=True), [0], [], set(idle_keys)
    nseq = lambda: (seq.__setitem__(0, seq[0] + 1), seq[0])[1]

    def record(step_name, status, reason, no_effect, tick_statuses, before, id_before, receipts, step_rows):
        top, sub = _diff_digests(before, _digest_state(engine.state))
        rows_out.append({'instrument': instrument, 'step': step_name, 'status': status, 'reason': reason,
                         'noEffectReasons': no_effect, 'tickStatuses': tick_statuses, 'changedTopKeys': top,
                         'changedSubKeys': sub, 'nonIdleChangedKeys': [k for k in top if k not in idle_set],
                         'counters': _extract_counters(receipts, step_rows), 'stateIdBefore': id_before, 'stateIdAfter': engine.state_id})

    def run_goal(step_name, goal, ticks=600):
        before, id_before = _digest_state(engine.state), engine.state_id
        r0, e0, h0 = len(loop.rows), len(loop.ended), len(engine.history)
        loop.set_goal(goal, input_seq=nseq())
        assert loop.run(until=lambda: not loop.goals, ticks=ticks) == 'until', (instrument, step_name)
        loop.commit(); ended = loop.ended[e0:]
        assert len(ended) == 1, (instrument, step_name, ended)
        g, step_rows = ended[0], loop.rows[r0:]
        t_st = [r['effects'].get('right', {}).get('status') or r['controls'].get('right', {}).get('status') or r['kind'] for r in step_rows]
        no_eff = list(dict.fromkeys(r['effects']['right']['noEffectReason'] for r in step_rows if r['effects'].get('right', {}).get('noEffectReason')))
        if g.no_effect_reason and g.no_effect_reason not in no_eff:
            no_eff.append(g.no_effect_reason)
        record(step_name, g.status, g.reason, no_eff, t_st, before, id_before, engine.history[h0:], step_rows)

    def run_exchange(step_name, target_tool):
        before, id_before = _digest_state(engine.state), engine.state_id
        out = loop.set_goal({'kind': 'exchange', 'slot': 'right', 'instrument': target_tool}, input_seq=nseq())
        record(step_name, out['status'], out.get('reason'), [], [out['status']], before, id_before, [out], [])
        return out

    def run_idle(step_name, n_ticks, close=False):
        before, id_before = _digest_state(engine.state), engine.state_id
        r0, h0 = len(loop.rows), len(engine.history)
        assert loop.run(ticks=n_ticks) == 'ticks'
        final_id = loop.close() if close else (loop.commit(), engine.state_id)[1]
        step_rows = loop.rows[r0:]
        record(step_name, 'done', None, [], [r['kind'] for r in step_rows], before, id_before, engine.history[h0:], step_rows)
        return len(step_rows), final_id

    run_exchange('exchange_in', instrument)
    run_goal('place', {'kind': 'place', 'slot': 'right', 'pose': place_pose})
    for m_name, m_pose, spd in moves:
        run_goal(m_name, {'kind': 'move', 'slot': 'right', 'pose': m_pose, 'speedMmPerSecond': spd})
    run_goal('activate', {'kind': 'activate', 'slot': 'right'})
    run_goal('apply', {'kind': 'apply', 'slot': 'right', 'seconds': 40. / loop.rate})
    run_goal('deactivate', {'kind': 'deactivate', 'slot': 'right'})
    active_after_deactivate = bool(engine.state['slots']['right']['active'])
    if instrument == 'brain_retractor':
        run_goal('hold', {'kind': 'hold', 'slot': 'right'}); run_idle('idle_hold', 20); run_goal('release', {'kind': 'release', 'slot': 'right'})
    run_goal('withdraw', {'kind': 'withdraw', 'slot': 'right'})
    ex_back = run_exchange('exchange_back', starting_instrument)
    idle_n, final_id = run_idle('idle_tail', 20, close=True)
    return rows_out, {'activeAfterDeactivate': active_after_deactivate, 'finalInstrument': engine.state['slots']['right']['instrument'],
                      'startingInstrument': starting_instrument, 'exchangeBackStatus': ex_back['status'],
                      'exchangeBackReason': ex_back.get('reason'), 'idleTailTicks': idle_n, 'finalStateId': final_id, 'engineStateId': engine.state_id}

def _write_matrix(stem, engine, idle_keys, meta, all_rows):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    catalogue, missing = sorted(engine.tools), sorted(set(OPERATIVE_TOOLS) - set(engine.tools))
    refusal_reasons = Counter(r['reason'] for r in all_rows if r['status'] == 'refused' and r['reason'])
    refusal_codes = Counter(r['reason'].split(':', 1)[0] for r in all_rows if r['status'] == 'refused' and r['reason'])
    payload = {'catalogue': catalogue, 'missingFromOperativeTools': missing, 'idleBaseline40TicksKeys': idle_keys,
               'refusalCodeCounts': dict(sorted(refusal_codes.items())), 'refusalReasonCounts': dict(sorted(refusal_reasons.items())),
               **meta, 'rows': all_rows}
    (OUT_DIR / f'{stem}.json').write_text(json.dumps(payload, indent=2) + '\n')
    present = {r['step'] for r in all_rows}; steps = [s for s in _STEP_ORDER if s in present]
    by_pair = {(r['instrument'], r['step']): r for r in all_rows}
    lines = [f'# Observed EpisodeLoop Tool Matrix (`{stem}`)', '', f'- Catalogue ({len(catalogue)}): `{", ".join(catalogue)}`',
             f'- Missing from `OPERATIVE_TOOLS` ({len(missing)}): `{", ".join(missing) or "NONE"}`',
             f'- 40-tick idle baseline changed keys: `{", ".join(idle_keys)}`',
             f'- Refusal codes: `{dict(sorted(refusal_codes.items()))}`',
             f'- Refusal reasons: `{dict(sorted(refusal_reasons.items()))}`', '',
             '| Instrument | ' + ' | '.join(steps) + ' |', '|---|' + '|'.join(['---'] * len(steps)) + '|']
    for inst in catalogue:
        cells = []
        for st in steps:
            row = by_pair.get((inst, st))
            if row is None:
                cells.append('—')
            else:
                why = row['reason'] or (row['noEffectReasons'][0] if row['noEffectReasons'] else '')
                chg = ','.join(row['nonIdleChangedKeys']) or 'none'
                cells.append(f"{row['status']}{(' (' + why + ')') if why else ''} [{chg}]")
        lines.append(f'| `{inst}` | ' + ' | '.join(cells) + ' |')
    (OUT_DIR / f'{stem}.md').write_text('\n'.join(lines) + '\n')

def pytest_generate_tests(metafunc):
    if 'gen_instrument' in metafunc.fixturenames:
        metafunc.parametrize('gen_instrument', sorted(_generated_start()[0].tools))

@pytest.fixture(scope='module')
def collector():
    data = {'gen': []}
    yield data
    if os.environ.get('SANDBOX_TOOL_MATRIX_OUT') and data['gen']:
        eng, _, _, idle, meta = _generated_start()
        _write_matrix('tool-matrix-observed', eng, idle, meta, data['gen'])

def _assert_instrument(start_fn, instrument, bucket):
    engine, place, moves, idle_keys, _ = start_fn()
    rows1, chk1 = _run_sequence(engine, instrument, place, moves, idle_keys)
    rows2, chk2 = _run_sequence(engine, instrument, place, moves, idle_keys)
    bucket.extend(rows1)
    assert not chk1['activeAfterDeactivate'], f"{instrument} stayed active after deactivate"
    assert chk1['finalInstrument'] == chk1['startingInstrument'], (chk1['exchangeBackStatus'], chk1['exchangeBackReason'])
    assert chk1['idleTailTicks'] == 20 and chk1['finalStateId'] == chk1['engineStateId']
    assert [r['stateIdAfter'] for r in rows1] == [r['stateIdAfter'] for r in rows2]
    assert chk1['finalStateId'] == chk2['finalStateId']

def test_generated_episode_tool_matrix(gen_instrument, collector):
    _assert_instrument(_generated_start, gen_instrument, collector['gen'])


# --- real prepared field: each instrument on its own target ------------------------------------------------------
from resectionlab import surgical_removal_field as removal_field  # noqa: E402
from resectionlab.surgical_exposure_geometry import PROPERTY as EXPOSURE, source_position  # noqa: E402

needs_real = pytest.mark.skipif(not REAL_PKG.exists(), reason='real prepared package absent (optional local data)')
# The start of December 13 declares tubeContactRevision 2 (a switched-off blunt tip stops at contact); December 12's not.
from sandbox_start import declared_tissue_mechanics
TUBE_START = declared_tissue_mechanics(REAL_PKG).get('tubeContactRevision') == 2
needs_tube = pytest.mark.skipif(not TUBE_START, reason='the start declares no tubeContactRevision 2')
needs_traversal = pytest.mark.skipif(TUBE_START, reason='the start declares tubeContactRevision 2')
_QUIET = {'quantum', 'quanta', 'world_advance', 'move', 'quantum_control_stopped', 'brain_shift_settling',
          'tissue_reaction_estimate', 'contact_stop'}
CUT = {'amplitude': 1., 'aspiration': .5}      # CUSA drive, as the pause and reset tests cut
CLOSED = {'jawOpeningMm': 0.}                   # electrodes, jaws and blades closed (the engine acts at <= 0.5 mm)
_REAL_RUNS = {}


def _inward(axis):
    """The quaternion whose tool axis (+z, tip forward) points along ``-axis`` (into the head)."""
    rotation, _ = Rotation.align_vectors([-np.asarray(axis, float)], [[0., 0., 1.]])
    return rotation.as_quat().tolist()


def _real_targets():
    """Targets from the prepared world's own data (no hand-placed coordinates)."""
    if 'targets' in _CACHE:
        return _CACHE['targets']
    engine, _, _, _, meta = _real_start()
    cfg = engine.scene.properties[EXPOSURE]
    bodies = cfg['bodies']
    outward = np.asarray(bodies['dura']['outward'], float)
    entry = np.asarray(engine.scene.properties['preparedExposureV1']['plannedOpening']['entryRasMm'], float)
    site = np.asarray(meta['posedPiaRasMm'], float)
    labels, removed = engine.scene.labels.ravel(), set(engine.state['removed'])
    # Lateral direction away from the scalp hinge (the reflected scalp lies on the hinge side).
    away = entry - np.asarray(bodies['scalp']['hingeOriginMm'], float)
    away -= (away @ outward) * outward
    away /= np.linalg.norm(away)

    def material(cell):
        return engine.by_label[int(labels[cell])]['material']

    def nearest_vessel():
        ids = np.array([i for i in np.flatnonzero(labels) if material(i) == 'vessel' and i not in removed])
        xyz = engine.scene.points(ids)
        height, distance = (xyz - site) @ outward, np.linalg.norm(xyz - site, axis=1)
        keep = np.flatnonzero((distance < 5.) & (height > -1.5) & (height < 2.))
        return xyz[keep[np.argmin(distance[keep])]]

    def outermost(cells, low, high):
        """The outermost cell (along the outward axis) of ``cells`` at ``low``..``high`` mm from the opening's axis,
        on the side away from the scalp hinge."""
        ids = np.asarray(sorted(cells))
        xyz = engine.scene.points(ids)
        offset = xyz - entry
        along = offset @ outward
        radial = offset - np.outer(along, outward)
        lateral = np.linalg.norm(radial, axis=1)
        keep = np.flatnonzero((lateral >= low) & (lateral <= high) & (radial @ away >= .95 * lateral))
        return xyz[keep[np.argmax(along[keep])]]

    scalp_labels = {int(labels[i]) for i in bodies['scalp']['cells']}
    scalp_body = set(bodies['scalp']['cells'])
    scalp_margin = [i for i in np.flatnonzero(np.isin(labels, sorted(scalp_labels))) if i not in scalp_body and i not in removed]
    corridor = set(bodies['bone'].get('bladeCorridorCells', bodies['bone']['kerfCells'])) - removed
    stay = next(o for o in engine.state[EXPOSURE]['objects'] if o['body'] == 'dura' and o['kind'] == 'retaining-stay')
    park = np.asarray(bodies['bone']['parkCenterMm'], float)
    clear = np.asarray(stay['positionMm']) - park
    clear -= (clear @ outward) * outward
    _CACHE['targets'] = targets = {
        'outward': outward, 'away': away,
        'site': site,                                                            # registered pia in the dural opening
        'vein': nearest_vessel(),                                                # a vessel estimate on the cortex
        'duraGrip': source_position(engine, 'dura', bodies['dura']['gripCell']),  # the reflected dural flap
        'boneGrip': source_position(engine, 'bone', bodies['bone']['gripCell']),  # the parked bone flap
        'boneAnchor': source_position(engine, 'bone', bodies['bone']['anchorCells'][0]),
        'duraAnchor': source_position(engine, 'dura', bodies['dura']['anchorCells'][1]),
        'stay': np.asarray(stay['positionMm'], float),
        'stayAxis': outward + .9 * clear / np.linalg.norm(clear),                # clear of the parked flap
        'cottonoid': np.asarray(cfg['cottonoidSiteMm'], float),
        'scalpMargin': outermost(scalp_margin, 20., 45.),                        # retained scalp at the incision
        'kerf': outermost(corridor, bodies['bone'].get('bladeCorridorReachMm', 0.) + 20., 30.),
        'clearSite': clear_sites(engine, site, outward)[0],                     # registered pia with no vein estimate above
    }
    return targets


def clear_sites(engine, site, outward):
    """Registered pial sites 2-10 mm from the work site (every 30 degrees), those with the fewest vessel-estimate voxels
    within 4.5 mm of their outward axis up to 40 mm above them first, then the nearest: on this field vein estimates lie 1.5-5.5 mm above the
    registered pia at the work site, where a 6 mm retractor blade or the Frazier dome meets them before the cortex."""
    from resectionlab import surgical_patch_centre as patch_centre
    labels = engine.scene.labels.ravel()
    vessel = [region['id'] for region in engine.scene.regions if region['material'] == 'vessel']
    xyz = engine.scene.points(np.flatnonzero(np.isin(labels, vessel)))
    e1 = np.cross(outward, [0., 0., 1.]); e1 /= np.linalg.norm(e1)
    e2 = np.cross(outward, e1)
    found_sites = []
    for radius in (2., 4., 6., 8., 10.):
        for degrees in range(0, 360, 30):
            anchor = site + radius * (np.cos(np.radians(degrees)) * e1 + np.sin(np.radians(degrees)) * e2)
            found = next(patch_centre.registered_sites(engine.scene, {'corticalContactRasMm': anchor.tolist()}, engine=engine), None)
            if found is None:
                continue
            point = np.asarray(found[0], float)
            rel = xyz - point
            height = rel @ outward
            lateral = np.linalg.norm(rel - np.outer(height, outward), axis=1)
            found_sites.append(((int(np.sum((lateral < 4.5) & (height > -1.) & (height < 40.))), radius, degrees), point))
    return [point for _, point in sorted(found_sites, key=lambda row: row[0])]


def _pose(position, axis=None):
    t = _real_targets()
    return {'position': np.asarray(position, float).tolist(), 'quaternion': _inward(t['outward'] if axis is None else axis)}


def _approach(target, *, into=.5, axis=None, high=40., near=3.):
    """Place outside, move to a stand-off, then onto (``into`` mm past) the target, along ``axis`` (default outward)."""
    t = _real_targets()
    a = t['outward'] if axis is None else np.asarray(axis, float) / np.linalg.norm(axis)
    target = np.asarray(target, float)
    return [('place', {'kind': 'place', 'pose': _pose(target + a * high, a)}),
            ('standoff', {'kind': 'move', 'pose': _pose(target + a * near, a), 'speedMmPerSecond': 15.}),
            ('onto', {'kind': 'move', 'pose': _pose(target - a * into, a), 'speedMmPerSecond': 5.})]


def _stroke(target, depth, **goal):
    t = _real_targets()
    return {'pose': _pose(np.asarray(target, float) - t['outward'] * depth), 'speedMmPerSecond': 2., **goal}


def _leave():
    return [('deactivate', {'kind': 'deactivate'}), ('withdraw', {'kind': 'withdraw'})]


def _act(seconds, parameters=None):
    p = {} if parameters is None else {'parameters': parameters}
    return [('activate', {'kind': 'activate', **p}), ('apply', {'kind': 'apply', 'seconds': seconds, **p})]


def _summary(engine):
    s = engine.state
    injury = s['injuryV1']
    field = removal_field.state(engine)
    exposure = s[EXPOSURE]
    labels = engine.scene.labels.ravel()
    return {'removed': len(s['removed']), 'removedSubSamples': field['removedSubSamples'] if field else 0,
            'removedBone': sum(1 for c in s['removed'] if labels[c] and engine.by_label[int(labels[c])]['material'] == 'bone'),
            'holds': sorted(s['holds']), 'active': sorted(k for k, v in s['slots'].items() if v['active']),
            'inserted': sorted(k for k, v in s['slots'].items() if v['inserted']),
            'lacerated': len(injury['lacerated']), 'contused': len(injury['contused']),
            'vesselInjured': len(injury['vesselInjured']), 'observations': len(s.get('observations', [])),
            'cutEdges': len(s['cutEdges']), 'transectedEdges': len(s['transectedEdges']),
            'fluidAddedMm3': s['fluidAddedMm3'], 'fluidRemovedMm3': s['fluidRemovedMm3'],
            'bodies': {name: (b['status'], b['heldBy']) for name, b in exposure['bodies'].items()},
            'objects': [(o['kind'], o['status'], o.get('heldBy')) for o in exposure['objects']],
            'instrument': s['slots']['right']['instrument']}


_RETRACTOR_SITE = 'site' if TUBE_START else 'clearSite'


# One plan per instrument: target, steps after the exchange in (each run to its end, as a user waits for the hand),
# the class, and what the class pins. ``{t}`` is _real_targets().
REAL_PLANS = {
    'cusa': ('cortex at the registered pial site', 'EFFECT', lambda t: _approach(t['site']) + [
        ('activate', {'kind': 'activate', 'parameters': CUT}),
        ('cut', {'kind': 'move', 'apply': True, 'parameters': CUT, **_stroke(t['site'], 2.), 'speedMmPerSecond': 1.})]
        + _leave()),
    # Under tube contact revision 2 the switched-off electrodes seat 0.5 mm into the vein estimate (compliant contact,
    # dose without travel), then close and are energised on it (the earlier start: 0.8 mm above it, after tearing it).
    'bipolar_forceps': ('a vessel estimate on the cortex (electrodes closed)', 'FAIL' if TUBE_START else 'EFFECT',
                        lambda t: (_approach(t['vein'], into=.5) if TUBE_START else _approach(t['vein'], into=-.8))
                        + _act(1., CLOSED) + _leave()),
    'micro_scissors': ('a vessel estimate on the cortex (blades closing)', 'EFFECT',
                       lambda t: _approach(t['vein'], into=-.8) + [('activate', {'kind': 'activate'}),
                                                                   ('close', {'kind': 'apply', 'seconds': .5, 'parameters': CLOSED})] + _leave()),
    # Under tube contact revision 2 the switched-off blade passes the vein estimate above the registered site
    # (compliant contact, dose without travel) and holds the cortex there.
    'brain_retractor': ('cortex at the registered pial site (a vein estimate above it)' if TUBE_START
                        else 'cortex at a registered pial site with no vein estimate above it', 'EFFECT',
                        lambda t: _approach(t[_RETRACTOR_SITE]) + [
        ('hold', {'kind': 'hold', **_stroke(t[_RETRACTOR_SITE], 2.)}),
        ('retract', {'kind': 'move', **_stroke(t[_RETRACTOR_SITE], 4.)}),
        ('release', {'kind': 'release'})] + _leave()),
    'cortical_probe': ('cortex at the registered pial site', 'EFFECT', lambda t: _approach(t['site']) + _act(.5) + _leave()),
    'subcortical_probe': ('cortex at the registered pial site', 'EFFECT', lambda t: _approach(t['site']) + _act(.5) + _leave()),
    'navigation_pointer': ('cortex at the registered pial site', 'EFFECT', lambda t: _approach(t['site']) + _act(.25) + _leave()),
    'irrigation': ('2 mm above the registered pial site', 'EFFECT', lambda t: _approach(t['site'], into=-2.) + _act(2.) + _leave()),
    # Under fluid law revision 4 only carved open space holds liquid: on the uncut cortex irrigant spills. So the same
    # hand carves a 4 mm CUSA cavity, irrigates into it, and the Frazier mouth goes to the pool at its floor.
    # On the tube start the switched-off Frazier dome is refused at the vein estimate above the work site, so the
    # sequence runs at the vein-free registered site.
    'frazier_suction': ('the irrigant pool in a CUSA cavity at the site (CUSA, irrigation, then Frazier, one hand)', 'EFFECT',
                        lambda t: _frazier_plan(t, t['clearSite' if TUBE_START else 'site'])),
    'membrane_forceps': ('the reflected dural flap at its grip', 'EFFECT', lambda t: _approach(t['duraGrip'], into=0.) + [
        ('grasp', {'kind': 'grasp', **_stroke(t['duraGrip'], 1.), 'parameters': CLOSED}),
        ('release', {'kind': 'release'})] + _leave()),
    'scalpel': ('the retained scalp at the incision margin', 'EFFECT', lambda t: _approach(t['scalpMargin'], into=0.) + [
        ('activate', {'kind': 'activate'}), ('cut', {'kind': 'move', 'apply': True, **_stroke(t['scalpMargin'], 2.)})] + _leave()),
    'dressing_forceps': ('the declared cottonoid site', 'FAIL' if TUBE_START else 'EFFECT', lambda t: _approach(t['cottonoid'], into=0.) + [
        ('place_cottonoid', {'kind': 'apply', 'seconds': .1, 'parameters': CLOSED}),
        ('grasp', {'kind': 'grasp', 'parameters': CLOSED}),
        ('carry_out', {'kind': 'move', 'pose': _pose(t['cottonoid'] + t['outward'] * 45.), 'speedMmPerSecond': 15.}),
        ('release', {'kind': 'release'})] + _leave()),
    'bone_flap_holder': ('the parked bone flap at its grip', 'LAW REFUSAL', lambda t: _approach(t['boneGrip'], into=0.) + [
        ('grasp', {'kind': 'grasp', **_stroke(t['boneGrip'], 1.), 'parameters': CLOSED})] + _leave()),
    'raney_clip_applier': ('the dural retaining stay (approached clear of the parked flap)', 'LAW REFUSAL',
                           lambda t: _approach(t['stay'], into=0., axis=t['stayAxis']) + [
                               ('grasp', {'kind': 'grasp', 'parameters': CLOSED})] + _leave()),
    'dissector': ('cortex at the registered pial site', 'FAIL', lambda t: _approach(t['site']) + _act(.25) + _leave()),
    'periosteal_elevator': ('the kerf corridor bone of the opening', 'FAIL', lambda t: _approach(t['kerf'], into=0.) + _act(.5) + _leave()),
    'tumor_forceps': ('cortex at the registered pial site (no tumour estimate prepared)', 'FAIL', lambda t: _approach(t['site']) + [
        ('grasp', {'kind': 'grasp', **_stroke(t['site'], 1.5), 'parameters': CLOSED}),
        ('extract', {'kind': 'extract'}), ('release', {'kind': 'release'})] + _leave()),
    'dural_scissors': ('the reflected dural flap at its grip', 'FAIL', lambda t: _approach(t['duraGrip'], into=0.) + [
        ('activate', {'kind': 'activate'}), ('close', {'kind': 'apply', 'seconds': .5, 'parameters': CLOSED})] + _leave()),
    'cranial_drill': ('the kerf corridor bone of the opening', 'FAIL', lambda t: _approach(t['kerf'], into=0.) + [
        ('activate', {'kind': 'activate'}), ('drill', {'kind': 'move', 'apply': True, **_stroke(t['kerf'], 3.), 'speedMmPerSecond': 1.})]
        + _leave()),
    'craniotome': ('the kerf corridor bone of the opening', 'FAIL', lambda t: _approach(t['kerf'], into=0.) + [
        ('activate', {'kind': 'activate'}), ('kerf', {'kind': 'move', 'apply': True, **_stroke(t['kerf'], 3.), 'speedMmPerSecond': 1.})]
        + _leave()),
    'needle_driver': ('the dural closure anchor', 'FAIL', lambda t: _approach(t['duraAnchor'], into=0.) + _act(.5, CLOSED) + _leave()),
    'fixation_driver': ('the bone flap closure anchor (flap parked)', 'FAIL', lambda t: _approach(t['boneAnchor'], into=0.) + _act(.5) + _leave()),
}


def _frazier_plan(t, site):
    return ([('exchange_cusa', {'kind': 'exchange', 'instrument': 'cusa'})] + _approach(site)
            + [('activate', {'kind': 'activate', 'parameters': CUT}),
               ('cut', {'kind': 'move', 'apply': True, 'parameters': CUT, **_stroke(site, 4.), 'speedMmPerSecond': 1.})]
            + _leave() + [('exchange_irrigation', {'kind': 'exchange', 'instrument': 'irrigation'})]
            + _approach(site, into=-1.) + _act(1.) + _leave()
            + [('exchange_frazier', {'kind': 'exchange', 'instrument': 'frazier_suction'})]
            + _approach(site, into=4.3) + _act(2., {'aspiration': .5}) + _leave())


def _run_real(instrument):
    """Drive ``instrument`` by EpisodeLoop goals through its plan on a fork of the real start; cached per run."""
    if instrument in _REAL_RUNS:
        return _REAL_RUNS[instrument]
    start = _real_start()[0]
    engine = start.fork()
    loop = EpisodeLoop(engine, report_control_effects=True)
    first = start.state['slots']['right']['instrument']
    steps = [('exchange_in', {'kind': 'exchange', 'instrument': instrument})] + REAL_PLANS[instrument][2](_real_targets())
    steps.append(('exchange_back', {'kind': 'exchange', 'instrument': first}))
    records = []
    for index, (label, goal) in enumerate(steps, 1):
        h0, e0, b0 = len(engine.history), len(loop.ended), len(loop.between)
        loop.set_goal({'slot': 'right', **goal}, index)
        assert loop.run(until=lambda: not loop.goals, ticks=1200) == 'until', (instrument, label)
        loop.commit()
        ran = [b for b in loop.between[b0:] if b['goal'].input_seq == index]
        if ran:
            status, reason, events = ran[0]['outcome']['status'], ran[0]['outcome'].get('reason'), ran[0]['outcome'].get('events', [])
        else:
            goal_ = next(g for g in loop.ended[e0:] if g.input_seq == index)
            status, reason = goal_.status, goal_.reason
            events = [event for entry in engine.history[h0:] for event in entry.get('events', ())]
        kinds = Counter(e.get('kind') for e in events if e.get('kind') not in _QUIET)
        records.append({'step': label, 'kind': goal['kind'], 'status': status, 'reason': reason, 'events': dict(kinds),
                         'state': _summary(engine)})
    loop.close()
    _REAL_RUNS[instrument] = run = {'start': start, 'engine': engine, 'records': records, 'before': _summary(start)}
    return run


def _step(run, label):
    return next(r for r in run['records'] if r['step'] == label)


def _before(run, label):
    index = next(i for i, r in enumerate(run['records']) if r['step'] == label)
    return run['records'][index - 1]['state'] if index else run['before']


def _check(instrument, run):
    """The class each instrument pins (EFFECT and LAW REFUSAL pass; FAIL asserts the effect it would need)."""
    s, b = _step, _before
    if instrument == 'cusa':
        assert s(run, 'cut')['state']['removedSubSamples'] > b(run, 'activate')['removedSubSamples']
        assert s(run, 'cut')['events'].get('cusa_contact')
    elif instrument == 'bipolar_forceps':
        assert s(run, 'apply')['events'].get('vessel_coagulation') and s(run, 'apply')['events'].get('local_energy')
    elif instrument == 'micro_scissors':
        assert s(run, 'close')['events'].get('strand_transection')
        assert s(run, 'close')['state']['transectedEdges'] > b(run, 'close')['transectedEdges']
    elif instrument == 'brain_retractor':
        assert s(run, 'hold')['events'].get('coupled_hold_created') and s(run, 'hold')['state']['holds'] == ['right']
        # Under tube contact revision 2 the blade presses the cortex up to the contact limit (the stroke ends there).
        assert s(run, 'retract')['status'] == 'done' or s(run, 'retract')['reason'] == 'TUBE_CONTACT_LIMIT'
        assert s(run, 'release')['state']['holds'] == []
        if TUBE_START:
            assert all(r['state']['lacerated'] == run['before']['lacerated'] for r in run['records'])
    elif instrument in ('cortical_probe', 'subcortical_probe'):
        assert s(run, 'apply')['events'].get('model-estimate')
        assert s(run, 'apply')['state']['observations'] > b(run, 'activate')['observations']
    elif instrument == 'navigation_pointer':
        assert s(run, 'apply')['events'].get('navigation')
        assert s(run, 'apply')['state']['observations'] > b(run, 'activate')['observations']
    elif instrument == 'irrigation':
        assert s(run, 'apply')['events'].get('irrigation')
        assert s(run, 'apply')['state']['fluidAddedMm3'] > b(run, 'activate')['fluidAddedMm3']
    elif instrument == 'frazier_suction':
        aspirate = [r for r in run['records'] if r['step'] == 'apply'][-1]
        assert aspirate['events'].get('aspiration') and aspirate['state']['instrument'] == 'frazier_suction'
        assert aspirate['state']['fluidRemovedMm3'] > run['records'][run['records'].index(aspirate) - 1]['state']['fluidRemovedMm3']
    elif instrument == 'membrane_forceps':
        assert s(run, 'grasp')['events'].get('exposure_body_grasped')
        assert s(run, 'grasp')['state']['bodies']['dura'] == ('held', 'right')
        assert s(run, 'release')['events'].get('exposure_body_released')
        assert s(run, 'release')['state']['bodies']['dura'] == ('supported', None)
    elif instrument == 'scalpel':
        assert s(run, 'cut')['events'].get('incision') or s(run, 'activate')['events'].get('incision')
        assert s(run, 'cut')['state']['cutEdges'] > b(run, 'activate')['cutEdges']
    elif instrument == 'dressing_forceps':
        assert s(run, 'place_cottonoid')['events'].get('exposure_object_placed')
        assert ('cottonoid', 'carried', 'right') in s(run, 'grasp')['state']['objects']
        # Carrying it out of the field is refused by the carried-object sweep, so the hand keeps it inside.
        assert s(run, 'carry_out')['reason'] == 'OPERATIVE_CARRIED_OBJECT_COLLISION'
        assert s(run, 'release')['reason'] == 'OPERATIVE_RETRIEVAL_REQUIRES_EXTERIOR'
    elif instrument == 'bone_flap_holder':
        grasp = s(run, 'grasp')
        assert grasp['reason'] == 'OPERATIVE_CLOSE_DURA_BEFORE_REPLACEMENT', grasp
        assert grasp['state']['bodies']['bone'] == ('parked', None)
    elif instrument == 'raney_clip_applier':
        grasp = s(run, 'grasp')
        assert grasp['reason'] == 'OPERATIVE_REGRASP_BEFORE_STAY_REMOVAL', grasp
        assert ('retaining-stay', 'placed', None) in grasp['state']['objects']
    # FAIL: the effect the law would have on a world that carried what it needs.
    elif instrument in ('dissector', 'periosteal_elevator'):
        assert s(run, 'apply')['events'].get('attachment_release')
    elif instrument == 'tumor_forceps':
        assert s(run, 'grasp')['events'].get('grasp_created') and s(run, 'grasp')['state']['holds'] == ['right']
    elif instrument == 'dural_scissors':
        assert s(run, 'close')['events'].get('exposure_seam_cut') or s(run, 'close')['events'].get('sheet_opening')
    elif instrument == 'cranial_drill':
        assert s(run, 'drill')['state']['removedBone'] > b(run, 'activate')['removedBone']
    elif instrument == 'craniotome':
        assert s(run, 'kerf')['state']['removedBone'] > b(run, 'activate')['removedBone']
    elif instrument == 'needle_driver':
        assert any(kind == 'suture' for kind, _, _ in s(run, 'apply')['state']['objects'])
    elif instrument == 'fixation_driver':
        assert any(kind == 'bone-anchor' for kind, _, _ in s(run, 'apply')['state']['objects'])
    else:
        raise AssertionError('no plan for ' + instrument)


# What each FAIL instrument does instead, and what it would take (pinned by test_real_fail_reasons).
FAIL_REASONS = {
    'dissector': 'The dissect law releases declared soft attachments; the prepared world declares no `attachments` '
                 '(activate refused QUANTUM_CONTROL_REJECTED: MISSING_ATTACHMENT_PROPERTIES). The preparation should '
                 'carry the arachnoid/pial attachments of the working column.',
    'periosteal_elevator': 'The elevate law releases declared periosteal attachments; the prepared world declares no '
                           '`attachments` (MISSING_ATTACHMENT_PROPERTIES), and its stage is past elevation.',
    'tumor_forceps': 'No grasp: under passiveContactRevision 1 the Hex8 cortex is indented by the closing jaws, so no '
                     'cell lies in the working tip (no_material_effect; under tubeContactRevision 2 the closing stroke is '
                     'refused UNSUPPORTED_MATERIAL on the vein estimate above the site); then extraction is refused '
                     'GRASP_BEFORE_EXTRACTION. The preparation carries no tumour estimate (missingLayers: tumour_core).',
    'bipolar_forceps': 'Under tubeContactRevision 2 the switched-off electrodes seat 0.5 mm into the vein estimate '
                       '(compliant contact: contusion dose, nothing torn or removed), close and are energised on it: '
                       'energy is delivered (local_energy, thermal dose on the vessel cells) but the bleeding law '
                       '(vesselBleedingV1) seals only open wounds, and an intact vessel has none (0 '
                       'vessel_coagulation). The earlier EFFECT followed the switched-off tips tearing three '
                       'vein-estimate cells (a wound) on the approach. Needs a versioned bipolar law that seals an '
                       'intact vessel segment held between the closed electrodes.',
    'dressing_forceps': 'Under tubeContactRevision 2 the switched-off forceps are refused RETAINED_TISSUE_COLLISION on the '
                        'retained dura (assumed) on the way to the declared cottonoid site, which lies 8.5 mm below the '
                        'registered work-site pia under the dural margin; the earlier law tore through the dura. The '
                        'preparation should declare the cottonoid site on exposed cortex.',
    'dural_scissors': 'The operative dura law cuts only the authored dural seam, which the preparation delivers fully '
                      'cut and reflected (40/40 edges, status supported): no_material_effect on the flap or margin. It '
                      'needs a stage with the dura attached (the unopened host).',
    'cranial_drill': 'The operative bone law removes only authored port bone; the prepared opening declares no burr-hole '
                     'port (portCells [], pilotCenterMm null), so the kerf corridor gives no_material_effect and the stroke '
                     'dwells (BONE_CUTTING_IN_PROGRESS). The craniotomy is already complete in this stage.',
    'craniotome': 'Approaching the kerf the shaft guard stops it (SHAFT_COLLISION) before the side cutter meets bone; '
                  'the kerf law would refuse OPERATIVE_PILOT_REQUIRED anyway (no authored port column).',
    'needle_driver': 'Approximation needs a seated dural sheet; the dura is reflected on its stay (supported), so the '
                     'anchor gives no_material_effect. It needs the closure stage.',
    'fixation_driver': 'Fixation needs the bone flap seated; it is parked off the head, so the anchor gives '
                       'no_material_effect. It needs the replacement stage.',
}

if not TUBE_START:
    FAIL_REASONS.pop('dressing_forceps')   # the earlier start: EFFECT rows
    FAIL_REASONS.pop('bipolar_forceps')


def _observed_failure(instrument, run):
    """What the FAIL instrument's act step did (pinned)."""
    s = _step
    if instrument in ('dissector', 'periosteal_elevator'):
        assert s(run, 'activate')['status'] == 'refused'
        assert s(run, 'activate')['reason'].endswith('MISSING_ATTACHMENT_PROPERTIES')
    elif instrument == 'bipolar_forceps':
        assert s(run, 'onto')['status'] == 'done' and s(run, 'apply')['events'].get('local_energy')
        assert s(run, 'onto')['events'].get('contusion')       # compliant contact on the vein estimate: dose
        assert not s(run, 'apply')['events'].get('vessel_coagulation')
        assert all(r['state']['lacerated'] == run['before']['lacerated'] for r in run['records'])
    elif instrument == 'dressing_forceps':
        assert s(run, 'onto')['status'] == 'partial' and s(run, 'onto')['reason'] == 'RETAINED_TISSUE_COLLISION'
        assert not s(run, 'place_cottonoid')['events'].get('exposure_object_placed')
        assert all(r['state']['lacerated'] == run['before']['lacerated'] for r in run['records'])
    elif instrument == 'tumor_forceps' and TUBE_START:
        assert s(run, 'grasp')['status'] == 'partial' and s(run, 'grasp')['reason'] == 'UNSUPPORTED_MATERIAL'
        assert s(run, 'grasp')['state']['holds'] == [] and not s(run, 'grasp')['events'].get('grasp_created')
        assert s(run, 'extract')['status'] == 'rejected' and s(run, 'extract')['reason'] == 'GRASP_BEFORE_EXTRACTION'
    elif instrument == 'tumor_forceps':
        assert s(run, 'grasp')['status'] == 'done' and not s(run, 'grasp')['events'].get('grasp_created')
        assert s(run, 'grasp')['events'].get('no_material_effect') and s(run, 'grasp')['state']['holds'] == []
        assert s(run, 'extract')['status'] == 'rejected' and s(run, 'extract')['reason'] == 'GRASP_BEFORE_EXTRACTION'
    elif instrument == 'dural_scissors':
        assert s(run, 'close')['events'].get('no_material_effect') and s(run, 'close')['state']['bodies']['dura'][0] == 'supported'
    elif instrument == 'cranial_drill':
        assert s(run, 'drill')['reason'] == 'BONE_CUTTING_IN_PROGRESS' and s(run, 'drill')['events'].get('no_material_effect')
    elif instrument == 'craniotome':
        assert s(run, 'onto')['reason'] == 'SHAFT_COLLISION' and s(run, 'kerf')['events'].get('no_material_effect')
    elif instrument == 'needle_driver':
        assert s(run, 'apply')['events'].get('no_material_effect') and s(run, 'apply')['state']['bodies']['dura'][0] == 'supported'
    elif instrument == 'fixation_driver':
        assert s(run, 'apply')['events'].get('no_material_effect') and s(run, 'apply')['state']['bodies']['bone'][0] == 'parked'


def _real_params():
    params = []
    for instrument, (target, cls, _) in sorted(REAL_PLANS.items()):
        marks = [needs_real]
        if cls == 'FAIL':
            marks.append(pytest.mark.xfail(strict=True, raises=AssertionError, reason=FAIL_REASONS[instrument]))
        params.append(pytest.param(instrument, marks=marks, id=instrument))
    return params


@needs_real
def test_real_plans_cover_the_catalogue():
    assert sorted(REAL_PLANS) == sorted(_real_start()[0].tools)


@pytest.fixture(scope='module')
def real_table():
    """With ``SANDBOX_TOOL_MATRIX_OUT=1`` writes ``tool-targets-real.md`` (one row per instrument) next to the matrix."""
    rows = {}
    yield rows
    if os.environ.get('SANDBOX_TOOL_MATRIX_OUT') and rows:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        lines = ['# Each instrument on its own target, real prepared field (EpisodeLoop goals only)', '',
                 '| Instrument | Target | Class | Steps (status, reason, events) |', '|---|---|---|---|']
        for name in sorted(rows):
            target, cls, run = rows[name]
            steps = '; '.join(f"{r['step']}: {r['status']}" + (f" {r['reason']}" if r['reason'] else '')
                              + (f" {r['events']}" if r['events'] else '')
                              for r in run['records'] if r['step'] not in ('place', 'standoff'))
            lines.append(f'| `{name}` | {target} | {cls} | {steps} |')
        (OUT_DIR / 'tool-targets-real.md').write_text('\n'.join(lines) + '\n')


@pytest.mark.parametrize('instrument', _real_params())
def test_real_tool_on_its_target(instrument, real_table):
    run = _run_real(instrument)
    real_table[instrument] = (REAL_PLANS[instrument][0], REAL_PLANS[instrument][1], run)
    for record in run['records']:
        # No hand is left active after a deactivate, release, withdraw or exchange.
        if record['kind'] in ('deactivate', 'release', 'withdraw', 'exchange') and record['status'] != 'refused':
            assert 'right' not in record['state']['active'], (instrument, record['step'])
    _check(instrument, run)


@needs_real
@pytest.mark.parametrize('instrument', sorted(FAIL_REASONS))
def test_real_fail_reasons(instrument):
    _observed_failure(instrument, _run_real(instrument))


@needs_real
@pytest.mark.parametrize('instrument', ['membrane_forceps', 'dressing_forceps', 'bone_flap_holder'])
def test_real_grasp_recordings_replay_cold(instrument):
    """The real-field recordings with live grasps (and their checkpoints) replay cold to every commit id."""
    run = _run_real(instrument)
    start, engine = run['start'], run['engine']
    replay = start.fork()
    for action, receipt in zip(engine.actions[len(start.actions):], engine.history[len(start.history):]):
        outcome = replay.step(copy.deepcopy(action))
        assert outcome['stateId'] == receipt['stateAfter'], (action['operation'], outcome.get('reason'))
    assert replay.state_id == engine.state_id
    assert any(a['operation'] == 'quanta' and any(c['operation'] == 'grasp' for tick in a['controls'] for c in tick)
               for a in engine.actions[len(start.actions):])


# --- D4: safety invariants on the live path --------------------------------------------------------------------
def _drive(engine, instrument, steps):
    loop = EpisodeLoop(engine, report_control_effects=True)
    out = []
    for index, (label, goal) in enumerate([('exchange_in', {'kind': 'exchange', 'instrument': instrument})] + steps, 1):
        e0, b0 = len(loop.ended), len(loop.between)
        before = _summary(engine)
        loop.set_goal({'slot': 'right', **goal}, index)
        assert loop.run(until=lambda: not loop.goals, ticks=1200) == 'until'
        ran = [b for b in loop.between[b0:] if b['goal'].input_seq == index]
        ended = ran[0]['goal'] if ran else next(g for g in loop.ended[e0:] if g.input_seq == index)
        out.append({'step': label, 'status': ended.status, 'reason': ended.reason, 'before': before, 'after': _summary(engine)})
    loop.close()
    return out


def test_generated_inactive_push_stops_at_contact_and_removes_nothing():
    """Guarded scene (no injury mode): an inactive instrument pushed into tissue stops at contact."""
    engine = _generated_start()[0].fork()
    loop = EpisodeLoop(engine)
    for index, goal in enumerate([{'kind': 'exchange', 'slot': 'right', 'instrument': 'bipolar_forceps'},
                                  {'kind': 'place', 'slot': 'right', 'pose': {'position': [5., 6., -5.], 'quaternion': Q_GEN}},
                                  {'kind': 'move', 'slot': 'right', 'pose': {'position': [5., 6., 20.], 'quaternion': Q_GEN},
                                   'speedMmPerSecond': 10.}], 1):
        loop.set_goal(goal, index)
        assert loop.run(until=lambda: not loop.goals, ticks=800) == 'until'
    push = loop.ended[-1]
    assert push.status == 'partial' and push.reason == 'RETAINED_TISSUE_COLLISION'
    assert engine.state['slots']['right']['position'][2] < 12.5 and not engine.state['removed']


@needs_real
@needs_traversal
def test_real_inactive_push_books_every_traversed_cell_as_injury():
    """The real field declares surgicalInjuryV1 mode 'injury': an inactive push into cortex is not refused; every cell
    it travels through is booked (contusion dose, laceration beyond the travel distance), and what leaves occupancy is
    exactly the lacerated cells (injury, never a silent removal). Bone stays a refusal (next test)."""
    t = _real_targets()
    engine = _real_start()[0].fork()
    rows = _drive(engine, 'bipolar_forceps', _approach(t['site'], into=-3.)[:2] + [
        ('push', {'kind': 'move', 'pose': _pose(t['site'] - t['outward'] * 8.), 'speedMmPerSecond': 5.})])
    push = rows[-1]
    assert push['status'] == 'done'
    lacerated = push['after']['lacerated'] - push['before']['lacerated']
    assert lacerated > 10 and push['after']['contused'] > push['before']['contused']
    assert push['after']['removed'] - push['before']['removed'] == lacerated
    assert push['after']['removedSubSamples'] == push['before']['removedSubSamples']


def _depth_below(point, engine):
    t = _real_targets()
    return float((np.asarray(point, float) - np.asarray(engine.state['slots']['right']['position'])) @ t['outward'])


@needs_real
@needs_tube
@pytest.mark.parametrize('instrument,target', [('bipolar_forceps', 'site'), ('cusa', 'site'),
                                               ('brain_retractor', 'clearSite'), ('frazier_suction', 'clearSite')])
def test_real_switched_off_blunt_tip_stops_at_contact(instrument, target):
    """Tube contact revision 2 on the real start: pushed 8 mm into cortex at 5 mm/s, a switched-off blunt tip stops at
    the contact limit within about a millimetre of the registered pia; nothing is lacerated or removed."""
    t = _real_targets()
    engine = _real_start()[0].fork()
    point = t[target]
    rows = _drive(engine, instrument, _approach(point, into=-3.)[:2] + [
        ('push', {'kind': 'move', 'pose': _pose(point - t['outward'] * 8.), 'speedMmPerSecond': 5.})])
    push = rows[-1]
    assert push['status'] == 'partial' and push['reason'] == 'TUBE_CONTACT_LIMIT', (push['status'], push['reason'])
    for key in ('removed', 'removedSubSamples', 'lacerated', 'vesselInjured'):
        assert push['after'][key] == rows[0]['before'][key], key
    assert -.5 < _depth_below(point, engine) < 1.5
    contact = engine.state['tissueMechanicsV3']['lastTick']['passiveContact']['right']
    assert contact['status'] in ('tube-supported', 'tube-clear')


@needs_real
@needs_tube
def test_real_switched_off_tip_passes_a_vein_estimate_without_tearing_it():
    """The registered work site has vein-estimate voxels 1.5-5.5 mm above the pia, outside the patch: the 6 mm retractor
    blade presses through them as compliant contact (contusion dose, no travel; the earlier law tore through them and
    the unamended revision 2 refused there, 3-5 mm above the cortex) and stops at the contact limit on the cortex."""
    t = _real_targets()
    engine = _real_start()[0].fork()
    labels = engine.scene.labels.ravel()
    rows = _drive(engine, 'brain_retractor', _approach(t['site'], into=-3.)[:2] + [
        ('push', {'kind': 'move', 'pose': _pose(t['site'] - t['outward'] * 8.), 'speedMmPerSecond': 5.})])
    assert rows[-1]['status'] == 'partial' and rows[-1]['reason'] == 'TUBE_CONTACT_LIMIT', rows[-1]
    assert rows[-1]['after']['vesselInjured'] == rows[0]['before']['vesselInjured']
    assert rows[-1]['after']['lacerated'] == rows[0]['before']['lacerated']
    assert rows[-1]['after']['removed'] == rows[0]['before']['removed'] and abs(_depth_below(t['site'], engine)) < 1.
    dose = engine.state['injuryV1']['contusionDoseNs']
    assert any(engine.by_label[int(labels[int(c)])]['material'] == 'vessel' and v > 0. for c, v in dose.items())


@needs_real
@needs_tube
def test_real_sustained_switched_off_push_books_dose_from_the_solved_load():
    """A slow push to the limit, then 4 s resting there: the contusion dose grows by dt x the solved reaction per tick;
    nothing is torn or removed."""
    t = _real_targets()
    engine = _real_start()[0].fork()
    rows = _drive(engine, 'cusa', _approach(t['site'], into=-3.)[:2] + [
        ('push', {'kind': 'move', 'pose': _pose(t['site'] - t['outward'] * 8.), 'speedMmPerSecond': .5})])
    assert rows[-1]['reason'] == 'TUBE_CONTACT_LIMIT'
    before = dict(engine.state['injuryV1']['contusionDoseNs'])
    loop, forces = EpisodeLoop(engine), []
    for _ in range(160):
        loop.run(ticks=1)
        row = engine.state['tissueMechanicsV3']['lastTick']['passiveContact']['right']
        forces.append(row['forceN'] + row.get('opposingWall', {}).get('forceN', 0.))
    loop.close()
    dose = engine.state['injuryV1']['contusionDoseNs']
    grown = max(dose[c] - before.get(c, 0.) for c in dose)
    assert min(forces) > 0. and grown == pytest.approx(sum(forces) / 40., rel=1e-3)   # every tick dt x reaction
    assert len(engine.state['injuryV1']['lacerated']) == rows[0]['before']['lacerated']
    assert len(engine.state['removed']) == rows[0]['before']['removed']


@needs_real
@needs_tube
def test_real_active_cusa_cuts_the_same_with_and_without_the_tube_key():
    """Activated at the stand-off and cut 2 mm into the site: the same removal on the start and on a fork where only
    tubeContactRevision is removed (revision 2 changes nothing for an active CUSA)."""
    t = _real_targets()
    start = _real_start()[0]
    results = []
    for engine in (start.fork(), _without_tube(start)):
        rows = _drive(engine, 'cusa', _approach(t['site'])[:2] + [('activate', {'kind': 'activate', 'parameters': CUT}),
            ('cut', {'kind': 'move', 'apply': True, 'parameters': CUT, **_stroke(t['site'], 2.), 'speedMmPerSecond': 1.})])
        results.append((rows[-1]['status'], rows[-1]['reason'], sorted(engine.state['removed']),
                        removal_field.state(engine)['removedSubSamples'], engine.state['slots']['right']['position']))
    assert results[0] == results[1] and results[0][3] > 0


def _without_tube(engine):
    fork = engine.fork()
    tm = fork.state['tissueMechanicsV3']
    tm['declaration'].pop('tubeContactRevision')
    tm.pop('tubeContact', None)
    for key in [k for k in fork.__dict__ if k.startswith(('_tissue_v3', '_tissue_v4', '_cut_boundary_transport'))]:
        del fork.__dict__[key]
    return fork


@needs_real
def test_real_shaft_swung_into_the_bone_rim_is_refused():
    """With the tip held above the pia, swinging the shaft toward the retained skull ends at the shaft guard."""
    t = _real_targets()
    engine = _real_start()[0].fork()
    # Under tube contact revision 2 the tips swinging 1 mm above the work site meet its vein estimate first (refused
    # there); above the vein-free site the swing reaches the shaft guard as before.
    tip = t['clearSite' if TUBE_START else 'site'] + t['outward']
    rim = t['kerf'] + t['away'] * 6.
    axis = (rim - tip) / np.linalg.norm(rim - tip)
    rows = _drive(engine, 'bipolar_forceps', [
        ('place', {'kind': 'place', 'pose': _pose(tip + t['outward'] * 40.)}),
        ('approach', {'kind': 'move', 'pose': _pose(tip), 'speedMmPerSecond': 15.}),
        ('swing', {'kind': 'move', 'pose': _pose(tip, axis), 'angularDegPerSecond': 30., 'speedMmPerSecond': 5.})])
    assert rows[-2]['status'] == 'done'
    assert rows[-1]['status'] == 'partial' and rows[-1]['reason'] == 'SHAFT_COLLISION', rows[-1]
    reached = Rotation.from_quat(engine.state['slots']['right']['quaternion']).apply([0., 0., -1.])
    assert np.degrees(np.arccos(np.clip(reached @ axis, -1., 1.))) > 1.   # stopped short of the requested tilt


@needs_real
def test_real_active_cusa_on_a_vessel_estimate_books_vessel_injury():
    t = _real_targets()
    engine = _real_start()[0].fork()
    rows = _drive(engine, 'cusa', _approach(t['vein'], into=-1.) + [
        ('activate', {'kind': 'activate', 'parameters': CUT}), ('apply', {'kind': 'apply', 'seconds': 1., 'parameters': CUT}),
        ('deactivate', {'kind': 'deactivate'}), ('withdraw', {'kind': 'withdraw'})])
    apply = next(r for r in rows if r['step'] == 'apply')
    assert apply['after']['vesselInjured'] > apply['before']['vesselInjured']
    assert apply['after']['lacerated'] > apply['before']['lacerated']
    assert not rows[-1]['after']['active'] and not rows[-1]['after']['inserted']


@needs_real
def test_real_pause_and_reset_leave_no_hand_active(tmp_path):
    """On the real field: an activated CUSA is deactivated by a pause; a reset restores the baseline's inactive hands."""
    from test_surgical_episode_bridge import request, wait_for
    from test_surgical_episode_pause_reset import Writer
    session = BridgeSession(tmp_path)
    try:
        identity = request(session, 'loadCase', path=str(REAL_PKG))['caseHash']
        reply = request(session, 'surgicalRehearsal', caseHash=identity, command='resumeSavedState',
                        practiceHistory='selected', retainBaseline=True)
        writer = Writer(session, identity, reply, episode='real-pause').start()
        runner = writer.runner
        seq = runner.post('setGoal', goal={'kind': 'activate', 'slot': 'right', 'parameters': CUT})
        wait_for(lambda: writer.events('goal', setSeq=seq), 60)
        assert runner.loop.engine.state['slots']['right']['active']
        runner.post('pauseEpisode')
        wait_for(lambda: writer.events('paused'), 60)
        assert writer.events('paused')[0]['deactivated'] == ['right']
        assert not any(slot['active'] for slot in runner.loop.engine.state['slots'].values())
        runner.post('stopEpisode')
        writer.finish()
        after = request(session, 'surgicalRehearsal', caseHash=identity, command='resetPractice',
                        expectedEpisodeId=reply['branchId'])
        restored = session.surgical_sessions[identity][1]
        assert after['view']['stateId'] == reply['view']['stateId'] == restored.state_id
        assert not any(slot['active'] for slot in restored.state['slots'].values())
    finally:
        session.close()


DESKTOP_CUSA = {'amplitude': .5, 'aspiration': .5, 'irrigation': 4., 'duty': 1.}   # the desktop's default drive


def _held(engine, loop, axis, seconds, apply, seq0):
    """The desktop's held keys (W, with Space when ``apply``): every tick a ``move`` goal toward a request advanced at
    the steering speed (5 mm/s) along the shaft and leashed 1.5 mm from the accepted pose (live-manipulation.ts)."""
    request = np.asarray(engine.state['slots']['right']['position'], float)
    quat = list(engine.state['slots']['right']['quaternion'])
    removed = []
    for i in range(round(seconds * loop.rate)):
        accepted = np.asarray(engine.state['slots']['right']['position'], float)
        offset = request + axis * 5. / loop.rate - accepted
        offset *= min(1., 1.5 / max(np.linalg.norm(offset), 1e-12))
        request = accepted + offset
        loop.set_goal({'kind': 'move', 'slot': 'right', 'pose': {'position': request.tolist(), 'quaternion': quat},
                       'speedMmPerSecond': 5., 'angularDegPerSecond': 30., 'apply': apply, 'pivot': None,
                       'parameters': DESKTOP_CUSA}, seq0 + i)
        loop.step()
        removed.append(removal_field.state(engine)['removedSubSamples'])
    return removed


@needs_real
@needs_tube
def test_real_held_cut_advances_after_a_switched_off_press():
    """The desktop's Space + W on the CUSA at its stand-off (no separate activation): held switched off (W alone) the
    tip stops at the contact limit on the cortex and removes nothing; held with Space it removes tissue every second,
    advances at least 2 mm in 5 s into the cavity it makes, and no goal ends on the aspiration dwell (tubeContactRevision
    2 as amended: ``appliedCusa``; the unamended law stopped the energised face at the limit after the pressed band)."""
    from resectionlab import surgical_passive_contact as passive
    engine = _real_start()[0].fork()
    if not passive.applied_cusa_law(engine):
        pytest.skip('the start predates the appliedCusa amendment of tube contact revision 2')
    rows = _drive(engine, 'cusa', _approach(_real_targets()['site'], into=-2.)[:2])
    assert rows[-1]['status'] == 'done'
    loop = EpisodeLoop(engine, report_control_effects=True)
    axis = -_real_targets()['outward']
    site = _real_targets()['site']
    pressed = _held(engine, loop, axis, 1.5, False, 100)
    pressed_at = _depth_below(site, engine)
    assert pressed[-1] == 0 and loop.ended[-1].reason.startswith('TUBE_CONTACT_LIMIT')
    ended = len(loop.ended)
    cut = _held(engine, loop, axis, 5., True, 1000)
    advance = _depth_below(site, engine) - pressed_at
    per_second = cut[::40] + [cut[-1]]
    assert all(b > a for a, b in zip(per_second, per_second[1:])), per_second
    assert advance >= 2., advance
    assert all(goal.status == 'replaced' for goal in loop.ended[ended:]), Counter(
        (goal.status, goal.reason) for goal in loop.ended[ended:])
    loop.close()
