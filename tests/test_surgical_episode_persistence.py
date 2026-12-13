"""What a user did in one region survives work elsewhere (persistent stepping-revision-3 episode, EpisodeLoop goals only).

Real prepared field (PTNT_9458, corridor 1, ``cusa-standoff.ressectionlab`` named by ``tests/sandbox_start.py``;
skipped when absent). Site A is the
registered pial site of the prepared start. Site B is the registered pia 14.1 mm away inside the dural opening (found
from the engine's own pial surface, ``surgical_patch_centre.registered_sites``); with the declared 12 mm Hex8 box
(half width 6 mm, 2 cells per element) the box at B does not reach A's band. Every motion is an EpisodeLoop goal, the
live command the desktop sends, run unpaced.

The prepared start declares ``brainShiftV1`` (peak sag 5 mm along gravity, here -outward, settling in six 10 s
levels): while a user works the cortex sinks, so a return to A is aimed at A's current (shifted) position.

- P1 removal, wall and injury at A survive B; a further cut at A continues the cavity.
- P2 mechanical history at A. The start of December 12 (configuration ``50f924e2``) declares no
  ``persistenceRevision``: the history is dropped when the box follows the tool away (pinned), and a fork with
  ``persistenceRevision: 1`` injected keeps it. The start prepared under the configuration of December 13 declares it
  (and ``tubeContactRevision: 2``): the history is kept on the start itself.
- P3 holds across regions, tools, pause and idle.
- P4 idle evolution and cold replay. P5 fluid ledger and injury bookkeeping. P6 growth per revisit.

``SANDBOX_PERSISTENCE_OUT=1`` writes the measured numbers to ``testcases/outputs/sandbox-20261213/m3p/`` (or to the
directory it names).
"""
import copy, json, os, sys, time
from collections import Counter
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from resectionlab import surgical_brain_shift as shift
from resectionlab import surgical_material_boundary as material_boundary
from resectionlab import surgical_patch_centre as patch_centre
from resectionlab import surgical_removal_field as removal_field
from resectionlab import surgical_tissue_mechanics_v4 as v4
from resectionlab.core import semantic_digest
from resectionlab.surgical_episode_loop import EpisodeLoop

import test_surgical_episode_tool_matrix as matrix
from sandbox_start import declared_tissue_mechanics

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / 'testcases/outputs/sandbox-20261213/m3p'
if os.environ.get('SANDBOX_PERSISTENCE_OUT', '1') != '1':
    OUT_DIR = Path(os.environ['SANDBOX_PERSISTENCE_OUT'])
needs_real = matrix.needs_real
# Whether the start itself declares persistence (the configuration of December 13) or not (December 12).
PERSISTENT_START = declared_tissue_mechanics(matrix.REAL_PKG).get('persistenceRevision') == v4.PERSISTENCE_REVISION
needs_earlier = pytest.mark.skipif(PERSISTENT_START, reason='the start declares persistenceRevision 1')
needs_persistent = pytest.mark.skipif(not PERSISTENT_START, reason='the start declares no persistenceRevision')
CUT = matrix.CUT
MEASURED = {}
_RUNS = {}
_QUIET = matrix._QUIET | {'brain_shift_onset'}


def _write(name, value):
    MEASURED[name] = value
    if os.environ.get('SANDBOX_PERSISTENCE_OUT'):
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUT_DIR / f'{name}.json').write_text(json.dumps(value, indent=1, default=str) + '\n')


# --- driving --------------------------------------------------------------------------------------------------------
class Hands:
    """One EpisodeLoop on one engine; each goal runs to its end and is committed, as a user waits for the hand."""

    def __init__(self, engine):
        self.engine = engine
        self.loop = EpisodeLoop(engine, report_control_effects=True)
        self.seq = 0
        self.log = []
        self.timing = {}      # label -> (wall ms, world ticks) of the goal

    def go(self, label, goal, slot='right', ticks=2400):
        self.seq += 1
        engine, loop = self.engine, self.loop
        h0, began, tick0 = len(engine.history), time.perf_counter(), engine.state['worldClockV2']['ticks']
        outcome = loop.set_goal({'slot': slot, **goal}, self.seq)
        if goal['kind'] == 'exchange':
            loop.commit()
            row = (label, outcome['status'], outcome.get('reason'), {})
        else:
            assert loop.run(until=lambda: slot not in loop.goals and not loop.queued.get(slot), ticks=ticks) == 'until', (label, goal)
            loop.commit()
            ended = next(g for g in reversed(loop.ended) if g.input_seq == self.seq)
            events = Counter(e.get('kind') for entry in engine.history[h0:] for e in entry.get('events', ())
                             if e.get('kind') not in _QUIET)
            row = (label, ended.status, ended.reason, dict(events))
        self.log.append((slot, *row))
        self.timing[label] = ((time.perf_counter() - began) * 1e3, engine.state['worldClockV2']['ticks'] - tick0)
        return row

    def plan(self, steps, slot='right'):
        return [self.go(label, goal, slot) for label, goal in steps]

    def idle(self, ticks):
        assert self.loop.run(ticks=ticks) == 'ticks'
        self.loop.commit()

    def pause(self):
        """The bridge's pauseEpisode at loop level (surgical_live_loop.EpisodeRunner, pinned by the M1 tests): end
        every goal, deactivate the active hands that hold nothing, run their ticks, commit."""
        loop, engine = self.loop, self.engine
        self.seq += 1
        for slot in loop.pending_slots():
            loop.cancel_goal(slot, self.seq, 'EPISODE_PAUSED')
        for slot in sorted(engine.state['slots']):
            if engine.state['slots'][slot]['active'] and slot not in engine.state['holds'] and not engine.state['slots'][slot].get('grip'):
                loop.set_goal({'kind': 'deactivate', 'slot': slot}, self.seq)
        for _ in range(8):
            if not loop.goals:
                break
            loop.step()
        loop.commit()

    def close(self):
        return self.loop.close()


# --- the real field ---------------------------------------------------------------------------------------------------
def _sites():
    if 'sites' in _RUNS:
        return _RUNS['sites']
    start = matrix._real_start()[0]
    t = matrix._real_targets()
    a, outward = t['site'], t['outward']
    e1 = np.cross(outward, [0., 0., 1.]); e1 /= np.linalg.norm(e1)
    e2 = np.cross(outward, e1)

    def registered(anchor):
        return np.asarray(next(patch_centre.registered_sites(start.scene, {'corticalContactRasMm': anchor.tolist()},
                                                             engine=start))[0], float)

    def toward(degrees, distance):
        d = np.cos(np.radians(degrees)) * e1 + np.sin(np.radians(degrees)) * e2
        return registered(a + distance * d)

    # B and the walk: registered pia in the dural opening where an active CUSA is admitted (measured: 90, 270 and
    # 330 degrees are refused OPERATIVE_DEEP_INSTRUMENT_ON_CRANIAL_LAYER or have no trusted pia at this distance).
    hold = toward(240., 5.)
    away = hold - a
    away -= (away @ outward) * outward
    away /= np.linalg.norm(away)
    grip = t['duraGrip']
    flap = grip - a
    flap -= (flap @ outward) * outward
    flap /= np.linalg.norm(flap)
    # A2: retractor site of the one-hand P1/P2 run (3.9 mm from A). H: the left hand's retractor hold (5.8 mm from A),
    # approached on an axis tilted away from A so both shafts fit; the dural flap's grip likewise.
    if matrix.TUBE_START:
        # Under tube contact revision 2 a switched-off retractor is refused at the vein estimate above A2 and H (it
        # tore through it before): the retractor works at the vein-free registered sites nearest A instead.
        clear = [p for p in matrix.clear_sites(start, a, outward) if np.linalg.norm(p - a) > 3.]
        # H: 5.5-6.5 mm from A and 3 mm or more from A2, where the left retractor clears the withdrawn right CUSA
        # (measured: nearer or farther candidates meet TOOL_COLLISION:right or a vein estimate).
        a2 = clear[0]
        hold = next(p for p in clear[1:] if 5.5 <= np.linalg.norm(p - a) <= 6.5 and np.linalg.norm(p - a2) >= 3.)
        away = hold - a
        away -= (away @ outward) * outward
        away /= np.linalg.norm(away)
    else:
        a2 = toward(240., 3.)
    # B under tube contact revision 2: 60 degrees lies under the vein estimate (the switched-off CUSA is refused above
    # it); 30 degrees (13.0 mm) is vein-free and admits the active CUSA (0, 300 and 330 degrees: CRANIAL_LAYER).
    b = toward(30., 12.5) if matrix.TUBE_START else toward(60., 12.5)
    _RUNS['sites'] = sites = {'A': a, 'outward': outward, 'B': b, 'A2': a2,
                              'H': hold, 'holdAxis': (outward + .4 * away) / np.linalg.norm(outward + .4 * away),
                              'duraGrip': grip, 'flapAxis': (outward + .9 * flap) / np.linalg.norm(outward + .9 * flap),
                              'walk': [toward(d, 12.5) for d in (0., 30., 60., 210., 240., 300.)]}
    return sites


def _cell(engine, point):
    index = np.rint(engine.scene.inverse[:3, :3] @ np.asarray(point, float) + engine.scene.inverse[:3, 3]).astype(int)
    return int(np.ravel_multi_index(index, engine.scene.shape))


def _shift_at(engine, point):
    """Brain-shift displacement (mm) of the source cell at ``point`` (identity before onset or at level 0)."""
    cell = _cell(engine, point)
    return shift.current_points(engine, [cell])[0] - engine.scene.points(np.asarray([cell]))[0]


def _now(engine, point):
    return np.asarray(point, float) + _shift_at(engine, point)


def _approach(engine, site, into=.5):
    return matrix._approach(_now(engine, site), into=into)


# Under tube contact revision 2 a switched-off CUSA brought onto the cortex rests pressing it, and switched on it
# first aspirates the tissue pressed into its face band (the stroke ends TISSUE_ASPIRATION_IN_PROGRESS after a few
# hundred sub-samples): the cavity scripts bring it to 0.5 mm above the site before switching it on.
CUSA_INTO = -.5 if matrix.TUBE_START else .5


def _cut(engine, site, depth, speed=1.):
    return {'kind': 'move', 'apply': True, 'parameters': CUT, **matrix._stroke(_now(engine, site), depth), 'speedMmPerSecond': speed}


def _cusa_cavity(hands, site, depth, tag):
    engine = hands.engine
    return hands.plan([(tag + label, goal) for label, goal in _approach(engine, site, CUSA_INTO)]
                      + [(tag + 'activate', {'kind': 'activate', 'parameters': CUT}), (tag + 'cut', _cut(engine, site, depth))]
                      + [(tag + label, goal) for label, goal in matrix._leave()])


def _near(engine, cells, centre, radius=6.):
    cells = np.asarray(sorted(int(c) for c in cells), np.int64)
    if not len(cells):
        return cells
    return cells[np.linalg.norm(engine.scene.points(cells) - np.asarray(centre), axis=1) <= radius]


def _field_entry(field, cell):
    cells = field['cells']
    value = cells[cell] if cell in cells else cells[str(cell)]
    return value.tolist() if hasattr(value, 'tolist') else value


def _material_record(engine, centre, radius=6.):
    """Everything the removal field, the material wall and the injury ledger hold in A's band (source frame)."""
    field = removal_field.state(engine)
    cells = _near(engine, map(int, field['cells']), centre, radius)
    wall = _near(engine, material_boundary.wall_cells(engine), centre, radius)
    rows = material_boundary.wall_rows(engine, wall)
    injury = engine.state['injuryV1']
    events = [e for e in injury['events'] if np.linalg.norm(np.asarray(e.get('positionMm', e.get('pointRasMm', [1e9] * 3)), float)
                                                             - centre) <= radius] if injury.get('events') else []
    return {'fieldCells': cells.tolist(), 'fieldDigest': semantic_digest({str(c): _field_entry(field, int(c)) for c in cells}),
            'emptied': _near(engine, field['emptied'], centre, radius).tolist(),
            'removed': _near(engine, engine.state['removed'], centre, radius).tolist(),
            'wallCells': len(wall), 'wallDigest': semantic_digest([wall.tolist()] + [r.tolist() for r in rows]),
            'lacerated': _near(engine, injury['lacerated'], centre, radius).tolist(),
            'contused': _near(engine, injury['contused'], centre, radius).tolist(),
            'vesselInjured': _near(engine, injury['vesselInjured'], centre, radius).tolist(),
            'injuryEvents': len(injury.get('events') or ()), 'injuryEventsNear': semantic_digest(events),
            'totalsMm3': copy.deepcopy(injury['totalsMm3']), 'removedSubSamples': field['removedSubSamples']}


def _mechanics(engine, gids=None, centre=None):
    tm = engine.state['tissueMechanicsV3']
    history = tm['history']
    keys = list(history) if gids is None else [g for g in gids if g in history]
    rows = np.asarray([history[k] for k in keys], float) if keys else np.zeros((0, 3, 8, 3))
    deformation = engine.state['deformation']
    near = _near(engine, map(int, deformation), centre, 6.) if centre is not None else np.asarray([], np.int64)
    store = tm.get('persistence')
    dormant = {g for bucket in store['buckets'].values() for g in bucket} if store else set()
    return {'origin': list(tm['originIndex']), 'historyElements': len(history),
            'maxU': float(np.abs(rows[:, 0]).max()) if len(rows) else 0., 'maxZ': float(np.abs(rows[:, 1:]).max()) if len(rows) else 0.,
            'deformedCellsNearA': len(near),
            'maxDeformationNearA': float(max((np.linalg.norm(deformation[str(c)]) for c in near), default=0.)),
            'dormantElements': len(dormant) if store else None,
            'dormantOfA': len([g for g in (gids or ()) if g in dormant]) if store else None,
            'lastPersistence': (tm.get('lastTick') or {}).get('persistence'), 'recentres': tm['recentres'],
            'elapsedSeconds': engine.state['elapsedSeconds']}


def _box(engine):
    tm = engine.state['tissueMechanicsV3']
    lo = np.asarray(tm['originIndex']); hi = lo + tm['declaration']['cellsPerElement'] * np.asarray(tm['elementCounts'])
    return lo, hi


def _in_box(engine, cells, halo=0):
    lo, hi = _box(engine)
    ijk = np.column_stack(np.unravel_index(np.asarray(cells, np.int64), engine.scene.shape))
    return np.all((ijk >= lo - halo) & (ijk < hi + halo), axis=1)


def _fluid(engine, centre=None):
    law = engine.state['fluidLawV2']
    ledger = law['ledgerV4']
    held = sum(int(body['volumeQ']) for body in law['bodies'])
    at = None
    if centre is not None:     # every body, with its distance from the site at rest and from its shifted position
        here = _now(engine, centre)
        at = []
        for body in law['bodies']:
            points = engine.scene.points(np.asarray(body['cells'], np.int64))
            at.append({'id': body['id'], 'volumeQ': body['volumeQ'], 'bloodQ': body.get('bloodQ', 0), 'cells': len(body['cells']),
                       'fromSiteMm': float(np.min(np.linalg.norm(points - np.asarray(centre), axis=1))),
                       'fromShiftedSiteMm': float(np.min(np.linalg.norm(points - here, axis=1)))})
    return {'initialQ': ledger['initialQ'], 'in': dict(ledger['in']), 'out': dict(ledger['out']), 'heldQ': held,
            'bodies': len(law['bodies']), 'conservation': dict(law['conservation']),
            'addedMm3': engine.state['fluidAddedMm3'], 'removedMm3': engine.state['fluidRemovedMm3'],
            'escapedMm3': engine.state['fluidEscapedMm3'], 'bodiesDigest': semantic_digest(law['bodies']), 'atSite': at}


def _with_persistence(engine):
    """A fork that declares the existing ``persistenceRevision: 1`` (counterfactual: the prepared start does not)."""
    fork = engine.fork()
    tm = fork.state['tissueMechanicsV3']
    if tm['declaration'].get('persistenceRevision') == v4.PERSISTENCE_REVISION:
        return fork                     # the start declares it already
    tm['declaration']['persistenceRevision'] = v4.PERSISTENCE_REVISION
    tm['persistence'] = v4.initial_persistence(tm['material'])
    for key in [k for k in fork.__dict__ if k.startswith(('_tissue_v3', '_tissue_v4', '_cut_boundary_transport'))]:
        del fork.__dict__[key]
    return fork


def _aba(variant):
    """CUSA cavity at A, a retractor load beside it, irrigation into the cavity; CUSA at B; 5 s idle; back to A."""
    if variant in _RUNS:
        return _RUNS[variant]
    s = _sites()
    start = matrix._real_start()[0]
    engine = start.fork() if variant == 'declared' else _with_persistence(start)
    hands, a, b, a2 = Hands(engine), s['A'], s['B'], s['A2']
    out = {'distanceAB': float(np.linalg.norm(b - a)), 'boxAtStart': [x.tolist() for x in _box(engine)]}
    _cusa_cavity(hands, a, 3., 'A:')
    out['cavitySubSamples'] = removal_field.state(engine)['removedSubSamples'] - removal_field.state(start)['removedSubSamples']
    hands.go('exchange retractor', {'kind': 'exchange', 'instrument': 'brain_retractor'})
    hands.plan([('R:' + label, goal) for label, goal in _approach(engine, a2)]
               + [('R:hold', {'kind': 'hold', **matrix._stroke(_now(engine, a2), 2.)}),
                  ('R:retract', {'kind': 'move', **matrix._stroke(_now(engine, a2), 3.)})])
    out['holding'] = _mechanics(engine, centre=a)
    gids = list(engine.state['tissueMechanicsV3']['history'])
    out['holdingGids'] = len(gids)
    hands.go('R:release', {'kind': 'release'})
    out['released'] = _mechanics(engine, gids, a)
    hands.plan([('R:' + label, goal) for label, goal in matrix._leave()])
    hands.go('exchange irrigation', {'kind': 'exchange', 'instrument': 'irrigation'})
    hands.plan([('I:' + label, goal) for label, goal in _approach(engine, a, into=-1.)]
               + [('I:activate', {'kind': 'activate'}), ('I:apply', {'kind': 'apply', 'seconds': 1.})] + matrix._leave())
    out['leave'] = _mechanics(engine, gids, a)
    out['recordLeave'] = _material_record(engine, a)
    out['fluidLeave'] = _fluid(engine, a)
    out['shiftLeave'] = (_shift_at(engine, a).tolist(), engine.state['brainShiftV1']['level'])
    lacerated_before_b = len(engine.state['injuryV1']['lacerated'])
    hands.go('exchange cusa', {'kind': 'exchange', 'instrument': 'cusa'})
    _cusa_cavity(hands, b, 3., 'B:')
    out['atB'] = _mechanics(engine, gids, a)
    out['boxAtB'] = [x.tolist() for x in _box(engine)]
    out['aBandInBoxAtB'] = int(_in_box(engine, out['recordLeave']['fieldCells']).sum())
    out['bCutSubSamples'] = removal_field.state(engine)['removedSubSamples'] - out['recordLeave']['removedSubSamples']
    out['laceratedAtB'] = len(engine.state['injuryV1']['lacerated']) - lacerated_before_b
    hands.idle(200)
    out['idle'] = _mechanics(engine, gids, a)
    hands.plan([('return:' + label, goal) for label, goal in _approach(engine, a)[:2]])
    out['returned'] = _mechanics(engine, gids, a)
    out['recordReturn'] = _material_record(engine, a)
    out['fluidReturn'] = _fluid(engine, a)
    out['shiftReturn'] = (_shift_at(engine, a).tolist(), engine.state['brainShiftV1']['level'])
    out['boxOnReturn'] = [x.tolist() for x in _box(engine)]
    hands.plan([('again:onto', _approach(engine, a, CUSA_INTO)[2][1]), ('again:activate', {'kind': 'activate', 'parameters': CUT})])
    hands.go('again:first tick', {'kind': 'apply', 'seconds': 1. / hands.loop.rate, 'parameters': CUT})
    out['firstContactTick'] = _mechanics(engine, gids, a)
    before = removal_field.state(engine)['removedSubSamples']
    hands.go('again:same depth', _cut(engine, a, 3.))
    out['sameDepthSubSamples'] = removal_field.state(engine)['removedSubSamples'] - before
    record_same = _material_record(engine, a)
    hands.go('again:deeper', _cut(engine, a, 5.))
    out['deeperSubSamples'] = removal_field.state(engine)['removedSubSamples'] - out['recordReturn']['removedSubSamples'] - out['sameDepthSubSamples']
    out['recordDeeper'] = _material_record(engine, a)
    out['recordSameDepth'] = record_same
    hands.plan(matrix._leave())
    hands.close()
    out['log'] = hands.log
    out['engine'], out['start'] = engine, start
    _RUNS[variant] = out
    return out


def _report(out):
    return {k: v for k, v in out.items() if k not in ('engine', 'start')}


# --- P3: holds across regions, tools, pause and idle ----------------------------------------------------------------------
def _held_deflection(engine, hold_site):
    """Published displacement of the cells within 3 mm of the held site (current frame of the site)."""
    deformation = engine.state['deformation']
    near = _near(engine, map(int, deformation), hold_site, 3.)
    values = [np.linalg.norm(deformation[str(c)]) for c in near]
    return {'cells': len(near), 'maxMm': float(max(values, default=0.)), 'meanMm': float(np.mean(values)) if values else 0.}


def _retractor_across(variant='hold'):
    """Left retractor hold beside A; right: CUSA at A, Frazier, CUSA, B, a pause and resume, back to A.
    ``variant='none'``: the same right hand without the left hold."""
    key = 'p3-' + variant
    if key in _RUNS:
        return _RUNS[key]
    s = _sites()
    start = matrix._real_start()[0]
    engine = start.fork()
    hands, a, b, h, axis = Hands(engine), s['A'], s['B'], s['H'], s['holdAxis']
    out = {'samples': []}

    def sample(label):
        tm = engine.state['tissueMechanicsV3']
        held = sorted({c for hold in engine.state['holds'].values() for c in hold['cells']})
        out['samples'].append({'at': label, 'holds': sorted(engine.state['holds']), 'box': [x.tolist() for x in _box(engine)],
                               'recentre': (tm.get('lastTick') or {}).get('recentre'),
                               'heldCells': len(held), 'heldInBox': bool(_in_box(engine, held).all()) if held else None,
                               'holdDigest': semantic_digest(engine.state['holds'].get('left')),
                               'deflection': _held_deflection(engine, h),
                               'historyElements': len(tm['history']), 't': engine.state['elapsedSeconds']})

    if variant == 'hold':
        hands.go('L:exchange', {'kind': 'exchange', 'instrument': 'brain_retractor'}, 'left')
        here = _now(engine, h)
        hands.plan([('L:' + label, goal) for label, goal in matrix._approach(here, into=.3, axis=axis)]
                   + [('L:hold', {'kind': 'hold', 'pose': matrix._pose(here - axis * 2., axis), 'speedMmPerSecond': 2.}),
                      ('L:retract', {'kind': 'move', 'pose': matrix._pose(here - axis * 3., axis), 'speedMmPerSecond': 2.})], 'left')
        sample('held')
    _cusa_cavity(hands, a, 3., 'A:')
    sample('after CUSA at A')
    hands.go('exchange frazier', {'kind': 'exchange', 'instrument': 'frazier_suction'})
    hands.plan([('F:' + label, goal) for label, goal in _approach(engine, a, into=-1.)]
               + [('F:activate', {'kind': 'activate', 'parameters': {'aspiration': .5}}),
                  ('F:apply', {'kind': 'apply', 'seconds': 1., 'parameters': {'aspiration': .5}})] + matrix._leave())
    hands.go('exchange cusa', {'kind': 'exchange', 'instrument': 'cusa'})
    sample('after Frazier and back to CUSA')
    _cusa_cavity(hands, b, 3., 'B:')
    sample('after CUSA at B')
    hands.pause()
    hands.loop.rebase()
    hands.idle(200)
    sample('paused, resumed, 5 s idle')
    hands.plan([('return:' + label, goal) for label, goal in _approach(engine, a, CUSA_INTO)])
    sample('returned onto A')
    out['engine'], out['hands'] = engine, hands
    _RUNS[key] = out
    return out


def _cut_beside(run, release):
    """From the returned state: (optionally release the left hold) then the same deeper CUSA cut at A."""
    engine = run['engine'].fork()
    hands = Hands(engine)
    a = _sites()['A']
    if release:
        hands.go('L:release', {'kind': 'release'}, 'left')
    else:
        hands.idle(1)
    base = removal_field.state(engine)['removedSubSamples']
    # 5 mm deep the right CUSA meets the left retractor's shaft at the December 13 hold site (TOOL_COLLISION:left).
    hands.plan([('activate', {'kind': 'activate', 'parameters': CUT}), ('deeper', _cut(engine, a, 3.5 if matrix.TUBE_START else 5.))])
    result = {'subSamples': removal_field.state(engine)['removedSubSamples'] - base, 'holds': sorted(engine.state['holds']),
              'fieldDigest': semantic_digest(_material_record(engine, a)['fieldDigest']), 'log': hands.log}
    hands.close()
    return result


def _grip_through_tool_changes():
    """Left hand: the membrane forceps hold the reflected dural flap. Right hand: B, CUSA -> Frazier -> CUSA exchanges,
    a pause and resume, 10 s idle."""
    if 'grip' in _RUNS:
        return _RUNS['grip']
    s = _sites()
    engine = matrix._real_start()[0].fork()
    hands = Hands(engine)
    out = {'samples': []}
    grip, axis = s['duraGrip'], s['flapAxis']
    hands.go('L:exchange', {'kind': 'exchange', 'instrument': 'membrane_forceps'}, 'left')
    out['take'] = hands.plan([('L:' + label, goal) for label, goal in matrix._approach(grip, into=0., axis=axis)]
                             + [('L:grasp', {'kind': 'grasp', 'pose': matrix._pose(grip - axis, axis), 'speedMmPerSecond': 2.,
                                             'parameters': matrix.CLOSED})], 'left')

    def sample(label):
        exposure = engine.state[matrix.EXPOSURE]
        dura = exposure['bodies']['dura']
        out['samples'].append({'at': label, 'holds': sorted(engine.state['holds']), 'dura': (dura['status'], dura['heldBy']),
                               'duraDigest': semantic_digest(dura), 'leftPose': semantic_digest(engine.state['slots']['left']),
                               't': engine.state['elapsedSeconds']})

    sample('taken')
    hands.plan([('R:' + label, goal) for label, goal in _approach(engine, s['B'], into=-3.)] + matrix._leave())
    for tool in ('frazier_suction', 'cusa'):
        hands.go('R:exchange ' + tool, {'kind': 'exchange', 'instrument': tool})
        sample('right exchanged to ' + tool)
    hands.go('R:place', _approach(engine, s['B'], into=-3.)[0][1])
    hands.pause()
    sample('paused')
    hands.loop.rebase()
    hands.idle(400)
    sample('resumed, 10 s idle')
    hands.plan(matrix._leave())
    sample('right withdrawn')
    out['engine'], out['hands'] = engine, hands
    _RUNS['grip'] = out
    return out


# --- P4: idle evolution --------------------------------------------------------------------------------------------------
_CLOCKS = {'elapsedSeconds', 'worldClockV2'}


def _families(engine):
    return {key: semantic_digest(value) for key, value in engine.state.items()}


def _idle_evolution(seconds=30):
    """CUSA cavity at A and irrigation into it, then ``seconds`` of nothing pressed, sampled once per simulated second."""
    if 'idle' in _RUNS:
        return _RUNS['idle']
    s = _sites()
    start = matrix._real_start()[0]
    engine = start.fork()
    hands, a = Hands(engine), s['A']
    _cusa_cavity(hands, a, 3., 'A:')
    hands.go('exchange irrigation', {'kind': 'exchange', 'instrument': 'irrigation'})
    hands.plan([('I:' + label, goal) for label, goal in _approach(engine, a, into=-1.)]
               + [('I:activate', {'kind': 'activate'}), ('I:apply', {'kind': 'apply', 'seconds': 1.})] + matrix._leave())
    rate = hands.loop.rate
    ticks0 = engine.state['worldClockV2']['ticks']
    previous, changed, rest = _families(engine), Counter(), []
    per_second = []
    began = time.perf_counter()
    for second in range(seconds):
        hands.idle(int(rate))
        now = _families(engine)
        keys = sorted(k for k in now if now[k] != previous.get(k))
        per_second.append(keys)
        changed.update(keys)
        rest.append(engine.state['worldClockV2'].get('rest') is not None)
        previous = now
    wall = time.perf_counter() - began
    out = {'ticks': engine.state['worldClockV2']['ticks'] - ticks0, 'expectedTicks': int(seconds * rate),
           'changedSeconds': dict(changed), 'perSecond': per_second, 'restAfterSecond': rest,
           'brainShiftLevel': engine.state['brainShiftV1']['level'], 'fluid': _fluid(engine, a),
           'wallSecondsPerIdleSecond': wall / seconds, 'restRecord': engine.state['worldClockV2'].get('rest')}
    hands.close()
    out['engine'], out['start'] = engine, start
    _RUNS['idle'] = out
    return out


# --- P6: growth per revisit ------------------------------------------------------------------------------------------------
def _row_bytes(loop):
    import pickle
    return sum(len(pickle.dumps(row)) for row in loop.rows) + sum(len(pickle.dumps(c)) for c in loop.commits)


def _sizes(engine):
    field = removal_field.state(engine)
    tm = engine.state['tissueMechanicsV3']
    store = tm.get('persistence')
    return {'fieldCells': len(field['cells']), 'emptied': len(field['emptied']), 'removed': len(engine.state['removed']),
            'historyElements': len(tm['history']), 'deformation': len(engine.state['deformation']),
            'dormantElements': sum(len(b) for b in store['buckets'].values()) if store else None,
            'actions': len(engine.actions), 'receipts': len(engine.history),
            'lastReceiptBytes': len(json.dumps(engine.history[-1], default=str)),
            'injuryEvents': len(engine.state['injuryV1'].get('events') or ())}


def _revisits(visits=5):
    if 'revisits' in _RUNS:
        return _RUNS['revisits']
    import resource
    s = _sites()
    engine = matrix._real_start()[0].fork()
    hands, a, b = Hands(engine), s['A'], s['B']
    rows = []
    for visit in range(visits):
        _cusa_cavity(hands, a, 2. + visit, f'A{visit}:')      # each visit 1 mm deeper (relative to the shifted site)
        ms, ticks = hands.timing[f'A{visit}:cut']
        before = removal_field.state(engine)['removedSubSamples']
        hands.plan([(f'A{visit}:' + label, goal) for label, goal in _approach(engine, a, CUSA_INTO)]
                   + [(f'A{visit}:activate again', {'kind': 'activate', 'parameters': CUT}),
                      (f'A{visit}:dwell', {'kind': 'apply', 'seconds': 1., 'parameters': CUT})] + matrix._leave())
        dwell_ms, dwell_ticks = hands.timing[f'A{visit}:dwell']
        _cusa_cavity(hands, b, 2. + visit, f'B{visit}:')
        rows.append({'visit': visit + 1, 'msPerTickCutAtA': ms / ticks, 'cutTicks': ticks,
                     'msPerTickDwellAtA': dwell_ms / dwell_ticks,
                     'dwellSubSamples': removal_field.state(engine)['removedSubSamples'] - before, **_sizes(engine),
                     'loopRows': len(hands.loop.rows), 'loopBytes': _row_bytes(hands.loop),
                     'maxRssMb': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2 ** 20})
    walk = []
    for index, site in enumerate(s['walk']):
        log = _cusa_cavity(hands, site, 2., f'W{index}:')
        ms, ticks = hands.timing[f'W{index}:cut']
        walk.append({'site': index, 'statuses': [r[1] for r in log], 'msPerTickCut': ms / ticks, **_sizes(engine),
                     'loopRows': len(hands.loop.rows), 'loopBytes': _row_bytes(hands.loop)})
    hands.close()
    _RUNS['revisits'] = out = {'visits': rows, 'walk': walk, 'engine': engine}
    return out


def _replays_cold(start, engine):
    replay = start.fork()
    for action, receipt in zip(engine.actions[len(start.actions):], engine.history[len(start.history):]):
        outcome = replay.step(copy.deepcopy(action))
        assert outcome['stateId'] == receipt['stateAfter'], (action['operation'], outcome.get('reason'))
    return replay.state_id == engine.state_id


# --- the tests -------------------------------------------------------------------------------------------------------------
def _gen_pose(x, y, z):
    return {'position': [float(x), float(y), float(z)], 'quaternion': matrix.Q_GEN}


def _gen_cut(hands, x, y, depth, dwell=8.):
    return hands.plan([('place', {'kind': 'place', 'pose': _gen_pose(x, y, -5.)}),
                       ('onto', {'kind': 'move', 'pose': _gen_pose(x, y, 9.), 'speedMmPerSecond': 10.}),
                       ('activate', {'kind': 'activate', 'parameters': CUT}),
                       ('cut', {'kind': 'move', 'pose': _gen_pose(x, y, depth), 'apply': True, 'parameters': CUT, 'speedMmPerSecond': 1.}),
                       ('dwell', {'kind': 'apply', 'seconds': dwell, 'parameters': CUT}),
                       ('deactivate', {'kind': 'deactivate'}), ('withdraw', {'kind': 'withdraw'})])


def test_generated_a_b_a_keeps_the_cavity_and_the_cut_continues():
    """Reduced generated coupon (tissue z 12-16): a cavity at A (5, 6) survives a cavity at B (12, 12), 9.2 mm away, and
    5 s of idle, byte for byte; a further cut at A then grows from it; the recording replays cold."""
    start = matrix._generated_start()[0]
    engine = start.fork()
    hands = Hands(engine)
    a, b = np.array([5., 6., 12.]), np.array([12., 12., 12.])
    removed = lambda centre: _near(engine, engine.state['removed'], centre, 3.).tolist()
    _gen_cut(hands, *a[:2], 11.)      # the coupon's CUSA is work-limited: the stroke ends TISSUE_ASPIRATION_IN_PROGRESS
    record = (removed(a), semantic_digest(engine.state.get('injuryV1')), semantic_digest(engine.state['cusaV4']))
    assert record[0], 'no cavity at A'
    _gen_cut(hands, *b[:2], 11.)
    assert removed(b)
    hands.idle(int(5 * hands.loop.rate))
    assert removed(a) == record[0] and semantic_digest(engine.state.get('injuryV1')) == record[1]
    _gen_cut(hands, *a[:2], 12., 12.)
    assert set(record[0]) < set(removed(a))
    hands.close()
    assert _replays_cold(start, engine)


@needs_real
def test_sites_are_apart_and_the_box_at_b_misses_a():
    out = _aba('declared')
    assert out['distanceAB'] >= 12.
    assert out['cavitySubSamples'] >= 256 and out['bCutSubSamples'] >= 256     # a cavity at each site
    assert out['aBandInBoxAtB'] == 0, 'the box at B still covers part of the A band'


@needs_real
def test_p1_removal_wall_and_injury_at_a_survive_b_and_the_cut_continues():
    out = _aba('declared')
    leave, back = out['recordLeave'], out['recordReturn']
    for key in ('fieldCells', 'fieldDigest', 'emptied', 'removed', 'wallCells', 'wallDigest', 'lacerated', 'contused',
                'vesselInjured'):
        assert leave[key] == back[key], key
    # What moved: the posed position of A, by brain-shift settling only (one level = peakSagMm / settlingSteps along gravity).
    state = out['engine'].state['brainShiftV1']
    step_mm = state['peakSagMm'] / state['settlingSteps']
    moved = np.asarray(out['shiftReturn'][0]) - np.asarray(out['shiftLeave'][0])
    levels = out['shiftReturn'][1] - out['shiftLeave'][1]
    assert np.linalg.norm(moved) <= levels * step_mm + 1.01        # one level per 10 s, plus one cell of rasterisation
    if np.linalg.norm(moved):
        assert moved @ np.asarray(state['gravityRasUnit']) > .9 * np.linalg.norm(moved)
    # Back at A: the same stroke finds the cavity (almost nothing left to remove); a deeper one grows from its floor.
    assert out['sameDepthSubSamples'] < .1 * out['cavitySubSamples']
    assert out['deeperSubSamples'] >= 256
    assert set(leave['fieldCells']) <= set(out['recordDeeper']['fieldCells'])
    assert set(leave['emptied']) <= set(out['recordDeeper']['emptied'])
    _write('p1-declared', {k: v for k, v in _report(out).items() if k != 'log'})


@needs_real
@needs_earlier
def test_p2_declared_revision4_drops_the_history_when_the_box_follows_the_tool():
    """DEFICIENT as declared: the released retractor's indentation (the 20 s Prony branch holds it) is published while the
    tool is at A and dropped when the box follows the withdrawing tool (``_publish`` deletes the old box's displacement and
    ``history`` keeps only the new box's elements). On return A starts from rest."""
    out = _aba('declared')
    assert out['holding']['maxU'] > .5 and out['released']['maxDeformationNearA'] > .05
    assert out['released']['maxZ'] > .1
    assert out['leave']['historyElements'] == 0 and out['leave']['deformedCellsNearA'] == 0
    assert out['returned']['maxU'] < 1e-9 and out['returned']['maxDeformationNearA'] < 1e-9
    assert out['firstContactTick']['maxU'] < 1e-9


@needs_real
def test_p2_persistence_revision1_keeps_the_history_of_a():
    """``persistenceRevision: 1`` (declared by the start of December 13; injected into a fork of the earlier start): A's
    elements go dormant when the box leaves, relax by the declared free-recovery law while away, and re-enter from the
    store on return."""
    out = _aba('persistence')
    declared = _aba('declared')
    assert out['recordReturn']['fieldDigest'] == declared['recordReturn']['fieldDigest']   # the material law is untouched
    leave, back = out['leave'], out['returned']
    # Magnitudes follow the load: under tube contact revision 2 the retractor indents only to the contact limit (0.047 mm
    # released at A on the December 13 start, 0.20 mm when it tore in on December 12), so the floor is 1e-5 mm.
    assert leave['dormantOfA'] > 0 and leave['maxDeformationNearA'] > 1e-5
    assert back['maxDeformationNearA'] > 1e-5 and back['maxU'] + back['maxZ'] > 1e-5
    # Free recovery while dormant: the slow mode (about 30 s) dominates after the fast one (0.5 s) has gone.
    modes = v4.free_recovery_modes(out['engine'].state['tissueMechanicsV3']['material'])
    _write('p2-persistence-modes', repr(modes))
    away = back['elapsedSeconds'] - leave['elapsedSeconds']
    ratio = back['maxDeformationNearA'] / leave['maxDeformationNearA']
    assert .6 * np.exp(-away / 30.) < ratio < 1.4 * np.exp(-away / 30.), (ratio, away)
    _write('p2-persistence', {k: v for k, v in _report(out).items()
                              if k in ('holding', 'released', 'leave', 'atB', 'idle', 'returned', 'firstContactTick')})
    _write('p2-declared', {k: v for k, v in _report(declared).items()
                           if k in ('holding', 'released', 'leave', 'atB', 'idle', 'returned', 'firstContactTick')})


@needs_real
@needs_persistent
def test_p2_holds_on_the_prepared_start_itself():
    """P2 on the start as prepared (no injected key): what the retractor left at A goes dormant when the box follows the
    withdrawing tool, relaxes by the slow free-recovery mode while the hand works at B, and is restored on return."""
    out = _aba('declared')
    _write('p2-start', {k: v for k, v in _report(out).items()
                        if k in ('holding', 'released', 'leave', 'atB', 'idle', 'returned', 'firstContactTick')})
    leave, back = out['leave'], out['returned']
    # Magnitudes follow the load: under tube contact revision 2 the retractor indents only to the contact limit (0.047 mm
    # released at A on the December 13 start, 0.20 mm when it tore in on December 12), so the floor is 1e-5 mm.
    assert leave['dormantOfA'] > 0 and leave['maxDeformationNearA'] > 1e-5
    assert back['maxDeformationNearA'] > 1e-5 and back['maxU'] + back['maxZ'] > 1e-5
    away = back['elapsedSeconds'] - leave['elapsedSeconds']
    ratio = back['maxDeformationNearA'] / leave['maxDeformationNearA']
    assert .6 * np.exp(-away / 30.) < ratio < 1.4 * np.exp(-away / 30.), (ratio, away)
    _write('p2-start', {k: v for k, v in _report(out).items()
                        if k in ('holding', 'released', 'leave', 'atB', 'idle', 'returned', 'firstContactTick')})


@needs_real
def test_p3_retractor_hold_survives_tools_regions_pause_and_still_constrains():
    run = _retractor_across('hold')
    samples = run['samples']
    assert all(sample['holds'] == ['left'] for sample in samples)
    assert len({sample['holdDigest'] for sample in samples}) == 1                 # the hold record itself never changes
    assert all(sample['heldInBox'] for sample in samples)                         # the box stays on the hold
    if not PERSISTENT_START:
        assert len({tuple(map(tuple, sample['box'])) for sample in samples}) == 1  # B acts outside the patch
    # Under persistence revision 1 the box may move toward the load as far as keeps every held cell inside (above).
    first, last = samples[0]['deflection'], samples[-1]['deflection']
    assert first['maxMm'] > .5 and first['cells'] == last['cells']
    # Held tissue stays deflected. Under persistence revision 1 the box recentres toward the hold, which changes the
    # far-field support around it (measured +1.6 % mean deflection on the December 13 start); without it the box is pinned.
    assert abs(last['meanMm'] - first['meanMm']) < (5e-2 if PERSISTENT_START else 1e-3) * first['meanMm']
    kept, released = _cut_beside(run, False), _cut_beside(run, True)
    assert kept['holds'] == ['left'] and released['holds'] == []
    assert kept['subSamples'] != released['subSamples'] and kept['fieldDigest'] != released['fieldDigest']
    _write('p3-retractor', {'samples': samples, 'cutWithHold': kept['subSamples'], 'cutReleased': released['subSamples']})


@needs_real
def test_p3_membrane_forceps_hold_survives_the_other_hands_tools_pause_and_idle():
    run = _grip_through_tool_changes()
    assert run['take'][-1][1] == 'done' and 'exposure_body_grasped' in run['take'][-1][3]
    assert all(sample['dura'] == ('held', 'left') for sample in run['samples'])
    assert len({sample['duraDigest'] for sample in run['samples']}) == 1
    assert len({sample['leftPose'] for sample in run['samples']}) == 1
    assert run['samples'][-2]['t'] - run['samples'][-3]['t'] >= 10.
    _write('p3-membrane', run['samples'])


@needs_real
def test_p3_frazier_takes_no_grip_on_the_prepared_field():
    """NOT COVERED: an active Frazier 1 mm into the cortex beside A takes no suction grip on this field (the stock-aperture
    acquisition of ``suctionTractionV1`` finds no owner), so a suction grip cannot be carried across regions here."""
    s = _sites()
    engine = matrix._real_start()[0].fork()
    # On the December 13 start the left Frazier clears the withdrawn right CUSA at A2 (at H: TOOL_COLLISION:right).
    hands, h, axis = Hands(engine), s['A2' if matrix.TUBE_START else 'H'], s['holdAxis']
    rows = hands.plan(matrix._approach(h, into=-1., axis=axis)[:2]
                      + [('activate', {'kind': 'activate', 'parameters': {'aspiration': .5}}),
                         ('onto', {'kind': 'move', 'pose': matrix._pose(h - axis, axis), 'speedMmPerSecond': 1.})], 'left')
    hands.close()
    assert [row[1] for row in rows] == ['done'] * 4
    assert not engine.state['holds'] and not any('suction_hold_created' in row[3] for row in rows)


@needs_real
def test_p4_idle_evolves_fluid_vessels_and_shift_ticks_every_tick_and_replays_cold():
    out = _idle_evolution()
    assert out['ticks'] == out['expectedTicks']                     # never skipped
    seconds = len(out['perSecond'])
    assert out['changedSeconds']['worldClockV2'] == seconds and out['changedSeconds']['elapsedSeconds'] == seconds
    assert out['changedSeconds'].get('fluidLawV2') == seconds       # the liquid keeps settling and draining
    # Under persistence revision 1 the dormant tissue keeps relaxing by its free-recovery law while nothing is pressed.
    resting_families = ('cusaV4', 'removed', 'injuryV1', 'holds', 'slots') + (() if PERSISTENT_START else ('tissueMechanicsV3', 'deformation'))
    for resting in resting_families:
        assert resting not in out['changedSeconds'], resting
    assert out['fluid']['conservation']['violations'] == 0
    assert _replays_cold(out['start'], out['engine'])
    _write('p4-idle', {k: v for k, v in out.items() if k not in ('engine', 'start')})


@needs_real
def test_p5_fluid_ledger_closes_and_injury_is_booked_once():
    out = _aba('declared')
    for fluid in (out['fluidLeave'], out['fluidReturn']):
        assert fluid['initialQ'] + sum(fluid['in'].values()) == sum(fluid['out'].values()) + fluid['heldQ']
        assert fluid['conservation']['violations'] == 0
    # The irrigant delivered into A (a body without blood) is not forgotten: what leaves the body while the hand is at
    # B is booked as spill by fluid law revision 4 (measured: the 0.17 mm3 left in A's cavity spills within 2.6 s).
    leave, back = out['fluidLeave'], out['fluidReturn']
    irrigant = sum(body['volumeQ'] for body in leave['atSite'] if body['bloodQ'] == 0)
    kept = sum(body['volumeQ'] for body in back['atSite'] if body['bloodQ'] == 0)
    assert irrigant > 0
    assert back['out']['spilledQ'] - leave['out']['spilledQ'] >= irrigant - kept
    injury = out['engine'].state['injuryV1']
    for name in ('lacerated', 'contused', 'vesselInjured'):
        assert len(set(injury[name])) == len(injury[name]), name
    _write('p5', {'fluidLeave': out['fluidLeave'], 'fluidReturn': out['fluidReturn'],
                  'totalsLeave': out['recordLeave']['totalsMm3'], 'totalsReturn': out['recordReturn']['totalsMm3']})


@needs_real
def test_p6_revisits_grow_with_the_work_not_with_the_visits():
    out = _revisits()
    visits, walk = out['visits'], out['walk']
    _write('p6', {'visits': visits, 'walk': walk})
    if not PERSISTENT_START:
        assert all(row['historyElements'] == 0 for row in visits)  # the declared patch keeps no store
    per_visit = np.diff([row['actions'] for row in visits])
    assert per_visit.max() - per_visit.min() <= 8                     # the recording grows per goal, not per visit
    assert max(row['lastReceiptBytes'] for row in visits + walk) < 2048
    assert visits[-1]['maxRssMb'] - visits[0]['maxRssMb'] < 256
    # The live loop keeps the newest ROWS_WINDOW tick rows (exact aggregates over all of them): bounded by the window.
    from resectionlab.surgical_episode_loop import ROWS_WINDOW
    assert walk[-1]['loopBytes'] < 2048 * (ROWS_WINDOW + len(out['engine'].actions))
    # Per-tick cost is reported, not asserted: it follows the local cavity (A's dwell) and the machine's load.
