"""Observed EpisodeLoop tool matrix over engine.tools on generated and optional real-head scenes."""
import json, os, sys, tempfile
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
REAL_PKG = ROOT / 'testcases/outputs/patient-to-surgery-20261212/b6/corridor-1/start-final/cusa-standoff.ressectionlab'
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
    if 'real_instrument' in metafunc.fixturenames:
        if REAL_PKG.exists():
            metafunc.parametrize('real_instrument', sorted(_real_start()[0].tools))
        else:
            metafunc.parametrize('real_instrument', [pytest.param('__missing__', marks=pytest.mark.skip(reason='real package absent'))])

@pytest.fixture(scope='module')
def collector():
    data = {'gen': [], 'real': []}
    yield data
    if os.environ.get('SANDBOX_TOOL_MATRIX_OUT'):
        for key, stem, fn in (('gen', 'tool-matrix-observed', _generated_start), ('real', 'tool-matrix-observed-real', _real_start)):
            if data[key] and (key == 'gen' or REAL_PKG.exists()):
                eng, _, _, idle, meta = fn()
                _write_matrix(stem, eng, idle, meta, data[key])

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

def test_real_episode_tool_matrix(real_instrument, collector):
    _assert_instrument(_real_start, real_instrument, collector['real'])
