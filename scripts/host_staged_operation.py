"""Continuation of a paused host rehearsal: field control, re-registration, staged resection and justified closure.

Every motion is a public engine action in the operating-table frame. The
operator uses the preoperative image, the registered pointer and probe
readings, its own commanded tool path and the axial field observations. The
hidden ooze ledger and the true shift are never read here.

Disclosure: the scripted operator plans from the case's exact segmentation with
no segmentation error; only registration error and intra-operative shift are
modelled. The plan target, the vessel estimate, the tissue mask of its own tool
path (``Aspirator.tissue``), ``ShaftClearance`` and ``cavity_shape`` all read the
scene's exact labels, so its residual estimate is close to the hidden truth.

Stages (each saves a named checkpoint):

* ``field-resolved``: suction the pooled bed clear, observe matched windows,
  coagulate recurring columns under irrigation, observe again, and press a
  counted patty when return persists; then record the decision to continue.
* ``re-registered``: survey, navigation and subcortical stimulation at the
  observed wall; estimate the sag of the exposed surface and re-plan.
* ``resection-stage-N``: CUSA lines through the existing corticotomy from a
  pivot, core first and then outward; after each stage withdraw, irrigate,
  suction, observe, take a navigation reading and a subcortical estimate at
  the cavity wall toward the nearest tract, and decide to continue or stop.
* ``haemostasis``: final field control, conforming lining (revision 3),
  pressed patty (revision 5), timed tamponade, retrieval and matched windows.
* ``closure-ready``: irrigate until clear (bounded), the axial readiness pair,
  angled pairs only for wall it cannot see, and the engine's guarded closure
  readiness record (revision 3; run 10 used revision 2). A refusal stops the run before closure.

Second engine batch (extent stages from stage 3): a closed sector stops work in
that sector only; thin septa are taken first; the corticotomy is extended
within the opened dura when straight access ends with most of the extent left;
the run ends on no admissible line, every remaining sector closed, vascular
risk, uncontrolled bleeding or a budget of ``EXTENT_STAGE_LIMIT`` extent stages.
Each extent stage records a debrief ledger (``stageLedger``), including
tract-membership removal from ``membership_harm`` (estimated, function UNKNOWN).
"""
from __future__ import annotations

import math

import numpy as np

from glioma_walkthrough_actions import DOWN, pose

# assumed-research: the operator's wide axial look over the working cavity (mm).
WIDE_FIELD_MM = 6.
# assumed-research: a visible pool smaller than this is left for the next look (mm3).
SUCTION_MIN_POOL_MM3 = .05
# assumed-research: irrigant left at a coagulation site so the electrodes work wet (mm3).
IRRIGATION_SPOT_MM3 = .6
# assumed-research: number of recurring columns coagulated per field-control round.
BIPOLAR_SITES_PER_ROUND = 4
# assumed-research: tamponade hold of a pressed patty before it is retrieved (s).
TAMPONADE_SECONDS = 120.
# assumed-research: final hold over the lined bed, long enough for lined faces to stop under the lining law (s).
FINAL_TAMPONADE_SECONDS = 360.
# assumed-research: lining area as a multiple of the operator's wall-area estimate, to cover undercuts.
LINING_AREA_FACTOR = 2.5
# The covering revisions this operator uses: open-space lining and open-space patty.
LINING_REVISION, PATTY_REVISION = 3, 5
# assumed-research: the Frazier's liquid uptake per second of an aspiration in the recorded runs (mm3/s).
SUCTION_FLOW_MM3_PER_S = 12.
# assumed-research: the uptake the operator sets for the clearing loop under fluid law 2, where suction draws
# on the whole connected body (0.25 ml/s, far below the free flow of a wall-vacuum Frazier; no measured value).
CLEARING_FLOW_MM3_PER_S = 250.
# Partial outcomes of a suction-only aspirator move that stop the tip where it is (progress, not failure).
SUCTION_PARTIALS = ('TISSUE_ASPIRATION_IN_PROGRESS', 'SHAFT_COLLISION', 'RETAINED_TISSUE_COLLISION')
# Partial outcomes of a thin instrument brought down an opened line: it stops where the engine left it.
LINE_TOOL_PARTIALS = ('SHAFT_COLLISION', 'RETAINED_TISSUE_COLLISION')


def corticotomy(live):
    """Observed corticotomy column and the estimated lesion entry from the recorded corridor assessment."""
    for row in reversed(live.rows):
        if 'corridorAssessment' in row:
            plan = row['corridorAssessment']
            return np.asarray(plan['surfaceMm']), np.asarray(plan['estimatedLesionEntryMm'])
    raise ValueError('No observed corridor assessment in this episode')


def _pools(live, survey, centre, radius):
    rows = []
    for row in survey['pools']:
        point = np.asarray(live.frame.point(row['topRasMm']))
        if np.linalg.norm(point[:2] - centre[:2]) <= radius + live.scene.spacing[0]:
            rows.append((row['mixedFluidMm3'], tuple(row['ij']), point))
    return sorted(rows, key=lambda row: (-row[0], row[1]))


def suction_field(live, hand, centre, *, radius=WIDE_FIELD_MM, limit=8, label='bed', aspirator=None,
                  flow=SUCTION_FLOW_MM3_PER_S):
    """Clear visible pools in the footprint with the Frazier lowered vertically through surveyed clearance.

    The suction stays in the field between aspirations; each target is the
    largest visible pool whose full vertical lumen path the survey admits.
    Returns the visible fluid removed and the pools left unreachable.
    """
    from host_rehearsal_actions import AxialFieldAccess, _return_assistant, _survey
    _return_assistant(live, hand)  # A far-parked assistant first returns to the scrub side.
    removed_before = live.view['metrics']['fluidRemovedMm3']
    unreachable = []
    inserted = False
    for _ in range(limit):
        survey = _survey(live, hand, centre, opening=True)
        pools = [row for row in _pools(live, survey, centre, radius) if row[0] >= SUCTION_MIN_POOL_MM3]
        if not pools:
            break
        access = AxialFieldAccess(live.scene, live.frame, survey)
        target = None
        for volume, ij, point in pools:
            tip = access.suction_tip(point)
            if tip is not None:
                target = (ij, tip)
                break
        if target is None:
            unreachable = [ij for _, ij, _ in pools]
            break
        ij, tip = target
        lift = np.array([tip[0], tip[1], max(tip[2] + 8., centre[2] + 6.)])
        if not inserted:
            hand.prepare('frazier_suction', lift, orientation=DOWN, parameters={'aspiration': 0.})
            inserted = True
        else:
            here = np.asarray(hand.slot['position'])
            hand.action('Lift the idle suction and move over the next visible pool', 'move', .6,
                        path=[pose([*here[:2], lift[2]]), pose(lift)])
        hand.action('Lower idle suction through the surveyed clearance to the ' + label + ' pool', 'move', .6, at=tip)
        hand.action('Aspirate the visible pool without advancing the lumen', 'apply', 1.,
                    parameters={'aspiration': .5, 'flowMm3PerSecond': float(flow)})
        hand.action('Release suction before lifting', 'apply', .1, parameters={'aspiration': 0.})
        here = np.asarray(hand.slot['position'])
        hand.action('Lift the suction above the bed', 'move', .4, at=[*here[:2], lift[2]])
    if inserted:
        hand.withdraw('Withdraw the suction from the cleared ' + label)
    if unreachable and aspirator is not None:
        survey = _survey(live, hand, centre, opening=True)
        pools = [row for row in _pools(live, survey, centre, radius) if row[0] >= SUCTION_MIN_POOL_MM3]
        known = unreachable_registry(aspirator)
        # One honest attempt per pool: a pool a re-angled suction-only pass could not clear is left.
        fresh = [row for row in pools if row[1] not in known]
        if fresh:
            aspirate_tunnels(live, aspirator, fresh)
            survey = _survey(live, hand, centre, opening=True)
            pools = [row for row in _pools(live, survey, centre, radius) if row[0] >= SUCTION_MIN_POOL_MM3]
            attempted = {row[1] for row in fresh}
            for volume, ij, _ in pools:
                if ij in attempted:
                    known[ij] = {'column': list(map(int, ij)), 'volumeMm3': float(volume),
                                 'recordedAtAction': live.rows[-1]['index'],
                                 'attempt': 'one re-angled suction-only pass within the corridor cone'}
        unreachable = [ij for volume, ij, _ in pools]
    return live.view['metrics']['fluidRemovedMm3'] - removed_before, unreachable


def _line_key(line):
    return (round(float(line['tiltDeg']), 3), round(float(line['azimuthRad']), 4),
            None if line.get('origin') is None else tuple(round(float(v), 2) for v in line['origin']))


def swept_line_registry(aspirator):
    """Worked lines already swept with suction only in this operation tail."""
    if not hasattr(aspirator, 'swept_lines'):
        aspirator.swept_lines = set()
    return aspirator.swept_lines


def unreachable_registry(aspirator):
    """Pools one honest attempt could not reach, by column: recorded with their volume and left."""
    if not hasattr(aspirator, 'unreachable'):
        aspirator.unreachable = {}
    return aspirator.unreachable


# The aspirator's own suction at zero amplitude clears liquid in a tunnel too narrow for the Frazier.
SUCTION_MODE = {'amplitude': 0., 'aspiration': 1., 'irrigation': 0., 'duty': 1.}
# assumed-research: a pool belongs to a worked line when its top lies this close to the line's swept centre (mm).
TUNNEL_MATCH_MM = 1.5


def aspirate_tunnels(live, aspirator, pools, *, limit=12):
    """Clear pools left in narrow worked tunnels with the aspirator's suction at zero amplitude.

    Each pool is matched to the worked line whose swept centre passes nearest
    its visible top; the tip runs down that same line to just above the pool,
    aspirates without fragmentation and retraces.
    """
    from host_resection_plan import tool_quaternion
    lines = list(getattr(aspirator, 'lines', ()))
    done = []
    if pools and aspirator.assistant is not None:
        park_assistant_far(live, aspirator.assistant, aspirator=aspirator)  # Clear the handpiece sweep.
    for volume, ij, top in pools[:limit]:
        best = None
        for line in lines:
            d = np.asarray(line['direction'], dtype=float)
            h = aspirator.h_point(d, line.get('origin'))
            tip = np.asarray(line['tipMm'])
            ab = tip - h
            t = float(np.clip((top - h) @ ab / max(ab @ ab, 1e-12), 0., 1.))
            gap = float(np.linalg.norm(h + t * ab - top))
            if gap <= TUNNEL_MATCH_MM and (best is None or gap < best[0]):
                best = (gap, line, h + max(0., t - .5 / max(np.linalg.norm(ab), 1e-9)) * ab)
        if best is None:
            # No worked line passes the pool: aim a straight line from the pivot at its visible top.
            target = np.asarray(top) + [0., 0., .5]
            axis = target - aspirator.plan.pivot
            if np.linalg.norm(axis) < 1. or axis[2] >= -.3 * np.linalg.norm(axis):
                continue
            axis /= np.linalg.norm(axis)
            if math.degrees(math.acos(-axis[2])) > max(TILT_RINGS_DEG):
                continue
            line = {'direction': axis.tolist(), 'origin': None, 'tipMm': target.tolist(),
                    'tiltDeg': math.degrees(math.acos(-axis[2])), 'azimuthRad': math.atan2(axis[1], axis[0])}
            best = (0., line, target)
        if any(entry['line'] is best[1] for entry in done):
            continue
        _, line, stop = best
        d = np.asarray(line['direction'], dtype=float)
        origin = line.get('origin')
        h = aspirator.h_point(d, origin)
        q = tool_quaternion(d)
        hand = aspirator.hand
        length = float(np.linalg.norm(stop - h))
        try:
            if aspirator.mounted is None:
                aspirator.mount(d, origin)
            else:
                aspirator.reorient(d, origin)
            hand.action('Lower the aspirator in its own tunnel with suction only', 'apply', max(.4, length / 15.),
                        path=[pose(stop, q)], parameters=SUCTION_MODE, allowed_partial=SUCTION_PARTIALS)
            hand.action('Aspirate the tunnel pool without fragmentation', 'apply', 1., parameters=SUCTION_MODE,
                        allowed_partial=SUCTION_PARTIALS)
            hand.action('Retrace the suction-only aspirator to above the cortex', 'apply', max(.4, length / 15.),
                        path=[pose(h, q)], parameters=SUCTION_MODE, allowed_partial=SUCTION_PARTIALS)
        except ValueError as error:
            # Recorded and skipped; the aspirator backs out before the next pool.
            aspirator.skip('tunnel suction', error, column=list(map(int, ij)))
            continue
        done.append({'column': list(map(int, ij)), 'lineTiltDeg': line['tiltDeg'], 'visibleMm3': volume, 'line': line})
    if aspirator.mounted is not None:
        aspirator.leave('Withdraw the suction-only aspirator along the line')
    if pools and aspirator.assistant is not None:
        from host_rehearsal_actions import _return_assistant
        _return_assistant(live, aspirator.assistant)
    return [{k: v for k, v in entry.items() if k != 'line'} for entry in done]


def sweep_tunnels(live, aspirator, *, dwell=.5):
    """Run the suction-only aspirator to the end of every worked line, where liquid gathers out of view."""
    from host_resection_plan import tool_quaternion
    # Bounded: each worked line is swept once per operation tail; a repeat pass at the same tunnel end
    # is not made (liquid that returns there is left for the windows to report).
    done_keys = swept_line_registry(aspirator)
    lines = sorted((line for line in getattr(aspirator, 'lines', ()) if _line_key(line) not in done_keys),
                   key=lambda line: (line['tiltDeg'], line['azimuthRad']))
    if not lines:
        return {'lines': 0, 'swept': 0, 'fluidRemovedMm3': 0., 'alreadySwept': len(done_keys)}
    before = live.view['metrics']['fluidRemovedMm3']
    hand = aspirator.hand
    if aspirator.assistant is not None:
        park_assistant_far(live, aspirator.assistant, aspirator=aspirator)  # Clear the handpiece sweep.
    swept = 0
    for line in lines:
        d = np.asarray(line['direction'], dtype=float)
        origin = line.get('origin')
        h = aspirator.h_point(d, origin)
        tip = np.asarray(line['tipMm']) - .5 * d / np.linalg.norm(d)
        q = tool_quaternion(d)
        length = float(np.linalg.norm(tip - h))
        try:
            if aspirator.mounted is None:
                aspirator.mount(d, origin)
            else:
                aspirator.reorient(d, origin)
            hand.action('Run the suction-only aspirator down a worked tunnel', 'apply', max(.4, length / 15.) + dwell,
                        path=[pose(tip, q)], parameters=SUCTION_MODE, allowed_partial=SUCTION_PARTIALS)
            hand.action('Retrace the suction-only aspirator to above the cortex', 'apply', max(.4, length / 15.),
                        path=[pose(h, q)], parameters=SUCTION_MODE, allowed_partial=SUCTION_PARTIALS)
            swept += 1
        except ValueError as error:
            aspirator.skip('tunnel sweep', error, tiltDeg=line['tiltDeg'], azimuthRad=line['azimuthRad'])
        done_keys.add(_line_key(line))  # One attempt per line, whether or not it was refused.
    if aspirator.mounted is not None:
        aspirator.leave('Withdraw the suction-only aspirator along the line')
    if aspirator.assistant is not None:
        from host_rehearsal_actions import _return_assistant
        _return_assistant(live, aspirator.assistant)
    return {'lines': len(lines), 'swept': swept, 'fluidRemovedMm3': live.view['metrics']['fluidRemovedMm3'] - before}


def observe_window(live, hand, aim, *, radius=WIDE_FIELD_MM, seconds=20.):
    """One timed axial window over a recorded footprint, with signed per-column changes as the engine reports them."""
    from host_rehearsal_actions import _survey
    reading = _survey(live, hand, aim, interval=seconds, radius=radius)
    before, after = reading['before'], reading['after']
    old = {tuple(p['ij']): p['mixedFluidMm3'] for p in before['pools']}
    new = {tuple(p['ij']): p['mixedFluidMm3'] for p in after['pools']}
    changes = {ij: new.get(ij, 0.) - old.get(ij, 0.) for ij in sorted(old.keys() | new.keys())}
    gains = {ij: max(0., v) for ij, v in changes.items()}
    footprint = after.get('assessableColumns') or []
    hidden = sum(1 for sample in (before, after) for c in (sample.get('assessableColumns') or []) if c[2] is None)
    total = reading.get('sampleColumns') or 0
    seen = [sample['visibleColumns'] / total if total else 0. for sample in (before, after)]
    gross_gain = sum(gains.values())
    gross_loss = sum(max(0., -v) for v in changes.values())
    gain = (None if before['mixedFluidMm3'] is None or after['mixedFluidMm3'] is None
            else after['mixedFluidMm3'] - before['mixedFluidMm3'])
    return {'inspection': reading['actionNumber'], 'aimRasMm': reading['aimRasMm'], 'radiusMm': reading['radiusMm'],
            'startElapsedSeconds': before['elapsedSeconds'], 'endElapsedSeconds': after['elapsedSeconds'],
            'visibleGainMm3': gain, 'grossGainMm3': gross_gain, 'grossLossMm3': gross_loss,
            'drainedOutOfViewMm3': max(0., gross_loss - gross_gain),
            'largestColumnGainMm3': max(gains.values(), default=0.),
            'columnGainsMm3': {f'{i},{j}': v for (i, j), v in sorted(gains.items()) if v > 0.},
            'footprintColumns': len(footprint), 'sampleColumns': total, 'footprintSeenFraction': seen,
            'columnsHiddenByLiquid': hidden,
            'hardwareOccludedColumns': after.get('hardwareOccludedColumns'),
            'liningCoveredColumns': after.get('liningCoveredColumns'), '_gains': gains, '_reading': reading}


def observe_pair(live, hand, aim, record, *, radius=WIDE_FIELD_MM, seconds=20.):
    """Two consecutive matched windows judged by the engine's readiness thresholds."""
    from resectionlab.surgical_closure_readiness import (DRAIN_TOLERANCE_MM3, MIN_ASSESSABLE_FRACTION,
                                                         RETURN_THRESHOLD_MM3)
    pair = [observe_window(live, hand, aim, radius=radius, seconds=seconds) for _ in range(2)]
    threshold = RETURN_THRESHOLD_MM3
    visible = all(w['footprintColumns'] > 0 and min(w['footprintSeenFraction']) >= MIN_ASSESSABLE_FRACTION
                  for w in pair)
    quiet = (visible and all(w['grossGainMm3'] < threshold and w['largestColumnGainMm3'] < threshold
                             and w['drainedOutOfViewMm3'] < DRAIN_TOLERANCE_MM3 for w in pair))
    recurring = {ij: pair[0]['_gains'][ij] + pair[1]['_gains'][ij]
                 for ij in pair[0]['_gains'].keys() & pair[1]['_gains'].keys()
                 if pair[0]['_gains'][ij] > 0. and pair[1]['_gains'][ij] > 0.}
    summary = {'windows': [{k: v for k, v in w.items() if not k.startswith('_')} for w in pair],
               'adequatelySeen': visible, 'quiet': quiet, 'thresholdMm3PerWindow': threshold,
               'recurringColumns': {f'{i},{j}': v for (i, j), v in sorted(recurring.items())}}
    record.append(summary)
    return summary, recurring, pair


def irrigate_spot(live, hand, point, *, volume=IRRIGATION_SPOT_MM3, label='coagulation site'):
    """Leave a small, sub-obscuring volume of irrigant at a site so bipolar works wet."""
    above = np.asarray(point) + [0., 0., 2.]
    hand.prepare('irrigation', above + [0., 0., 6.])
    hand.action('Bring the irrigation nozzle over the ' + label, 'move', .5, at=above)
    hand.action('Irrigate the ' + label + ' lightly', 'apply', .5, parameters={'flowMm3PerSecond': volume / .5, 'depthMm': 2.})
    hand.withdraw('Withdraw the irrigation nozzle')


def coagulate_recurring(live, left, right, aim, recurring, treated):
    """Coagulate up to BIPOLAR_SITES_PER_ROUND visible recurring columns, each wet from a light irrigation."""
    from host_rehearsal_actions import AxialFieldAccess, _contact_bipolar, _survey
    done = []
    survey = None
    for ij, _ in sorted(recurring.items(), key=lambda item: -item[1]):
        if len(done) >= BIPOLAR_SITES_PER_ROUND:
            break
        if ij in treated:
            continue
        treated.add(ij)
        if survey is None:
            survey = _survey(live, right, aim, opening=True)
            clear = {(i, j): k for i, j, k in survey['columns'] if k is not None}
            access = AxialFieldAccess(live.scene, live.frame, survey)
        if ij not in clear:
            continue
        cell = np.array([*ij, clear[ij]])
        if access.bipolar_seat(cell) is None:
            continue
        survey = None  # The next site is chosen from a fresh look after this treatment.
        point = live.scene.points([np.ravel_multi_index(tuple(cell), live.scene.shape)])[0]
        irrigate_spot(live, left, point)
        if _contact_bipolar(live, right, point):
            done.append({'column': list(map(int, ij)), 'surfaceTableMm': point.tolist(),
                         'wet': True, 'actionNumber': live.rows[-1]['index']})
    return done


def visible_aim(live, hand, aim, *, radius=WIDE_FIELD_MM):
    """The aim itself when its tissue face is visible, else the deepest visible face in the footprint."""
    from host_rehearsal_actions import _survey
    survey = _survey(live, hand, aim, opening=True)
    scene = live.scene
    centre = tuple(np.rint(scene.inverse[:2, :3] @ aim + scene.inverse[:2, 3]).astype(int))
    clear = {(i, j): k for i, j, k in survey['columns'] if k is not None}
    # A pooled column's tissue lies below its visible liquid top (the same bound AxialFieldAccess uses).
    bound = dict(clear)
    for row in survey['pools']:
        top = live.frame.point(row['topRasMm'])
        level = int(np.rint(scene.inverse[2, :3] @ top + scene.inverse[2, 3])) - 1
        bound[tuple(row['ij'])] = min(bound.get(tuple(row['ij']), level), level)

    def open_floor(i, j, k):
        # The forceps and the folded material descend vertically: every neighbouring column must be
        # known to lie no higher than this face (an unexamined column may be higher).
        return all(bound.get((i + a, j + b), np.inf) <= k for a in range(-1, 2) for b in range(-1, 2))
    near = [(k, (i, j)) for (i, j), k in clear.items()
            if math.hypot((i - centre[0]) * scene.spacing[0], (j - centre[1]) * scene.spacing[1]) <= radius
            and open_floor(i, j, k)]
    if centre in clear and open_floor(*centre, clear[centre]):
        return np.asarray(aim, dtype=float)
    if not near:
        return np.asarray(aim, dtype=float)
    k, (i, j) = min(near)
    return scene.points([np.ravel_multi_index((i, j, k), scene.shape)])[0]


def press_patty(live, hand, aim, area, *, seconds=TAMPONADE_SECONDS, label='bed'):
    """Press one counted patty over the inspected bed for a timed tamponade, then retrieve it for the count."""
    from host_rehearsal_actions import _survey
    aim = visible_aim(live, hand, aim)
    _survey(live, hand, aim)
    from resectionlab.surgical_field_dressing import site
    observed = None
    reading = live.view['operatorObservationV1']['fieldInspection']
    if reading and reading['after'].get('surfaceRasMm') is not None:
        observed = reading
    if observed is None:
        return None
    face = np.asarray(live.frame.point(observed['after']['surfaceRasMm'])) + [0., 0., .5 * live.scene.spacing[2]]
    hand.prepare('dressing_forceps', face + [0., 0., 8.], orientation=DOWN, parameters={'jawOpeningMm': 0.})
    try:
        live.step('Press a counted cottonoid patty over the ' + label, {
            'slot': hand.side, 'operation': 'apply', 'duration': 2.4, 'fieldDressingRevision': PATTY_REVISION,
            'fieldObservationIndex': observed['observationIndex'], 'sheetAreaMm2': float(area),
            'pose': pose(face, hand.slot['quaternion'])})
    except ValueError as error:
        hand.withdraw('Withdraw the forceps with the undelivered patty')
        return {'refused': str(error)[-120:]}
    placed_at = live.rows[-1]['index']  # The placing action itself.
    hand.withdraw('Leave the patty pressing the ' + label + ' and withdraw the forceps')
    patty = next(o for o in reversed(live.view['operativeExposureV1']['objects'])
                 if o['kind'] == 'cottonoid' and o.get('fieldDressingRevision') == PATTY_REVISION)
    waited = 0.
    while waited < seconds - 1e-9:
        interval = min(30., seconds - waited)
        live.step('Hold tamponade over the ' + label, {'slot': hand.side, 'operation': 'inspect', 'duration': interval})
        waited += interval
    retrieval = retrieve_patty(live, hand, patty['id'])
    return {'objectId': patty['id'], 'areaMm2': float(area), 'coveredSourceCells': len(patty['coveredCells']),
            'coveredAreaMm2': patty.get('coveredAreaMm2'), 'tamponadeSeconds': seconds, 'placedAtAction': placed_at,
            'retrieval': retrieval}


# assumed-research: grasp attempts at a pressed patty, each at its freshly read position.
PATTY_GRASP_ATTEMPTS = 2


def retrieve_patty(live, hand, patty_id, *, attempts=PATTY_GRASP_ATTEMPTS):
    """Grasp the patty where the engine now shows it, carry it out for the count; a failure is recorded."""
    reason = None
    for attempt in range(1, attempts + 1):
        patty = next(o for o in live.view['operativeExposureV1']['objects'] if o['id'] == patty_id)
        if patty['status'] != 'placed':
            return {'retrieved': patty['status'] == 'retrieved', 'attempts': attempt - 1, 'status': patty['status']}
        centre = np.asarray(patty['positionMm'], dtype=float)  # Re-read after the hold: the bed moves.
        try:
            hand.prepare('dressing_forceps', centre + [0., 0., 8.], orientation=DOWN, parameters={'jawOpeningMm': 0.})
            grip = hand.contact('Grasp the pressed patty', centre + [0., 0., patty['radiusMm'] + .15], operation='grasp')
            if not any(e['kind'] == 'exposure_object_grasped' for e in grip['events']):
                raise ValueError('The forceps did not grasp the pressed patty')
            hand.action('Carry the patty to the exterior count', 'move', .8,
                        at=[*centre[:2], max(centre[2] + 30., hand.clearance)])
            released = hand.action('Release the retrieved patty at the exterior', 'release')
            if not any(e['kind'] == 'exposure_object_retrieved' for e in released['events']):
                raise ValueError('The patty failed the exterior count')
            hand.withdraw('Withdraw the dressing forceps')
            return {'retrieved': True, 'attempts': attempt}
        except ValueError as error:
            reason = str(error)[-160:]
            try:
                hand.withdraw('Withdraw the forceps after a failed patty grasp')
            except ValueError as stuck:
                reason += ' / withdraw: ' + str(stuck)[-80:]
                break
    return {'retrieved': False, 'attempts': attempts, 'reason': reason}


def resolve_field(live, left, right, aim, *, radius=WIDE_FIELD_MM, rounds=2, label='bed', patty_area=None,
                  aspirator=None):
    """Suction, matched observation, wet bipolar on recurring columns, observe again; patty if return persists."""
    record = {'observations': [], 'suction': [], 'bipolar': [], 'tamponade': None}
    treated = set()
    for round_number in range(rounds + 1):
        removed, unreachable = suction_field(live, left, aim, radius=radius, label=label, aspirator=aspirator)
        record['suction'].append({'visibleFluidRemovedMm3': removed, 'unreachablePools': [list(ij) for ij in unreachable]})
        summary, recurring, _ = observe_pair(live, right, aim, record['observations'], radius=radius)
        if summary['quiet']:
            record['outcome'] = 'quiet'
            return record
        if round_number == rounds:
            break
        if not summary['adequatelySeen'] and not recurring:
            continue  # Liquid still hid a column; suction again before judging return.
        done = coagulate_recurring(live, left, right, aim, recurring, treated)
        record['bipolar'].extend(done)
        if not done and patty_area is not None and record['tamponade'] is None:
            record['tamponade'] = press_patty(live, right, aim, patty_area, label=label)
    if patty_area is not None and record['tamponade'] is None:
        record['tamponade'] = press_patty(live, right, aim, patty_area, label=label)
        suction_field(live, left, aim, radius=radius, label=label, aspirator=aspirator)
        summary, _, _ = observe_pair(live, right, aim, record['observations'], radius=radius)
        if summary['quiet']:
            record['outcome'] = 'quiet'
            return record
    record['outcome'] = 'return-persists'
    return record


# ---------------------------------------------------------------------------
# Staged resection through the existing corticotomy
# ---------------------------------------------------------------------------

# assumed-research: stop band for a registered subcortical estimate to a tract
# estimate outside the contoured lesion (mm). Inside the generated lesion the
# source tract masks overlap tumour; those overlaps are recorded, not used to stop.
STOP_BAND_MM = 3.
# assumed-research: planned clearance of the aspirator tip centre from a vessel estimate (mm).
VESSEL_CLEARANCE_MM = 2.4
# assumed-research: within this distance of a (sagged) vessel estimate the aspirator runs at the
# profile's sparing amplitude, at which vessel walls take no dose.
VESSEL_SPARING_MM = 4.5
# assumed-research: tip-centre inset from the planned extent boundary (tip radius plus half a cell).
EXTENT_INSET_MM = 2.
# assumed-research: fraction of the observed surface sag applied to deeper tissue in the re-registered plan.
DEPTH_SAG_FRACTION = .8
# assumed-research: corridor cone radius admitted through cortex and white matter above the lesion (mm).
CORRIDOR_RADIUS_MM = 4.
# assumed-research: tilt rings (degrees) and azimuth spacing at depth for the pivot fan.
TILT_RINGS_DEG = (0., 7., 14., 21., 28., 35., 42.)
AZIMUTH_SPACING_RAD = .12
# assumed-research: height above the observed cortex where the aspirator changes orientation (mm).
REORIENT_HEIGHT_MM = 3.
# Assumed-research timing estimate: tumour fragments at about 0.6 of the 40 mm3/s profile capacity.
EXPECTED_RELATIVE_RATE = .6
# assumed-research: offset of the vertical neck lines from the pivot axis (mm); with the 1.5 mm tip
# they open about a 6 mm neck through which the 3 mm suction lumen can reach the cavity.
NECK_OFFSET_MM = 1.5
# assumed-research: a probe reading toward a tract closes this azimuth sector (radians either side).
SECTOR_HALF_WIDTH_RAD = math.radians(40.)


def _edt(mask, spacing):
    """Distance from each True cell to the nearest False cell; infinite when there is no False cell."""
    from scipy import ndimage
    if mask.all():
        return np.full(mask.shape, np.inf)
    return ndimage.distance_transform_edt(mask, sampling=spacing)


class StagedPlan:
    """Preoperative extent, corridor and pivot fan in the estimated current (sagged) table frame."""

    def __init__(self, live, surface_mm, sag_mm):
        from host_resection_plan import PreoperativeAnatomy
        scene = live.scene
        self.scene = scene
        anatomy = PreoperativeAnatomy(scene)
        self.anatomy = anatomy
        labels = scene.labels
        materials = {r['id']: r['material'] for r in scene.regions}
        tumour = anatomy.target
        tracts = scene.properties.get('hostTractMembershipV1', {}).get('regions', {})
        outside = np.zeros(labels.size, dtype=bool)
        overlap = {}
        inside = {}
        from scipy import ndimage
        # Unlabelled pockets enclosed by the contour (for example intralesional vessel
        # estimates) belong to the lesion envelope, not to tract outside it.
        flat = ndimage.binary_fill_holes(tumour).ravel()
        for name, runs in tracts.items():
            cells = np.concatenate([np.arange(start, start + count) for start, count in runs])
            outside[cells[~flat[cells]]] = True
            overlap[name] = int(np.count_nonzero(flat[cells]))
            inside[name] = cells[flat[cells]]
        self.tract_overlap = overlap
        outside = outside.reshape(labels.shape)
        vessel = np.isin(labels, [i for i, m in materials.items() if m == 'vessel'])
        rigid = np.isin(labels, [i for i, m in materials.items() if m in ('bone', 'membrane')])
        # The scalp, bone and dural flaps are reflected or parked away from their source cells.
        flaps = np.zeros(labels.size, dtype=bool)
        for body in scene.properties['operativeExposureV1']['bodies'].values():
            flaps[np.asarray(body['cells'], dtype=np.int64)] = True
        rigid &= ~flaps.reshape(labels.shape)
        self.d_tract = _edt(~outside, scene.spacing)
        self.d_vessel = _edt(~vessel, scene.spacing)
        self.extent = tumour & (self.d_tract > STOP_BAND_MM) & ~vessel
        # Reported only: tract estimate inside the lesion that the planned extent removes.
        # The plan treats it as lesion; the structure-harm v2 ledger charges it as tract too.
        extent = self.extent.ravel()
        self.planned_intratumoural_tract_mm3 = {name: float(np.count_nonzero(extent[cells])) * float(scene.voxel_mm3)
                                                for name, cells in inside.items()}
        # Shift the preoperative masks by the estimated sag (an integer number of cells along -z).
        self.sag_cells = int(round(sag_mm * DEPTH_SAG_FRACTION / scene.spacing[2]))
        self.sag_mm = float(sag_mm)

        def sagged(mask):
            out = np.zeros_like(mask)
            k = self.sag_cells
            out[:, :, :mask.shape[2] - k] = mask[:, :, k:] if k else mask
            return out
        self.extent_now = sagged(self.extent)
        self.d_tract_now = sagged(self.d_tract)
        if self.sag_cells:
            self.d_tract_now[:, :, -self.sag_cells:] = np.inf  # Above the grid's shifted top: no tract estimate.
        self.tumour_now = sagged(tumour)
        self.vessel_now = sagged(vessel)
        self.rigid = rigid
        self.inset = _edt(self.extent_now, scene.spacing)
        self.vessel_gap = _edt(~self.vessel_now, scene.spacing)
        self.surface = np.asarray(surface_mm, dtype=float)
        top = np.flatnonzero(self.tumour_now[self._ij(self.surface)])
        self.roof_z = self._z(top.max()) if len(top) else self.surface[2] - 6.
        self.pivot = np.array([self.surface[0], self.surface[1], .5 * (self.surface[2] + self.roof_z)])
        self.extent_cells = int(self.extent.sum())

    def _ij(self, point):
        i, j, _ = np.rint(self.scene.inverse[:3, :3] @ point + self.scene.inverse[:3, 3]).astype(int)
        return i, j

    def _z(self, k):
        return float(self.scene.affine[2, 3] + k * self.scene.spacing[2])

    def _index(self, points):
        return np.rint(np.asarray(points) @ self.scene.inverse[:3, :3].T + self.scene.inverse[:3, 3]).astype(int)

    def admissible(self, point):
        """Tip centre allowed: inset inside the planned extent, or inside the corridor cone above the lesion."""
        index = self._index([point])[0]
        if np.any(index < 0) or np.any(index >= self.scene.shape):
            return False
        index = tuple(index)
        if self.vessel_gap[index] < VESSEL_CLEARANCE_MM or self.rigid[index]:
            return False
        if self.inset[index] >= EXTENT_INSET_MM:
            return True
        columns = getattr(self, 'projection_columns', None)
        if columns is not None:
            # Projection corticotomy (operator v2): corridor tissue over the planned extent's columns inside the
            # entry zone, down to the column's own lesion roof, never inside the tract stop band.
            i, j, _ = index
            return bool(columns[i, j] and point[2] >= self.projection_roof_z[i, j] - EXTENT_INSET_MM - .5
                        and self.d_tract_now[index] > STOP_BAND_MM)
        lateral = math.hypot(point[0] - self.pivot[0], point[1] - self.pivot[1])
        # The corridor cone continues through the lesion roof until the tip centre is fully inside.
        return point[2] >= self.roof_z - EXTENT_INSET_MM - .5 and lateral <= getattr(self, 'corridor_radius', CORRIDOR_RADIUS_MM)

    def line(self, direction, *, max_depth=None):
        """Deepest contiguous admissible tip centre along ``direction`` from the pivot, or None."""
        direction = np.asarray(direction, dtype=float) / np.linalg.norm(direction)
        # The part above the pivot crosses the corridor cone to the exterior.
        for s in np.arange((self.surface[2] - self.pivot[2]) / direction[2], 0., .5):
            if not self.admissible(self.pivot + s * direction):
                return None
        end = None
        for s in np.arange(0., 45., .5):
            point = self.pivot + s * direction
            if max_depth is not None and point[2] < max_depth:
                break
            if not self.admissible(point):
                break
            end = s
        if end is None or self.pivot[2] + end * direction[2] > self.roof_z - 2.:
            return None
        return {'direction': direction.tolist(), 'endS': float(end), 'end': (self.pivot + end * direction).tolist()}

    def line_from(self, origin, direction, *, max_length=45.):
        """Deepest contiguous admissible tip centre along ``direction`` from ``origin`` (as ``line``), or None."""
        origin = np.asarray(origin, dtype=float)
        direction = np.asarray(direction, dtype=float) / np.linalg.norm(direction)
        if direction[2] >= -.2:
            return None
        for s in np.arange((self.surface[2] - origin[2]) / direction[2], 0., .5):
            if not self.admissible(origin + s * direction):
                return None
        end = None
        for s in np.arange(0., max_length, .5):
            if not self.admissible(origin + s * direction):
                break
            end = s
        if end is None or origin[2] + end * direction[2] > self.roof_z - 2.:
            return None
        tilt = math.degrees(math.acos(-direction[2]))
        return {'direction': direction.tolist(), 'origin': origin.tolist(), 'endS': float(end),
                'end': (origin + end * direction).tolist(), 'tiltDeg': tilt,
                'azimuthRad': math.atan2(direction[1], direction[0])}

    def fan(self, tilt_deg, *, max_depth=None, closed=()):
        tilt = math.radians(tilt_deg)
        count = 1 if tilt == 0. else max(4, int(round(2 * math.pi * math.sin(tilt) / AZIMUTH_SPACING_RAD)))
        rows = []
        for n in range(count):
            azimuth = 2 * math.pi * n / count
            if any(abs((azimuth - a + math.pi) % (2 * math.pi) - math.pi) <= SECTOR_HALF_WIDTH_RAD for a in closed):
                continue
            d = [math.sin(tilt) * math.cos(azimuth), math.sin(tilt) * math.sin(azimuth), -math.cos(tilt)]
            row = self.line(d, max_depth=max_depth)
            if row is not None:
                row.update(tiltDeg=float(tilt_deg), azimuthRad=float(azimuth))
                rows.append(row)
        return rows

    def vessel_near(self, point):
        index = self._index([point])[0]
        if np.any(index < 0) or np.any(index >= self.scene.shape):
            return False
        return bool(self.vessel_gap[tuple(index)] < VESSEL_SPARING_MM)

    def neck_lines(self, radius=NECK_OFFSET_MM, count=6):
        """Vertical lines around the pivot axis that widen the corridor neck for the suction lumen."""
        rows = []
        for n in range(count):
            azimuth = 2 * math.pi * n / count
            origin = self.pivot + radius * np.array([math.cos(azimuth), math.sin(azimuth), 0.])
            end = None
            for s in np.arange(0., self.pivot[2] - self.roof_z + EXTENT_INSET_MM + 1e-9, .5):
                point = origin - [0., 0., s]
                index = tuple(self._index([point])[0])
                if self.rigid[index] or self.vessel_gap[index] < VESSEL_CLEARANCE_MM:
                    break
                end = s
            if end is not None and end > 0.:
                rows.append({'direction': [0., 0., -1.], 'origin': origin.tolist(), 'endS': float(end),
                             'end': (origin - [0., 0., end]).tolist(), 'tiltDeg': 0., 'azimuthRad': float(azimuth),
                             'neck': True})
        return rows

    def summary(self):
        return {'plannedExtentCells': self.extent_cells, 'stopBandMm': STOP_BAND_MM,
                'vesselClearanceMm': VESSEL_CLEARANCE_MM, 'extentInsetMm': EXTENT_INSET_MM,
                'observedSurfaceSagMm': self.sag_mm, 'appliedSagMm': self.sag_cells * float(self.scene.spacing[2]),
                'pivotTableMm': self.pivot.tolist(), 'lesionRoofTableMm': self.roof_z,
                'tractOverlapWithLesionCells': self.tract_overlap,
                'plannedIntratumouralTractRemovalMm3': self.planned_intratumoural_tract_mm3,
                'provenance': "the case's exact segmentation (lesion contour, tract and vessel labels) with no "
                              'segmentation error, registered readings and the observed surface sag; only '
                              'registration error and intra-operative shift are modelled; assumed-research margins'}


class ShaftClearance:
    """Clearance of the mounted instrument from the visible exposure: scalp, skull, dura and the moved flaps.

    Brain and lesion are excluded because they have sagged away from their
    preoperative cells; the part of the tool checked here stays above the
    observed cortex, and the tip itself always works with the aspirator running.
    """

    def __init__(self, live):
        from host_rehearsal_actions import Field
        field = Field(live)
        materials = {r['id']: r['material'] for r in live.scene.regions}
        layers = {row['name']: row.get('role') for row in live.scene.properties['hostRehearsalV1']['layers']}
        cerebral = [r['id'] for r in live.scene.regions
                    if materials[r['id']] in ('tumor', 'vessel') or layers.get(r['name']) in (
                        'cortex', 'white', 'deep', 'brainstem', 'cerebellum') or r['name'].endswith('(tract)')]
        solid = (field.labels > 0) & ~np.isin(field.labels, cerebral)
        self.scene = live.scene
        self.distance = _edt(~solid, live.scene.spacing)
        self.slack = float(np.linalg.norm(live.scene.spacing)) / 2. + .25

    def clear(self, tip, direction, *, start, radii=((0., 80., .5), (80., 184., 10.))):
        d = np.asarray(direction, dtype=float) / np.linalg.norm(direction)
        for a, b, radius in radii:
            for offset in np.arange(max(a, start), b + 1e-9, .5):
                point = np.asarray(tip) - offset * d
                index = np.rint(self.scene.inverse[:3, :3] @ point + self.scene.inverse[:3, 3]).astype(int)
                if np.any(index < 0) or np.any(index >= self.scene.shape):
                    continue
                if self.distance[tuple(index)] < radius + self.slack:
                    return False
        return True


class Aspirator:
    """Pivot-fan CUSA lines with the tip running from above the cortex, retraced along each line."""

    def __init__(self, live, hand, plan):
        from host_rehearsal_actions import _aspirator_settings
        self.live, self.hand, self.plan = live, hand, plan
        self.params = _aspirator_settings(live, 1.)
        scene = live.scene
        self.swept = np.zeros(scene.shape, dtype=bool)
        materials = {r['id']: r['material'] for r in scene.regions}
        tissue = np.isin(scene.labels, [i for i, m in materials.items() if m in ('soft_tissue', 'tumor')])
        k = plan.sag_cells
        self.tissue = np.zeros_like(tissue)
        self.tissue[:, :, :tissue.shape[2] - k] = tissue[:, :, k:] if k else tissue
        self.counts = {'skippedPoses': 0}
        self.mounted = None
        self.assistant = None  # The left hand, parked beyond the handpiece sweep before a tilted line.
        self.crossings = []  # Hands-crossed re-entries, recorded for the debrief.
        self.clearance = ShaftClearance(live)
        self.log = []

    def h_point(self, direction, origin=None):
        d = np.asarray(direction, dtype=float)
        origin = self.plan.pivot if origin is None else np.asarray(origin, dtype=float)
        z = self.plan.surface[2] + REORIENT_HEIGHT_MM
        return origin + (z - origin[2]) / d[2] * d

    def exterior(self, direction, origin=None):
        from host_resection_plan import EXTERIOR_Z, line_point
        origin = self.plan.pivot if origin is None else np.asarray(origin, dtype=float)
        return line_point(origin, np.asarray(direction, dtype=float), EXTERIOR_Z)

    def _ball(self, a, b):
        scene = self.scene = self.live.scene
        a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
        lo = np.floor(np.minimum(a, b) - 2.5).astype(int)
        hi = np.ceil(np.maximum(a, b) + 2.5).astype(int)
        lo_i = np.maximum(np.rint(scene.inverse[:3, :3] @ lo + scene.inverse[:3, 3]).astype(int), 0)
        hi_i = np.minimum(np.rint(scene.inverse[:3, :3] @ hi + scene.inverse[:3, 3]).astype(int) + 1, scene.shape)
        grid = np.indices(hi_i - lo_i).reshape(3, -1).T + lo_i
        centres = grid @ scene.affine[:3, :3].T + scene.affine[:3, 3]
        ab = b - a
        t = np.clip((centres - a) @ ab / max(ab @ ab, 1e-12), 0., 1.)
        near = np.linalg.norm(centres - (a + t[:, None] * ab), axis=1) <= 1.5 + .5
        return tuple(grid[near].T)

    def work(self, a, b):
        cells = self._ball(a, b)
        return float(np.count_nonzero(self.tissue[cells] & ~self.swept[cells])) * self.live.scene.voxel_mm3

    def mark(self, a, b):
        self.swept[self._ball(a, b)] = True

    def _pose_path(self, start, end, direction, step=1.5):
        from host_resection_plan import tool_quaternion
        q = tool_quaternion(direction)
        length = float(np.linalg.norm(np.asarray(end) - start))
        count = max(1, math.ceil(length / step))
        points = [np.asarray(start) + (np.asarray(end) - start) * (i / count) for i in range(1, count + 1)]
        return [pose(p, q) for p in points], points

    def _vessel_injured(self, first):
        """A vessel wall failure shows in an accepted outcome of this line; the operator stops the stroke."""
        for row in self.live.rows[first:]:
            if any(e.get('kind') in ('cusa_spared_failure', 'vessel_injury') for e in row['events']):
                self.vessel_injury = row['index']
                return True
        return False

    def _clear_assistant(self, direction):
        d = np.asarray(direction, dtype=float)
        tilt = math.degrees(math.acos(min(1., -d[2] / np.linalg.norm(d))))
        if self.assistant is not None and tilt > ASSISTANT_CLEAR_TILT_DEG:
            park_assistant_far(self.live, self.assistant, aspirator=self)

    def skip(self, what, error, **detail):
        """Record work given up after a refusal; back the aspirator out so the next item starts clear."""
        self.skipped = getattr(self, 'skipped', [])
        self.skipped.append({'what': what, 'actionNumber': self.live.rows[-1]['index'] if self.live.rows else None,
                             'reason': str(error).split(': ', 1)[-1][:160], **detail})
        if self.mounted is not None:
            self.leave('Withdraw the aspirator after the refused ' + what)

    def mount(self, direction, origin=None):
        from host_resection_plan import tool_quaternion
        self._clear_assistant(direction)
        hand = self.hand
        exterior, h = self.exterior(direction, origin), self.h_point(direction, origin)
        q = tool_quaternion(direction)
        if hand.slot['instrument'] != 'cusa' or not self.live.view['slots'][hand.side]['inserted']:
            if hand.slot['instrument'] != 'cusa':
                self.live.step('Select cusa', {'slot': hand.side, 'operation': 'exchange', 'duration': .1, 'instrument': 'cusa'})
            hand.action('Mount the aspirator outside the head on the planned line', 'place',
                        path=[pose(hand.slot['position'], hand.slot['quaternion']), pose(exterior, q)], parameters=self.params)
        outcome = self._guarded(hand.action, 'Bring the idle aspirator down the line to above the cortex', 'move',
                                max(.4, float(np.linalg.norm(h - exterior)) / 25.), path=[pose(h, q)],
                                allowed_partial=COLLISION_PARTIALS)
        if outcome['status'] != 'accepted':
            self.crossings.append({'actionNumber': self.live.rows[-1]['index'], 'where': 'descent to above the cortex',
                                   'reason': str(outcome.get('reasonCode') or outcome.get('reason'))})
            if self.assistant is not None:
                park_assistant_far(self.live, self.assistant)
            hand.action('Bring the idle aspirator down the line to above the cortex (after clearing the other hand)',
                        'move', max(.4, float(np.linalg.norm(h - np.asarray(hand.slot['position']))) / 25.), path=[pose(h, q)])
        self.mounted = list(direction)
        self.mounted_origin = None if origin is None else list(origin)

    def reorient(self, direction, origin=None):
        """Change orientation only above the cortex; leave and re-enter if the swept shaft is not clear."""
        from host_resection_plan import swept_directions, tool_quaternion
        self._clear_assistant(direction)
        if self.mounted is None:  # Parking the assistant needed the aspirator out of the field.
            self.mount(direction, origin)
            return
        old = np.asarray(self.mounted)
        start = np.asarray(self.hand.slot['position'])
        end = self.h_point(direction, origin)
        count = 8
        ok = all(self.clearance.clear((1 - t) * start + t * end, axis, start=0.)
                 for t, axis in zip(np.linspace(0., 1., count + 1)[1:], swept_directions(old, direction, count)))
        if not ok:
            self.leave()
            self.mount(direction, origin)
            return
        outcome = self._guarded(self.hand.action, 'Turn the aspirator above the cortex onto the next line', 'move',
                                max(.3, float(np.linalg.norm(end - start)) / 10.), path=[pose(end, tool_quaternion(direction))],
                                allowed_partial=COLLISION_PARTIALS)
        if outcome is not None and outcome['status'] == 'accepted':
            self.mounted = list(direction)
            self.mounted_origin = None if origin is None else list(origin)
            return
        # Hands crossed: stop where the engine left the tool, back out along the mounted axis, clear the
        # other hand, then enter on the new line from outside.
        self.hands_crossed(outcome, 'turn above the cortex')
        self.mount(direction, origin)

    def _guarded(self, act, *args, **kwargs):
        """Submit one motion; a tool collision (partial or refused) comes back as its outcome instead of raising."""
        try:
            return act(*args, **kwargs)
        except ValueError as error:
            if 'TOOL_COLLISION' not in str(error):
                raise
            return {'status': 'rejected', 'reason': str(error).split(': ', 1)[-1], 'events': []}

    def hands_crossed(self, outcome, where):
        """Stop fragmentation, back out to above the cortex with suction only, leave, clear the other hand."""
        from host_resection_plan import tool_quaternion
        reason = (outcome or {}).get('reasonCode') or (outcome or {}).get('reason') or 'TOOL_COLLISION'
        self.crossings.append({'actionNumber': self.live.rows[-1]['index'], 'where': where, 'reason': str(reason)})
        if self.mounted is not None:
            hand = self.hand
            if self.live.view['slots'][hand.side]['active']:
                hand.action('Stop ultrasonic aspiration after meeting the other hand', 'deactivate')
            d = np.asarray(self.mounted, dtype=float)
            h = self.h_point(d, getattr(self, 'mounted_origin', None))
            tip = np.asarray(hand.slot['position'])
            if np.linalg.norm(tip - h) > .05:
                try:
                    hand.action('Back out to above the cortex with suction only', 'apply',
                                max(.4, float(np.linalg.norm(tip - h)) / 15.), path=[pose(h, tool_quaternion(d))],
                                parameters=SUCTION_MODE, allowed_partial=SUCTION_PARTIALS)
                except ValueError as error:
                    self.crossings[-1]['suctionBackout'] = str(error).split(': ', 1)[-1][:120]
        self.leave('Back the aspirator out along its axis after meeting the other hand')
        if self.assistant is not None:
            park_assistant_far(self.live, self.assistant, aspirator=self)

    def leave(self, label='Withdraw the aspirator along the line to the exterior'):
        if self.mounted is None:
            return
        from host_resection_plan import tool_quaternion
        d = np.asarray(self.mounted)
        hand = self.hand
        tip = np.asarray(hand.slot['position'])
        exterior = self.exterior(d, getattr(self, 'mounted_origin', None))
        if self.live.view['slots'][hand.side]['active']:
            hand.action('Stop ultrasonic aspiration', 'deactivate')
        q = tool_quaternion(d)
        height = max(hand.clearance, exterior[2])
        path = [pose(exterior, q), pose([*hand.parking[:2], height], DOWN), pose(hand.parking, DOWN)]
        outcome = self._guarded(hand.action, label, 'withdraw', max(.5, float(np.linalg.norm(exterior - tip)) / 25.),
                                path=path, allowed_partial=COLLISION_PARTIALS)
        if outcome['status'] != 'accepted':
            # One retry after clearing the other hand; a second failure stops the run with its cause.
            if self.assistant is not None:
                park_assistant_far(self.live, self.assistant)
            hand.action(label + ' (retry after clearing the other hand)', 'withdraw',
                        max(.5, float(np.linalg.norm(exterior - np.asarray(hand.slot['position']))) / 25.), path=path)
        self.mounted = None

    def run(self, row, label):
        """One line; meeting the other hand is a hands-crossed re-entry, retried once, then recorded and skipped."""
        for attempt in range(2):
            try:
                return self._run(row, label)
            except ValueError as error:
                if 'TOOL_COLLISION' not in str(error):
                    raise
                self.hands_crossed({'reason': str(error).split(': ', 1)[-1]}, 'line ' + label)
        self.skip('line after a second hands-crossed meeting', 'TOOL_COLLISION', tiltDeg=row.get('tiltDeg'),
                  azimuthRad=row.get('azimuthRad'))
        return {'line': row, 'status': 'hands-crossed'}

    def _run(self, row, label):
        """One line: turn above the cortex, descend with the tip running, retrace to above the cortex."""
        from host_rehearsal_actions import _active
        d = np.asarray(row['direction'])
        origin = row.get('origin')
        h, end = self.h_point(d, origin), np.asarray(row['end'])
        if not self.clearance.clear(h, d, start=0.):
            return {'line': row, 'status': 'shaft-clearance'}
        if self.mounted is None:
            self.mount(d, origin)
        elif not np.allclose(self.mounted, d) or np.linalg.norm(np.asarray(self.hand.slot['position']) - h) > 1e-6:
            self.reorient(d, origin)
        poses, points = self._pose_path(h, end, d)
        works = []
        previous = h
        for point in points:
            works.append(self.work(previous, point) / EXPECTED_RELATIVE_RATE)
            previous = point
        # Near a vessel estimate the tip runs at the profile's sparing amplitude, where vessel
        # walls take no ultrasonic dose; elsewhere at full amplitude.
        from host_rehearsal_actions import _aspirator_settings
        sparing = [self.plan.vessel_near(point) for point in points]
        reached, index = 1, 0
        first = len(self.live.rows)
        while index < len(poses):
            end_group = index
            while end_group < len(poses) and sparing[end_group] == sparing[index]:
                end_group += 1
            params = _aspirator_settings(self.live, .4) if sparing[index] else self.params
            start = pose(self.hand.slot['position'], self.hand.slot['quaternion'])
            got = _active(self.hand, label + (' at sparing amplitude near a vessel estimate' if sparing[index] else ''),
                          [start] + poses[index:end_group], [0.] + works[index:end_group], params, self.counts,
                          max_seconds=25., max_poses=40)
            reached = index + got
            if got < end_group - index + 1 or self._vessel_injured(first):
                break
            index = end_group
        tip = np.asarray(self.hand.slot['position'])
        self.mark(h, tip)
        back, _ = self._pose_path(tip, h, d)
        if np.linalg.norm(tip - h) > .05:
            # Retrace with the tip running, at the sparing amplitude where the line passes a vessel estimate.
            back_points = [np.asarray(item['position']) for item in back]
            flags = [self.plan.vessel_near(point) for point in back_points]
            # Operator v2: a tip that cannot retrace at the vessel-sparing amplitude is not dwelled at that
            # amplitude (no tissue yields to it, so the recorded exit dwell never ends); aspiration is stopped
            # and the aspirator withdrawn idle along its line, any new tip contact recorded by the engine.
            v2 = getattr(self.plan, 'strategy', None) == STRATEGY_V2
            index = 0
            while index < len(back):
                end_group = index
                while end_group < len(back) and flags[end_group] == flags[index]:
                    end_group += 1
                params = _aspirator_settings(self.live, .4) if flags[index] else self.params
                got = _active(self.hand, 'Retrace the line to above the cortex with the tip running'
                              + (' at sparing amplitude' if flags[index] else ''),
                              [pose(self.hand.slot['position'], self.hand.slot['quaternion'])] + back[index:end_group],
                              [0.] * (end_group - index + 1), params, self.counts, max_seconds=25., max_poses=40,
                              entering=v2 and flags[index])
                if v2 and flags[index] and got < end_group - index + 1:
                    stalled = {'tipMm': np.round(self.hand.slot['position'], 2).tolist(),
                               'actionNumber': self.live.rows[-1]['index']}
                    self.leave('Stop aspiration and withdraw the aspirator idle along the line: the tip did not '
                               'retrace at the vessel-sparing amplitude')
                    self.retrace_stalls = getattr(self, 'retrace_stalls', []) + [stalled]
                    break
                index = end_group
            self._vessel_injured(first)
        after = self.live.view['metrics']
        entry = {'line': {k: row[k] for k in ('tiltDeg', 'azimuthRad', 'endS') if k in row}, 'status': 'worked',
                 'reachedPoses': int(reached), 'plannedPoses': len(poses) + 1,
                 'tipDepthTableMm': float(tip[2]), 'tipMm': tip.tolist(), 'actionNumber': self.live.rows[-1]['index']}
        if self.mounted is None and getattr(self, 'retrace_stalls', None) and \
                self.retrace_stalls[-1]['actionNumber'] >= first:
            entry['retraceStalledWithdrawnIdle'] = self.retrace_stalls[-1]
        self.log.append(entry)
        return entry


# ---------------------------------------------------------------------------
# Registration, probing along a line and the stage loop
# ---------------------------------------------------------------------------

def assess(live, hand, decision, reason, note):
    live.step({'continue': 'Continue', 'stop': 'Stop', 'pause': 'Pause', 'redirect': 'Redirect'}[decision]
              + ' resection: ' + reason.replace('-', ' '),
              {'slot': hand.side, 'operation': 'assessResection', 'duration': 0,
               'assessment': {'decision': decision, 'reason': reason, 'note': note[:320]}})


def observed_sag(live, hand, centre):
    """Median descent of visible unresected cortex near the corticotomy from the preoperative cortical top."""
    from host_rehearsal_actions import _survey
    from host_resection_plan import PreoperativeAnatomy
    survey = _survey(live, hand, centre, opening=True)
    anatomy = PreoperativeAnatomy(live.scene)
    scene = live.scene
    rows = []
    for i, j, k in survey['columns']:
        if k is None or not np.isfinite(anatomy.cerebral_top[i, j]):
            continue
        x, y = scene.affine[0, 3] + i * scene.spacing[0], scene.affine[1, 3] + j * scene.spacing[1]
        radial = math.hypot(x - centre[0], y - centre[1])
        if 5. <= radial <= 10.:
            rows.append((radial, scene.affine[2, 3] + k * scene.spacing[2], anatomy.cerebral_top[i, j]))
    if not rows:
        raise ValueError('No visible cortex near the corticotomy to measure surface sag')
    observed = np.array([z for _, z, _ in rows])
    preop = np.array([t for _, _, t in rows])
    sag = float(np.median(preop - observed))
    surface = float(np.median(observed)) + .5 * scene.spacing[2]
    return {'sagMm': sag, 'surfaceTableZ': surface, 'columns': len(rows),
            'inspection': survey['actionNumber'] if 'actionNumber' in survey else live.rows[-1]['index']}


def _line_tool(live, hand, instrument, direction, tip, label, *, parameters=None):
    """Mount a thin instrument on a line outside the head and bring it to ``tip`` through the opened line."""
    from host_resection_plan import EXTERIOR_Z, line_point, tool_quaternion
    d = np.asarray(direction, dtype=float)
    q = tool_quaternion(d)
    exterior = line_point(np.asarray(tip), d, EXTERIOR_Z)
    if hand.slot['instrument'] != instrument:
        live.step('Select ' + instrument, {'slot': hand.side, 'operation': 'exchange', 'duration': .1, 'instrument': instrument})
    hand.action('Mount ' + instrument + ' outside the head on the line', 'place',
                path=[pose(hand.slot['position'], hand.slot['quaternion']), pose(exterior, q)], parameters=parameters)
    try:
        # A retained-tissue or shaft contact stops the tool where the engine leaves it; it reads from there.
        hand.action(label, 'move', max(.5, float(np.linalg.norm(exterior - tip)) / 25.), path=[pose(tip, q)],
                    allowed_partial=LINE_TOOL_PARTIALS)
    except ValueError as error:
        live.rows[-1].setdefault('lineToolRefusals', []).append(str(error)[-160:])
        _line_withdraw(hand, exterior, q, 'Withdraw ' + instrument + ' after a refused descent')
        return None, q
    return exterior, q


def _line_withdraw(hand, exterior, q, label):
    tip = np.asarray(hand.slot['position'])
    height = max(hand.clearance, exterior[2])
    hand.action(label, 'withdraw', max(.5, float(np.linalg.norm(exterior - tip)) / 25.),
                path=[pose(exterior, q), pose([*hand.parking[:2], height], DOWN), pose(hand.parking, DOWN)])


def navigate_on_line(live, hand, direction, tip):
    before = live.view['operatorObservationV1']['navigation']
    previous = before['observationIndex'] if before else None
    exterior, q = _line_tool(live, hand, 'navigation_pointer', direction, tip,
                             'Bring the tracked pointer down the opened line to the cavity')
    if exterior is None:
        return None
    hand.action('Read the registered preoperative image at the pointer', 'inspect')
    reading = live.view['operatorObservationV1']['navigation']
    _line_withdraw(hand, exterior, q, 'Withdraw the tracked pointer along the line')
    if not reading or reading['observationIndex'] == previous:
        return None
    return reading


def probe_on_line(live, hand, direction, tip, *, advance=4., step=.5):
    """Advance the subcortical probe along the line from ``tip`` until fresh electrode contact."""
    from host_resection_plan import tool_quaternion
    settings = {'amplitudeMa': 1., 'frequencyHz': 400., 'pulseWidthUs': 500.}  # assumed-research (as the host operator)
    d = np.asarray(direction, dtype=float) / np.linalg.norm(direction)
    previous = live.view['operatorObservationV1']['mapping'].get('subcortical')
    prior = previous.get('observationIndex') if previous else None
    exterior, q = _line_tool(live, hand, 'subcortical_probe', d, tip, 'Bring the subcortical probe down the opened line')
    if exterior is None:
        return None
    row = None
    # Advance only while stimulating: an energized probe step meets the wall as a contact, not a blunt push.
    for s in np.arange(step, advance + 1e-9, step):
        try:
            hand.action('Stimulate the cavity wall along the line at first electrode contact', 'apply', .35,
                        at=np.asarray(tip) + s * d, orientation=q, parameters=settings, allowed_partial=LINE_TOOL_PARTIALS)
        except ValueError as error:
            live.rows[-1].setdefault('lineToolRefusals', []).append(str(error)[-160:])
            break
        current = live.view['operatorObservationV1']['mapping'].get('subcortical')
        if current and current['observationIndex'] != prior and current.get('contactDetected'):
            row = current
            break
    _line_withdraw(hand, exterior, q, 'Withdraw the subcortical probe along the line')
    return row


def preoperative_index(plan, point):
    """Preoperative grid index of a point in the sagged current table frame, or None outside the grid.

    The plan shifted its masks down by ``plan.sag_cells`` cells; that shift is
    converted to millimetres with the grid spacing before it is undone.
    """
    lifted = np.asarray(point, dtype=float) + [0., 0., plan.sag_cells * float(plan.scene.spacing[2])]
    index = np.rint(plan.scene.inverse[:3, :3] @ lifted + plan.scene.inverse[:3, 3]).astype(int)
    if np.any(index < 0) or np.any(index >= plan.scene.shape):
        return None
    return tuple(int(n) for n in index)


def tract_estimate(plan, reading):
    """Operator's distance from the registered probe point to tract estimate outside the contoured lesion."""
    if not reading or reading.get('imageAssociation') != 'registered-preoperative' or reading.get('position') is None:
        return None, None
    point = np.asarray(reading['position'])  # The table-frame view already holds the registered image point.
    index = np.rint(plan.scene.inverse[:3, :3] @ point + plan.scene.inverse[:3, 3]).astype(int)
    if np.any(index < 0) or np.any(index >= plan.scene.shape):
        return None, None
    nearest = min(((t['estimatedDistanceMm'], t['regionName']) for t in reading.get('tracts', ())
                   if t.get('estimatedDistanceMm') is not None), default=(None, None))
    return float(plan.d_tract[tuple(index)]), nearest


# assumed-research: visible return in the 5 s stage look (mm3) that, with pools beyond suction reach,
# is treated as bleeding the operator cannot control while debulking (4 mm3/s); slower ooze is
# aspirated by the running tip and controlled at the end.
UNCONTROLLED_RETURN_MM3 = 20.
# Stages: tilt rings worked in each stage (degrees). Stage 1 opens the corridor and lesion roof;
# stage 2 debulks the central core. Later stages are target-driven extent stages (extent_stages).
STAGES = ((0., 7.), (14.,))
# assumed-research: stage 1 works only this far below the lesion roof (mm), opening the corridor.
CORRIDOR_STAGE_DEPTH_MM = 6.


def _state(live):
    for row in reversed(live.rows):
        if 'resectionState' in row:
            state = row['resectionState']
            adopt = getattr(live, 'adopt_strategy', None)
            if adopt is not None and 'strategy' not in state:
                # A run that adopts operator v2 at a recorded checkpoint works on a copy: the parent's rows keep
                # their recorded state, and the copy is saved on the first new row.
                state = adopt_strategy(state, adopt, live.rows[-1]['index'])
            return state
    return None


def _save_state(live, state, aspirator=None):
    if aspirator is not None:
        state['handsCrossedReentries'] = state.get('handsCrossedReentries', []) + [
            c for c in aspirator.crossings if c not in state.get('handsCrossedReentries', [])]
        state['skippedWork'] = state.get('skippedWork', []) + [
            c for c in getattr(aspirator, 'skipped', []) if c not in state.get('skippedWork', [])]
        state['unreachablePools'] = sorted(unreachable_registry(aspirator).values(), key=lambda row: row['column'])
        state['sweptTunnelLines'] = sorted([list(k[:2]) + [None if k[2] is None else list(k[2])]
                                            for k in swept_line_registry(aspirator)], key=str)
    live.rows[-1]['resectionState'] = state


def _window_note(window, name):
    """A recorded window in words: its gross gain when measured, and how much of the footprint was seen."""
    seen = window.get('footprintSeenFraction')
    seen = f" ({min(seen):.2f} of the footprint seen)" if seen else ''
    if window.get('inspection') is not None:
        name = f"{name} (action {window['inspection']})"
    if window.get('grossGainMm3') is None and window.get('visibleGainMm3') is None:
        return f'{name}: no liquid measured{seen}.'
    gain = window.get('grossGainMm3', window.get('visibleGainMm3'))
    return f"{name} {gain:.2f} mm3 gross gain in {window['endElapsedSeconds'] - window['startElapsedSeconds']:.0f} s{seen}."


def stage_progress(state, number):
    """How far an extent stage got, read from the saved state (works for checkpoints of earlier drivers)."""
    if number in state.get('completedStages', ()):
        return 'completed'
    if any(row.get('stage') == number for row in state.get('fieldControl', ())):
        return 'field-controlled'
    if any(line.get('stage') == number for line in state.get('lines', ())):
        return 'lines-worked'
    return 'not-started'


def _rebuild(live, right, state, left=None):
    plan = StagedPlan(live, np.asarray(state['surfaceMm']), state['sagMm'])
    plan.strategy = (state.get('strategy') or {}).get('operator', 'pivot-fan-v1')
    aspirator = Aspirator(live, right, plan)
    aspirator.assistant = left
    aspirator.lines = state['lines']
    aspirator.unreachable = {tuple(row['column']): row for row in state.get('unreachablePools', ())}
    aspirator.swept_lines = {(a, b, None if o is None else tuple(o)) for a, b, o in state.get('sweptTunnelLines', ())}
    for line in state['lines']:
        aspirator.mark(aspirator.h_point(line['direction'], line.get('origin')), np.asarray(line['tipMm']))
    return plan, aspirator


# Outcomes of a motion that met the other hand: handled as a hands-crossed re-entry, never fatal on first meeting.
COLLISION_PARTIALS = ('TOOL_COLLISION',)
# The scrub-side assistant pose (70 mm lateral) clears the 184 mm handpiece up to this tilt (44 mm sweep at 14 degrees).
ASSISTANT_CLEAR_TILT_DEG = 14.
# Beyond the reach of the aspirator's 184 mm handpiece on any line through the corticotomy (as _treat).
ASSISTANT_FAR_MM = (0., -260., 140.)


def park_assistant_far(live, left, *, aspirator=None):
    """Move the idle assistant instrument out of the tilted aspirator's handpiece sweep.

    If the move meets the mounted aspirator, the aspirator leaves along its axis
    and the park is tried once more; a second refusal stops the run with its cause.
    """
    far = list(ASSISTANT_FAR_MM)
    for attempt in range(2):
        tip = np.asarray(left.slot['position'])
        if np.linalg.norm(tip - far) <= .1:
            break
        try:
            left.action('Park the idle assistant instrument clear of the tilted aspirator', 'withdraw', 1.5,
                        path=[pose([tip[0], tip[1], max(tip[2], 140.)], left.slot['quaternion']),
                              pose([tip[0], -260., 140.], DOWN), pose(far, DOWN)])
            break
        except ValueError as error:
            if attempt or 'TOOL_COLLISION' not in str(error) or aspirator is None or aspirator.mounted is None:
                raise
            aspirator.crossings.append({'actionNumber': live.rows[-1]['index'], 'where': 'parking the assistant',
                                        'reason': str(error).split(': ', 1)[-1][:120]})
            aspirator.leave('Withdraw the aspirator so the assistant can park')
    left.parking = far


def run_stage(live, left, right, plan, aspirator, state, number, tilts, *, max_depth=None):
    rows = [row for tilt in tilts for row in plan.fan(tilt, max_depth=max_depth, closed=state['closedSectors'])]
    rows.sort(key=lambda row: (row['tiltDeg'], row['azimuthRad']))
    if number == 1:
        rows = plan.neck_lines() + rows
    if max(tilts) > ASSISTANT_CLEAR_TILT_DEG:
        park_assistant_far(live, left)
    label = ('Open the corridor and the lesion roof along the planned line' if number == 1 else
             f'Debulk stage {number} of the lesion along the planned line')
    worked = []
    for row in rows:
        if getattr(aspirator, 'vessel_injury', None) is not None:
            break
        entry = aspirator.run(row, label)
        if entry['status'] == 'worked':
            tip = np.asarray(entry['tipMm'])  # The deepest accepted tip of the line, before its retrace.
            line = {'direction': row['direction'], 'origin': row.get('origin'), 'tipMm': tip.tolist(), 'tiltDeg': row['tiltDeg'],
                    'azimuthRad': row['azimuthRad'], 'stage': number,
                    'reachedFraction': entry['reachedPoses'] / entry['plannedPoses']}
            state['lines'].append(line)
            worked.append(line)
    aspirator.leave('Withdraw the aspirator along the line after the stage')
    return worked


def review_stage(live, left, right, plan, state, number, worked, aspirator=None):
    """Inspect, irrigate and suction, then a navigation reading and a subcortical estimate toward the nearest tract."""
    centre = plan.pivot
    from host_rehearsal_actions import _return_assistant
    _return_assistant(live, left)
    removed, unreachable = suction_field(live, left, centre, radius=WIDE_FIELD_MM, label='cavity',
                                         aspirator=aspirator)
    window = observe_window(live, right, centre, radius=WIDE_FIELD_MM, seconds=5.)
    # The wall toward the nearest estimated tract outside the lesion: the worked line whose end lies closest.
    best = None
    for line in worked:
        index = preoperative_index(plan, line['tipMm'])
        if index is None:
            continue
        distance = float(plan.d_tract[index])
        if best is None or distance < best[0]:
            best = (distance, line)
    review = {'stage': number, 'linesWorked': len(worked), 'suction': {'visibleFluidRemovedMm3': removed,
              'unreachablePools': [list(ij) for ij in unreachable]},
              'window': {k: v for k, v in window.items() if not k.startswith('_')}}
    if best is None:
        state['reviews'].append(review)
        return review, None
    line = best[1]
    d = np.asarray(line['direction'])
    tip = np.asarray(line['tipMm']) - 1. * d / np.linalg.norm(d)
    navigation = navigate_on_line(live, right, d, tip) or {}
    probe = probe_on_line(live, right, d, tip)
    distance, nearest = tract_estimate(plan, probe)
    review.update(navigation={'imageRegion': navigation.get('imageRegion'),
                              'distanceToPlannedTumourMm': navigation.get('distanceToPlannedTumourMm'),
                              'reportedImageTableMm': navigation.get('reportedImageRasMm')},
                  probe={'contactDetected': bool(probe and probe.get('contactDetected')),
                         'imageAssociation': probe.get('imageAssociation') if probe else None,
                         'registeredPositionTableMm': probe.get('position') if probe else None,
                         'engineNearestTractMm': nearest[0] if nearest else None,
                         'engineNearestTract': nearest[1] if nearest else None,
                         'estimatedDistanceOutsideLesionMm': distance, 'stopBandMm': STOP_BAND_MM,
                         'sectorAzimuthRad': line['azimuthRad'], 'lineTiltDeg': line['tiltDeg']})
    state['reviews'].append(review)
    return review, line


def staged_resection(live, left, right):
    """Stages after the corridor: debulk outward, review after each, stop on the declared rules."""
    state = _state(live)
    plan, aspirator = _rebuild(live, right, state, left)
    stop = None
    v2 = plan.strategy == STRATEGY_V2
    for number, tilts in enumerate(STAGES, 1):
        if number in state['completedStages']:
            continue
        if v2 and number > 1:
            # Operator v2 replaces the pivot-fan core stage with independent lines from the extent stages on.
            state.setdefault('skippedStages', []).append({'stage': number, 'reason': 'pivot-fan core stage replaced '
                                                          'by independent lines (operator v2)'})
            state['completedStages'].append(number)
            continue
        worked = run_stage(live, left, right, plan, aspirator, state, number, tilts,
                           max_depth=(plan.roof_z - CORRIDOR_STAGE_DEPTH_MM) if number == 1 else None)
        if getattr(aspirator, 'vessel_injury', None) is not None:
            state['vesselInjuryAction'] = aspirator.vessel_injury
        review, line = review_stage(live, left, right, plan, state, number, worked, aspirator)
        state['completedStages'].append(number)
        probe = review.get('probe') or {}
        distance = probe.get('estimatedDistanceOutsideLesionMm')
        window = review['window']
        note = (f"Stage {number}: {len(worked)} lines. Nearest tract estimate outside the lesion "
                f"{'unknown' if distance is None else f'{distance:.1f} mm'} at the {probe.get('lineTiltDeg', 0):.0f} degree wall; "
                f"band {STOP_BAND_MM:g} mm. " + _window_note(window, 'Visible return') + " "
                "Function, residual and shift remain unknown.")
        if distance is not None and distance <= STOP_BAND_MM:
            state['closedSectors'].append(probe['sectorAzimuthRad'])
        gain = window['visibleGainMm3']
        if state.get('vesselInjuryAction') is not None:
            stop = ('vascular-risk', note + f" A vessel wall failed under the aspirator at action {state['vesselInjuryAction']}.")
        elif gain is not None and gain >= UNCONTROLLED_RETURN_MM3 and review['suction']['unreachablePools']:
            stop = ('uncontrolled-bleeding', note + ' Brisk return refills the bed beyond suction reach.')
        elif len(state['closedSectors']) >= 3:
            stop = ('functional-risk', note + ' Three wall sectors reached the tract stop band.')
        if stop is None:
            assess(live, right, 'continue', 'planned-accessible-tissue', note)
        _save_state(live, state, locals().get('aspirator'))
        live.save(f'resection-stage-{number}')
        if stop is not None:
            break
    if stop is None:
        stop = (extent_stages_v2 if v2 else extent_stages)(live, left, right, plan, aspirator, state)
    state['stop'] = {'reason': stop[0], 'note': stop[1]}
    assess(live, right, 'stop', stop[0], stop[1])
    _save_state(live, state, locals().get('aspirator'))
    return state


# ---------------------------------------------------------------------------
# Extent stages: target the uncovered planned extent through a widened corticotomy
# ---------------------------------------------------------------------------

# assumed-research: line origins on a disc of this radius at the pivot depth (mm), and the
# corridor cone radius admitted through cortex above the lesion in these stages (mm).
EXTENT_NECK_RADIUS_MM = 3.
EXTENT_CORRIDOR_MM = 6.
# assumed-research: after the first extent stage the corticotomy is widened for lateral access:
# origins on a 5 mm disc and an 8 mm cone through cortex and white matter above the lesion.
WIDENED_NECK_RADIUS_MM = 5.
WIDENED_CORRIDOR_MM = 8.
# Target sampling spacing (mm) over the uncovered planned extent.
EXTENT_TARGET_SPACING_MM = 2.
# A line is worked only if it would open at least this much of the planned extent (mm3, assumed-research).
EXTENT_MIN_GAIN_MM3 = 12.
# Declared budget: lines per extent stage and extent stages per operation (a time budget, not a stop rule).
# Extent stages are numbered from 3; the budget counts them all, those already recorded included.
EXTENT_LINES_PER_STAGE = 18
EXTENT_STAGE_LIMIT = 14
# assumed-research: corticotomy extensions within the planned entry zone, applied in order when no straight
# line opens EXTENT_MIN_GAIN_MM3 while more than EXTEND_WHEN_REMAINING of the planned extent is left:
# (corridor cone radius through cortex above the lesion, line-origin disc radius), mm.
CORTICOTOMY_EXTENSIONS_MM = ((10., 7.), (12., 9.))
EXTEND_WHEN_REMAINING = .5
# Clearance kept between an extended corridor and the edge of the dural opening (mm, assumed-research).
ENTRY_ZONE_MARGIN_MM = 1.


class WallBudgetSpent(Exception):
    """The declared engine wall-time budget ended; the run stops at its last saved stage checkpoint."""


def check_wall_budget(live, where):
    from time import perf_counter
    deadline = getattr(live, 'wall_deadline', None)
    if deadline is not None and perf_counter() > deadline:
        raise WallBudgetSpent(f'before {where} at action {live.rows[-1]["index"]}')


def _engine(live):
    """The in-process engine of a direct run, for the debrief ledger only (never for operator decisions)."""
    return getattr(live, 'engine', None)


def debrief_ledger(live, plan):
    """Hidden-truth and ledger quantities for the debrief. Never read by the operator's decisions."""
    view = live.view
    metrics = view['metrics']
    row = {'actionNumber': live.rows[-1]['index'], 'simulatedSeconds': metrics['elapsedSeconds'],
           'tumourRemovedMm3': metrics.get('targetRemovedMm3'), 'tumourTotalMm3': None,
           'nonTargetRemovedMm3': metrics.get('nonTargetRemovedMm3'),
           'bloodLossMm3': metrics.get('bloodLossMm3'), 'depositedBloodMm3': metrics.get('depositedBloodMm3'),
           'vesselEncounters': metrics.get('vesselEncounters'),
           'openVesselWoundsByKind': metrics.get('openVesselWoundsByKind'),
           'oozingTumourCells': metrics.get('oozingTumourCells'),
           'injury': {k: v for k, v in metrics.items() if 'njury' in k}}
    engine = _engine(live)
    if engine is None:
        row['ledger'] = 'UNKNOWN: bridge run, no in-process engine for the debrief ledger'
        return row
    scene = engine.scene
    target = {r['id'] for r in scene.regions if engine.by_label[r['id']].get('target')}
    labels = scene.labels.ravel()
    row['tumourTotalMm3'] = float(np.isin(labels, list(target)).sum()) * float(scene.voxel_mm3)
    removed = np.asarray(engine.state['removed'], dtype=np.int64)
    extent = plan.extent.ravel()
    row['plannedExtentMm3'] = float(extent.sum()) * float(scene.voxel_mm3)
    row['plannedExtentRemovedMm3'] = float(extent[removed].sum()) * float(scene.voxel_mm3)
    row['nonTargetByRegionMm3'] = {name: value for name, value in sorted(metrics['removedByLabelMm3'].items())
                                   if not any(engine.by_label[t]['name'] == name for t in target)}
    from resectionlab.surgical_functional_mapping import membership_harm
    try:
        harm = membership_harm(engine)
        row['tractMembershipRemoval'] = {
            'provenance': 'estimated', 'function': 'UNKNOWN',
            'meaning': 'Removal of tract-estimate membership cells; inside-lesion cells count as tract-membership '
                       'removal, not as known function.',
            'tracts': {name: {k: t[k] for k in ('regionName', 'family', 'removedMm3', 'insideTargetMm3',
                                                 'outsideTargetMm3')}
                       for name, t in harm['tracts'].items() if t['removedMm3'] > 0}}
    except ValueError as error:
        row['tractMembershipRemoval'] = {'status': 'UNKNOWN', 'reason': str(error)[:160]}
    bleeding = engine.state.get('vesselBleedingV1') or {}
    row['vesselWounds'] = len(bleeding.get('wounds', {}))
    row['fluid'] = fluid_ledger(live)
    debrief = getattr(live, 'removal_debrief', None)
    if debrief is not None:
        row['removalDebriefTotals'] = {k: round(v, 3) if isinstance(v, float) else v
                                       for k, v in debrief.totals.items()}
    from resectionlab import surgical_removal_field as removal_field
    if removal_field.enabled(engine):
        metrics_field = removal_field.metrics(engine)
        row['removalField'] = {k: metrics_field[k] for k in (
            'removalFieldV1RemovedMm3', 'removalFieldV1PartialCells', 'removalFieldV1PartialRemovedMm3',
            'removalFieldV1TargetRemovedMm3', 'removalFieldV1NonTargetRemovedMm3', 'removalFieldV1RemovedByLabelMm3',
            'removalFieldV1RemovedByTractMm3')}
    return row


def fluid_ledger(live):
    """Liquid, per-body level and blood share, and the bleeding ledger, for the debrief only (hidden truth)."""
    metrics = live.view['metrics']
    row = {'actionNumber': live.rows[-1]['index'], 'simulatedSeconds': metrics['elapsedSeconds'],
           **{k: metrics.get(k) for k in ('fluidPresentMm3', 'fluidRemovedMm3', 'fluidEscapedMm3', 'fluidAddedMm3',
                                          'bloodLossMm3', 'depositedBloodMm3')}}
    engine = _engine(live)
    if engine is None:
        return row
    clock = engine.state.get('worldClockV2')
    row['worldTicks'] = clock['ticks'] if clock else None
    from resectionlab.surgical_closure_readiness import _ledger
    ledger = _ledger(engine)
    row['bleeding'] = {k: ledger.get(k) for k in ('status', 'activeOozeSites', 'activeOozeAreaMm2', 'rateMm3PerSecond',
                                                  'bloodLossMm3', 'blockedReservoirMm3')}
    row['bleeding']['openVesselWounds'] = len(ledger.get('openVesselWounds') or ())
    law = engine.state.get('fluidLawV2')
    if law is None:
        row['fluidLaw'] = 'revision 1 (no per-body record)'
        return row
    from resectionlab.surgical_fluid_hydrostatic import SCALE
    bodies = sorted(law['bodies'], key=lambda b: (-b['volumeQ'], b['id']))
    volume = sum(b['volumeQ'] for b in bodies)
    blood = sum(b['bloodQ'] for b in bodies)
    row['fluidLaw'] = {
        'bodies': len(bodies), 'heldMm3': volume / SCALE, 'bloodShareOverall': blood / volume if volume else 0.,
        'largest': [{'id': b['id'], 'cells': len(b['cells']), 'volumeMm3': round(b['volumeQ'] / SCALE, 3),
                     'levelMm': b.get('levelMm'), 'subLevelMm': b.get('subLevelMm'),
                     'bloodShare': round(b['bloodQ'] / b['volumeQ'], 4) if b['volumeQ'] else 0.,
                     'bloodInflowMm3PerSecond': b.get('bloodInflowMm3PerSecond')} for b in bodies[:4]],
        'ledgerMm3': {k: law['ledger'][k] / SCALE for k in ('removedQ', 'removedBloodQ', 'spilledQ', 'bloodInQ',
                                                           'irrigantInQ', 'unattributedInQ')}}
    return row


def entry_zone_radius(plan):
    """Largest disc about the pivot that lies inside the opened dura (the planned entry zone), less a margin."""
    scene = plan.scene
    dura = np.asarray(scene.properties['operativeExposureV1']['bodies']['dura']['cells'], dtype=np.int64)
    aperture = np.zeros(scene.shape[:2], dtype=bool)
    aperture.ravel()[np.unique(dura // scene.shape[2])] = True
    i, j = np.indices(scene.shape[:2])
    x = scene.affine[0, 3] + i * scene.spacing[0]
    y = scene.affine[1, 3] + j * scene.spacing[1]
    gap = np.hypot(x - plan.pivot[0], y - plan.pivot[1])
    outside = gap[~aperture]
    return float(outside.min() - .5 * scene.spacing[0] - ENTRY_ZONE_MARGIN_MM) if len(outside) else math.inf


def remaining_targets(plan, aspirator):
    """Uncovered planned extent the tip can reach (inset cells not yet swept), as grid indices."""
    return np.argwhere((plan.inset >= EXTENT_INSET_MM) & ~aspirator.swept)


def all_remaining_sectors_closed(plan, aspirator, closed):
    """True when uncovered extent remains and every part of it lies in a closed azimuth sector."""
    if not closed:
        return False
    picks = remaining_targets(plan, aspirator)
    if not len(picks):
        return False
    points = picks @ plan.scene.affine[:3, :3].T + plan.scene.affine[:3, 3]
    lateral = points[:, :2] - plan.pivot[:2]
    radial = np.hypot(lateral[:, 0], lateral[:, 1])
    if np.any(radial <= 1.):
        return False  # Extent under the pivot belongs to no sector.
    azimuth = np.arctan2(lateral[:, 1], lateral[:, 0])
    inside = np.zeros(len(points), dtype=bool)
    for a in closed:
        inside |= np.abs((azimuth - a + math.pi) % (2 * math.pi) - math.pi) <= SECTOR_HALF_WIDTH_RAD
    return bool(inside.all())
# Between-stage tamponade (s, assumed-research): long enough for pressed ooze faces to stop under the patty law.
STAGE_TAMPONADE_SECONDS = 360.


def _ball_mask_cells(plan, a, b):
    scene = plan.scene
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    lo = np.maximum(np.rint(scene.inverse[:3, :3] @ (np.minimum(a, b) - 2.5) + scene.inverse[:3, 3]).astype(int), 0)
    hi = np.minimum(np.rint(scene.inverse[:3, :3] @ (np.maximum(a, b) + 2.5) + scene.inverse[:3, 3]).astype(int) + 1,
                    scene.shape)
    grid = np.indices(hi - lo).reshape(3, -1).T + lo
    centres = grid @ scene.affine[:3, :3].T + scene.affine[:3, 3]
    ab = b - a
    t = np.clip((centres - a) @ ab / max(ab @ ab, 1e-12), 0., 1.)
    return tuple(grid[np.linalg.norm(centres - (a + t[:, None] * ab), axis=1) <= 2.].T)


def septum_cells(plan, swept):
    """Retained planned-extent cells with swept cavity on both sides within two cells along one axis."""
    retained = plan.extent_now & ~swept
    thin = np.zeros_like(retained)
    for axis in range(3):
        for gap in (1, 2):
            low = np.roll(swept, gap, axis)
            high = np.roll(swept, -1, axis) if gap == 1 else (np.roll(swept, -1, axis) | np.roll(swept, -2, axis))
            thin |= retained & low & high
    return thin


def cavity_shape(plan, swept):
    """Connected components of the operator's swept cavity and the thinnest retained wall inside the extent."""
    from scipy import ndimage
    cavity = swept & (plan.tumour_now | plan.extent_now | (plan.scene.labels > 0))
    _, components = ndimage.label(cavity, structure=np.ones((3, 3, 3), bool))
    thin = septum_cells(plan, swept)
    one = np.zeros_like(thin)
    for axis in range(3):
        one |= plan.extent_now & ~swept & np.roll(swept, 1, axis) & np.roll(swept, -1, axis)
    return {'connectedComponents': int(components), 'septumCellsUnder3': int(thin.sum()),
            'thinnestRetainedWallCells': 1 if one.any() else (2 if thin.any() else 3)}


def extent_candidates(plan, aspirator, closed=(), neck_radius=EXTENT_NECK_RADIUS_MM):
    """Lines from a disc of origins at the pivot depth toward uncovered planned extent, scored by opened extent."""
    scene = plan.scene
    swept = aspirator.swept
    inside = (plan.inset >= EXTENT_INSET_MM) & ~swept
    septum = septum_cells(plan, swept)
    step = max(1, int(round(EXTENT_TARGET_SPACING_MM / scene.spacing[0])))
    picks = np.argwhere(inside)
    picks = picks[(picks[:, 0] % step == 0) & (picks[:, 1] % step == 0) & (picks[:, 2] % step == 0)]
    extra = np.argwhere(septum & (plan.inset >= EXTENT_INSET_MM))
    targets = np.vstack([picks, extra]) if len(extra) else picks
    rows = []
    seen = set()
    for ijk in targets:
        target = scene.affine[:3, :3] @ ijk + scene.affine[:3, 3]
        lateral = target[:2] - plan.pivot[:2]
        radial = float(np.linalg.norm(lateral))
        azimuth = math.atan2(lateral[1], lateral[0]) if radial > 1e-6 else 0.
        if any(abs((azimuth - a + math.pi) % (2 * math.pi) - math.pi) <= SECTOR_HALF_WIDTH_RAD for a in closed):
            continue
        offset = min(neck_radius, radial)
        origin = plan.pivot + (np.array([*(lateral / radial * offset), 0.]) if radial > 1e-6 else 0.)
        direction = target - origin
        key = (round(float(direction[0] / -direction[2]), 2), round(float(direction[1] / -direction[2]), 2),
               round(float(origin[0]), 1), round(float(origin[1]), 1))
        if key in seen or direction[2] >= 0.:
            continue
        seen.add(key)
        row = plan.line_from(origin, direction)
        if row is None or math.degrees(math.acos(-row['direction'][2])) > max(TILT_RINGS_DEG):
            continue
        cells = _ball_mask_cells(plan, aspirator.h_point(row['direction'], row['origin']), row['end'])
        gain = float(np.count_nonzero(plan.extent_now[cells] & ~swept[cells])) * scene.voxel_mm3
        spent = aspirator.tissue[cells] & ~plan.tumour_now[cells] & ~swept[cells]
        corridor = np.zeros_like(spent)
        if getattr(plan, 'corticotomy_accepted', False):
            # Under a recorded corticotomy extension, tissue in the widened cone above the lesion is the
            # decided corticotomy; it is reported, not weighed against the line.
            points = np.column_stack(cells) @ scene.affine[:3, :3].T + scene.affine[:3, 3]
            corridor = spent & (points[:, 2] >= plan.roof_z - EXTENT_INSET_MM - .5) & (
                np.hypot(points[:, 0] - plan.pivot[0], points[:, 1] - plan.pivot[1]) <= plan.corridor_radius)
        cost = float(np.count_nonzero(spent & ~corridor)) * scene.voxel_mm3
        row.update(gainMm3=gain, nonTargetMm3=cost, corticotomyMm3=float(np.count_nonzero(corridor)) * scene.voxel_mm3,
                   radialMm=radial,
                   septum=bool(np.count_nonzero(septum[cells])))
        rows.append((row, cells))
    return rows


def select_extent_lines(plan, aspirator, closed=(), limit=EXTENT_LINES_PER_STAGE, neck_radius=EXTENT_NECK_RADIUS_MM):
    """Greedy: most opened extent per line, thin septa first; septum lines are worked first, then centre-out.

    With ``septa_first`` (the second engine batch) every admissible septum line is chosen and worked before
    any other line; without it the historical +20 mm3 septum bonus applies.
    """
    rows = extent_candidates(plan, aspirator, closed, neck_radius)
    swept = aspirator.swept.copy()
    chosen = []
    septa_first = getattr(plan, 'septa_first', False)
    while rows and len(chosen) < limit:
        best, best_score = None, None
        for index, (row, cells) in enumerate(rows):
            gain = float(np.count_nonzero(plan.extent_now[cells] & ~swept[cells])) * plan.scene.voxel_mm3
            if septa_first:
                score = (bool(row['septum']), gain - 2. * row['nonTargetMm3'])
                admissible = gain >= EXTENT_MIN_GAIN_MM3 and score[1] > 0.
            else:
                score = gain - 2. * row['nonTargetMm3'] + (20. if row['septum'] else 0.)
                admissible = gain >= EXTENT_MIN_GAIN_MM3 and score > 0.
            if admissible and (best_score is None or score > best_score):
                best, best_score = index, score
        if best is None:
            break
        row, cells = rows.pop(best)
        swept[cells] = True
        chosen.append(row)
    if septa_first:
        chosen.sort(key=lambda row: (not row['septum'], row['radialMm'], row['azimuthRad']))
    else:
        chosen.sort(key=lambda row: (row['radialMm'], row['azimuthRad']))
    return chosen


def stage_field_control(live, left, right, plan, aspirator, state, number):
    """Between stages: a matched wet/controlled checkpoint pair around suction and a timed patty tamponade."""
    from host_rehearsal_actions import _return_assistant
    _return_assistant(live, left)
    _save_state(live, state, locals().get('aspirator'))
    live.save(f'stage-{number}-wet')
    suction_field(live, left, plan.pivot, radius=WIDE_FIELD_MM, limit=3, label='cavity', aspirator=aspirator)
    area = min(lining_max(), max(20., cavity_wall_area(aspirator)))
    patty = press_patty(live, right, plan.pivot, area, label='resection bed between stages',
                        seconds=STAGE_TAMPONADE_SECONDS)
    suction_field(live, left, plan.pivot, radius=WIDE_FIELD_MM, limit=3, label='cavity', aspirator=aspirator)
    window = observe_window(live, right, plan.pivot, radius=WIDE_FIELD_MM, seconds=5.)
    record = {'stage': number, 'patty': patty, 'window': {k: v for k, v in window.items() if not k.startswith('_')}}
    state.setdefault('fieldControl', []).append(record)
    _save_state(live, state, locals().get('aspirator'))
    live.save(f'stage-{number}-controlled')
    return record


def _corticotomy(state, number, first):
    """Corridor cone and origin-disc radii in force for an extent stage (mm)."""
    if state.get('corticotomyLevel', 0):
        return tuple(state['corticotomyRadiiMm'])
    return (WIDENED_CORRIDOR_MM, WIDENED_NECK_RADIUS_MM) if number > first else (EXTENT_CORRIDOR_MM,
                                                                                EXTENT_NECK_RADIUS_MM)


def _select_or_extend(live, plan, aspirator, state, number, first):
    """Lines for this stage; when none opens enough extent and most of it is left, extend the corticotomy."""
    while True:
        corridor, neck = _corticotomy(state, number, first)
        plan.corridor_radius = corridor
        plan.corticotomy_accepted = bool(state.get('corticotomyLevel', 0))
        rows = select_extent_lines(plan, aspirator, state['closedSectors'], neck_radius=neck)
        if rows:
            return rows
        level = state.get('corticotomyLevel', 0)
        remaining = float(np.count_nonzero(plan.extent_now & ~aspirator.swept)) * plan.scene.voxel_mm3
        planned = plan.extent_cells * plan.scene.voxel_mm3
        zone = entry_zone_radius(plan)
        if level >= len(CORTICOTOMY_EXTENSIONS_MM) or remaining <= EXTEND_WHEN_REMAINING * planned:
            return []
        wanted = CORTICOTOMY_EXTENSIONS_MM[level]
        reach = min(wanted[0], zone)  # Never beyond the planned entry zone.
        to = [reach, min(wanted[1], reach)]
        decision = {'stage': number, 'actionNumber': live.rows[-1]['index'], 'fromMm': [corridor, neck],
                    'toMm': to, 'requestedMm': list(wanted), 'entryZoneRadiusMm': zone,
                    'operatorRemainingExtentMm3': remaining, 'operatorPlannedExtentMm3': planned,
                    'reason': 'straight-tool access ended with most of the planned extent left; cortex and white '
                              'matter in the widened corridor cone are removed by decision and charged in the debrief'}
        if reach <= corridor + 1e-9:
            decision['refused'] = 'no wider corridor fits inside the planned entry zone (the opened dura)'
            state.setdefault('corticotomyExtensions', []).append(decision)
            return []
        state['corticotomyLevel'] = level + 1
        state['corticotomyRadiiMm'] = to
        state.setdefault('corticotomyExtensions', []).append(decision)


def extent_stages(live, left, right, plan, aspirator, state):
    """Work the uncovered planned extent until a stop rule fires, gain runs out or the declared budget is spent.

    Stop rules (second engine batch): a closed sector stops work in that sector only; the run ends when no
    admissible line opens EXTENT_MIN_GAIN_MM3 (after any corticotomy extension within the planned entry
    zone), when every sector with remaining extent is closed, on vascular risk or uncontrolled bleeding,
    or when EXTENT_STAGE_LIMIT extent stages are spent. Thin septa are taken first.
    """
    from time import perf_counter
    first = len(STAGES) + 1
    plan.septa_first = True
    ledger = state.setdefault('stageLedger', [])
    for number in range(first, first + EXTENT_STAGE_LIMIT):
        progress = stage_progress(state, number)
        if progress == 'completed':
            continue
        check_wall_budget(live, f'extent stage {number}')
        began = {'stage': number, 'resumedFrom': progress, 'firstAction': live.rows[-1]['index'] + 1,
                 'startSimulatedSeconds': live.view['metrics']['elapsedSeconds'], '_wall': perf_counter()}
        if progress == 'not-started':
            rows = _select_or_extend(live, plan, aspirator, state, number, first)
            if not rows:
                return ('limited-exposure', f'Stage {number}: no straight line through the corticotomy opens at least '
                        f'{EXTENT_MIN_GAIN_MM3:g} mm3 of the planned extent'
                        + (' after extending the corticotomy within the planned entry zone'
                           if state.get('corticotomyExtensions') else '')
                        + '; the rest is beyond straight-tool access.')
            if max(row['tiltDeg'] for row in rows) > ASSISTANT_CLEAR_TILT_DEG:
                park_assistant_far(live, left, aspirator=aspirator)
            worked = []
            for row in rows:
                if getattr(aspirator, 'vessel_injury', None) is not None:
                    break
                entry = aspirator.run(row, f'Debulk the planned extent, stage {number}, centre outward')
                if entry['status'] == 'worked':
                    line = {'direction': row['direction'], 'origin': row['origin'], 'tipMm': entry['tipMm'],
                            'tiltDeg': row['tiltDeg'], 'azimuthRad': row['azimuthRad'], 'stage': number,
                            'reachedFraction': entry['reachedPoses'] / entry['plannedPoses'],
                            'septum': bool(row.get('septum'))}
                    state['lines'].append(line)
                    worked.append(line)
            aspirator.leave('Withdraw the aspirator along the line after the stage')
        else:
            # Resumed inside this stage: its lines are already in the saved state.
            worked = [line for line in state['lines'] if line.get('stage') == number]
            plan.corridor_radius = _corticotomy(state, number, first)[0]
            plan.corticotomy_accepted = bool(state.get('corticotomyLevel', 0))
        if getattr(aspirator, 'vessel_injury', None) is not None:
            state['vesselInjuryAction'] = aspirator.vessel_injury
        shape = cavity_shape(plan, aspirator.swept)
        if progress == 'field-controlled':
            control = next(row for row in reversed(state['fieldControl']) if row['stage'] == number)
        else:
            control = stage_field_control(live, left, right, plan, aspirator, state, number)
        review, _ = review_stage(live, left, right, plan, state, number, worked, aspirator)
        review['cavityShape'] = shape
        state['completedStages'].append(number)
        probe = review.get('probe') or {}
        distance = probe.get('estimatedDistanceOutsideLesionMm')
        if distance is not None and distance <= STOP_BAND_MM:
            state['closedSectors'].append(probe['sectorAzimuthRad'])
        # Notes quote only recorded windows: the tamponade window and the review window of this stage.
        note = (f"Stage {number}: {len(worked)} lines ({sum(bool(line.get('septum')) for line in worked)} septa). "
                f"Cavity {shape['connectedComponents']} component(s), {shape['septumCellsUnder3']} septum cells. "
                f"Tract outside lesion {'unknown' if distance is None else f'{distance:.1f} mm'}; "
                f"{len(state['closedSectors'])} sector(s) closed. "
                + _window_note(control['window'], 'Tamponade window') + ' '
                + _window_note(review['window'], 'Review window'))
        stop = None
        gain = review['window'].get('visibleGainMm3')
        if state.get('vesselInjuryAction') is not None:
            stop = ('vascular-risk', note + f" A vessel wall failed at action {state['vesselInjuryAction']}.")
        elif gain is not None and gain >= UNCONTROLLED_RETURN_MM3 and review['suction']['unreachablePools']:
            stop = ('uncontrolled-bleeding', note + ' Brisk return refills the bed beyond suction reach.')
        elif all_remaining_sectors_closed(plan, aspirator, state['closedSectors']):
            stop = ('functional-risk', note + ' Every sector with uncovered planned extent is closed at the tract '
                    'stop band.')
        entry = {k: v for k, v in began.items() if not k.startswith('_')}
        entry.update(lastAction=live.rows[-1]['index'],
                     actions=live.rows[-1]['index'] - began['firstAction'] + 1,
                     simulatedSeconds=live.view['metrics']['elapsedSeconds'] - began['startSimulatedSeconds'],
                     wallSeconds=perf_counter() - began['_wall'], linesWorked=len(worked),
                     septumLines=sum(bool(line.get('septum')) for line in worked),
                     corticotomyMm=list(_corticotomy(state, number, first)),
                     closedSectorsRad=list(state['closedSectors']),
                     tamponadeWindow=_window_note(control['window'], 'Tamponade window'),
                     reviewWindow=_window_note(review['window'], 'Review window'),
                     reviewVisibleGainMm3=gain, stop=stop[0] if stop else None,
                     debrief=debrief_ledger(live, plan))
        ledger.append(entry)
        _save_state(live, state, locals().get('aspirator'))
        if stop is not None:
            return stop
        assess(live, right, 'continue', 'planned-accessible-tissue', note)
        _save_state(live, state, locals().get('aspirator'))
        live.save(f'resection-stage-{number}')
    return ('declared-budget-spent', f'The declared operator time budget of {EXTENT_STAGE_LIMIT} extent stages is '
            'spent; the uncovered planned extent is left in place (residual in the debrief).')


# Suction passes before the final windows while visible pools remain.
SUCTION_ROUNDS = 4
# assumed-research: margin added around the operator's own swept columns for the readiness footprint (mm),
# and the widening applied when the record reports cavity columns outside the footprint (mm).
READINESS_MARGIN_MM = 2.
READINESS_WIDEN_MM = 2.


def cavity_wall_area(aspirator):
    """Faces between the operator's swept tissue and unswept tissue: an estimate of the cavity wall (mm2)."""
    swept = aspirator.swept & aspirator.tissue
    unswept = aspirator.tissue & ~aspirator.swept
    faces = 0
    for axis in range(3):
        a = [slice(None)] * 3
        b = [slice(None)] * 3
        a[axis], b[axis] = slice(1, None), slice(None, -1)
        faces += int(np.count_nonzero(swept[tuple(a)] & unswept[tuple(b)]))
        faces += int(np.count_nonzero(swept[tuple(b)] & unswept[tuple(a)]))
    return float(faces)


def residual_estimate(plan, aspirator):
    """Operator's estimate: preoperative contour cells (at the applied sag) not swept by its own tool path."""
    return float(np.count_nonzero(plan.tumour_now & ~aspirator.swept)) * plan.scene.voxel_mm3


def recurring_site(live, hand, aim, recurring):
    """The visible column with the largest recurring return, as an aim for an extending sheet."""
    from host_rehearsal_actions import _survey
    survey = _survey(live, hand, aim, opening=True)
    clear = {(i, j): k for i, j, k in survey['columns'] if k is not None}
    for ij, _ in sorted(recurring.items(), key=lambda item: -item[1]):
        if ij in clear:
            return live.scene.points([np.ravel_multi_index((*ij, clear[ij]), live.scene.shape)])[0]
    return None


def place_lining(live, hand, aim, area):
    from host_rehearsal_actions import _survey
    aim = visible_aim(live, hand, aim)
    _survey(live, hand, aim)
    reading = live.view['operatorObservationV1']['fieldInspection']
    if reading['after'].get('surfaceRasMm') is None:
        return None
    # Inspection RAS fields are not converted by the table view.
    face = np.asarray(live.frame.point(reading['after']['surfaceRasMm'])) + [0., 0., .5 * live.scene.spacing[2]]
    hand.prepare('dressing_forceps', face + [0., 0., 8.], orientation=DOWN, parameters={'jawOpeningMm': 0.})
    try:
        outcome = live.step('Line the resection cavity with one counted haemostatic sheet', {
            'slot': hand.side, 'operation': 'apply', 'duration': 2.4, 'fieldDressingRevision': LINING_REVISION,
            'fieldObservationIndex': reading['observationIndex'], 'sheetAreaMm2': float(area),
            'pose': pose(face, hand.slot['quaternion'])})
    except ValueError as error:
        # A refused delivery changes nothing; the forceps leaves with the sheet still outside.
        hand.withdraw('Withdraw the forceps with the undelivered sheet')
        return {'refused': str(error)[-120:]}
    placed_at = live.rows[-1]['index']  # The placing action itself.
    hand.withdraw('Leave the counted lining in place and withdraw the forceps')
    event = next(e for e in outcome['events'] if e['kind'] == 'field_cover_conformed')
    return {'objectId': event['objectId'], 'declaredAreaMm2': float(area), 'coveredAreaMm2': event['coveredAreaMm2'],
            'coveredSourceCells': event['coveredSourceCells'], 'actionNumber': placed_at}


def final_haemostasis(live, left, right):
    from host_rehearsal_actions import _return_assistant
    _return_assistant(live, left)
    state = _state(live)
    plan, aspirator = _rebuild(live, right, state, left)
    centre = plan.pivot
    aim, radius = readiness_footprint(live, plan, aspirator)
    record = resolve_field(live, left, right, aim, radius=radius, rounds=1, label='resection bed',
                           aspirator=aspirator)
    record['footprint'] = {'aimTableMm': aim.tolist(), 'radiusMm': radius}
    if record['outcome'] != 'quiet':
        estimate = cavity_wall_area(aspirator)
        wanted = max(20., LINING_AREA_FACTOR * estimate)
        record['wallAreaEstimateMm2'] = estimate
        record['linings'] = [place_lining(live, right, centre, min(lining_max(), wanted))]
        record['tamponade'] = press_patty(live, right, centre, min(lining_max(), wanted), label='lined resection bed',
                                          seconds=FINAL_TAMPONADE_SECONDS)
    # Liquid gathered at the ends of the worked tunnels, out of the axial view, is cleared before the final looks.
    record['tunnelSweep'] = sweep_tunnels(live, aspirator)
    state['haemostasis'] = record
    _save_state(live, state, locals().get('aspirator'))
    return record


def lining_max():
    from resectionlab.surgical_cavity_lining import MAX_AREA_MM2
    return MAX_AREA_MM2


def readiness_footprint(live, plan, aspirator, extra=0.):
    """Aim and radius of an axial footprint over the operator's own swept columns, in the table frame."""
    from resectionlab.surgical_resection_assessment import MAX_FIELD_RADIUS_MM
    scene = live.scene
    columns = np.unique(np.argwhere(aspirator.swept & aspirator.tissue)[:, :2], axis=0)
    xy = columns * scene.spacing[:2] + scene.affine[:2, 3]
    centre = .5 * (xy.min(axis=0) + xy.max(axis=0))
    reach = float(np.max(np.linalg.norm(xy - centre, axis=1))) if len(xy) else 0.
    radius = min(MAX_FIELD_RADIUS_MM, reach + .5 * float(scene.spacing[0]) + READINESS_MARGIN_MM + extra)
    return np.array([centre[0], centre[1], plan.surface[2]]), float(radius)


# assumed-research: the irrigate-until-clear loop: rounds, irrigant per round, settling time before the
# look, and the operator's "runs clear" judgement (wall hidden by liquid in a look, as a fraction of the wall).
IRRIGATION_ROUNDS = 4
IRRIGATION_VOLUME_MM3 = 400.
IRRIGATION_SETTLE_SECONDS = 5.
CLEAR_HIDDEN_FRACTION = .05
# Readiness attempts in the tail; each is irrigation, the axial pair, angled pairs as needed, and one record.
READINESS_ATTEMPTS = 3
# assumed-research: microscope tilt used for an angled pair (the admissible limit, to see under the margin).
ANGLED_TILT_DEG = 30.


# Closure readiness revision for new runs: revision 3 does not count wall under a lining or patty as seen
# (surgical_closure_readiness). Run 10 was recorded under revision 2, whose seen wall includes lined wall.
READINESS_REVISION = 3


class ClosureRefused(ValueError):
    """The engine's guarded readiness record did not pass; the run stops before closure with its reasons."""


def _ras_vector(live, vector):
    return (live.frame.rotation @ np.asarray(vector, dtype=float)).tolist()


def readiness_look(live, hand, aim, radius, direction, seconds, label):
    """One opted-in readiness window (or a short look) along a table-frame view direction."""
    action = {'slot': hand.side, 'operation': 'inspect', 'duration': float(seconds),
              'bedSiteRasMm': live.frame.ras_point(aim), 'fieldOpticsRevision': 2, 'fieldRadiusMm': float(radius),
              'closureReadiness': {'revision': READINESS_REVISION, 'viewDirectionRas': _ras_vector(live, direction)}}
    live.step(label, action)
    row = live.view['observations'][-1]
    if row.get('actionNumber') != live.rows[-1]['index'] or 'closureWindow' not in row:
        raise ValueError('The readiness window was not recorded')
    return row


def _look_summary(row):
    sample = row['closureWindow']['after']
    return {'actionNumber': row['actionNumber'], 'tiltDeg': row['closureWindow']['tiltDeg'],
            'wallCells': sample['wallCells'], 'seenCells': sample['seenCells'],
            'hiddenByGeometry': sample['hiddenByGeometry'], 'hiddenByLiquid': sample['hiddenByLiquid'],
            'hiddenByHardware': sample['hiddenByHardware'], 'outsideField': sample['outsideField'],
            'visibleLiquidMm3': sample['visibleLiquidMm3'], 'tintShare': sample['tint']['bloodShareUpperBound']}


def irrigate(live, hand, aim, volume=IRRIGATION_VOLUME_MM3):
    """Fill the cavity from the irrigation nozzle held above the corticotomy."""
    above = np.asarray(aim, dtype=float) + [0., 0., 3.]
    hand.prepare('irrigation', above + [0., 0., 6.])
    hand.action('Bring the irrigation nozzle over the cavity', 'move', .5, at=above)
    hand.action('Irrigate the cavity', 'apply', 1., parameters={'flowMm3PerSecond': float(volume), 'depthMm': 2.})
    hand.withdraw('Withdraw the irrigation nozzle')


def irrigate_until_clear(live, left, right, aim, radius, aspirator, *, rounds=IRRIGATION_ROUNDS):
    """Bounded loop: suction, look, irrigate, settle, suction, look; stop when the look runs clear.

    The looks are short readiness looks (not windows). The look after suction bounds the blood left in the
    field before the irrigant dilutes it; the judgement reads only the look's own record.
    """
    axial = [0., 0., -1.]
    record = []
    # Under fluid law 2 suction draws on the whole body, so the operator aspirates at the clearing rate.
    flow = CLEARING_FLOW_MM3_PER_S if fluid_law_2(live) else SUCTION_FLOW_MM3_PER_S
    for number in range(1, rounds + 1):
        removed, unreachable = suction_field(live, left, aim, radius=radius, label='lined resection bed',
                                             aspirator=aspirator, flow=flow)
        low = readiness_look(live, right, aim, radius, axial, .1, 'Look into the suctioned cavity')
        irrigate(live, left, aim)
        live.step('Let the irrigant settle', {'slot': right.side, 'operation': 'inspect',
                                              'duration': IRRIGATION_SETTLE_SECONDS})
        again, still = suction_field(live, left, aim, radius=radius, label='irrigated resection bed',
                                     aspirator=aspirator, flow=flow)
        look = readiness_look(live, right, aim, radius, axial, .1, 'Look whether the irrigation runs clear')
        summary = _look_summary(look)
        # Judged over the wall the look has an unhindered sightline to (seen or hidden by liquid only).
        open_wall = summary['seenCells'] + summary['hiddenByLiquid']
        clear = summary['hiddenByLiquid'] <= CLEAR_HIDDEN_FRACTION * max(1, open_wall)
        record.append({'round': number, 'suctionBeforeMm3': removed, 'suctionAfterMm3': again,
                       'unreachablePools': [list(ij) for ij in still], 'lookAfterSuction': _look_summary(low),
                       'look': summary, 'irrigantMm3': IRRIGATION_VOLUME_MM3, 'runsClear': bool(clear),
                       'suctionFlowMm3PerSecond': flow})
        if clear:
            break
    return record


def _seen_by_pair(pair):
    from resectionlab.surgical_closure_readiness import from_runs
    sets = [from_runs(row['closureWindow'][phase]['seenRuns']) for row in pair for phase in ('before', 'after')]
    common = sets[0]
    for other in sets[1:]:
        common = np.intersect1d(common, other)
    return common


def observe_readiness_pair(live, hand, aim, radius, direction, label):
    from resectionlab.surgical_closure_readiness import WINDOW_SECONDS
    return [readiness_look(live, hand, aim, radius, direction, WINDOW_SECONDS, label) for _ in range(2)]


def angled_directions(live, aim, unseen, *, count=3):
    """View directions tilted toward the azimuths where the axial pair left wall unseen (table frame)."""
    if not len(unseen):
        return []
    scene = live.scene
    points = scene.points(unseen)
    lateral = points[:, :2] - np.asarray(aim, dtype=float)[:2]
    azimuth = np.arctan2(lateral[:, 1], lateral[:, 0])
    bins = ((azimuth + math.pi) / (2 * math.pi) * 12).astype(int) % 12
    weight = np.bincount(bins, minlength=12).astype(float)
    chosen = []
    for _ in range(count):
        smoothed = weight + np.roll(weight, 1) + np.roll(weight, -1)  # A 90-degree sector about each bin.
        best = int(np.argmax(smoothed))
        if smoothed[best] <= 0:
            break
        near = [(best + k) % 12 for k in (-1, 0, 1)]
        members = np.isin(bins, near)
        angle = math.atan2(np.sin(azimuth[members]).sum(), np.cos(azimuth[members]).sum())
        t = math.radians(ANGLED_TILT_DEG)
        chosen.append({'azimuthRad': angle, 'unseenCells': int(members.sum()),
                       'direction': [math.sin(t) * math.cos(angle), math.sin(t) * math.sin(angle), -math.cos(t)]})
        for k in near:
            weight[k] = 0.
    return chosen


def _pair_gains(pair):
    rows = []
    for row in pair:
        before = {(a, b): v for a, b, v in row['closureWindow']['before']['liquidColumns']}
        after = {(a, b): v for a, b, v in row['closureWindow']['after']['liquidColumns']}
        rows.append({ij: max(0., after.get(ij, 0.) - before.get(ij, 0.)) for ij in before.keys() | after.keys()})
    return {ij: rows[0][ij] + rows[1][ij] for ij in rows[0].keys() & rows[1].keys() if rows[0][ij] > 0 and rows[1][ij] > 0}


def closure_readiness(live, left, right, *, attempts=READINESS_ATTEMPTS):
    """Irrigate until clear, the axial pair, angled pairs only for wall it cannot see, then the guarded record.

    Revision 2 of the engine's readiness law. The operator reads only its own looks and the record's
    operator view; the engine ledger stays hidden. A failure the tail cannot change (wall no admissible
    direction sees) ends the attempts. The law is never relaxed: the run stops with the record's reasons.
    """
    from time import perf_counter
    from resectionlab.surgical_closure_readiness import MIN_ASSESSABLE_FRACTION, MAX_VIEW_DIRECTIONS, from_runs
    state = _state(live)
    plan, aspirator = _rebuild(live, right, state, left)
    residual = residual_estimate(plan, aspirator)
    history = []
    treated = set()
    extra = 0.
    began = perf_counter()
    for attempt in range(1, attempts + 1):
        aim, radius = readiness_footprint(live, plan, aspirator, extra)
        entry = {'attempt': attempt, 'aimTableMm': aim.tolist(), 'radiusMm': radius,
                 'irrigation': irrigate_until_clear(live, left, right, aim, radius, aspirator)}
        axial = observe_readiness_pair(live, right, aim, radius, [0., 0., -1.], 'Axial readiness window')
        seen = _seen_by_pair(axial)
        wall = from_runs(axial[-1]['closureWindow']['after']['wallRuns'])
        fraction = len(np.intersect1d(seen, wall)) / max(1, len(wall))
        entry['axialPair'] = {'actions': [row['actionNumber'] for row in axial], 'wallCells': int(len(wall)),
                              'seenAtAllEnds': int(len(np.intersect1d(seen, wall))), 'seenFraction': fraction,
                              'ends': [_look_summary(row) for row in axial]}
        angled = []
        if fraction < MIN_ASSESSABLE_FRACTION:
            unseen = np.setdiff1d(wall, seen)
            for choice in angled_directions(live, aim, unseen, count=MAX_VIEW_DIRECTIONS - 1):
                pair = observe_readiness_pair(live, right, aim, radius, choice['direction'],
                                              f"Angled readiness window, {ANGLED_TILT_DEG:g} degrees")
                got = _seen_by_pair(pair)
                angled.append({**choice, 'actions': [row['actionNumber'] for row in pair],
                               'seenAtAllEnds': int(len(got)), 'newlySeen': int(len(np.setdiff1d(got, seen))),
                               'ends': [_look_summary(row) for row in pair]})
                seen = np.union1d(seen, got)
        entry['angledPairs'] = angled
        note = (f"Stop: {state['stop']['reason']}. Operator residual estimate {residual:.0f} mm3 from the case's exact "
                "segmentation and its own tool path; the true residual is not observed.")
        live.step('Request the closure readiness record', {
            'slot': right.side, 'operation': 'assessClosure', 'duration': 0,
            'closureReadiness': {'revision': READINESS_REVISION, 'guarded': True, 'residualEstimateMm3': round(residual, 1),
                                 'note': note}})
        readiness = live.view['operatorObservationV1']['closureReadiness']['records'][-1]
        failed = sorted(k for k, v in readiness['criteria'].items() if not v['passed'])
        entry['readiness'] = {'actionNumber': readiness['actionNumber'], 'passed': readiness['passed'],
                              'failed': failed, 'reasons': {k: readiness['criteria'][k].get('reason') for k in failed},
                              'criteria': _criteria_digest(readiness['criteria'])}
        history.append(entry)
        state['readiness'] = history
        _save_state(live, state, aspirator)
        if readiness['passed'] or attempt == attempts:
            break
        if 'wallSeeable' in failed:
            entry['wallUnseeable'] = ('Wall no admissible direction can see is a property of the cavity; no tail '
                                      'action changes it.')
            if 'visibleReturn' not in failed:
                entry['ended'] = 'Only failures the tail cannot change remain.'
                break
        if 'footprintCoversCavity' in failed:
            extra += READINESS_WIDEN_MM
        if 'visibleReturn' in failed:
            recurring = _pair_gains(axial)
            if recurring:
                done = coagulate_recurring(live, left, right, aim, recurring, treated)
                entry['bipolar'] = done
                if not done:
                    site = recurring_site(live, right, aim, recurring)
                    area = lining_max()
                    entry['extendingLining'] = place_lining(live, right, aim if site is None else site, area)
                    entry['tamponade'] = press_patty(live, right, aim if site is None else site, area,
                                                     label='newly lined bed', seconds=FINAL_TAMPONADE_SECONDS)
        if {'fieldVisible', 'visibleReturn'} & set(failed):
            entry['tunnelSweep'] = sweep_tunnels(live, aspirator)
    state['readiness'] = history
    state['readinessWallSeconds'] = perf_counter() - began
    state['readinessLimitations'] = ('The scripted operator plans from the case\'s exact segmentation (no segmentation '
                                     'error); the record gates on observable criteria only, and the engine ledger is '
                                     'kept beside it for the debrief.')
    _save_state(live, state, aspirator)
    final = live.view['operatorObservationV1']['closureReadiness']['records'][-1]
    if not final['passed']:
        raise ClosureRefused('The guarded closure readiness record did not pass after '
                             f'{len(history)} attempts; failed: {history[-1]["readiness"]["failed"]}; '
                             f'{history[-1]["readiness"]["reasons"]}')
    return history


def _criteria_digest(criteria):
    """The record's criteria for the operation record, with the per-cell list replaced by its count."""
    return {name: {k: v for k, v in row.items() if k != 'unseeableWallCells'} for name, row in criteria.items()}


# assumed-research: the operator's "aspirate until clear" loop on the visible pool: passes at most, and
# Frazier aspirations per pass (each pass re-surveys the field first).
CLEAR_PASSES = 6
CLEAR_ASPIRATIONS_PER_PASS = 3


def fluid_law_2(live):
    """Whether the episode's own recorded configure actions declared fluid law revision 2."""
    return any(row['action'].get('operation') == 'configure' and row['action'].get('fluidLawRevision') == 2
               for row in getattr(live, 'rows', ()))


def clear_field(live, left, right, plan, aspirator, *, label, passes=CLEAR_PASSES):
    """Aspirate the visible pool until a short axial look says the field is clear, or the passes are spent.

    The judgement reads only the look's own record: wall hidden by liquid at most ``CLEAR_HIDDEN_FRACTION``
    of the wall the look has an unhindered sightline to (the irrigate-until-clear judgement). Liquid volume,
    per-body level and blood share before and after each pass come from the debrief ledger, which the
    operator never reads.
    """
    from host_rehearsal_actions import _return_assistant
    _return_assistant(live, left)
    aim, radius = readiness_footprint(live, plan, aspirator)
    axial = [0., 0., -1.]
    record = {'label': label, 'aimTableMm': aim.tolist(), 'radiusMm': radius, 'firstAction': live.rows[-1]['index'] + 1,
              'suctionFlowMm3PerSecond': CLEARING_FLOW_MM3_PER_S,
              'startSimulatedSeconds': live.view['metrics']['elapsedSeconds'], 'passes': [],
              'criterion': f'hidden by liquid <= {CLEAR_HIDDEN_FRACTION:g} of the wall with a sightline (short axial look)',
              'ledgerBefore': fluid_ledger(live)}
    for number in range(passes + 1):
        look = _look_summary(readiness_look(live, right, aim, radius, axial, .1, 'Look whether the field is clear'))
        open_wall = look['seenCells'] + look['hiddenByLiquid']
        clear = look['hiddenByLiquid'] <= CLEAR_HIDDEN_FRACTION * max(1, open_wall)
        if record['passes']:
            record['passes'][-1]['lookAfter'] = look
        if clear or number == passes:
            record.update(clear=bool(clear), finalLook=look, passesUsed=number)
            break
        before = fluid_ledger(live)
        removed, unreachable = suction_field(live, left, aim, radius=radius, limit=CLEAR_ASPIRATIONS_PER_PASS,
                                             label=label, aspirator=aspirator, flow=CLEARING_FLOW_MM3_PER_S)
        record['passes'].append({'pass': number + 1, 'lookBefore': look, 'suctionRemovedMm3': removed,
                                 'unreachablePools': [list(ij) for ij in unreachable],
                                 'ledgerBefore': before, 'ledgerAfter': fluid_ledger(live)})
    record.update(lastAction=live.rows[-1]['index'], ledgerAfter=fluid_ledger(live),
                  simulatedSeconds=live.view['metrics']['elapsedSeconds'] - record['startSimulatedSeconds'])
    return record


def _field_cleared(live, landmarks, left, right):
    """Under fluid law 2, before resuming the resection: aspirate the pooled field until clear (bounded)."""
    state = _state(live)
    plan, aspirator = _rebuild(live, right, state, left)
    record = clear_field(live, left, right, plan, aspirator, label='pooled cavity')
    state['fieldClearing'] = [record]
    look = record['finalLook']
    note = (f"Field {'clear' if record['clear'] else 'not clear'} after {record['passesUsed']} suction pass(es): "
            f"{look['hiddenByLiquid']} of {look['seenCells'] + look['hiddenByLiquid']} wall cells with a sightline "
            f"hidden by liquid; {look['visibleLiquidMm3']:.1f} mm3 visible. Resume the staged resection.")
    assess(live, right, 'continue', 'planned-accessible-tissue', note)
    _save_state(live, state, aspirator)


def _haemostasis_cleared(live, landmarks, left, right):
    """Final haemostasis as before, then the field cleared again under fluid law 2."""
    final_haemostasis(live, left, right)
    state = _state(live)
    plan, aspirator = _rebuild(live, right, state, left)
    state.setdefault('fieldClearing', []).append(
        clear_field(live, left, right, plan, aspirator, label='resection bed after haemostasis'))
    _save_state(live, state, aspirator)


# ---------------------------------------------------------------------------
# Continuation checkpoints for rehearse_host_glioma.py
# ---------------------------------------------------------------------------

def _reassess_paused_field(live, landmarks, left, right):
    """The paused bed: try the Frazier, then decide how to restore visibility."""
    surface, _ = corticotomy(live)
    last = next(row for row in reversed(live.rows) if row['action'].get('bedSiteRasMm') is not None)
    aim = np.asarray(live.frame.point(last['action']['bedSiteRasMm']))
    from host_rehearsal_actions import _survey
    removed, unreachable = suction_field(live, left, aim, radius=4., label='paused bed')
    record = {'pausedAt': live.rows[-1]['index'], 'visibleFluidRemovedMm3': removed,
              'unreachablePools': [list(ij) for ij in unreachable]}
    if unreachable:
        looks = [row for row in live.view['observations'] if row.get('kind') == 'surface-fluid-inspection'
                 and row['after']['elapsedSeconds'] - row['before']['elapsedSeconds'] >= 20. - 1e-6
                 and None not in (row['before']['mixedFluidMm3'], row['after']['mixedFluidMm3'])][-2:]
        gains = [row['after']['mixedFluidMm3'] - row['before']['mixedFluidMm3'] for row in looks]
        seen = (f"The last {len(gains)} recorded 20 s looks gained "
                + ', '.join(f'{g:.2f}' for g in gains) + ' mm3.') if gains else 'No 20 s look is recorded.'
        note = (seen + f" {len(unreachable)} visible pool(s) lie where the Frazier lumen cannot reach. Open the "
                'planned corridor with the running aspirator, which clears the pool, then control the field.')
        assess(live, right, 'redirect', 'field-visibility', note)
    live.rows[-1]['pausedFieldReassessment'] = record


def _reregister(live, landmarks, left, right):
    surface, entry = corticotomy(live)
    measured = observed_sag(live, right, surface)
    surface_now = np.array([surface[0], surface[1], measured['surfaceTableZ']])
    plan = StagedPlan(live, surface_now, measured['sagMm'])
    d = np.array([0., 0., -1.])
    tip = np.array([surface[0], surface[1], surface_now[2] + 1.])
    navigation = navigate_on_line(live, right, d, tip)
    probe = probe_on_line(live, right, d, tip, advance=12.)
    distance, nearest = tract_estimate(plan, probe)
    state = {'surfaceMm': surface_now.tolist(), 'sagMm': measured['sagMm'], 'plan': plan.summary(), 'lines': [],
             'closedSectors': [], 'completedStages': [], 'reviews': [],
             **({'strategy': strategy_record(landmarks)} if landmarks.get('accessStrategyV2') else {}),
             'registration': {'surfaceSag': measured, 'navigationImageRegion': navigation.get('imageRegion'),
                              'probeEstimatedDistanceOutsideLesionMm': distance,
                              'engineNearestTract': nearest[1] if nearest else None,
                              'engineNearestTractMm': nearest[0] if nearest else None}}
    note = (f"Re-registered: visible cortex near the corticotomy lies {measured['sagMm']:.1f} mm below the "
            f"preoperative surface over {measured['columns']} columns; the plan applies "
            f"{plan.sag_cells * float(live.scene.spacing[2]):.1f} mm ({plan.sag_cells} cells) at depth. "
            f"Pointer image region {(navigation.get('imageRegion') or {}).get('name', 'unknown')}; tract estimate outside "
            f"the lesion {'unknown' if distance is None else f'{distance:.1f} mm'}. Proceed through the existing corticotomy.")
    assess(live, right, 'continue', 'planned-accessible-tissue', note)
    _save_state(live, state, locals().get('aspirator'))


def _open_corridor(live, landmarks, left, right):
    state = _state(live)
    plan, aspirator = _rebuild(live, right, state, left)
    worked = run_stage(live, left, right, plan, aspirator, state, 1, STAGES[0],
                       max_depth=plan.roof_z - CORRIDOR_STAGE_DEPTH_MM)
    state['completedStages'].append(1)
    from host_rehearsal_actions import _return_assistant
    _return_assistant(live, left)
    record = resolve_field(live, left, right, plan.pivot, radius=WIDE_FIELD_MM, rounds=2, label='opened corridor',
                           patty_area=min(lining_max(), max(20., cavity_wall_area(aspirator))), aspirator=aspirator)
    state['corridorField'] = record
    state['reviews'].append({'stage': 1, 'linesWorked': len(worked), 'field': record['outcome']})
    windows = record['observations'][-1]['windows']
    note = (f"Corridor opened with {len(worked)} lines. Field after suction and wet bipolar: "
            f"{windows[0]['visibleGainMm3']:.2f} then {windows[1]['visibleGainMm3']:.2f} mm3 per 20 s "
            f"({record['outcome']}). Continue the staged debulking; covered and deep bleeding remain unknown.")
    if record['outcome'] == 'quiet':
        assess(live, right, 'continue', 'planned-accessible-tissue', note)
    else:
        assess(live, right, 'continue', 'planned-accessible-tissue',
               note + ' Return is slow ooze; resection proceeds and haemostasis is repeated at the end.')
    _save_state(live, state, locals().get('aspirator'))


def _resect(live, landmarks, left, right):
    staged_resection(live, left, right)


def _haemostasis(live, landmarks, left, right):
    final_haemostasis(live, left, right)


def _closure_ready(live, landmarks, left, right):
    closure_readiness(live, left, right)


def continuation_checkpoints(field_clearing=False):
    """Continuation stages; ``field_clearing`` (fluid law 2 declared) adds the clearing loops."""
    from host_rehearsal_actions import _close_dura, _close_scalp, _replace_bone, _return_assistant

    def _return_and_close_dura(live, landmarks, left, right):
        _return_assistant(live, left)
        _close_dura(live, landmarks, left, right)
    return [
        ('field-reassessed', 'treatment', _reassess_paused_field),
        ('re-registered', 'treatment', _reregister),
        ('corridor-opened', 'treatment', _open_corridor),
        *([('field-cleared', 'treatment', _field_cleared)] if field_clearing else []),
        ('resected', 'treatment', _resect),
        ('haemostasis', 'treatment', _haemostasis_cleared if field_clearing else _haemostasis),
        ('closure-ready', 'treatment', _closure_ready),
        ('dura-closed', 'closure', _return_and_close_dura),
        ('bone-fixed', 'closure', _replace_bone),
        ('scalp-closed', 'closure', _close_scalp),
    ]


def resume_index(live, checkpoints):
    """Where a continuation resumes: after a paused field, a named stage, or inside the staged resection."""
    names = [name for name, *_ in checkpoints]
    name = live.resume
    if name in names:
        return names.index(name) + 1
    if name.startswith('resection-stage-') or (name.startswith('stage-') and name.endswith(('-wet', '-controlled'))):
        state = _state(live) or {}
        if 'field-cleared' in names and not state.get('fieldClearing'):
            return names.index('field-cleared')  # A fork under fluid law 2 clears the field first.
        return names.index('resected')
    last = live.rows[-1] if live.rows else None
    if (name == 'last-accepted' and last and last['action'].get('operation') == 'assessResection'
            and last['action']['assessment']['decision'] == 'pause'):
        return 0
    raise ValueError(f'No continuation resumes from {name}')


# ---------------------------------------------------------------------------
# Operator v2 (manifests/experiments/access-planning-v2.json): projection corticotomy, independent straight
# lines from many origins, and local closure in place of the all-depth sector wedge.
# ---------------------------------------------------------------------------

STRATEGY_V2 = 'independent-lines-local-closure-v2'
# assumed-research: footprint of one subcortical probe reading: the 1 mA monopolar spread (about 1 mm per mA)
# plus the 0.48 mm electrode radius, rounded up (mm).
PROBE_FOOTPRINT_MM = 2.
# assumed-research: registration allowance around a reading: twice the scene's declared 2.0 mm target
# registration error (navigationV1), so a closed patch covers the wall the reading may in truth speak for (mm).
REGISTRATION_ALLOWANCE_MM = 4.
# A reading inside the stop band closes the wall within this radius of the probed point, at its own depth (mm).
CLOSED_PATCH_RADIUS_MM = PROBE_FOOTPRINT_MM + REGISTRATION_ALLOWANCE_MM
# A line whose tip centre ends within this estimated distance of tract outside the lesion opens tract-adjacent
# wall (stop band 3 + tip inset 2 + probe footprint 2): it needs its own probe reading before it advances there.
TRACT_ADJACENT_MM = STOP_BAND_MM + EXTENT_INSET_MM + PROBE_FOOTPRINT_MM
# Lateral offsets (mm) of a line's origin from the vertical over its target, toward the corticotomy centre,
# tried in order; every origin lies at the pivot depth inside the projection corticotomy.
ORIGIN_OFFSETS_MM = (0., 3., 6., 9., 12.)
PROBE_ADVANCE_MM = 4.


def adopt_strategy(state, record, position):
    """A copy of a recorded resection state that continues under operator v2 from ``position``.

    Wall readings the recorded operator took inside the stop band become closed local patches (its sector
    closures are not carried, because v2 replaces the all-depth wedge with the patch the reading speaks for).
    """
    import copy
    state = copy.deepcopy(state)
    state['strategy'] = {**record, 'adoptedAtAction': position}
    patches = []
    for review in state.get('reviews', ()):
        probe = review.get('probe') or {}
        distance = probe.get('estimatedDistanceOutsideLesionMm')
        if distance is not None and distance <= STOP_BAND_MM and probe.get('registeredPositionTableMm') is not None:
            patches.append({'pointMm': list(probe['registeredPositionTableMm']), 'radiusMm': CLOSED_PATCH_RADIUS_MM,
                            'readingMm': distance, 'stage': review.get('stage'),
                            'source': 'recorded review reading adopted at resume'})
    state['closedPatches'] = patches
    state['recordedClosedSectorsNotCarried'] = list(state.get('closedSectors', ()))
    return state


def strategy_record(landmarks):
    """The operator plan the landmarks carry (plan_host_access.py build-plan-v2), as recorded in the state."""
    plan = landmarks['accessStrategyV2']
    if plan.get('operator') != STRATEGY_V2:
        raise ValueError('Unknown operator strategy in accessStrategyV2')
    return {'operator': STRATEGY_V2, 'candidateId': plan['candidateId'], 'corticotomy': plan['corticotomy'],
            'planningSceneId': plan['planningSceneId'], 'predictedReachMm3': plan.get('predictedReachMm3'),
            'closedPatchRadiusMm': CLOSED_PATCH_RADIUS_MM, 'probeFootprintMm': PROBE_FOOTPRINT_MM,
            'tractAdjacentMm': TRACT_ADJACENT_MM, 'stopBandMm': STOP_BAND_MM,
            'minimumGainMm3': EXTENT_MIN_GAIN_MM3, 'maxTiltDeg': max(TILT_RINGS_DEG),
            'originOffsetsMm': list(ORIGIN_OFFSETS_MM)}


def entry_zone_mask(plan):
    """Table columns inside the opened dura less ENTRY_ZONE_MARGIN_MM: where a corticotomy may be made."""
    from scipy import ndimage
    scene = plan.scene
    dura = np.asarray(scene.properties['operativeExposureV1']['bodies']['dura']['cells'], dtype=np.int64)
    aperture = np.zeros(scene.shape[:2], dtype=bool)
    aperture.ravel()[np.unique(dura // scene.shape[2])] = True
    aperture = ndimage.binary_fill_holes(ndimage.binary_closing(aperture, iterations=1))
    inner = _edt(aperture, scene.spacing[:2])
    return inner > ENTRY_ZONE_MARGIN_MM + .5 * float(scene.spacing[0])


def enable_projection(plan):
    """Admit the projection corticotomy: corridor over the planned extent's columns inside the entry zone.

    Bounded by the opened dura (``entry_zone_mask``); the engine's own guards still refuse an intracranial
    instrument on a retained cranial layer (``OPERATIVE_DEEP_INSTRUMENT_ON_CRANIAL_LAYER``) and any shaft contact.
    """
    columns = plan.extent_now.any(axis=2)
    zone = entry_zone_mask(plan)
    k_top = plan.extent_now.shape[2] - 1 - np.argmax(plan.extent_now[:, :, ::-1], axis=2)
    plan.projection_columns = columns & zone
    plan.projection_roof_z = plan.scene.affine[2, 3] + k_top * plan.scene.spacing[2]
    return {'columns': int(plan.projection_columns.sum()), 'extentColumns': int(columns.sum()),
            'entryZoneColumns': int(zone.sum()),
            'bound': 'opened dura less 1 mm (entry zone); engine guards: cranial layer, shaft collision'}


def _segment_distance(point, a, b):
    point, a, b = (np.asarray(v, dtype=float) for v in (point, a, b))
    ab = b - a
    t = np.clip((point - a) @ ab / max(ab @ ab, 1e-12), 0., 1.)
    return float(np.linalg.norm(point - (a + t * ab)))


def _tract_distance(plan, point):
    index = preoperative_index(plan, point)
    return math.inf if index is None else float(plan.d_tract[index])


def candidate_lines_v2(plan, aspirator, state):
    """Independent straight lines toward the uncovered planned extent, each from its own origin.

    Every line is checked on its own: admissible tissue all along (``line_from``), tilt at most the operator's
    42 degrees, shaft clearance of the mounted assembly, no closed wall patch within ``CLOSED_PATCH_RADIUS_MM``
    of its new path. A line ending at tract-adjacent wall is marked ``needsProbe`` with the depth it may reach
    before its own reading. Returns (rows with their swept cells, refused lines).
    """
    scene = plan.scene
    swept = aspirator.swept
    septum = septum_cells(plan, swept)
    step = max(1, int(round(EXTENT_TARGET_SPACING_MM / scene.spacing[0])))
    picks = np.argwhere((plan.inset >= EXTENT_INSET_MM) & ~swept)
    picks = picks[(picks % step == 0).all(axis=1)]
    extra = np.argwhere(septum & (plan.inset >= EXTENT_INSET_MM))
    targets = np.vstack([picks, extra]) if len(extra) else picks
    closed = np.array([p['pointMm'] for p in state.get('closedPatches', ())], dtype=float).reshape(-1, 3)
    cleared = np.array([p['pointMm'] for p in state.get('clearedPatches', ())], dtype=float).reshape(-1, 3)
    centre = plan.pivot
    max_tilt = max(TILT_RINGS_DEG)
    rows, refused, seen = [], [], set()
    counts = {'targets': int(len(targets)), 'targetInClosedPatch': 0, 'noAdmissibleLine': 0, 'duplicate': 0}
    for ijk in targets:
        target = scene.affine[:3, :3] @ ijk + scene.affine[:3, 3]
        if len(closed) and np.min(np.linalg.norm(closed - target, axis=1)) <= CLOSED_PATCH_RADIUS_MM:
            counts['targetInClosedPatch'] += 1
            continue
        toward = centre[:2] - target[:2]
        radial = float(np.linalg.norm(toward))
        row, duplicate = None, False
        for offset in ORIGIN_OFFSETS_MM:
            shift = toward / radial * min(offset, radial) if radial > 1e-6 else np.zeros(2)
            origin = np.array([target[0] + shift[0], target[1] + shift[1], plan.pivot[2]])
            direction = target - origin
            if direction[2] >= -1e-6 or math.degrees(math.acos(-direction[2] / np.linalg.norm(direction))) > max_tilt:
                continue
            unit = direction / np.linalg.norm(direction)
            key = tuple(np.round(origin[:2], 1)) + tuple(np.round(unit, 2))
            if key in seen:
                duplicate = True
                continue
            seen.add(key)
            row = plan.line_from(origin, direction)
            if row is not None:
                break
        if row is None:
            counts['duplicate' if duplicate else 'noAdmissibleLine'] += 1
            continue
        d = np.asarray(row['direction'])
        origin = np.asarray(row['origin'])
        h = aspirator.h_point(d, origin)
        end = np.asarray(row['end'])
        summary = {'originMm': np.round(origin, 2).tolist(), 'direction': np.round(d, 4).tolist(),
                   'endMm': np.round(end, 2).tolist(), 'tiltDeg': round(row['tiltDeg'], 1)}
        if not aspirator.clearance.clear(h, d, start=0.):
            refused.append({**summary, 'reason': 'shaft-clearance'})
            continue
        roof_s = max(0., (plan.roof_z - origin[2]) / d[2]) if d[2] < 0 else 0.
        new_start = origin + roof_s * d
        near = [p for p in closed if _segment_distance(p, new_start, end) <= CLOSED_PATCH_RADIUS_MM]
        if near:
            refused.append({**summary, 'reason': 'closed-patch', 'patchMm': np.round(near[0], 2).tolist()})
            continue
        needs_probe, reach_s = False, row['endS']
        if _tract_distance(plan, end) <= TRACT_ADJACENT_MM and not (
                len(cleared) and np.min(np.linalg.norm(cleared - end, axis=1)) <= PROBE_FOOTPRINT_MM):
            needs_probe = True
            reach_s = 0.
            for s in np.arange(row['endS'], -1e-9, -.5):
                if _tract_distance(plan, origin + s * d) > TRACT_ADJACENT_MM:
                    reach_s = float(s)
                    break
        cells = _ball_mask_cells(plan, h, end)
        gain = float(np.count_nonzero(plan.extent_now[cells] & ~swept[cells])) * scene.voxel_mm3
        spent = aspirator.tissue[cells] & ~plan.tumour_now[cells] & ~swept[cells]
        points = np.column_stack(cells) @ scene.affine[:3, :3].T + scene.affine[:3, 3]
        ij = np.column_stack(cells)[:, :2]
        corridor = spent & plan.projection_columns[ij[:, 0], ij[:, 1]] & (
            points[:, 2] >= plan.projection_roof_z[ij[:, 0], ij[:, 1]] - EXTENT_INSET_MM - .5)
        row.update(gainMm3=gain, nonTargetMm3=float(np.count_nonzero(spent & ~corridor)) * scene.voxel_mm3,
                   corticotomyMm3=float(np.count_nonzero(corridor)) * scene.voxel_mm3,
                   radialMm=radial, septum=bool(np.count_nonzero(septum[cells])), needsProbe=needs_probe,
                   probeFromS=reach_s, endTractEstimateMm=_tract_distance(plan, end))
        rows.append((row, cells))
    return rows, refused, counts


def select_lines_v2(plan, aspirator, state, limit=EXTENT_LINES_PER_STAGE):
    """Greedy as the recorded operator (septa first, then most opened extent, gain - 2 x non-target > 0, at least
    EXTENT_MIN_GAIN_MM3), over independent lines; returns (chosen, refused, counts)."""
    rows, refused, counts = candidate_lines_v2(plan, aspirator, state)
    swept = aspirator.swept.copy()
    chosen = []
    while rows and len(chosen) < limit:
        best, best_score = None, None
        for index, (row, cells) in enumerate(rows):
            gain = float(np.count_nonzero(plan.extent_now[cells] & ~swept[cells])) * plan.scene.voxel_mm3
            score = (bool(row['septum']), gain - 2. * row['nonTargetMm3'])
            if gain >= EXTENT_MIN_GAIN_MM3 and score[1] > 0. and (best_score is None or score > best_score):
                best, best_score = index, score
        if best is None:
            break
        row, cells = rows.pop(best)
        swept[cells] = True
        chosen.append(row)
    for row, _ in rows:
        refused.append({'originMm': np.round(row['origin'], 2).tolist(), 'direction': np.round(row['direction'], 4).tolist(),
                        'endMm': np.round(row['end'], 2).tolist(), 'tiltDeg': round(row['tiltDeg'], 1),
                        'reason': 'gain-below-minimum-or-cost', 'gainMm3': row['gainMm3'],
                        'nonTargetMm3': row['nonTargetMm3']})
    chosen.sort(key=lambda row: (not row['septum'], row['radialMm'], row['azimuthRad']))
    return chosen, refused, counts


def all_remaining_in_closed_patches(plan, aspirator, patches):
    """True when uncovered reachable extent remains and all of it lies inside closed wall patches."""
    if not patches:
        return False
    picks = remaining_targets(plan, aspirator)
    if not len(picks):
        return False
    points = picks @ plan.scene.affine[:3, :3].T + plan.scene.affine[:3, 3]
    centres = np.array([p['pointMm'] for p in patches], dtype=float)
    nearest = np.min(np.linalg.norm(points[:, None, :] - centres[None, :, :], axis=2), axis=1)
    return bool(np.all(nearest <= CLOSED_PATCH_RADIUS_MM))


def _line_part(row, s):
    d = np.asarray(row['direction'], dtype=float)
    return {**row, 'endS': float(s), 'end': (np.asarray(row['origin'], dtype=float) + s * d).tolist()}


def work_line_v2(live, right, plan, aspirator, state, row, number, label):
    """One admitted line: work it, or work it to its probe depth, read the wall, then advance or close a patch."""
    record = {'stage': number, 'originMm': np.round(row['origin'], 2).tolist(),
              'direction': np.round(row['direction'], 4).tolist(), 'endMm': np.round(row['end'], 2).tolist(),
              'tiltDeg': round(row['tiltDeg'], 1), 'gainMm3': row['gainMm3'], 'nonTargetMm3': row['nonTargetMm3'],
              'corticotomyMm3': row['corticotomyMm3'], 'septum': row['septum'], 'needsProbe': row['needsProbe'],
              'endTractEstimateMm': row['endTractEstimateMm'], 'firstAction': live.rows[-1]['index'] + 1}
    entries = []
    if not row['needsProbe']:
        entries.append(aspirator.run(row, label))
        record['decision'] = 'worked'
    else:
        d = np.asarray(row['direction'], dtype=float)
        h = aspirator.h_point(d, row['origin'])
        start = max(row['probeFromS'], float((np.asarray(h) - np.asarray(row['origin'])) @ d) + 1.)
        if row['probeFromS'] > 0.:
            entries.append(aspirator.run(_line_part(row, row['probeFromS']), label + ' to the probe depth'))
        aspirator.leave('Withdraw the aspirator before reading the wall ahead')
        tip = np.asarray(row['origin'], dtype=float) + start * d
        if entries and entries[-1].get('status') == 'worked':
            tip = np.asarray(entries[-1]['tipMm'])
        reading = probe_on_line(live, right, d, tip - d, advance=PROBE_ADVANCE_MM)
        distance, nearest = tract_estimate(plan, reading)
        record['probe'] = {'contactDetected': bool(reading and reading.get('contactDetected')),
                           'registeredPositionTableMm': reading.get('position') if reading else None,
                           'estimatedDistanceOutsideLesionMm': distance,
                           'engineNearestTract': nearest[1] if nearest else None,
                           'engineNearestTractMm': nearest[0] if nearest else None,
                           'actionNumber': live.rows[-1]['index']}
        if distance is None:
            record['decision'] = 'refused: probe gave no registered reading, the line stays at its probe depth'
        elif distance <= STOP_BAND_MM:
            patch = {'pointMm': list(reading['position']), 'radiusMm': CLOSED_PATCH_RADIUS_MM,
                     'readingMm': distance, 'stage': number, 'actionNumber': live.rows[-1]['index']}
            state.setdefault('closedPatches', []).append(patch)
            record['decision'] = 'closed: the reading is inside the stop band; this wall patch is closed'
        else:
            state.setdefault('clearedPatches', []).append(
                {'pointMm': list(reading['position']), 'radiusMm': PROBE_FOOTPRINT_MM, 'readingMm': distance,
                 'stage': number, 'actionNumber': live.rows[-1]['index']})
            contact = float((np.asarray(reading['position']) - np.asarray(row['origin'])) @ d)
            advance = min(row['endS'], contact + PROBE_FOOTPRINT_MM)
            record['decision'] = f'advanced on the reading to {advance:.1f} mm of {row["endS"]:.1f} mm'
            if advance > max(row['probeFromS'], 0.) + .5:
                entries.append(aspirator.run(_line_part(row, advance), label + ' after the wall reading'))
    worked = [e for e in entries if e.get('status') == 'worked']
    record.update(lastAction=live.rows[-1]['index'], statuses=[e.get('status') for e in entries])
    state.setdefault('lineAdmission', []).append(record)
    if not worked:
        return None
    tip = np.asarray(worked[-1]['tipMm'])
    line = {'direction': row['direction'], 'origin': row['origin'], 'tipMm': tip.tolist(), 'tiltDeg': row['tiltDeg'],
            'azimuthRad': row['azimuthRad'], 'stage': number,
            'reachedFraction': worked[-1]['reachedPoses'] / worked[-1]['plannedPoses'], 'septum': row['septum']}
    state['lines'].append(line)
    return line


def _past_wall_deadline(live):
    from time import perf_counter
    deadline = getattr(live, 'wall_deadline', None)
    return deadline is not None and perf_counter() > deadline


def _plain(value):
    """A selected line as JSON (numpy arrays and scalars to lists and floats)."""
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, np.ndarray)):
        return [_plain(v) for v in value]
    if isinstance(value, np.generic):
        return value.item()
    return value


def pause_between_lines(live, state, aspirator, number, part, remaining):
    """Stop a chunk between two lines of a stage: the aspirator leaves, the lines still to work are saved
    with the state in a checkpoint, and the next chunk resumes them unchanged (no reselection)."""
    aspirator.leave('Withdraw the aspirator along the line at a chunk boundary')
    state['pendingLines'] = {'stage': number, 'part': part, 'rows': _plain(remaining)}
    _save_state(live, state, aspirator)
    live.save(f'resection-stage-{number}-part-{part}')
    raise WallBudgetSpent(f'between lines of extent stage {number} at action {live.rows[-1]["index"]}')


def extent_stages_v2(live, left, right, plan, aspirator, state):
    """Extent stages of operator v2: independent lines, probe before tract-adjacent wall, local closure.

    Stop rules: no admissible line opens EXTENT_MIN_GAIN_MM3; every remaining reachable target lies in a closed
    wall patch; vascular risk; uncontrolled bleeding; or EXTENT_STAGE_LIMIT extent stages (the recorded budget).
    """
    from time import perf_counter
    first = len(STAGES) + 1
    plan.septa_first = True
    state.setdefault('projectionCorticotomy', enable_projection(plan))
    state.setdefault('closedPatches', [])
    ledger = state.setdefault('stageLedger', [])
    for number in range(first, first + EXTENT_STAGE_LIMIT):
        progress = stage_progress(state, number)
        if progress == 'completed':
            continue
        pending = state.get('pendingLines')
        if pending is not None and pending['stage'] == number:
            progress = 'lines-pending'
        check_wall_budget(live, f'extent stage {number}')
        began = {'stage': number, 'resumedFrom': progress, 'firstAction': live.rows[-1]['index'] + 1,
                 'startSimulatedSeconds': live.view['metrics']['elapsedSeconds'], '_wall': perf_counter()}
        if progress in ('not-started', 'lines-pending'):
            if progress == 'lines-pending':
                rows, part = pending['rows'], pending['part'] + 1
                state.pop('pendingLines')
            else:
                select_began = perf_counter()
                rows, refused, counts = select_lines_v2(plan, aspirator, state)
                state.setdefault('lineRefusals', []).append(
                    {'stage': number, 'counts': counts, 'lines': refused,
                     'selectionWallSeconds': round(perf_counter() - select_began, 1)})
                part = 1
        if progress == 'not-started':
            if not rows:
                if all_remaining_in_closed_patches(plan, aspirator, state['closedPatches']):
                    return ('functional-risk', f'Stage {number}: every remaining reachable target lies inside a wall '
                            f'patch closed by a probe reading within the {STOP_BAND_MM:g} mm stop band.')
                return ('limited-exposure', f'Stage {number}: no independent straight line through the projection '
                        f'corticotomy opens at least {EXTENT_MIN_GAIN_MM3:g} mm3 of the planned extent outside closed '
                        f'wall patches ({len(refused)} lines refused, {counts["noAdmissibleLine"]} targets without an '
                        'admissible line); the rest is beyond straight-tool access.')
        if progress in ('not-started', 'lines-pending'):
            if max(row['tiltDeg'] for row in rows) > ASSISTANT_CLEAR_TILT_DEG:
                park_assistant_far(live, left, aspirator=aspirator)
            worked = [line for line in state['lines'] if line.get('stage') == number]
            for position, row in enumerate(rows):
                if getattr(aspirator, 'vessel_injury', None) is not None:
                    break
                if position and _past_wall_deadline(live):
                    pause_between_lines(live, state, aspirator, number, part, rows[position:])
                line = work_line_v2(live, right, plan, aspirator, state, row, number,
                                    f'Debulk the planned extent on an independent line, stage {number}')
                if line is not None:
                    worked.append(line)
            aspirator.leave('Withdraw the aspirator along the line after the stage')
        else:
            worked = [line for line in state['lines'] if line.get('stage') == number]
        if getattr(aspirator, 'vessel_injury', None) is not None:
            state['vesselInjuryAction'] = aspirator.vessel_injury
        shape = cavity_shape(plan, aspirator.swept)
        if progress == 'field-controlled':
            control = next(row for row in reversed(state['fieldControl']) if row['stage'] == number)
        else:
            control = stage_field_control(live, left, right, plan, aspirator, state, number)
        review, line = review_stage(live, left, right, plan, state, number, worked, aspirator)
        review['cavityShape'] = shape
        state['completedStages'].append(number)
        probe = review.get('probe') or {}
        distance = probe.get('estimatedDistanceOutsideLesionMm')
        if distance is not None and distance <= STOP_BAND_MM and probe.get('registeredPositionTableMm') is not None:
            state['closedPatches'].append({'pointMm': list(probe['registeredPositionTableMm']),
                                           'radiusMm': CLOSED_PATCH_RADIUS_MM, 'readingMm': distance,
                                           'stage': number, 'source': 'stage review'})
        note = (f"Stage {number}: {len(worked)} independent lines "
                f"({sum(bool(item.get('septum')) for item in worked)} septa). Cavity {shape['connectedComponents']} "
                f"component(s). Tract outside lesion at the review wall {'unknown' if distance is None else f'{distance:.1f} mm'}; "
                f"{len(state['closedPatches'])} wall patch(es) closed (radius {CLOSED_PATCH_RADIUS_MM:g} mm). "
                + _window_note(control['window'], 'Tamponade window') + ' '
                + _window_note(review['window'], 'Review window'))
        stop = None
        gain = review['window'].get('visibleGainMm3')
        if state.get('vesselInjuryAction') is not None:
            stop = ('vascular-risk', note + f" A vessel wall failed at action {state['vesselInjuryAction']}.")
        elif gain is not None and gain >= UNCONTROLLED_RETURN_MM3 and review['suction']['unreachablePools']:
            stop = ('uncontrolled-bleeding', note + ' Brisk return refills the bed beyond suction reach.')
        elif all_remaining_in_closed_patches(plan, aspirator, state['closedPatches']):
            stop = ('functional-risk', note + ' Every remaining reachable target lies in a closed wall patch.')
        entry = {k: v for k, v in began.items() if not k.startswith('_')}
        entry.update(lastAction=live.rows[-1]['index'], actions=live.rows[-1]['index'] - began['firstAction'] + 1,
                     simulatedSeconds=live.view['metrics']['elapsedSeconds'] - began['startSimulatedSeconds'],
                     wallSeconds=perf_counter() - began['_wall'], linesWorked=len(worked),
                     septumLines=sum(bool(item.get('septum')) for item in worked),
                     closedPatches=len(state['closedPatches']), clearedPatches=len(state.get('clearedPatches', ())),
                     tamponadeWindow=_window_note(control['window'], 'Tamponade window'),
                     reviewWindow=_window_note(review['window'], 'Review window'),
                     reviewVisibleGainMm3=gain, stop=stop[0] if stop else None, debrief=debrief_ledger(live, plan))
        ledger.append(entry)
        _save_state(live, state, aspirator)
        if stop is not None:
            return stop
        assess(live, right, 'continue', 'planned-accessible-tissue', note)
        _save_state(live, state, aspirator)
        live.save(f'resection-stage-{number}')
    return ('declared-budget-spent', f'The declared operator time budget of {EXTENT_STAGE_LIMIT} extent stages is '
            'spent; the uncovered planned extent is left in place (residual in the debrief).')
