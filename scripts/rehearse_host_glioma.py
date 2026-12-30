#!/usr/bin/env python3
"""Run a complete operative rehearsal on a host head through the desktop's public actions.

The source is a case written by build_host_glioma_rehearsal.py. Every motion is
a checked engine action submitted through the same bridge the desktop uses. The
operator works in the operating-table frame (see host_rehearsal_frame.py); the
engine receives and records patient RAS millimetres. Each named checkpoint is
saved as an editable workspace with its accepted action receipt.

  rehearse_host_glioma.py run SOURCE --landmarks LANDMARKS.json --output DIRECTORY [--through STAGE]
  rehearse_host_glioma.py run CHECKPOINT --resume --landmarks LANDMARKS.json --output NEW_DIRECTORY [--through STAGE]
  rehearse_host_glioma.py run CHECKPOINT --resume --direct --landmarks LANDMARKS.json --output DIRECTORY [--through STAGE]
  rehearse_host_glioma.py audit DIRECTORY/complete.ressectionlab [--require-complete]

``--direct`` resumes a saved checkpoint package from its embedded engine state
(a few seconds, no replay of the prefix) and submits each new action to that
engine with ``SurgicalEngine.step``, the same step the bridge's practice branch
takes. Packages are written in the bridge's format on the same branch, so
``engine_segment_bench.py --from checkpoint`` re-executes the new actions and
checks every recorded state id. With ``--direct`` the output directory may
already exist (staged runs resume into it); a package is never overwritten.

``--declare-models integrated`` (with ``--direct``) records the ``configure``
declarations of stepping revision 2 (40 Hz world clock), the sub-cell removal
field and fluid law revision 2, in that order. An intact run positions the
head before declaring the models. A resumed run forks the saved state into
a new practice episode and declares the models as its first new actions.

``--declare-models sandbox`` declares the sandbox's integrated configuration,
the values the desktop declares (desktop/src/integrated-configuration.json):
on an intact run stepping revision 2, removal field revision 2 and fluid law
revision 4 after the position; on a resumed dura-open state the inserted tools
leave by their last recorded exit, then Hex8 revision 4, inactive CUSA
contact, embedded vessels (or a not-applicable note with the nearest lumen
distance) and the arachnoid at the patch centre by rule
(scripts/integrated_rehearsal.py).

  rehearse_host_glioma.py replay SOURCE --landmarks L --recorded PACKAGE --output DIR [--cutter cusa]

re-executes the recorded public actions of PACKAGE on a bound intact SOURCE
under the sandbox set: the recorded model declarations are replaced by the
opening part, the patch part is declared at the first declaration state, and
the run stops at the cutter's stand-off (before its first apply). It saves
DIR/cusa-standoff.ressectionlab with its receipt and replay-summary.json.
  rehearse_host_glioma.py reopen CHECKPOINT --output NEW_DIRECTORY
"""
from __future__ import annotations

import argparse
from contextlib import closing
import copy
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]

STAGES = ('approach', 'scalp', 'bone', 'dura', 'treatment', 'closure')


# The integrated model set of November 30 (docs/surgical-physics-v2.md, docs/cusa-contact-model.md):
# stepping revision 2 first (fluid law 2 requires it in the engine; the bridge admits the removal field
# only on a stepping-revision-2 episode), then the removal field, then fluid law 2 (needs a patient position).
WORLD_CLOCK_HZ = 40


def integrated_declarations():
    """The ``configure`` actions an integrated fork records first, in the order the engine and bridge admit."""
    from resectionlab import surgical_removal_field as removal_field
    return [{'slot': 'left', 'operation': 'configure', 'steppingRevision': 2, 'worldClockHz': WORLD_CLOCK_HZ},
            {'slot': 'left', 'operation': 'configure', 'removalField': removal_field.default_declaration()},
            {'slot': 'left', 'operation': 'configure', 'fluidLawRevision': 2}]


def sandbox_declarations(engine=None, landmarks=None, recorded=()):
    """The sandbox set (scripts/integrated_rehearsal.py, desktop/src/integrated-configuration.json).

    Intact (no engine): the opening part, recorded after the position. On a dura-open saved state: the opening
    items not yet recorded, then the patch part at the patch centre by rule; the state must be a declaration
    state. Returns (actions, notes).
    """
    from integrated_rehearsal import opening_declarations, patch_centre, patch_declarations, setup_blockers
    opening = opening_declarations()
    if engine is None:
        return opening, []
    blockers = setup_blockers(engine, landmarks)
    if blockers:
        raise ValueError('NOT_A_DECLARATION_STATE: ' + ', '.join(blockers))
    declared = declared_models(recorded)
    actions = [a for a in opening if not any(k in declared for k in a if k not in ('slot', 'operation'))]
    centre, source = patch_centre(engine, landmarks)
    if centre is None:
        raise ValueError('PATCH_CENTRE_UNKNOWN: no cortical-contact landmark and no dural opening in the scene')
    patch, notes = patch_declarations(engine, centre)
    return actions + patch, [{'item': 'patchCentre', 'centerRasMm': centre, 'source': source}, *notes]


MODEL_KEYS = ('steppingRevision', 'worldClockHz', 'removalField', 'fluidLawRevision', 'tissueMechanics',
              'cusaPassiveContactRevision', 'embeddedVessels', 'membranes')


class _AnyReason:
    def __contains__(self, reason):
        return True


def replay_standoff(live, recorded, landmarks, *, cutter='cusa', receipt=None, settle_seconds=0.,
                    stage_registered_site=False, stepping_revision=None):
    """Re-execute recorded public actions on a bound intact case under the sandbox set, to the cutter's stand-off.

    The recorded model declarations are replaced by the sandbox opening part, declared where the first of them was
    recorded. After every accepted action, the first declaration state (integrated_rehearsal.setup_blockers) gets
    the patch part at the patch centre by rule. The run stops before the first activation of ``cutter`` (its
    stand-off: exchanged, placed and moved, not yet applied). A recorded partial is admitted; every status is
    compared with the recorded receipt when one is given. With ``settle_seconds``, at the first state after the
    opening where both tools are out and only the lattice blocks, the operator waits (recorded 1 s inspect actions,
    at most that long) for it to come to rest. Returns a summary.
    """
    from integrated_rehearsal import setup_blockers
    opening, _ = sandbox_declarations()
    if stepping_revision is not None:
        opening[0]['steppingRevision'] = stepping_revision
    opened = patch_at = None
    notes, differences, blockers = [], [], {}
    holder = None
    waited, waits = 0., []
    statuses = {row['index']: row for row in (receipt or {}).get('actions', [])}
    for index, action in enumerate(recorded):
        if action.get('operation') == 'configure' and any(k in action for k in MODEL_KEYS):
            if opened is None:
                for item in opening:
                    names = sorted(k for k in item if k not in ('slot', 'operation'))
                    live.step('Declare the model: ' + ', '.join(names), item)
                opened = len(live.engine.actions)
            continue
        slot = action.get('slot')
        if action.get('operation') == 'exchange':
            if stage_registered_site and patch_at is not None and action.get('instrument') == cutter:
                break
            holder = slot if action.get('instrument') == cutter else (None if slot == holder else holder)
        if holder is not None and slot == holder and action.get('operation') == 'apply':
            break
        outcome = live.step(f"Recorded action {index}: {action.get('operation')}", copy.deepcopy(action),
                            allowed_partial=_AnyReason())
        row = statuses.get(index + 1)
        if row is not None and row['status'] != outcome['status']:
            differences.append({'recordedIndex': index, 'recorded': row['status'], 'now': outcome['status'],
                                'reason': outcome.get('reason')})
        if opened is not None and patch_at is None:
            found = setup_blockers(live.engine, landmarks)
            if found and settle_seconds > waited and set(found) <= {'lattice moving', 'lattice displaced'}:
                while found and waited < settle_seconds:
                    live.step('Wait for the brain to come to rest', {'slot': 'right', 'operation': 'inspect', 'duration': 1.})
                    waited += 1.
                    found = setup_blockers(live.engine, landmarks)
                waits.append({'afterRecordedIndex': index, 'seconds': waited, 'blockers': found})
                settle_seconds = 0.
            if not found:
                actions, notes = sandbox_declarations(live.engine, landmarks, live.rows)
                for item in actions:
                    names = sorted(k for k in item if k not in ('slot', 'operation'))
                    live.step('Declare the model: ' + ', '.join(names), item)
                patch_at = {'recordedIndex': index, 'position': len(live.engine.actions) - len(actions),
                            'stateId': live.rows[-len(actions) - 1]['stateAfter']} if actions else None
            elif 'dura not open' not in found:
                key = ', '.join(found)
                blockers[key] = blockers.get(key, 0) + 1
    else:
        index = None
    return {'openingDeclaredAt': opened, 'patchDeclared': patch_at, 'notes': notes,
            'stoppedBeforeRecordedIndex': index, 'cutterSlot': holder, 'statusDifferences': differences, 'waits': waits,
            'blockersAfterOpening': blockers}


def declared_models(rows):
    """Model declarations among the recorded actions (public: they are the episode's own configure actions)."""
    found = {}
    for row in rows:
        action = row['action']
        if action.get('operation') != 'configure':
            continue
        for key in ('steppingRevision', 'worldClockHz', 'removalField', 'fluidLawRevision', 'tissueMechanics',
                    'cusaPassiveContactRevision', 'embeddedVessels', 'membranes'):
            if key in action:
                found[key] = action[key]
    return found


def perform(live, landmarks, through, stop_after=None):
    """Advance from the intact source, or from a named checkpoint, through the requested stage.

    A checkpoint that paused for reassessment, or one saved by the staged
    continuation, resumes with the continuation stages of host_staged_operation.
    """
    from host_rehearsal_actions import CHECKPOINTS, hands
    if live.scene.identity != landmarks['sceneId']:
        raise ValueError('Source geometry and landmarks differ')
    left, right = hands(live)
    checkpoints = CHECKPOINTS
    pending = getattr(live, 'opening_declarations', None) or ()
    field_clearing = ('fluidLawRevision' in declared_models(live.rows)
                      or any('fluidLawRevision' in action for action in pending))
    if landmarks.get('accessStrategyV1') or landmarks.get('accessStrategyV2'):
        from host_rehearsal_actions import _seat_planned_kerf, planned_kerf
        from host_staged_operation import continuation_checkpoints
        through_corticotomy = next(i + 1 for i, item in enumerate(checkpoints) if item[0] == 'after-cusa')
        continuation = continuation_checkpoints(field_clearing=field_clearing)
        registration = next(i for i, item in enumerate(continuation) if item[0] == 're-registered')
        checkpoints = checkpoints[:through_corticotomy] + continuation[registration:]
        if (landmarks.get('accessStrategyV1') or {}).get('kerfPlanner') == 'interpolated-window-v1':
            after_pilot = next(i + 1 for i, item in enumerate(checkpoints) if item[0] == 'bone-pilot')
            checkpoints.insert(after_pilot, ('bone-guard-seated', 'bone', _seat_planned_kerf))
            if live.resume is None:
                planned_kerf(live, landmarks)
    names = [name for name, *_ in checkpoints]
    if landmarks.get('accessStrategyV2') and live.resume is not None:
        # Operator v2 continues a recorded checkpoint: its plan is adopted on a copy of the recorded state.
        from host_staged_operation import strategy_record
        live.live.adopt_strategy = strategy_record(landmarks)
    if live.resume is not None and live.resume not in names:
        from host_staged_operation import continuation_checkpoints, resume_index
        # Under fluid law 2 the operator clears the field before resecting and again after haemostasis.
        checkpoints = continuation_checkpoints(field_clearing=field_clearing)
        first = resume_index(live, checkpoints)
    else:
        first = 0 if live.resume is None else names.index(live.resume) + 1
    for name, phase, work in checkpoints[first:]:
        if STAGES.index(phase) > STAGES.index(through):
            return
        if getattr(live, 'wall_deadline', None) is not None and live.rows:
            from host_staged_operation import check_wall_budget
            check_wall_budget(live, name)
        live.phase = phase
        work(live, landmarks, left, right)
        live.save(name)
        if name == stop_after:
            return


def save_run_endpoint(live, through, *, stop_after):
    if stop_after is not None:
        return
    if through == 'closure':
        if not live.view['operativeExposureV1'].get('complete'):
            raise ValueError('Closure has not reached the engine completion gate')
        live.save('complete')
    else:
        live.save('early-' + through)


def stand_off_refusal(preview, baseline):
    """A positive motion status in injury mode can still include tissue damage."""
    if preview['status'] != 'accepted':
        return preview.get('reason') or preview['status']
    for event in preview.get('events', ()):
        if event['kind'] in ('contusion', 'laceration', 'plunge', 'avulsion', 'protected_contact', 'vessel_injury'):
            return event.get('code') or event['kind']
    if any(preview['metrics'][key] > baseline[key] for key in ('targetRemovedMm3', 'nonTargetRemovedMm3')):
        return 'CUSA_STANDOFF_REMOVED_TISSUE'
    return None


def stage_prepared_cusa(table, site, *, check_vessels, access_reason):
    """Check the entire inactive insertion on a fork before recording any of it."""
    import numpy as np
    from glioma_walkthrough_actions import DOWN, pose
    from resectionlab import surgical_cusa_flat_tip as flat_tip
    from resectionlab.surgical_operative_exposure import prepared_corridor_blocker

    live = table.live
    engine = live.engine
    reference = table.frame.point(site)
    clearance = 2. * flat_tip.outer_radius(engine)
    point = [reference[0], reference[1], reference[2] + clearance]
    ras_standoff = table.frame.ras_point(point)
    if access_reason is None:
        access_reason = prepared_corridor_blocker(engine, site, check_vessels=check_vessels, full_profile=True)
    if access_reason is None:
        exchanges = []
        for side, tool in (('left', 'frazier_suction'), ('right', 'cusa')):
            slot = engine.state['slots'][side]
            if slot['instrument'] == tool or (side == 'left' and slot['instrument'] == 'brain_retractor'):
                continue
            exchanges.append((f'Select {tool} for the intradural {side} hand',
                              {'slot': side, 'operation': 'exchange', 'duration': .1, 'instrument': tool}))
        slot = engine.state['slots']['right']
        parked = table.frame.point(slot['position'])
        quaternion = table.frame.quaternion(slot['quaternion'])
        upper_corner = live.scene.points([live.scene.labels.size - 1])[0]
        height = max(parked[2], table.frame.point(upper_corner)[2]) + 3.
        insertion = []
        for label, operation, target, duration in (
            ('Mount CUSA at the parked hand', 'place', pose(parked, quaternion), .1),
            ('Lift CUSA above the working grid', 'move', pose([*parked[:2], height], quaternion), .8),
            ('Align CUSA over the declared patch column', 'move', pose([*reference[:2], height], DOWN), .7),
        ):
            insertion.append((label, {'slot': 'right', 'operation': operation, 'duration': duration, 'pose': target}))
        insertion.append(('Stage inactive CUSA above the registered cortical work site',
                          {'slot': 'right', 'operation': 'move', 'duration': .8,
                           'path': [pose([*reference[:2], height], DOWN), pose(point, DOWN)]}))
        probe = engine.fork()
        baseline = probe.metrics()
        for _, action in (*exchanges, *insertion):
            result = probe.step(table.frame.ras_action(action), check=live.check)
            access_reason = stand_off_refusal({**result, 'metrics': probe.metrics()}, baseline)
            if access_reason is not None:
                break
        if access_reason is None:
            # Recheck the corridor through to cortex with the actual inserted
            # assembly and the post-positioning anatomy.
            inserted = probe.state['slots']['right']
            if (not inserted['inserted'] or inserted['active']
                    or not np.allclose(inserted['position'], ras_standoff, rtol=0., atol=1.e-6)):
                access_reason = 'CUSA_STANDOFF_POSE_NOT_REACHED'
            else:
                access_reason = prepared_corridor_blocker(probe, site, check_vessels=check_vessels, full_profile=True)
    if access_reason is not None:
        return {'cusaAccess': 'view-only', 'cusaAccessReason': access_reason,
                'cusaStandoffRasMm': ras_standoff, 'cusaStandoffPlannedOnly': True}

    for label, action in exchanges:
        table.step(label, action)
    live.save('cusa-approach-start')
    for label, action in insertion:
        table.step(label, action)
    return {'cusaAccess': 'clear', 'standOffAbovePosedPiaMm': clearance, 'cusaStandoffRasMm': ras_standoff}


def finish_exposed_field(live, landmarks, *, fixed_patch_column=False, check_vessels=True, access_reason=None):
    """Declare the patch on registered pia and stage CUSA outside that same surface."""
    from itertools import chain
    import numpy as np

    from glioma_walkthrough_actions import DOWN, pose
    from host_rehearsal_actions import hands
    from host_rehearsal_frame import TableEpisode
    from resectionlab import surgical_operative_exposure as exposure
    from resectionlab.surgical_patch_centre import patch_centre, registered_sites
    from resectionlab import surgical_tissue_mechanics_v4 as hex8

    if not exposure._access(live.engine):
        raise ValueError('STANDOFF_REQUIRES_OPEN_DURA')
    live.phase = 'dura'
    table = TableEpisode(live)
    left, right = hands(table)
    for hand in (left, right):
        row = hand.slot
        if row['inserted'] or row['active']:
            hand.withdraw(f'Withdraw the {hand.side} tool before staging the CUSA')
    declared = declared_models(live.rows)
    if not hex8.enabled(live.engine):
        if 'fluidLawRevision' not in declared:
            raise ValueError('STANDOFF_REQUIRES_SANDBOX_OPENING_DECLARATIONS')
        actions, notes = sandbox_declarations(live.engine, landmarks, live.rows)
        for action in actions:
            names = sorted(k for k in action if k not in ('slot', 'operation'))
            live.step('Declare the model: ' + ', '.join(names), action)
    else:
        notes = []
    patch = live.engine.state[hex8.FIELD]['declaration']
    if fixed_patch_column:
        from resectionlab.surgical_patch_centre import REGISTERED_PIA
        centre, source = patch['centerRasMm'], REGISTERED_PIA
    else:
        centre, source = patch_centre(live.scene, landmarks)
    if centre is None:
        raise ValueError('PATCH_CENTRE_UNKNOWN: no supported registered pia inside the dural opening')
    sites = registered_sites(live.scene, landmarks, engine=live.engine)
    if fixed_patch_column:
        # A prepared start keeps the declared approach column when testing clearance.
        inverse = live.scene.inverse
        column = (inverse[:2, :3] @ centre + inverse[:2, 3]).round().astype(int)
        sites = (site for site in sites if np.array_equal(
            (inverse[:2, :3] @ site[0] + inverse[:2, 3]).round().astype(int), column))
    sites = iter(sites)
    first = next(sites, None)
    if fixed_patch_column:
        if first is None:
            site = np.asarray(centre)
            access_reason = access_reason or 'STANDOFF_SURFACE_UNKNOWN'
        else:
            site = first[0]
        staged = stage_prepared_cusa(table, site, check_vessels=check_vessels, access_reason=access_reason)
        return {'patchCentreRasMm': patch['centerRasMm'], 'patchCentreSource': source, 'notes': notes,
                'posedPiaRasMm': site.tolist(), **({'posedPiaProposedOnly': True} if first is None else {}),
                'position': len(live.engine.actions),
                'stateId': live.engine.state_id, **staged}
    if first is None:
        raise ValueError('STANDOFF_SURFACE_UNKNOWN: no supported posed pia inside the dural opening')
    live.save('cusa-approach-start')
    baseline = live.engine.metrics()
    start = len(live.rows)
    right.prepare('cusa', table.frame.point(first[0]))
    for row in live.rows[start:]:
        reason = stand_off_refusal(row, baseline)
        if reason is not None:
            raise ValueError(f'CUSA_STANDOFF_PREPARATION_REFUSED: {reason}')
    working_radius = max(part['radiusMm'] for part in right.slot['contactGeometry'] if part['part'] == 'working')
    if patch['centerRasMm'] != centre:
        source = 'tissue mechanics centre already recorded in the source checkpoint'
    fixed_centre = table.frame.point(patch['centerRasMm'])
    refusals = {}
    for site, _ in chain((first,), sites):
        reference = table.frame.point(site)
        if max(abs(value - center) for value, center in zip(reference, fixed_centre)) >= patch['halfWidthMm']:
            continue
        for multiple in (2., 3., 4., 6.):
            clearance = multiple * working_radius
            point = [reference[0], reference[1], reference[2] + clearance]
            if point[2] >= right.slot['position'][2]:
                continue
            if max(abs(value - center) for value, center in zip(point, fixed_centre)) >= patch['halfWidthMm']:
                continue
            exterior = [reference[0], reference[1], right.slot['position'][2]]
            candidate = {'slot': right.side, 'operation': 'move', 'duration': .8,
                         'path': [pose(exterior, DOWN), pose(point, DOWN)]}
            result = table.command('preview', action=candidate)
            reason = stand_off_refusal(result, baseline)
            if reason is None:
                table.step('Stage inactive CUSA above the registered cortical work site', candidate)
                return {'patchCentreRasMm': patch['centerRasMm'], 'patchCentreSource': source, 'notes': notes,
                        'posedPiaRasMm': site.tolist(), 'refusedCandidates': refusals,
                        'cusaStandoffRasMm': table.frame.ras_point(point), 'position': len(live.engine.actions),
                        'stateId': live.engine.state_id}
            refusals[reason] = refusals.get(reason, 0) + 1
    raise ValueError('CUSA_STANDOFF_UNREACHABLE: ' + json.dumps(refusals, sort_keys=True))


def prove_patch_contact(live, landmarks):
    """Load the declared patch with a stock blunt cap and record the engine's contact witness."""
    import numpy as np
    from scipy.spatial.transform import Rotation
    from glioma_walkthrough_actions import DOWN, pose
    from host_rehearsal_actions import hands
    from host_rehearsal_frame import TableEpisode
    from resectionlab import surgical_passive_contact as passive
    from resectionlab.surgical_patch_centre import registered_sites
    from resectionlab.surgical_tissue_mechanics_v4 import FIELD
    from resectionlab.surgical_tool_profiles import PROFILE_INDEX, profile_segments

    table = TableEpisode(live)
    _, hand = hands(table)
    live.phase = 'dura'
    if FIELD not in live.engine.state:
        raise ValueError('PATCH_WITNESS_REQUIRES_DECLARED_HEX8')
    if hand.slot['inserted'] or hand.slot['active']:
        hand.withdraw('Withdraw CUSA before the independent patch contact witness')
    cap = next(part for part in profile_segments(PROFILE_INDEX['dissector'], 0.) if part[4] == 'blunt-hook')
    cap_radius = cap[2]
    outward = table.frame.rotation[:, 2]
    orientation = table.frame.ras_quaternion(DOWN)
    cap_offset = Rotation.from_quat(orientation).apply(cap[1])
    refusals = {}
    for site, normal in registered_sites(live.scene, landmarks, engine=live.engine):
        for fraction in (.125, .25, .5):
            target = site + cap_radius * (1. - fraction) * normal - cap_offset
            patch = live.engine.state[FIELD]['declaration']
            if np.linalg.norm(table.frame.vector(site - patch['centerRasMm']), ord=np.inf) >= patch['halfWidthMm']:
                continue
            slot = {'position': target.tolist(), 'quaternion': orientation}
            contact, reason, _ = passive.blunt_contact_status(live.engine, slot)
            if contact is None or float(contact.penetration.max()) <= 0.:
                reason = reason or 'no positive indentation'
                refusals[reason] = refusals.get(reason, 0) + 1
                continue
            point = table.frame.point(target)
            hand.prepare('dissector', point)
            request = {'slot': hand.side, 'operation': 'move', 'duration': .5, 'pose': pose(point)}
            preview = table.command('preview', action=request)
            if preview['status'] != 'accepted':
                reason = preview.get('reason') or preview['status']
                refusals[reason] = refusals.get(reason, 0) + 1
                continue
            table.step('Approach the registered cortex with the inactive dissector', request)
            hand.action('Advance the world with the blunt cap held at contact', 'inspect', .025)
            tick = live.engine.state[FIELD].get('lastTick') or {}
            load = (tick.get('passiveContact') or {}).get(hand.side) or {}
            force = float(load.get('forceN') or 0.)
            if force > 0.:
                return {'surfacePointRasMm': site.tolist(), 'surfaceNormalRasUnit': normal.tolist(),
                        'approachOutwardRasUnit': outward.tolist(), 'tipRasMm': target.tolist(),
                        'patchCentreRasMm': patch['centerRasMm'], 'iterations': tick.get('iterations'),
                        'maxDisplacementMm': tick.get('maxDisplacementMm'), 'admission': tick.get('admission'),
                        'contact': load, 'refusedCandidates': refusals, 'stateId': live.engine.state_id}
            reason = load.get('status') or 'no positive measured Hex8 contact load'
            refusals[reason] = refusals.get(reason, 0) + 1
            hand.withdraw('Disengage the inactive dissector after the contact query')
    raise ValueError('PATCH_CONTACT_NOT_WITNESSED: ' + json.dumps(refusals, sort_keys=True))


class DirectEpisode:
    """A resumed checkpoint driven in process: the DesktopEpisode surface over a SurgicalEngine.

    The engine starts from the package's embedded checkpoint state; its
    history is seeded from the receipt rows so the operator observation reads
    the same receipts a bridge session holds. Each accepted action is appended
    to the receipt in the desktop format.
    """

    def __init__(self, source, output, landmarks, declarations=None, *, check=lambda: None):
        from time import perf_counter
        from engine_segment_bench import expected_ids, load_package, start_from_checkpoint
        from resectionlab.imaging import load_case, read_case_artifacts
        from rehearse_glioma_walkthrough import file_hash
        begin = perf_counter()
        self.output = output
        self.check = check
        self.scene, record, self.branch = load_package(source)
        witness = json.loads(source.with_suffix('.json').read_text())
        if witness['sha256'] != file_hash(source) or witness['branchId'] != self.branch:
            raise ValueError('The checkpoint receipt does not match its package')
        self.engine, position = start_from_checkpoint(self.scene, record, source, expected_ids(source, record))
        if position != witness['position'] or self.engine.state_id != witness['finalId']:
            raise ValueError('The checkpoint state is not the receipt endpoint')
        self.rows = witness['actions']
        if [row['index'] for row in self.rows] != list(range(1, position + 1)):
            raise ValueError('The receipt does not hold one row per recorded action')
        previous = 0.
        history = []
        for row, action in zip(self.rows, self.engine.actions):
            history.append({'action': action, 'stateBefore': row['stateBefore'], 'stateAfter': row['stateAfter'],
                            'status': row['status'], 'reason': row.get('reason'),
                            'reasonCode': (row['reason'].split(':')[0] if row.get('reason') else None),
                            'completedFraction': row['completedFraction'], 'events': row['events'],
                            'elapsedSeconds': row['elapsedSeconds'] - previous})
            previous = row['elapsedSeconds']
        self.engine.history = history
        self.attempts = list(self.rows)
        self.parent, self.phase = witness['parent'], witness['stage']
        self.case_hash, self.episode = witness['caseHash'], self.branch
        self.resume = source.stem if position or source.stem != 'editable-start' else None
        self.case = load_case(source)
        self.artifacts = read_case_artifacts(source)
        self._view = None
        self.removal_debrief = None
        self.landmarks = landmarks
        if callable(declarations) and self.resume is None:
            declarations = declarations()[0]
        self.opening_declarations = declarations if self.resume is None else None
        if declarations and self.resume is not None:
            self._fork(declarations, witness)
        self._prepare_removal_debrief()
        self.loadSeconds = perf_counter() - begin
        print(f'direct resume {source.name} at {position} in {self.loadSeconds:.1f} s', flush=True)

    def _prepare_removal_debrief(self):
        from resectionlab import surgical_removal_field as removal_field
        if removal_field.enabled(self.engine):
            from removal_debrief import RemovalDebrief
            self.removal_debrief = RemovalDebrief(self.engine)

    def declare_intact_models(self):
        for action in self.opening_declarations or ():
            names = sorted(k for k in action if k not in ('slot', 'operation'))
            self.step('Declare the model: ' + ', '.join(names), action)
        self._prepare_removal_debrief()

    def _fork(self, declarations, witness):
        """A new practice episode from this saved state whose first recorded actions declare the models.

        Built as the bridge's resumeSavedState builds one (surgical_practice.start); the parent is
        the saved state at its position, which is not replay-verified here.
        """
        import copy
        from resectionlab import surgical_practice as practice
        record = json.loads(json.dumps(self.artifacts['surgical_toolbox']))
        snapshot = self.engine.snapshot()
        binding = practice.source_binding(self.engine, self.case_hash, snapshot, record)
        position = len(self.engine.actions)
        seal = practice.checkpoint(binding, record['branchId'], position, self.engine.state_id,
                                   self.engine.actions)['checkpointSeal']
        child = practice.start(self.engine, record, self.case_hash,
                               {'branchId': record['branchId'], 'position': position, 'checkpointSeal': seal}, self.scene)
        # The parent package carries no per-action timeline; the receipt rows hold it (save/open budget).
        child.pop('timeline', None)
        artifacts = copy.copy(self.artifacts)
        artifacts['surgical_toolbox'] = child
        self.artifacts = artifacts
        parent_branch, self.branch = self.branch, child['branchId']
        self.episode = self.branch
        self.parent = {'caseHash': self.case_hash, 'branchId': parent_branch, 'position': position,
                       'stateId': self.engine.state_id, 'file': witness['file'], 'sha256': witness['sha256'],
                       'grandparent': witness['parent'],
                       'resumedFromSavedState': True, 'replayVerified': False,
                       'label': ('Resumed from a saved state, not replay-verified; recorded under different laws '
                                 'from its parent (the declarations below are its first actions).')}
        self.phase = 'treatment'
        if callable(declarations):
            # A set computed from the state (the sandbox set): inserted tools leave by their slot's last recorded
            # exit first, then the set is built at the declaration state (integrated_rehearsal.py).
            from integrated_rehearsal import withdrawal
            for slot, row in sorted(self.engine.state['slots'].items()):
                if row['inserted'] or row['active']:
                    self.step(f'Withdraw the {slot} tool along its last recorded exit',
                              withdrawal({'actions': self.engine.actions}, slot)[1])
            declarations, self.parent['declarationNotes'] = declarations(self.engine, self.landmarks, self.rows)
            for note in self.parent['declarationNotes']:
                print('declaration note:', json.dumps(note), flush=True)
        for action in declarations:
            names = sorted(k for k in action if k not in ('slot', 'operation'))
            self.step('Declare the model: ' + ', '.join(names), action)
        self.parent['declarations'] = [row['action'] for row in self.rows[position:]]

    @property
    def view(self):
        if self._view is None:
            # displayFieldPoolsV1 is display only (no operator decision reads it). Under fluid law 2 it cannot
            # be built between the declaration and the first world tick (fluidBodiesV2 KeyError 'levelMm',
            # an engine defect recorded in docs/operative-rehearsal-resume.md), so the driver never builds it.
            self._view = self.engine.view(include_history=False, _omit_fields=('displayFieldPoolsV1',))
        return self._view

    @property
    def last(self):
        return {'position': len(self.engine.actions), 'view': self.view}

    def step(self, label, action, *, allowed_partial=()):
        from time import perf_counter
        before = self.engine.state_id
        debrief = self.removal_debrief
        if debrief is not None:
            debrief.begin_action()
        start = perf_counter()
        try:
            outcome = self.engine.step(action, check=self.check)
        finally:
            if debrief is not None:
                debrief.end_action()
        latency = (perf_counter() - start) * 1000
        self._view = None
        view = self.view
        row = {'index': len(self.engine.actions), 'phase': self.phase, 'label': label, 'action': action,
               'status': outcome['status'], 'reason': outcome.get('reason'), 'stateBefore': before,
               'stateAfter': view['stateId'], 'instrument': view['slots'][action['slot']]['instrument'],
               'acceptedPose': {k: view['slots'][action['slot']][k] for k in ('position', 'quaternion')},
               'operativeBodies': {k: {f: b[f] for f in ('status', 'angleRad', 'cutCount', 'heldBy')}
                                   for k, b in view['operativeExposureV1']['bodies'].items()},
               'completedFraction': outcome['completedFraction'], 'wallMs': latency,
               'elapsedSeconds': view['metrics']['elapsedSeconds'], 'events': outcome['events'],
               'metrics': {k: view['metrics'].get(k) for k in (
                   'targetRemovedMm3', 'nonTargetRemovedMm3', 'debrisMm3', 'debrisRemovedMm3',
                   'fluidAddedMm3', 'fluidPresentMm3', 'fluidEscapedMm3', 'fluidRemovedMm3')}}
        if debrief is not None and debrief.last is not None:
            row['removalDebrief'] = debrief.last  # Analysis only: swept and removed tissue of this action.
        self.attempts.append(row)
        if outcome['status'] == 'rejected':
            raise ValueError(f"{label}: {outcome['reason']}")
        if self.engine.actions[-1] != action:
            row['requestedAction'], row['action'] = action, self.engine.actions[-1]
        self.rows.append(row)
        print(f"{row['index']:4d}  {self.phase}  {label}  {row['status']}  {latency / 1000:.1f}s", flush=True)
        if row['index'] % 20 == 0:
            try:
                from dev_job import progress
                progress({'action': row['index'], 'total': None, 'label': label[:60],
                          'simulatedSeconds': row['elapsedSeconds']})
            except ImportError:
                pass
        if outcome['status'] == 'partial' and (outcome.get('reasonCode') or outcome['reason']) not in allowed_partial:
            raise ValueError(f"{label}: unexpected partial: {outcome['reason']}")
        return outcome

    def command(self, name, **arguments):
        if name != 'preview':
            raise ValueError('Only preview is available in a direct episode')
        return self.engine.preview(arguments['action'], include_view=False)

    def save(self, name):
        import copy
        from resectionlab.imaging import save_case
        from rehearse_glioma_walkthrough import dump, file_hash
        if name == 'last-accepted':
            name = f'last-accepted-{len(self.engine.actions)}'
        path = self.output / (name + '.ressectionlab')
        if path.exists():
            # A witness saved again by a later staged run (for example first-bipolar) keeps its position.
            name = f'{name}-{len(self.engine.actions)}'
            path = self.output / (name + '.ressectionlab')
        if path.exists():
            raise ValueError(f'{path.name} exists; a staged run never overwrites a package')
        artifacts = copy.copy(self.artifacts)
        toolbox = dict(artifacts['surgical_toolbox'])
        toolbox['branches'] = {**toolbox['branches'], self.branch: self.engine.snapshot()}
        toolbox['position'] = len(self.engine.actions)
        artifacts['surgical_toolbox'] = toolbox
        rules = {key: self.landmarks[key] for key in ('openingRule', 'patchSiteRule', 'lesionEvidence')
                 if key in self.landmarks}
        if rules:
            artifacts['host_opening'] = {'caseHash': self.case_hash, 'sceneId': self.scene.identity, **rules}
            if 'lesionEvidence' not in rules:
                data = self.case.metadata.get('data_case') or {}
                artifacts['host_opening']['unknown'] = sorted(set(self.case.unknowns) |
                                                             set(data.get('missing_anatomy') or ()))
        pending = path.with_suffix('.partial.ressectionlab')
        save_case(self.case, pending, artifacts=artifacts)
        pending.replace(path)
        result = {'schema': 'resectionlab.glioma-walkthrough-history.v1', 'caseHash': self.case_hash,
                  'branchId': self.episode, 'parent': self.parent, 'stage': self.phase, 'file': path.name,
                  'sha256': file_hash(path), 'position': len(self.engine.actions),
                  'finalId': self.engine.state_id, 'actions': self.rows, 'attempts': len(self.attempts),
                  'driver': 'direct in-process engine resumed from an embedded checkpoint state'}
        if self.parent.get('resumedFromSavedState'):
            result['provenance'] = self.parent['label']
            result['declaredModels'] = self.parent['declarations']
        bounds = {}
        for item in self.rows:
            phase = bounds.setdefault(item['phase'], {'first': item['index'], 'last': item['index']})
            phase['last'] = item['index']
        result['phaseBoundaries'] = bounds
        if self.attempts and self.attempts[-1]['status'] == 'rejected':
            result['lastRefusal'] = self.attempts[-1]
        dump(self.output / (name + '.json'), result)
        print(f"{name}   {result['position']}   {result['finalId']}   {path}", flush=True)
        try:
            from dev_job import progress
            progress({'action': result['position'], 'total': None, 'checkpoint': name,
                      'stateId': result['finalId']})
        except ImportError:
            pass


def effective_declarations(engine):
    """Read the effective model declarations from their state owners."""
    from resectionlab import surgical_cusa_inactive_contact as passive, surgical_embedded_vessels as vessels
    from resectionlab import surgical_fluid_hydrostatic as fluid, surgical_membranes as membranes
    from resectionlab import surgical_removal_field as removal, surgical_tissue_mechanics_v4 as hex8
    from resectionlab import surgical_world_clock as world

    state = engine.state
    clock = state[world.FIELD]
    return {
        'patientPosition': copy.deepcopy(state['patientPosition']),
        'stepping': {'steppingRevision': clock['revision'], 'worldClockHz': clock['rateHz']},
        'removalField': copy.deepcopy(removal.state(engine)['declaration']),
        'fluidLawRevision': fluid.descriptor(engine)['revision'],
        'tissueMechanics': copy.deepcopy(state[hex8.FIELD]['declaration']),
        'cusaPassiveContactRevision': state[passive.FIELD],
        'embeddedVessels': copy.deepcopy(state[vessels.FIELD]['declaration']) if vessels.FIELD in state else None,
        'membranes': copy.deepcopy(state[membranes.FIELD]['declaration']),
    }


def prepared_work_column_box(engine):
    """Cover Hex8 boxes that can serve the local work column during approach and cutting."""
    import numpy as np
    from resectionlab import surgical_embedded_vessels as vessels
    from resectionlab import surgical_tissue_mechanics_v4 as hex8

    lo, hi = vessels._box_index(engine)
    state = engine.state[hex8.FIELD]
    declaration = state['declaration']
    if not declaration.get('recentre', True):
        return lo, hi
    pitch = engine.scene.spacing[2]
    outward = engine.scene.affine[:3, 2] / pitch
    centre = np.asarray(declaration['centerRasMm'])
    width = declaration['halfWidthMm']
    steps = math.ceil(2 * width / pitch)
    size = hi - lo
    for depth in np.linspace(-width, width, 2 * steps + 1):
        point = centre + depth * outward
        if not hex8._near_tissue(engine, point):
            continue
        offset, origin = hex8._shift_to(engine, state, point)
        if np.any(np.abs(offset) > size / 4.):
            lo = np.minimum(lo, origin - .5)
            hi = np.maximum(hi, origin - .5 + size)
    return lo, hi


def prepared_vessel_declaration(live, action, notes, *, max_paths):
    """Embed paths with movable rod nodes in the declared Hex8 element box."""
    import numpy as np
    from resectionlab import surgical_embedded_vessels as vessels

    lo, hi = prepared_work_column_box(live.engine)
    coverage_refusals = {'EMBEDDED_VESSELS_PATH_OUTSIDE_PATCH', 'EMBEDDED_VESSELS_PATH_TOO_SHORT_IN_PATCH'}
    declaration = action['embeddedVessels']
    admitted, refused = [], []
    for path in declaration['paths']:
        trial = {**action, 'embeddedVessels': {**declaration, 'paths': [path]}}
        probe = live.engine.fork()
        outcome = probe.step(trial)
        if outcome['status'] != 'accepted':
            reason = outcome.get('reason')
            if reason not in coverage_refusals:
                raise ValueError(f'Declare the model: embeddedVessels {path}: {reason}')
            refused.append({'path': path, 'reason': reason})
            continue
        rod = vessels._geometry(probe)[path]
        inside = vessels._index(probe, np.delete(rod.rest, rod.arc_ends, axis=0))
        if np.any(np.all((inside >= lo) & (inside < hi), axis=1)):
            admitted.append(path)
            if len(admitted) == max_paths:
                break
        else:
            # The solver holds every node on this rod. The bound lumen stays
            # in the scene and still participates in contact and guard queries.
            refused.append({'path': path, 'reason': 'EMBEDDED_VESSELS_NO_MOVABLE_NODE_IN_WORK_COLUMN'})
    status = 'admitted' if not refused else 'admitted-subset' if admitted else 'not-applicable'
    notes.append({'item': 'embeddedVessels', 'status': status,
                  'admittedPaths': admitted, 'refusedPaths': refused})
    return {**action, 'embeddedVessels': {**declaration, 'paths': admitted}} if admitted else None


def prepared_start_command(args, output, landmarks):
    if args.declare_models != 'sandbox':
        raise ValueError('PREPARED_START_REQUIRES_SANDBOX_CONFIGURATION')
    summary = prepare_start(args.source, output, landmarks, stepping_revision=args.stepping_revision)
    print(json.dumps({k: summary[k] for k in ('sceneId', 'position', 'stateId', 'wallSeconds')},
                     default=str), flush=True)


def prepared_site_anchors(scene, landmarks):
    """Keep the nominal site first, then search tissue under the authored dural footprint."""
    import numpy as np
    from resectionlab.surgical_patch_centre import exposed_cortex, flap_centre

    yield landmarks
    dura = scene.properties['operativeExposureV1']['bodies']['dura']['cells']
    anchor = landmarks.get('corticalContactRasMm')
    if anchor is None:
        anchor = flap_centre(scene)
    if anchor is None:
        return
    anchor = np.asarray(anchor)
    for point in sorted(scene.points(dura), key=lambda point: np.linalg.norm(point - anchor)):
        cortex = exposed_cortex(scene, point)
        if cortex is not None:
            yield {**landmarks, 'corticalContactRasMm': cortex}


def guarded_prepared_site(engine, landmarks, check, *, check_vessels=True, working_field=False):
    """Select a full-profile route, or retain a registered site for viewing."""
    from resectionlab.surgical_operative_exposure import (
        PREPARED_MIN_CONE_HALF_ANGLE_DEG, prepared_corridor_blocker, prepared_working_cone,
    )
    from resectionlab.surgical_patch_centre import registered_sites
    import numpy as np

    refused, tested = [], set()
    best = None
    best_score = (-1., -1.)
    viewing = None
    outward = np.asarray(landmarks['outwardRasUnit']) if working_field else None
    for site_landmarks in prepared_site_anchors(engine.scene, landmarks):
        check()
        for site, normal in registered_sites(engine.scene, site_landmarks):
            key = tuple(np.round(site, 4)) if working_field else tuple(site)
            if key in tested:
                continue
            tested.add(key)
            check()
            selected = (site.tolist(), {**site_landmarks, 'corticalContactRasMm': site.tolist()})
            blocker = prepared_corridor_blocker(engine, site, check_vessels=check_vessels, full_profile=True)
            if blocker is not None:
                refused.append({'siteRasMm': site.tolist(), 'reason': blocker})
                if viewing is None:
                    viewing = (*selected, blocker)
                continue
            if not working_field:
                return *selected, refused, None
            cone = prepared_working_cone(engine, site, check_vessels=check_vessels, full_profile=True,
                                         angles=(3., PREPARED_MIN_CONE_HALF_ANGLE_DEG))
            alignment = float(normal @ outward)
            # Aim the flat CUSA face at a supported surface it can meet
            # squarely. Keep the best guarded site if the field is limited.
            if cone >= PREPARED_MIN_CONE_HALF_ANGLE_DEG and alignment >= .8:
                return *selected, refused, None
            if (cone, alignment) > best_score:
                best_score = (cone, alignment)
                best = selected
    if best is not None:
        return *best, refused, None
    if viewing is not None:
        site, selected_landmarks, blocker = viewing
        return site, selected_landmarks, refused, blocker
    raise ValueError('PATCH_CENTRE_UNKNOWN: no registered pia inside the dural opening')


def prepare_start(source, output, landmarks, *, stepping_revision=None, check=lambda: None):
    from hashlib import sha256
    from shutil import copyfile
    from time import perf_counter
    import numpy as np
    from resectionlab.desktop_bridge import BridgeSession
    from resectionlab.surgical_environment import load_environment
    from resectionlab.surgical_operative_exposure import PREPARED_PROPERTY, prepared_declaration, expand_runs
    from resectionlab.surgical_operative_exposure import prepared_field_metrics, validate_prepared_passive_settle
    from resectionlab.surgical_pial_boundary import PROPERTY as PIAL_BOUNDARY
    from resectionlab.surgical_source_surfaces import ASSET_NAME
    from rehearse_glioma_walkthrough import DesktopEpisode, dump
    from host_rehearsal_actions import site_up_position
    from integrated_rehearsal import CONFIGURATION, opening_declarations, patch_declarations, setup_blockers
    from resectionlab.surgical_patch_centre import REGISTERED_PIA

    check()
    source_scene = load_environment(source)
    if PREPARED_PROPERTY not in source_scene.properties:
        raise ValueError('PREPARED_START_REQUIRES_PREPARED_EXPOSURE')
    if PIAL_BOUNDARY not in source_scene.properties:
        raise ValueError('PREPARED_START_REQUIRES_REGISTERED_PIA')
    prepared = prepared_declaration(source_scene)
    del source_scene
    configuration_bytes = CONFIGURATION.read_bytes()
    configuration = json.loads(configuration_bytes)
    if configuration.get('schema') != 'resectionlab.integrated-configuration.v1':
        raise ValueError('INTEGRATED_CONFIGURATION_SCHEMA')
    landmarks = {**landmarks, 'patchSiteRule': 'registered-pia-v1'}
    output.mkdir(parents=True, exist_ok=False)
    companion = source.with_name(ASSET_NAME)
    if companion.is_file():
        copyfile(companion, output / ASSET_NAME)
    with TemporaryDirectory(dir=output) as scratch, closing(BridgeSession(Path(scratch))) as bridge:
        DesktopEpisode(bridge, source.absolute(), output, landmarks, False)
    live = DirectEpisode(output / 'editable-start.ressectionlab', output, landmarks, check=check)
    if live.scene.identity != landmarks['sceneId'] or live.case_hash != landmarks['caseHash']:
        raise ValueError('Source geometry and landmarks differ')
    if live.engine.actions:
        raise ValueError('PREPARED_START_REQUIRES_POSITION_ZERO')
    begin = perf_counter()
    live.phase = 'approach'
    try:
        stepping, removal_field, fluid = opening_declarations(configuration)
        if stepping_revision is not None:
            stepping['steppingRevision'] = stepping_revision
        for item in (stepping, removal_field):
            names = sorted(k for k in item if k not in ('slot', 'operation'))
            live.step('Declare the model: ' + ', '.join(names), item)
        # The assumed opening is already at rest. Positioning advances the
        # world, so configure the patch before the first gravitational load.
        blockers = setup_blockers(live.engine, landmarks)
        if blockers:
            raise ValueError('NOT_A_DECLARATION_STATE: ' + ', '.join(blockers))
        vascular_evidence = any(layer.get('role') == 'angiography_vessel'
                                for layer in live.scene.properties['hostRehearsalV1']['layers'])
        centre, site_landmarks, corridor_refusals, access_reason = guarded_prepared_site(
            live.engine, landmarks, check, check_vessels=vascular_evidence,
            working_field=prepared['rule']['schema'] == 'resectionlab.opening-by-rule.field-v2',
        )
        centre_ijk = np.rint(live.scene.inverse[:3, :3] @ np.asarray(centre)
                             + live.scene.inverse[:3, 3]).astype(int)
        col_idx = int(centre_ijk[0]) * int(live.scene.shape[1]) + int(centre_ijk[1])
        dural_cols = set(expand_runs(
            prepared['duralOpening']['columnRuns'],
            max_index=live.scene.shape[0] * live.scene.shape[1],
            label='duralOpening.column',
        ))
        if col_idx not in dural_cols:
            raise ValueError(f'PATCH_CENTRE_OUTSIDE_DURAL_FOOTPRINT: column {col_idx}')
        patch_actions, notes = patch_declarations(live.engine, centre, configuration, all_vessel_candidates=True)
        notes.insert(0, {'item': 'patchCentre', 'centerRasMm': centre, 'source': REGISTERED_PIA,
                         'blockedCorridorCandidates': corridor_refusals})
        if not vascular_evidence:
            notes.append({'item': 'vesselClearance', 'status': 'UNKNOWN', 'reason': 'No usable angiography layer'})
        declaration_state = {'position': len(live.engine.actions), 'stateId': live.engine.state_id}
        for item in patch_actions:
            if 'embeddedVessels' in item:
                item = prepared_vessel_declaration(live, item, notes,
                                                   max_paths=configuration['patch']['maxVesselPaths'])
                if item is None:
                    continue
            names = sorted(k for k in item if k not in ('slot', 'operation'))
            live.step('Declare the model: ' + ', '.join(names), item)
        live.step('Position the head with the selected craniotomy uppermost',
                  {'slot': 'right', 'operation': 'position', 'duration': .1,
                   'position': site_up_position(prepared['plannedOpening']['outwardRasUnit'])})
        live.step('Declare the model: fluidLawRevision', fluid)
        stand_off = finish_exposed_field(live, site_landmarks, fixed_patch_column=True,
                                        check_vessels=vascular_evidence, access_reason=access_reason)
        check()
        passive_settle = validate_prepared_passive_settle(live.engine)
    except InterruptedError:
        raise
    except Exception:
        live.save('last-accepted')
        raise
    cusa_access = {key: stand_off[key] for key in ('cusaAccess', 'cusaAccessReason') if key in stand_off}
    working_field = prepared_field_metrics(live.engine, np.asarray(stand_off['posedPiaRasMm']),
                                           check_vessels=vascular_evidence, cusa_access=cusa_access)
    live.artifacts['preparedCusaAccess'] = cusa_access
    live.save('cusa-standoff')
    dump(output / 'registered-site.json', stand_off)
    summary = {
        'schema': 'resectionlab.prepared-start.v1',
        'source': str(source),
        'caseHash': live.case_hash,
        'sceneId': live.scene.identity,
        'position': len(live.engine.actions),
        'stateId': live.engine.state_id,
        'wallSeconds': perf_counter() - begin,
        'configurationDigest': 'sha256:' + sha256(configuration_bytes).hexdigest(),
        'declarationState': declaration_state,
        'notes': notes,
        'standOff': stand_off,
        'workingField': working_field,
        'passiveSettle': passive_settle,
        'effectiveDeclarations': effective_declarations(live.engine),
    }
    dump(output / 'prepared-start.json', summary)
    return summary


# The intact start's hands: the scalpel for the incision, the Raney clip applier the assistant uses first.
INTACT_HANDS = (('right', 'scalpel'), ('left', 'raney_clip_applier'))


def prepare_intact_start(source, output, landmarks, *, stepping_revision=3, check=lambda: None, position=None,
                         start_edits=None):
    """Record the positioning and the sandbox opening declarations on an intact source; perform no opening.

    The source is a bound case marked ``intact_opening_planned`` (``plan_opening_by_rule.py --intact-from-rule``).
    The start declares ``exposureGateRevision: 1`` (the opening's procedural gates lifted, its physical ones kept), so
    the patch part of the configuration is declared here too, at the registered-pia centre, rather than at a dural
    opening. Both hands end withdrawn with the opening instruments selected.

    ``position`` is a declared patient position (the fields of ``surgical_position.validate_position``). Without it the
    head is turned until the planned craniotomy is uppermost (``site_up_position``).

    ``start_edits`` is a list of boxes (``surgical_start_edits``): the same start with one more action, which declares
    scalp, bone and dura taken out before the session. It is saved as a prepared field, never as an intact head.
    """
    from hashlib import sha256
    from shutil import copyfile
    from time import perf_counter
    from resectionlab.desktop_bridge import BridgeSession
    from resectionlab.imaging import load_case
    from resectionlab.surgical_host_rehearsal import INTACT_STAGE, PREPARED_PROPERTY
    from resectionlab.surgical_pial_boundary import PROPERTY as PIAL_BOUNDARY
    from resectionlab.surgical_source_surfaces import ASSET_NAME
    from rehearse_glioma_walkthrough import DesktopEpisode, dump
    from host_rehearsal_actions import hands, site_up_position
    from host_rehearsal_frame import TableEpisode
    from integrated_rehearsal import CONFIGURATION, opening_declarations, patch_centre, patch_declarations, setup_blockers

    check()
    case = load_case(source)
    marked = (case.metadata.get('integrated_rehearsal') or {})
    properties = case.metadata['surgical_properties']
    if marked.get('stage') != INTACT_STAGE or PREPARED_PROPERTY in properties:
        raise ValueError('INTACT_START_REQUIRES_INTACT_OPENING_PLAN')
    if PIAL_BOUNDARY not in properties:
        raise ValueError('INTACT_START_REQUIRES_REGISTERED_PIA')
    plan = json.loads(json.dumps(marked['openingPlan'], default=dict))
    # The source study the host rehearsal was derived from (its derived case id less the rehearsal suffix).
    patient = case.case_id.split('-OPERATIVE-REHEARSAL')[0]
    del case
    configuration_bytes = CONFIGURATION.read_bytes()
    configuration = json.loads(configuration_bytes)
    if configuration.get('schema') != 'resectionlab.integrated-configuration.v1':
        raise ValueError('INTEGRATED_CONFIGURATION_SCHEMA')
    output.mkdir(parents=True, exist_ok=False)
    companion = source.with_name(ASSET_NAME)
    if companion.is_file():
        copyfile(companion, output / ASSET_NAME)
    with TemporaryDirectory(dir=output) as scratch, closing(BridgeSession(Path(scratch))) as bridge:
        DesktopEpisode(bridge, source.absolute(), output, landmarks, False)
    live = DirectEpisode(output / 'editable-start.ressectionlab', output, landmarks, check=check)
    if live.scene.identity != landmarks['sceneId'] or live.case_hash != landmarks['caseHash']:
        raise ValueError('Source geometry and landmarks differ')
    if live.engine.actions:
        raise ValueError('INTACT_START_REQUIRES_POSITION_ZERO')
    begin = perf_counter()
    live.phase = 'approach'
    try:
        live.step('Position the head with the selected craniotomy uppermost' if position is None
                  else 'Position the head as declared for this start',
                  {'slot': 'right', 'operation': 'position', 'duration': .1,
                   'position': site_up_position(landmarks['outwardRasUnit']) if position is None else position})
        stepping, removal_field, fluid = opening_declarations(configuration)
        stepping['steppingRevision'] = stepping_revision
        for item in (stepping, removal_field, fluid):
            names = sorted(k for k in item if k not in ('slot', 'operation'))
            live.step('Declare the model: ' + ', '.join(names), item)
        # As the recorded host opening: both idle instruments are parked clear of the planned incision.
        table = TableEpisode(live)
        parked = dict(zip(('left', 'right'), hands(table)))
        for side, tool in INTACT_HANDS:
            parked[side].withdraw(f'Park the {side} instrument clear of the planned incision')
            slot = live.engine.state['slots'][side]
            if slot['instrument'] != tool:
                live.step(f'Select {tool} for the {side} hand',
                          {'slot': side, 'operation': 'exchange', 'duration': .1, 'instrument': tool})
        live.step('Declare the model: exposureGateRevision',
                  {'slot': 'left', 'operation': 'configure', 'exposureGateRevision': 1})
        check()
        pending = setup_blockers(live.engine, landmarks)
        patch = None
        centre, rule = patch_centre(live.engine, landmarks) if not pending else (None, None)
        if centre is not None:
            actions, notes = patch_declarations(live.engine, centre, configuration)
            for item in actions:
                if 'embeddedVessels' in item:   # as the prepared start: only paths with a movable node in the patch
                    item = prepared_vessel_declaration(live, item, notes,
                                                       max_paths=configuration['patch']['maxVesselPaths'])
                    if item is None:
                        continue
                names = sorted(k for k in item if k not in ('slot', 'operation', 'duration'))
                live.step('Declare the model: ' + ', '.join(names), item)
            patch = {'status': 'declared', 'rule': rule, 'centerRasMm': [round(float(v), 2) for v in centre],
                     'notes': [n['item'] for n in notes]}
    except InterruptedError:
        raise
    except Exception:
        live.save('last-accepted')
        raise
    if start_edits is not None:
        live.step('Declare the prepared field: scalp, bone and dura taken out over the target',
                  {'slot': 'left', 'operation': 'configure', 'startEdits': {'revision': 1, 'solids': start_edits}})
    name = 'intact-start' if start_edits is None else 'prepared-field'
    live.save(name)
    state = live.engine.state
    exposure = live.view['operativeExposureV1']['bodies']
    summary = {
        'schema': 'resectionlab.prepared-start.v1',
        'kind': 'intact',
        'stage': INTACT_STAGE,
        'label': marked['label'],
        'patientId': patient,
        'startFile': 'intact-start.ressectionlab',
        'source': str(source),
        'caseHash': live.case_hash,
        'sceneId': live.scene.identity,
        'position': len(live.engine.actions),
        'stateId': live.engine.state_id,
        'wallSeconds': perf_counter() - begin,
        'configurationDigest': 'sha256:' + sha256(configuration_bytes).hexdigest(),
        'openingActions': 0,
        'openingPlan': plan,
        'patchDeclaration': patch or {'status': 'pending', 'rule': 'integrated_rehearsal.setup_blockers',
                                      'blockers': pending},
        'exposureGateRevision': live.engine.state.get('exposureGateRevision'),
        'bodies': {name: {key: body[key] for key in ('status', 'angleRad', 'cutCount', 'heldBy')}
                   for name, body in exposure.items()},
        'hands': {side: {key: state['slots'][side][key] for key in ('instrument', 'inserted', 'active', 'position')}
                  for side in ('left', 'right')},
        'effectiveDeclarations': intact_declarations(live.engine),
    }
    if start_edits is not None:
        field = state['startEditsV1']
        summary.update(kind='prepared', stage=field['stage'], label=field['statement'], startFile='prepared-field.ressectionlab',
                       startEdits=field, openedBy='declaration on the intact start, not an operation')
        summary['openingPlan'] = {**plan, 'performed': False}
    dump(output / 'prepared-start.json', summary)
    return summary


def intact_declarations(engine):
    """The declarations an intact start holds (the patch part is absent until the declaration state)."""
    from resectionlab import surgical_fluid_hydrostatic as fluid, surgical_removal_field as removal
    from resectionlab import surgical_tissue_mechanics_v4 as hex8, surgical_world_clock as world

    state = engine.state
    clock = state[world.FIELD]
    return {
        'patientPosition': copy.deepcopy(state['patientPosition']),
        'stepping': {'steppingRevision': clock['revision'], 'worldClockHz': clock['rateHz']},
        'removalField': copy.deepcopy(removal.state(engine)['declaration']),
        'fluidLawRevision': fluid.descriptor(engine)['revision'],
        'tissueMechanics': copy.deepcopy(state[hex8.FIELD]['declaration']) if hex8.enabled(engine) else None,
        'procedurePolicy': copy.deepcopy(engine._procedure_policy),
        'closureReadiness': copy.deepcopy(state.get('closureReadinessV1')),
    }


def intact_start_command(args, output, landmarks):
    position = None
    if args.position_declaration is not None:
        from resectionlab.surgical_position import validate_position
        position = json.loads(args.position_declaration.read_text())
        validate_position(position)
    edits = None if args.start_edits is None else json.loads(args.start_edits.read_text())
    summary = prepare_intact_start(args.source, output, landmarks, position=position, start_edits=edits)
    print(json.dumps({k: summary[k] for k in ('sceneId', 'position', 'stateId', 'wallSeconds', 'stage')},
                     default=str), flush=True)


def replay_command(args, output, landmarks):
    from hashlib import sha256
    from time import perf_counter
    from engine_segment_bench import load_package
    from resectionlab.desktop_bridge import BridgeSession
    from rehearse_glioma_walkthrough import DesktopEpisode, dump
    from integrated_rehearsal import CONFIGURATION
    output.mkdir(parents=True, exist_ok=False)
    configuration_bytes = CONFIGURATION.read_bytes()
    with TemporaryDirectory() as scratch, closing(BridgeSession(Path(scratch))) as bridge:
        DesktopEpisode(bridge, args.source.absolute(), output, landmarks, False)
    live = DirectEpisode(output / 'editable-start.ressectionlab', output, landmarks)
    if live.scene.identity != landmarks['sceneId']:
        raise ValueError('Source geometry and landmarks differ')
    recorded = load_package(args.recorded)[1]['actions']
    witness = args.recorded.with_suffix('.json')
    receipt = json.loads(witness.read_text()) if witness.is_file() else None
    live.phase = 'dura'
    begin = perf_counter()
    try:
        summary = replay_standoff(live, recorded, landmarks, cutter=args.cutter, receipt=receipt,
                                  settle_seconds=args.settle_seconds, stage_registered_site=args.registered_site,
                                  stepping_revision=args.stepping_revision)
        if args.registered_site:
            summary['registeredStandOff'] = finish_exposed_field(live, landmarks)
    except Exception:
        live.save('last-accepted')
        raise
    summary.update(wallSeconds=perf_counter() - begin, recorded=str(args.recorded), position=len(live.engine.actions),
                   stateId=live.engine.state_id, sceneId=live.scene.identity, caseHash=live.case_hash,
                   configurationDigest='sha256:' + sha256(configuration_bytes).hexdigest(),
                   effectiveDeclarations=effective_declarations(live.engine))
    live.save(args.cutter + '-standoff')
    dump(output / 'replay-summary.json', summary)
    print(json.dumps({k: summary[k] for k in ('patchDeclared', 'notes', 'stoppedBeforeRecordedIndex', 'position',
                                              'stateId', 'wallSeconds')}, default=str), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    run = commands.add_parser('run')
    run.add_argument('source', type=Path)
    run.add_argument('--landmarks', type=Path, required=True)
    run.add_argument('--output', type=Path, required=True)
    run.add_argument('--through', choices=STAGES, default='closure')
    run.add_argument('--resume', action='store_true', help='Continue a named checkpoint on its own practice branch')
    run.add_argument('--stop-after', help='Continuation checkpoint name after which the run stops (staged runs)')
    run.add_argument('--wall-budget-seconds', type=float,
                     help='Stop at the next stage checkpoint once this much wall time is spent (direct runs)')
    run.add_argument('--direct', action='store_true',
                     help='Use the in-process engine from an intact source or an embedded checkpoint')
    run.add_argument('--declare-models', choices=('integrated', 'sandbox'),
                     help='With --direct: declare the integrated models after positioning or in a continuation fork')
    again = commands.add_parser('replay', help='Re-execute a recorded opening on a bound intact case under the sandbox set')
    again.add_argument('source', type=Path)
    again.add_argument('--landmarks', type=Path, required=True)
    again.add_argument('--recorded', type=Path, required=True, help='Package whose recorded actions are re-executed')
    again.add_argument('--output', type=Path, required=True)
    again.add_argument('--cutter', default='cusa', help='Stop at this instrument\'s stand-off (before its first apply)')
    again.add_argument('--registered-site', action='store_true',
                       help='Declare and stage on the registered lesion-facing cortical site')
    again.add_argument('--settle-seconds', type=float, default=0.,
                       help='At the first tools-out state after the opening, wait up to this long for the lattice to rest')
    again.add_argument('--stepping-revision', type=int, choices=(2, 3),
                       help='Override the sandbox stepping revision at declaration (same clock rate)')
    for name, intent in (
        ('stand-off', 'Stage inactive CUSA above the registered cortex from an open-dura checkpoint'),
        ('probe-patch', 'Record a stock dissector loading the patch from a separate copy of the stand-off'),
    ):
        command = commands.add_parser(name, help=intent)
        command.add_argument('source', type=Path)
        command.add_argument('--landmarks', type=Path, required=True)
        command.add_argument('--output', type=Path, required=True)
    prep = commands.add_parser('prepared-start',
                               help='Record positioning and sandbox declarations on a prepared-exposure source and stage CUSA stand-off')
    prep.add_argument('source', type=Path)
    prep.add_argument('--landmarks', type=Path, required=True)
    prep.add_argument('--output', type=Path, required=True)
    prep.add_argument('--declare-models', choices=('sandbox',), default='sandbox')
    intact = commands.add_parser('intact-start',
                                 help='Record positioning and the sandbox opening declarations on an intact source '
                                      '(opening planned, not performed); both hands withdrawn')
    intact.add_argument('source', type=Path)
    intact.add_argument('--landmarks', type=Path, required=True)
    intact.add_argument('--output', type=Path, required=True)
    intact.add_argument('--position-declaration', type=Path,
                        help='A declared patient position (JSON) instead of the craniotomy turned uppermost')
    intact.add_argument('--start-edits', type=Path,
                        help='Boxes (JSON) of scalp, bone and dura to declare as taken out: saves prepared-field.ressectionlab instead')
    prep.add_argument('--stepping-revision', type=int, choices=(2, 3),
                      help='Override the sandbox stepping revision before either tool is inserted (same clock rate)')
    run.add_argument('--cache', type=Path, help='Persistent verified-cache directory under testcases/outputs for resumed runs')
    run.add_argument('--allow-cold-replay', action='store_true',
                     help='Replay the checkpoint when the cache has no entry for it (default with --cache: refuse with CACHE_MISS)')
    run.add_argument('--provisional', action='store_true',
                     help='Development only: admit an entry verified under different code, labelled provisional')
    verify = commands.add_parser('audit')
    verify.add_argument('package', type=Path)
    verify.add_argument('--require-complete', action='store_true')
    reopen = commands.add_parser('reopen', help='Verify cold and warm desktop bridge reopening in two fresh processes')
    reopen.add_argument('package', type=Path)
    reopen.add_argument('--output', type=Path, required=True, help='New directory for the isolated cache and timing receipt')
    args = parser.parse_args()
    if args.command == 'reopen':
        from host_reopen_verifier import verify_reopening
        print(verify_reopening(args.package, args.output))
        return
    from rehearse_glioma_walkthrough import DesktopEpisode, audit
    if args.command == 'audit':
        audit(args.package, require_complete=args.require_complete)
        return
    from plan_host_access import _output
    output = _output(args.output)
    from host_rehearsal_frame import TableEpisode
    landmarks = json.loads(args.landmarks.read_text())
    if args.command == 'prepared-start':
        prepared_start_command(args, output, landmarks)
        return
    if args.command == 'intact-start':
        intact_start_command(args, output, landmarks)
        return
    if args.command == 'replay':
        if args.registered_site:
            if args.cutter != 'cusa':
                parser.error('--registered-site stages the CUSA')
            landmarks['patchSiteRule'] = 'registered-pia-v1'
        replay_command(args, output, landmarks)
        return
    if args.command in ('stand-off', 'probe-patch'):
        from rehearse_glioma_walkthrough import dump
        landmarks['patchSiteRule'] = 'registered-pia-v1'
        output.mkdir(parents=True, exist_ok=False)
        live = DirectEpisode(args.source, output, landmarks)
        if live.scene.identity != landmarks['sceneId'] or live.case_hash != landmarks['caseHash']:
            raise ValueError('Source geometry and landmarks differ')
        stand_off = args.command == 'stand-off'
        operation = finish_exposed_field if stand_off else prove_patch_contact
        try:
            witness = operation(live, landmarks)
        except Exception:
            live.save('last-accepted')
            raise
        live.save('cusa-standoff' if stand_off else 'patch-contact')
        dump(output / 'registered-site.json', witness)
        print(json.dumps(witness), flush=True)
        return
    if args.direct:
        if args.cache is not None:
            parser.error('--direct uses no bridge cache')
        output.mkdir(parents=True, exist_ok=args.resume)
        source = args.source.absolute()
        if not args.resume:
            from resectionlab.desktop_bridge import BridgeSession
            with TemporaryDirectory() as scratch, closing(BridgeSession(Path(scratch))) as bridge:
                DesktopEpisode(bridge, source, output, landmarks, False)
            source = output / 'editable-start.ressectionlab'
        declarations = {'integrated': integrated_declarations(), 'sandbox': sandbox_declarations}.get(args.declare_models)
        live = TableEpisode(DirectEpisode(source, output, landmarks, declarations))
        if args.wall_budget_seconds is not None:
            from time import perf_counter
            live.live.wall_deadline = perf_counter() + args.wall_budget_seconds
        from host_staged_operation import ClosureRefused, WallBudgetSpent
        try:
            perform(live, landmarks, args.through, args.stop_after)
            save_run_endpoint(live, args.through, stop_after=args.stop_after)
        except WallBudgetSpent as spent:
            print('WALL_BUDGET_SPENT:', spent, flush=True)
            raise SystemExit(3)
        except ClosureRefused as refused:
            # An honest refusal: the recorded readiness state is saved and closure is not attempted.
            live.save('closure-refused')
            print('CLOSURE_REFUSED:', refused, flush=True)
            raise SystemExit(4)
        except Exception:
            live.save('last-accepted')
            raise
        return
    output.mkdir(parents=True, exist_ok=False)
    from resectionlab.desktop_bridge import BridgeSession
    with TemporaryDirectory() as scratch, closing(BridgeSession(Path(scratch))) as bridge:
        if args.declare_models is not None:
            parser.error('--declare-models forks a checkpoint in process; use it with --resume --direct')
        if args.cache is not None:
            cache = args.cache.absolute()
            if '..' in cache.parts or not cache.is_relative_to(ROOT / 'testcases' / 'outputs'):
                parser.error('Choose a cache directory under testcases/outputs')
            cache.mkdir(parents=True, exist_ok=True)
            bridge.surgical_cache_root = cache
            # A resumed run is warm or refuses with the cache's reason; a cold replay is an explicit choice.
            bridge.surgical_require_warm_open = args.resume and not args.allow_cold_replay
            bridge.surgical_allow_provisional = args.provisional
        live = TableEpisode(DesktopEpisode(bridge, args.source, output, landmarks, args.resume))
        try:
            perform(live, landmarks, args.through, args.stop_after)
            save_run_endpoint(live, args.through, stop_after=args.stop_after)
        except Exception:
            live.save('last-accepted')
            raise


if __name__ == '__main__':
    main()
